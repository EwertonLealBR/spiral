#!/usr/bin/env python3
"""agent_dashboard_core — PURE lifecycle builders for the issue-agent dashboard.

Derives a lifecycle snapshot from on-disk truth that the *server* layer
already read (agent_dashboard.py owns all I/O; every function here takes
data and never touches the filesystem):

  - run pairing by run_id (run_started / model_retry / agent_exit /
    run_finished), in-flight detection, `exited_not_recorded` /
    `runner_crashed` / `finished_without_started` flags, and a ledger
    merge for finish truth
  - queue snapshot from `queued` lines (FIFO, position = queue_size,
    dedupe by delivery id, dispatched items drop out)
  - smee stream health derived ONLY from open/error timestamps
    (`smee_recovered` is tolerated if the daemon ever emits it — verified
    absent in agent_daemon.py as of 2026-12-09)
  - daemon info (pid, version, model_chain, uptime) from the `started` line
  - assignment map `repo#issue` -> in-flight run

Log shape (source of truth: /Users/hmac/repositories/issue-agent/
agent_daemon.py, log() at :58): one JSON object per line, fields
`ts` (ISO-8601 UTC) and `kind`, plus per-kind fields:

    event_seen     {event, delivery, signature}
    queued         {event, repo, issue, action, delivery, queue_size}
    run_started    {run_id, repo, issue, event, action, models, log}
    model_retry    {run_id, model, exit_code}
    agent_exit     {repo, issue, model, exit_code, duration_s, session}
                   (NO run_id; one per spawn attempt)
    run_finished   {run_id, status, model, session, duration_s}
    notify_only    {event, delivery, repo, issue, action}
    runner_crash   {repo, detail}                  (no issue)
    queue_full_drop{repo, issue}
    queue_size     = the runner queue size AFTER this enqueue
    started        {version, repos, model_chain, pid}; startup_env {path}
    smee_stream_open {url} | smee_ready {} | smee_stream_error {error}
    smee_stream_closed {retry_in} | smee_reconnect {error, retry_in}

Ledger (source of truth: `Ledger(LEDGER_PATH)` at :790, path
`issue-agent/state/ledger.json`): {"deliveries": {...}, "issue_last_run":
{...}, "runs": [{ts, ts_epoch, run_id, repo, issue, event, action, status,
model, models_tried, session, log, duration_s}]} — `runs` capped to 300.

Standard library only, python3.9+. Malformed input increments
`parse_errors` and never raises.
"""

import json
import time
from datetime import datetime, timezone

RECENT_RUNS = 25
QUEUE_LIMIT = 12
QUEUE_DROPS_LIMIT = 25
DEFAULT_TAIL = 5000
SEEN_MATCH_WINDOW_S = 10.0

STREAM_ERROR_KINDS = (
    "smee_stream_error", "smee_stream_closed", "smee_reconnect",
)
SMEE_READY_KIND = "smee_ready"
SMEE_OPEN_KIND = "smee_stream_open"
SMEE_RECOVERED_KIND = "smee_recovered"  # tolerated if ever emitted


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


def fmt_duration(secs):
    """float seconds -> human 'window' string like '2m 3s' / 'ongoing'; None-safe."""
    if secs is None:
        return None
    try:
        s = max(0.0, float(secs))
    except (TypeError, ValueError):
        return None
    if s < 90:
        return "%ds" % round(s, 1)
    if s < 5400:
        return "%dm %ds" % (s / 60, s % 60)
    return "%dh %dm" % (s / 3600, (s % 3600) / 60)


# --------------------------------------------------------------------------
# Log parsing (pure: takes file TEXTS)
# --------------------------------------------------------------------------

def parse_log_line(line):
    """One daemon JSON log line -> dict, or None (malformed)."""
    try:
        entry = json.loads(line)
    except (ValueError, TypeError):
        return None
    if isinstance(entry, dict) and entry.get("kind"):
        entry["ts_epoch"] = to_epoch(entry.get("ts"))
        return entry
    return None


def _split_tail(text, tail):
    """File text -> list of the LAST `tail` meaningful lines."""
    if not isinstance(text, str):
        return []
    lines = text.splitlines()
    if tail and tail > 0:
        lines = lines[-tail:]
    return lines


