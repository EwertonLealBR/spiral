#!/usr/bin/env python3
"""agent_dashboard_core — pure lifecycle builders for the issue-agent dashboard.

Reads the daemon's on-disk truth (state/ledger.json, logs/launchd.out.log,
logs/runs/*.log) and derives a lifecycle snapshot:

  - run pairing by run_id (run_started / model_retry / agent_exit /
    run_finished), flagging in-flight and exit-not-recorded states
  - queue snapshot from `queued` log lines (position = queue_size)
  - smee stream health (last open/error/recovered + current gap)
  - daemon info (PID, version, model chain, uptime from the `started` line)
  - assignment map issue -> in-flight run (pure run-state derivation; label
    presence is impossible to verify offline)

Standard library only, python3.9+. No HTTP anywhere (agent_dashboard.py is
the thin server). Every line/file is parsed defensively: malformed input
increments `parse_errors` and never raises.
"""

import json
import os
import time
from datetime import datetime, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(SCRIPT_DIR)          # issue-agent/
LEDGER_PATH = os.path.join(ROOT_DIR, "state", "ledger.json")
LOG_DIR = os.path.join(ROOT_DIR, "logs")
OUT_LOG_PATH = os.path.join(LOG_DIR, "launchd.out.log")
RUNS_DIR = os.path.join(LOG_DIR, "runs")

RECENT_RUNS = 25
QUEUE_LIMIT = 12
MAX_PARSE_LINES = 4000
SEEN_MATCH_WINDOW_S = 10.0


def to_epoch(ts):
    """Coerce a timestamp (epoch float/int, ISO-8601 string) to float, else None."""
    if isinstance(ts, bool) or ts is None:
        return None
    if isinstance(ts, (int, float)):
        return float(ts)
    if isinstance(ts, str):
        s = ts.strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            pass
        try:
            if s.endswith(("Z", "z")):  # 'Z' unsupported in py3.9's fromisoformat
                s = s[:-1] + "+00:00"
            return float(datetime.fromisoformat(s).timestamp())
        except (ValueError, TypeError, OSError, OverflowError):
            return None
    return None


def iso(ts):
    """Epoch -> ISO-8601 UTC string; None-safe."""
    ts = to_epoch(ts)
    if ts is None:
        return None
    return datetime(*time.gmtime(ts)[:6], tzinfo=timezone.utc).isoformat()


def parse_log_line(line):
    """One daemon JSON log line -> dict, or None (malformed)."""
    try:
        entry = json.loads(line)
    except (ValueError, TypeError):
        return None
    if isinstance(entry, dict) and entry.get("kind"):
        ts = to_epoch(entry.get("ts"))
        try:
            entry["ts_epoch"] = ts if ts is not None else 0.0
        except Exception:
            entry["ts_epoch"] = 0.0
        return entry
    return None