def parse_logs(log_texts, tail=DEFAULT_TAIL):
    """Parse daemon-log file texts into chronological entries.

    `log_texts` is a list of file contents (str). The LAST `tail` lines of
    each text are considered; exact duplicate lines are dropped (the
    launchd stdout mirror is byte-identical to daemon.jsonl); entries are
    returned sorted chronologically. Returns (entries, parse_errors,
    per_source_stats) — never raises.
    """
    texts = [t for t in (log_texts or []) if isinstance(t, str)]
    raw, stats = [], []
    for idx, text in enumerate(texts):
        seen_lines = set()
        considered = parsed = errors = 0
        for line in _split_tail(text, tail):
            stripped = line.strip()
            if not stripped:
                continue  # blank: not a parse error
            considered += 1
            if stripped in seen_lines:
                parsed += 1
                continue  # byte-identical duplicate between mirror files
            seen_lines.add(stripped)
            try:
                entry = parse_log_line(stripped)
            except Exception:
                entry = None
            if entry is None:
                errors += 1
                continue
            raw.append((idx, entry.get("ts_epoch") or 0.0, len(raw), entry))
            parsed += 1
        stats.append({
            "index": idx, "lines_considered": considered,
            "lines_parsed": parsed, "parse_errors": errors,
        })
    raw.sort(key=lambda t: (t[1], t[0], t[2]))
    return [t[3] for t in raw], sum(s["parse_errors"] for s in stats), stats


def _entry_ts(entry):
    """Timestamp of a parsed log entry, float epoch or None."""
    return to_epoch(entry.get("ts_epoch") if entry.get("ts_epoch") is not None
                    else entry.get("ts"))


# --------------------------------------------------------------------------
# Run pairing
# --------------------------------------------------------------------------

def _new_run(entry):
    return {
        "run_id": entry.get("run_id"),
        "repo": entry.get("repo"),
        "issue": entry.get("issue"),
        "event": entry.get("event"),
        "action": entry.get("action"),
        "models": entry.get("models") or [],
        "log": entry.get("log"),
        "queued_ts": None, "queued_iso": None,
        "queue_position": None, "delivery": None,
        "seen_ts": None, "seen_iso": None,
        "started_ts": _entry_ts(entry),
        "started_iso": entry.get("ts"),
        "exits": [],
        "model_retries": [],
        "session": None,
        "exit_code": None,
        "exit_ts": None, "exit_iso": None, "exit_duration_s": None,
        "status": None,                  # from run_finished (or ledger merge)
        "finished_ts": None, "finished_iso": None,
        "duration_s": None,
        "models_tried": [],              # from ledger row
        "in_flight": False,
        "flagged": None,
        "elapsed_s": None,
    }


def _open_key(run):
    return (run.get("repo"), run.get("issue"))


def _run_sort_key(run):
    """Chronological key across log-paired / orphan / ledger-only records."""
    ts = run.get("started_ts") or run.get("finished_ts") \
        or run.get("exit_ts") or run.get("queued_ts") or 0.0
    return ts


def _merge_ledger_row(run, row, ts_of=lambda r: to_epoch(r.get("ts_epoch", r.get("ts")))):
    """Ledger row is authoritative finish truth; never demote a status."""
    if run["status"] is None and row.get("status"):
        run["status"] = row.get("status")
        run["finished_ts"] = run["finished_ts"] or ts_of(row)
        run["finished_iso"] = run["finished_iso"] or iso(ts_of(row))
        run["duration_s"] = run["duration_s"] if run["duration_s"] is not None \
            else row.get("duration_s")
    run["session"] = run["session"] or row.get("session")
    tried = row.get("models_tried")
    if isinstance(tried, list) and not run["models_tried"]:
        run["models_tried"] = [t for t in tried if isinstance(t, dict)]
    if run.get("model") is None and row.get("model"):
        run["model"] = row.get("model")


def pair_runs(entries, ledger_runs=None, now=None):
    """Pair daemon log entries into run lifecycle records.

    Rules (derived from agent_daemon.py, not from the prototype):
    - `run_started` opens a run; `queued`/`event_seen` pair to the run they
      preceded (by delivery id + repo#issue + chronology).
    - `agent_exit` has NO run_id — it attaches to the newest OPEN run with
      the same repo+issue; every attempt exit is kept in `exits`.
    - `run_finished(run_id)` closes the match: prefer an open run with that
      run_id that received an exit (the exit precedes the finish in the
      same thread, seconds apart); else the newest open run with that
      run_id; colliding/stale run_ids (ledger ids repeat — `next_run_id()`
      is len(runs)+1 and ids are reused across restarts) are tolerated:
      other open runs with the same id simply stay open.
    - `run_finished` for an unknown run_id yields an orphan record flagged
      "finished_without_started".
    - `runner_crash(repo)` (loop crash, no spawn happened) attaches to the
      newest open run of that repo with no exit yet and flags it
      "runner_crashed" (the run never ran; it will never finish).
    - A started run with an exit but no run_finished flags
      "exited_not_recorded"; a started run with neither exit nor finish is
      in-flight.
    - `ledger_runs` (state/ledger.json rows) merge finish truth + models.
    Returns all records (chronological, oldest first).
    """
    ledger_runs = [r for r in (ledger_runs or []) if isinstance(r, dict)]
    by_run_id = {}
    for row in ledger_runs:
        rid = row.get("run_id")
        if rid is not None:
            by_run_id[rid] = row  # last row per id wins (ledger keeps newest)
    last_started_ts = max(((_entry_ts(e) or 0.0) for e in entries
                            if e.get("kind") == "started"), default=None)

    runs = []
    claimed_by_row = set()   # indices of queued entries already paired
    pending_seen = []        # event_seen entries (pair to queued by delivery)
    ledger_consumed = set()  # ids of ledger rows merged into log-paired runs

    for entry in entries:
        kind = entry.get("kind")
        ts = _entry_ts(entry)

        if kind == "event_seen":
            pending_seen.append(entry)
            continue

        if kind == "queued":
            pair = {}
            deliver = entry.get("delivery")
            for cand in reversed(pending_seen):
                if deliver and cand.get("delivery") == deliver:
                    pair = {"seen_ts": _entry_ts(cand), "seen_iso": cand.get("ts")}
                    pending_seen.remove(cand)
                    break
            entry["_pair"] = pair
            continue

        if kind != "run_started":
            continue

        run = _new_run(entry)
        # queued phase: the latest queued (repo+issue) at/before this start
        for i in range(len(entries) - 1, -1, -1):
            cand = entries[i]
            if cand.get("kind") != "queued" or i in claimed_by_row:
                continue
            cand_ts = _entry_ts(cand)
            if cand_ts is None or ts is None or cand_ts > ts:
                continue
            if cand.get("repo") != run.get("repo") \
                    or cand.get("issue") != run.get("issue"):
                continue
            pair = cand.get("_pair") or {}
            run["queued_ts"] = cand_ts
            run["queued_iso"] = cand.get("ts")
            run["queue_position"] = cand.get("queue_size")
            run["delivery"] = cand.get("delivery")
            if pair.get("seen_ts") is not None:
                run["seen_ts"] = pair["seen_ts"]
                run["seen_iso"] = pair["seen_iso"]
            claimed_by_row.add(i)
            break
        runs.append(run)

    def find_open(pred, at=None):
        """Newest run matching pred; `at` = wall-clock of the log line —
        runs that START after `at` are invisible (they don't exist yet on
        the daemon's timeline; the agent_exit line carries no run_id, so a
        later reuse of the same repo+issue must not steal an old exit)."""
        for run in reversed(runs):
            if at is not None and run.get("started_ts") is not None \
                    and run["started_ts"] > at:
                continue
            if pred(run):
                return run
        return None

    for entry in entries:  # second pass: attach progress to opened runs
        kind = entry.get("kind")
        ts = _entry_ts(entry)

        if kind == "model_retry":
            run = find_open(lambda r: r["run_id"] == entry.get("run_id"), at=ts)
            if run is not None:
                run["model_retries"].append({
                    "model": entry.get("model"),
                    "exit_code": entry.get("exit_code"),
                    "ts": entry.get("ts"),
                })

        elif kind == "agent_exit":
            exit_line = {
                "model": entry.get("model"),
                "exit_code": entry.get("exit_code"),
                "duration_s": entry.get("duration_s"),
                "session": entry.get("session"),
                "ts": entry.get("ts"),
            }
            run = find_open(lambda r: _open_key(r) == (entry.get("repo"),
                                                       entry.get("issue"))
                            and r["status"] is None,
                            at=ts)
            if run is not None:
                run["exits"].append(exit_line)
                # keep the LATEST attempt's exit as the headline
                run["exit_code"] = entry.get("exit_code")
                run["exit_ts"] = ts
                run["exit_iso"] = entry.get("ts")
                run["exit_duration_s"] = entry.get("duration_s")
                if entry.get("session"):
                    run["session"] = entry.get("session")

        elif kind == "runner_crash":
            run = find_open(lambda r: (r.get("repo") == entry.get("repo")
                                       and r["exit_code"] is None
                                       and r["status"] is None),
                            at=ts)
            if run is not None:
                run["crashed_ts"] = ts
                run["crash_detail"] = entry.get("detail")

        elif kind == "run_finished":
            rid = entry.get("run_id")
            close = find_open(
                lambda r: r["run_id"] == rid and r["status"] is None
                and r["exit_code"] is not None,
                at=ts)
            if close is None:
                close = find_open(
                    lambda r: r["run_id"] == rid and r["status"] is None,
                    at=ts)
            if close is not None:
                close["status"] = entry.get("status")
                close["finished_ts"] = ts
                close["finished_iso"] = entry.get("ts")
                close["duration_s"] = entry.get("duration_s")
                if entry.get("session"):
                    close["session"] = entry.get("session")
                if entry.get("model"):
                    close["model"] = entry.get("model")
            else:
                runs.append(_orphan_finish(entry, ts))

    _classify_runs(runs, by_run_id, ledger_consumed, now=now,
                   last_started_ts=last_started_ts)
    _merge_ledger_only_runs(runs, ledger_runs, by_run_id, ledger_consumed)
    runs.sort(key=_run_sort_key)
    return runs