def tail_entries(path, max_entries=MAX_PARSE_LINES):
    """Read the tail of a JSONL file. Returns (entries, parse_errors).
    The whole file is read (log rotates at 5 MB), the newest
    `max_entries` parsed lines are kept in order."""
    if not path or not os.path.exists(path):
        return [], 0
    entries, parse_errors = [], 0
    try:
        with open(path, "r", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return [], 0
    for line in lines[-max_entries:]:
        try:
            entry = parse_log_line(line)
        except Exception:
            entry = None
        if entry is None:
            parse_errors += 1
            continue
        entries.append(entry)
    return entries, parse_errors


# --------------------------------------------------------------------------
# Run pairing
# --------------------------------------------------------------------------

def _entry_ts(entry):
    """Timestamp of a (parsed or raw) log entry, float epoch or None."""
    ts = entry.get("ts_epoch")
    if ts is not None:
        return to_epoch(ts)
    return to_epoch(entry.get("ts"))


def _new_run(entry):
    return {
        "run_id": entry.get("run_id"),
        "repo": entry.get("repo"),
        "issue": entry.get("issue"),
        "event": entry.get("event"),
        "action": entry.get("action"),
        "models": entry.get("models") or [],
        "log": entry.get("log"),
        "started_ts": _entry_ts(entry),
        "started_iso": entry.get("ts"),
        "seen_ts": None,
        "seen_iso": None,
        "queued_ts": None,
        "queued_iso": None,
        "exits": [],
        "model_retries": [],
        "session": None,
        "exit_code": None,
        "exit_ts": None,
        "status": None,           # from run_finished (or ledger merge)
        "finished_ts": None,
        "finished_iso": None,
        "duration_s": None,
        "in_flight": False,
        "flagged": None,
        "log_rel": None,
        "log_size": None,
        "log_mtime_iso": None,
    }


def _open_key(run):
    return (run.get("repo"), run.get("issue"))


def pair_runs(entries, ledger_runs=None):
    """Pair daemon log entries into run lifecycle records.

    - run_started opens a run; run_finished(run_id) closes it.
    - agent_exit attaches to the newest open run with the same repo+issue
      (the log line carries no run_id).
    - a run_started without run_finished stays in_flight;
      an agent_exit without run_finished sets flagged="exit_not_recorded".
    - run_finished for an unknown run_id yields an orphan record flagged
      "finished_without_started" (mismatched run ids are tolerated).
    - ledger_runs (ledger.json `runs` rows) merge/override finish truth.
    Returns runs in chronological (oldest-first) order.
    """
    ledger_runs = ledger_runs or []
    by_run_id = {}
    for row in ledger_runs:
        if isinstance(row, dict):
            rid = row.get("run_id")
            if rid is not None:
                by_run_id[rid] = row

    runs, orphans = [], []
    pending_seen, pending_queue = [], []
    for entry in entries:
        kind = entry.get("kind")
        if kind == "event_seen":
            pending_seen.append(entry)
            continue
        if kind == "queued":
            pending_queue.append(entry)
            continue
        if kind != "run_started":
            continue
        run = _new_run(entry)
        # "seen" phase: an event_seen inside the match window before the
        # matching queued entry (heuristic: event_seen carries no repo/issue)
        q = None
        for cand in reversed(pending_queue):
            if (cand.get("repo"), cand.get("issue")) == \
                    (run.get("repo"), run.get("issue")):
                q = cand
                break
        if q is not None:
            pending_queue.remove(q)
            run["queued_ts"] = _entry_ts(q)
            run["queued_iso"] = q.get("ts")
            run["position"] = q.get("queue_size")
            seen = None
            for cand in reversed(pending_seen):
                if run["queued_ts"] is not None and \
                        0 <= run["queued_ts"] - (_entry_ts(cand) or 0) \
                        <= SEEN_MATCH_WINDOW_S:
                    seen = cand
                    break
            if seen is not None:
                pending_seen.remove(seen)
                run["seen_ts"] = _entry_ts(seen)
                run["seen_iso"] = seen.get("ts")
        runs.append(run)

    for entry in entries:  # second pass: attach progress to opened runs
        kind = entry.get("kind")
        ts = _entry_ts(entry)
        if kind == "model_retry":
            for run in reversed(runs):
                if run["run_id"] == entry.get("run_id") and run["status"] is None \
                        and run.get("exited_fully") is not True:
                    run["model_retries"].append({
                        "model": entry.get("model"),
                        "exit_code": entry.get("exit_code"),
                        "ts": entry.get("ts"),
                    })
                    break
        elif kind == "agent_exit":
            for run in reversed(runs):
                if run["status"] is None and run.get("exit_code") is None and \
                        _open_key(run) == (entry.get("repo"), entry.get("issue")):
                    run["exits"].append({
                        "model": entry.get("model"),
                        "exit_code": entry.get("exit_code"),
                        "duration_s": entry.get("duration_s"),
                        "ts": entry.get("ts"),
                    })
                    run["exit_code"] = entry.get("exit_code")
                    run["exit_ts"] = ts
                    run["exit_iso"] = entry.get("ts")
                    run["exit_duration_s"] = entry.get("duration_s")
                    if entry.get("session"):
                        run["session"] = entry.get("session")
                    break
        elif kind == "run_finished":
            closed = False
            for run in reversed(runs):
                if run["run_id"] == entry.get("run_id") and run["status"] is None \
                        and run.get("closed") is not True:
                    run["status"] = entry.get("status")
                    run["finished_ts"] = ts
                    run["finished_iso"] = entry.get("ts")
                    run["duration_s"] = entry.get("duration_s")
                    run["closed"] = True
                    if entry.get("session"):
                        run["session"] = entry.get("session")
                    if entry.get("model"):
                        run["model"] = entry.get("model")
                    closed = True
                    break
            if not closed:
                orphans.append({
                    "run_id": entry.get("run_id"), "repo": None, "issue": None,
                    "status": entry.get("status"),
                    "finished_ts": ts, "finished_iso": entry.get("ts"),
                    "duration_s": entry.get("duration_s"),
                    "in_flight": False, "flagged": "finished_without_started",
                })

    for run in runs:
        row = by_run_id.get(run["run_id"])  # ledger is authoritative finish truth
        if row and run["status"] is None:
            run["status"] = row.get("status")
            run["finished_ts"] = run["finished_ts"] or _entry_ts(row)
            run["finished_iso"] = run["finished_iso"] or iso(row.get("ts_epoch"))
            run["duration_s"] = row.get("duration_s")
            run["session"] = run["session"] or row.get("session")
        if run["status"] is None:
            if run.get("exit_code") is not None:
                run["in_flight"] = False
                run["flagged"] = "exit_not_recorded"
            else:
                run["in_flight"] = True
        run.pop("closed", None)
        run.pop("exited_fully", None)
    runs.extend(orphans)
    return runs


# --------------------------------------------------------------------------
# Snapshots
# --------------------------------------------------------------------------

def queue_snapshot(entries, limit=QUEUE_LIMIT):
    """Recent `queued` events, newest first; position = queue_size."""
    out = []
    for entry in entries:
        if entry.get("kind") == "queued":
            out.append({
                "ts": entry.get("ts"),
                "event": entry.get("event"),
                "repo": entry.get("repo"),
                "issue": entry.get("issue"),
                "action": entry.get("action"),
                "delivery": entry.get("delivery"),
                "position": entry.get("queue_size"),
                "run_id": entry.get("run_id"),
            })
    return list(reversed(out[-limit:]))


def stream_health(entries, now=None):
    """Smee stream health: last open/error/recovered + current gap."""
    now = to_epoch(now) if now is not None else time.time()
    last_open = last_ready = last_bad = last_bad_reason = None
    last_recovered = None
    for entry in entries:
        kind = entry.get("kind")
        ts = _entry_ts(entry)
        if kind == "smee_stream_open":
            last_open = ts
        elif kind == "smee_ready":
            last_ready = ts
        elif kind in ("smee_stream_error", "smee_reconnect", "smee_stream_closed"):
            if last_bad is None or ts >= last_bad:
                last_bad = ts
                last_bad_reason = {k: entry.get(k) for k in
                                   ("error", "retry_in") if entry.get(k) is not None}
        elif kind == "smee_recovered":
            last_recovered = {
                "ts": entry.get("ts"), "ts_epoch": ts,
                "gap_s": entry.get("gap_s"),
                "missed_window": entry.get("missed_window"),
                "down_stretch_s": entry.get("down_stretch_s"),
            }
    last_good = max(x for x in (last_open, last_ready) if x is not None) \
        if (last_open is not None or last_ready is not None) else None
    if last_recovered and (last_good is None or last_recovered["ts_epoch"] > last_good):
        last_good = last_recovered["ts_epoch"]
    down = last_bad is not None and (last_good is None or last_bad > last_good)
    current_gap_s = round(now - last_good, 1) if last_good is not None else None
    return {
        "status": "down" if down else ("up" if last_good is not None else "unknown"),
        "last_open_iso": iso(last_open),
        "last_ready_iso": iso(last_ready),
        "last_bad_iso": iso(last_bad),
        "last_bad_reason": last_bad_reason,
        "current_gap_s": current_gap_s,
        "down_since_iso": iso(last_bad) if down else None,
        "last_recovered": last_recovered,
    }


def daemon_info(entries, now=None):
    """PID/version/model chain/uptime from the newest `started` line
    (+ the standalone `startup_env` PATH line, when present)."""
    now = to_epoch(now) if now is not None else time.time()
    started = None
    startup_env = None
    for entry in entries:
        if entry.get("kind") == "started":
            started = entry
        elif entry.get("kind") == "startup_env":
            startup_env = entry
    if not started:
        return None
    ts = _entry_ts(started)
    return {
        "pid": started.get("pid"),
        "version": started.get("version"),
        "model_chain": started.get("model_chain"),
        "repos": started.get("repos"),
        "started_iso": started.get("ts"),
        "uptime_s": round(now - ts, 1) if ts else None,
        "startup_path_env": (startup_env or {}).get("path"),
    }


def assignment_map(runs, now=None):
    """issue->{repo,#num} -> in-flight run info, derived purely from state."""
    now = to_epoch(now) if now is not None else time.time()
    out = {}
    for run in runs:
        if run.get("in_flight") and run.get("repo") and run.get("issue"):
            key = "{repo}#{n}".format(repo=run["repo"], n=run["issue"])
            out[key] = {
                "run_id": run.get("run_id"),
                "started_iso": run.get("started_iso"),
                "elapsed_s": round(now - run["started_ts"], 1)
                if run.get("started_ts") else None,
                "label_applied": True,  # run-state derivation (D2 adds label)
                "event": run.get("event"),
                "action": run.get("action"),
            }
    return out


def load_ledger(path):
    """Read the daemon ledger; returns (data dict or {})."""
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def stat_runs_dir(runs_dir):
    """log basename -> {size, mtime} for logs/runs/*.log (stat only)."""
    out = {}
    try:
        if os.path.isdir(runs_dir):
            for name in os.listdir(runs_dir):
                if not name.endswith(".log"):
                    continue
                try:
                    st = os.stat(os.path.join(runs_dir, name))
                    out[name] = {"size": st.st_size,
                                 "mtime": st.st_mtime}
                except OSError:
                    continue
    except OSError:
        pass
    return out


def _rel_log_path(log_abs):
    """Absolute run-log path -> path relative to ROOT_DIR."""
    if not log_abs:
        return None
    try:
        rel = os.path.relpath(log_abs, ROOT_DIR)
        return rel if not rel.startswith("..") else "logs/runs/" + \
            os.path.basename(log_abs)
    except ValueError:
        return "logs/runs/" + os.path.basename(log_abs or "")


def build_lifecycle(now=None, ledger_path=LEDGER_PATH, out_log_path=OUT_LOG_PATH,
                    runs_dir=RUNS_DIR):
    """Assemble the full /api/lifecycle payload. Never raises."""
    now = to_epoch(now) if now is not None else time.time()
    entries, parse_errors = tail_entries(out_log_path)
    ledger = load_ledger(ledger_path)
    ledger_runs = ledger.get("runs") if isinstance(ledger.get("runs"), list) else []
    runs = pair_runs(entries, ledger_runs=ledger_runs)
    stats = stat_runs_dir(runs_dir)
    for run in runs:
        log_rel = _rel_log_path(run.get("log"))
        if log_rel:
            run["log_rel"] = log_rel
        base = os.path.basename(run.get("log") or "")
        if base in stats:
            run["log_size"] = stats[base]["size"]
            run["log_mtime_iso"] = iso(stats[base]["mtime"])
    return {
        "generated_ts": iso(now),
        "in_flight": [r for r in runs if r.get("in_flight")],
        "assignments": assignment_map(runs, now=now),
        "queue": queue_snapshot(entries),
        "recent_runs": list(reversed(runs))[:RECENT_RUNS],
        "stream": stream_health(entries, now=now),
        "daemon": daemon_info(entries, now=now),
        "ledger_stats": {
            "deliveries_tracked": len(ledger.get("deliveries") or {}),
            "issue_last_run": len(ledger.get("issue_last_run") or {}),
            "runs_recorded": len(ledger_runs),
        },
        "parse_errors": parse_errors,
        "sources": {
            "ledger_exists": os.path.exists(ledger_path),
            "out_log_exists": os.path.exists(out_log_path),
            "run_logs": len(stats),
        },
    }