def _orphan_finish(entry, ts):
    return {
        "run_id": entry.get("run_id"), "repo": None, "issue": None,
        "event": None, "action": None, "models": [],
        "models_tried": [], "model_retries": [], "exits": [],
        "queued_ts": None, "queued_iso": None, "queue_position": None,
        "delivery": None, "seen_ts": None, "seen_iso": None,
        "started_ts": None, "started_iso": None,
        "log": entry.get("log"),
        "session": entry.get("session"),
        "model": entry.get("model"),
        "exit_code": None, "exit_ts": None, "exit_iso": None,
        "exit_duration_s": None,
        "status": entry.get("status"),
        "finished_ts": ts, "finished_iso": entry.get("ts"),
        "duration_s": entry.get("duration_s"),
        "in_flight": False,
        "flagged": "finished_without_started",
        "elapsed_s": None,
    }


def _classify_runs(runs, by_run_id, ledger_consumed, now=None,
                   last_started_ts=None):
    """Classify unclosed runs + merge ledger finish truth. Mutates runs.

    Ledger-row targeting is exit-aware: with reused run_ids (ledger
    `next_run_id` = len(runs)+1 repeats after pruning/restarts), the row
    belongs to the run whose agent_exit sits within a few seconds of the
    row's finish ts (the daemon logs agent_exit → run_finished seconds
    apart in one thread); fallback = newest still-open run with that id.
    """
    for rid, row in by_run_id.items():
        if rid not in ledger_consumed and isinstance(row, dict):
            target = _pick_ledger_target(runs, rid, row)
            if target is not None:
                _merge_ledger_row(target, row)
                ledger_consumed.add(rid)

    for run in runs:
        if run["status"] is not None:
            run["in_flight"] = False
        elif run.get("exit_code") is not None:
            # exit recorded but never followed by run_finished
            run["flagged"] = "exited_not_recorded"
            run["in_flight"] = False
        elif run.get("crash_detail") is not None:
            # the runner loop crashed before spawning — the run never ran
            run["flagged"] = "runner_crashed"
            run["in_flight"] = False
        elif run.get("started_ts") is not None and last_started_ts is not None \
                and run["started_ts"] < last_started_ts:
            # predates the newest daemon start: the process died with this
            # run in flight — it can never finish; do not fake in-flight
            run["flagged"] = "stale_restart"
            run["in_flight"] = False
        else:
            run["in_flight"] = True
            st = run.get("started_ts")
            if st is not None and now is not None:
                run["elapsed_s"] = round(max(0.0, now - st), 1)


def _pick_ledger_target(runs, rid, row):
    """The run whose exit timestamp matches the ledger row's finish time."""
    if row.get("status") is None:
        return None  # partial row: carry no finish truth
    row_ts = to_epoch(row.get("ts_epoch", row.get("ts")))
    exited = [r for r in runs if r["run_id"] == rid and r.get("exit_ts")]
    if row_ts is not None:
        near = [r for r in exited
                if abs(r["exit_ts"] - row_ts) <= 5.0]
        if len(near) == 1:
            return near[0]
    open_runs = [r for r in runs
                 if r["run_id"] == rid and r["status"] is None]
    if open_runs:
        return max(open_runs, key=lambda r: r.get("started_ts") or 0.0)
    if exited:
        return max(exited, key=lambda r: r["exit_ts"])
    return None


def _merge_ledger_only_runs(runs, ledger_runs, by_run_id, ledger_consumed):
    """Ledger rows with no `run_started` in the visible log window become
    ledger-only records (post-rotation history) — never in-flight."""
    for row in ledger_runs:
        rid = row.get("run_id")
        if rid is None or rid in ledger_consumed or rid not in by_run_id:
            continue
        if row.get("status") is None:
            continue  # partial row: nothing truthful to show
        run = _ledger_only_run(row)
        _merge_ledger_row(run, row)
        if run["status"] is None:
            continue
        runs.append(run)
        ledger_consumed.add(rid)


def _ledger_only_run(row):
    ts = to_epoch(row.get("ts_epoch", row.get("ts")))
    return {
        "run_id": row.get("run_id"), "repo": row.get("repo"),
        "issue": row.get("issue"), "event": row.get("event"),
        "action": row.get("action"), "models": [],
        "models_tried": [t for t in (row.get("models_tried") or [])
                         if isinstance(t, dict)],
        "model_retries": [], "exits": [],
        "queued_ts": None, "queued_iso": None, "queue_position": None,
        "delivery": None, "seen_ts": None, "seen_iso": None,
        "started_ts": ts, "started_iso": iso(ts) if ts else None,
        "log": row.get("log"),
        "session": row.get("session"), "model": row.get("model"),
        "exit_code": None, "exit_ts": None, "exit_iso": None,
        "exit_duration_s": None,
        "status": None, "finished_ts": ts, "finished_iso": iso(ts) if ts else None,
        "duration_s": row.get("duration_s"),
        "in_flight": False,
        "flagged": "ledger_only",
        "elapsed_s": None,
    }


# --------------------------------------------------------------------------
# Snapshots
# --------------------------------------------------------------------------

def queue_snapshot(entries, limit=QUEUE_LIMIT, now=None):
    """Pending queue from `queued` lines.

    - FIFO order (oldest first); the newest `limit` events are kept.
    - position = the daemon's queue_size (honored verbatim).
    - dedupe by delivery: the latest occurrence per delivery wins.
    - dispatched events (consumed by a paired run_started with the same
      repo+issue after the queued line) drop OUT of the pending list.
    - entries older than the newest `started` line are marked stale=True
      (the in-memory queue died with the daemon restart).
    """
    now = to_epoch(now) if now is not None else time.time()
    queued = [e for e in entries if e.get("kind") == "queued"]
    queued = queued[-limit:] if limit and limit > 0 else queued

    # dedupe by delivery (keep the latest occurrence per delivery id)
    by_delivery = {}
    for pos, e in enumerate(queued):
        key = e.get("delivery") or "nodelivery@%d" % pos
        by_delivery[key] = pos
    deduped = [e for pos, e in enumerate(queued)
               if by_delivery[e.get("delivery") or "nodelivery@%d" % pos] == pos]

    # dispatched: a run_started with same repo+issue at/after the queued ts
    starts = [(e.get("repo"), e.get("issue"), _entry_ts(e))
              for e in entries if e.get("kind") == "run_started"]
    last_started = max((e["ts_epoch"] or 0.0 for e in entries
                        if e.get("kind") == "started"), default=None)

    out = []
    for e in deduped:
        ts = _entry_ts(e)
        dispatched = any(rk == e.get("repo") and ri == e.get("issue")
                         and rt is not None and ts is not None and rt >= ts
                         for rk, ri, rt in starts)
        if dispatched:
            continue
        out.append({
            "ts": e.get("ts"),
            "ts_epoch": ts,
            "event": e.get("event"),
            "repo": e.get("repo"),
            "issue": e.get("issue"),
            "action": e.get("action"),
            "delivery": e.get("delivery"),
            "position": e.get("queue_size"),
            "elapsed_s": round(max(0.0, now - ts), 1)
            if ts is not None and now is not None else None,
            "stale": bool(last_started is not None and ts is not None
                          and ts < last_started),
        })
    out.sort(key=lambda x: (x["ts_epoch"] is None, x["ts_epoch"] or 0.0))
    return out


def queue_drops(entries, limit=QUEUE_DROPS_LIMIT):
    """Recent queue_full_drop events (enqueue declined), newest first."""
    out = [{
        "ts": e.get("ts"),
        "repo": e.get("repo"),
        "issue": e.get("issue"),
    } for e in entries if e.get("kind") == "queue_full_drop"]
    return list(reversed(out[-limit:]))


def stream_health(entries, now=None):
    """Smee stream health from open/error timestamps only.

    - health: "down" if the newest bad (error/closed/reconnect) line is
      newer than the newest good (open/ready/recovered) line; "up" if a
      good line exists; "no-data" if no smee lines at all (or no log).
    - gap_s (per the contract): after a open→error→open recovery,
      `gap_s = last_open - last_error` (the down stretch that just ended);
      while down, `gap_s = now - last_error` (ongoing).
    - missed_window: human string for the same span.
    - `smee_recovered` is tolerated if the daemon ever emits it.
    """
    now = to_epoch(now) if now is not None else time.time()
    last_open = last_ready = last_error = None
    last_error_detail = None
    last_recovered = None
    reconnects = errors_n = 0
    for entry in entries:
        kind = entry.get("kind")
        ts = _entry_ts(entry)
        if kind == SMEE_OPEN_KIND:
            last_open = ts
        elif kind == SMEE_READY_KIND:
            last_ready = ts
        elif kind in STREAM_ERROR_KINDS and ts is not None:
            errors_n += 1
            if kind == "smee_reconnect":
                reconnects += 1
            if last_error is None or ts >= last_error:
                last_error = ts
                last_error_detail = {
                    "kind": kind,
                    "error": entry.get("error"),
                    "retry_in": entry.get("retry_in"),
                }
        elif kind == SMEE_RECOVERED_KIND and ts is not None:
            last_recovered = {
                "ts": entry.get("ts"), "ts_epoch": ts,
                "gap_s": entry.get("gap_s"),
                "missed_window": entry.get("missed_window"),
            }
    goods = [t for t in (last_open, last_ready,
                         last_recovered["ts_epoch"] if last_recovered else None)
             if t is not None]
    last_good = max(goods) if goods else None

    if last_good is None and last_error is None:
        health = "no-data"
    elif last_error is not None and (last_good is None or last_error > last_good):
        health = "down"
    else:
        health = "up"

    gap_s = None
    missed_window = None
    if health == "down" and last_error is not None:
        gap_s = round(max(0.0, now - last_error), 1)
        missed_window = "ongoing %s (down since %s)" % (
            fmt_duration(now - last_error),
            (last_error_detail or {}).get("error") or "unknown error")
    elif health == "up" and last_open is not None and last_error is not None \
            and last_open >= last_error:
        # contract: gap_s = last_open - last_error (the just-ended down stretch)
        gap_s = round(max(0.0, last_open - last_error), 1)
        missed_window = "%s (%s → %s)" % (
            fmt_duration(gap_s), iso(last_error), iso(last_open))

    return {
        "health": health,
        "last_open": iso(last_open),
        "last_error": iso(last_error),
        "gap_s": gap_s,
        "missed_window": missed_window,
        "last_ready": iso(last_ready),
        "last_error_detail": last_error_detail,
        "last_recovered": last_recovered,
        "errors": errors_n,
        "reconnects": reconnects,
    }


def daemon_info(entries, now=None):
    """PID/version/model_chain/uptime from the newest `started` line."""
    now = to_epoch(now) if now is not None else time.time()
    started, startup_env = None, None
    for entry in entries:
        if entry.get("kind") == "started":
            started = entry
        elif entry.get("kind") == "startup_env":
            startup_env = entry
    if not started:
        return None
    chain = started.get("model_chain")
    if isinstance(chain, list):
        chain = [m if m is not None else "opencode-default" for m in chain]
    repos = started.get("repos")
    ts = _entry_ts(started)
    return {
        "pid": started.get("pid"),
        "version": started.get("version"),
        "model_chain": chain if chain is not None else [],
        "repos": repos if isinstance(repos, int) else None,
        "started_iso": started.get("ts"),
        "uptime_s": round(now - ts, 1) if ts is not None and now else None,
        "path_env": (startup_env or {}).get("path"),
    }


def assignment_map(runs, now=None):
    """`repo#issue` -> in-flight run (pure run-state derivation)."""
    now = to_epoch(now) if now is not None else time.time()
    out = {}
    for run in runs:
        if run.get("in_flight") and run.get("repo") and run.get("issue"):
            key = "{repo}#{n}".format(repo=run["repo"], n=run["issue"])
            out[key] = {
                "run_id": run.get("run_id"),
                "issue": run.get("issue"),
                "repo": run.get("repo"),
                "event": run.get("event"),
                "action": run.get("action"),
                "started_iso": run.get("started_iso"),
                "elapsed_s": run.get("elapsed_s"),
            }
    return out


# --------------------------------------------------------------------------
# Payload assembly (the /api/lifecycle contract)
# --------------------------------------------------------------------------

def build_lifecycle(log_texts, ledger_data, now=None,
                    ledger_sources=None, tail=DEFAULT_TAIL):
    """Assemble the /api/lifecycle payload. Takes data, never I/O.

    Contract keys (plus informational extras):
    {in_flight, queue, recent_runs(25 newest first), stream:{health,
    last_open, last_error, gap_s}, daemon:{pid, version, model_chain,
    uptime_s}, parse_errors}
    Never raises; missing/empty inputs produce empty sections and
    stream.health "no-data".
    """
    try:
        now = to_epoch(now) if now is not None else time.time()
        entries, parse_errors, per_source = parse_logs(log_texts, tail=tail)

        ledger = ledger_data if isinstance(ledger_data, dict) else {}
        ledger_runs = [r for r in (ledger.get("runs") or [])
                       if isinstance(r, dict)]

        runs = pair_runs(entries, ledger_runs=ledger_runs, now=now)
        in_flight = [r for r in runs if r.get("in_flight")]
        ranked = sorted(runs, key=_run_sort_key)
        recent = list(reversed(ranked))[:RECENT_RUNS]
        queue = queue_snapshot(entries, now=now)
        drops = queue_drops(entries)

        return {
            "generated_ts": iso(now),
            "in_flight": in_flight,
            "assignments": assignment_map(runs, now=now),
            "queue": queue,
            "queue_drops": drops,
            "recent_runs": recent,
            "stream": stream_health(entries, now=now),
            "daemon": daemon_info(entries, now=now),
            "ledger_stats": {
                "deliveries_tracked": len(ledger.get("deliveries") or {}),
                "issue_last_run": len(ledger.get("issue_last_run") or {}),
                "runs_recorded": len(ledger_runs),
            },
            "ledger_sources": ledger_sources if ledger_sources is not None else [],
            "log_sources": per_source,
            "parse_errors": parse_errors,
        }
    except Exception as exc:  # never crash the server on bad data
        return {
            "generated_ts": iso(now) if now is not None else None,
            "in_flight": [], "assignments": {}, "queue": [], "queue_drops": [],
            "recent_runs": [],
            "stream": {"health": "no-data", "last_open": None,
                       "last_error": None, "gap_s": None,
                       "missed_window": None},
            "daemon": None, "ledger_stats": {}, "ledger_sources": [],
            "log_sources": [], "parse_errors": -1,
            "error": repr(exc)[:200],
        }
