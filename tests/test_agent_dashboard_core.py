"""Pure lifecycle-core tests: pairing, queue, stream health, assignment,
contract shape, robustness. The suite runs in CI only (hardware rule: no
pytest on the local Mac)."""

import json

import agent_dashboard_core as core


# ---------------------------------------------------------------- fixtures

def ts(epoch):
    """Daemon-style ISO ts (whole seconds UTC) from an epoch float."""
    return core.iso(epoch)


def run_line(epoch, rid, repo="masoudghanbarii/R", issue=30, **kw):
    d = {"ts": ts(epoch), "kind": "run_started", "run_id": rid, "repo": repo,
         "issue": issue, "event": "issues", "action": "opened",
         "models": ["ollama-cloud/m", "llamacpp/q"], "log": "/x/run.log"}
    d.update(kw)
    return json.dumps(d)


def exit_line(epoch, repo="masoudghanbarii/R", issue=30, code=0,
              model="ollama-cloud/m", duration=10.0, **kw):
    d = {"ts": ts(epoch), "kind": "agent_exit", "repo": repo, "issue": issue,
         "model": model, "exit_code": code, "duration_s": duration}
    d.update(kw)
    return json.dumps(d)


def finish_line(epoch, rid, status="success", duration=12.0, **kw):
    d = {"ts": ts(epoch), "kind": "run_finished", "run_id": rid,
         "status": status, "model": "ollama-cloud/m", "session": "ses_x",
         "duration_s": duration}
    d.update(kw)
    return json.dumps(d)


def retry_line(epoch, rid, model="ollama-cloud/m", exit_code=1, **kw):
    d = {"ts": ts(epoch), "kind": "model_retry", "run_id": rid,
         "model": model, "exit_code": exit_code}
    d.update(kw)
    return json.dumps(d)


def queued_line(epoch, delivery, repo="masoudghanbarii/R", issue=30,
                size=1, **kw):
    d = {"ts": ts(epoch), "kind": "queued", "event": "issues", "repo": repo,
         "issue": issue, "action": "opened", "delivery": delivery,
         "queue_size": size}
    d.update(kw)
    return json.dumps(d)


def seen_line(epoch, delivery, **kw):
    d = {"ts": ts(epoch), "kind": "event_seen", "event": "issues",
         "delivery": delivery, "signature": True}
    d.update(kw)
    return json.dumps(d)


def build(texts=None, ledger=None, now=None, **kw):
    texts = ["\n".join(t) + "\n" if isinstance(t, (list, tuple)) else t
             for t in (texts or [])]
    return core.build_lifecycle(texts, ledger, now=now, **kw)


# ------------------------------------------------------- lifecycle pairing

def test_pair_in_flight():
    t_seen, t_queued, t_started, now = 1089.0, 1090.0, 1100.0, 1130.0
    p = build([[run_line(t_started, 7), seen_line(t_seen, "d1"),
                queued_line(t_queued, "d1", size=2)]], now=now)
    assert len(p["in_flight"]) == 1
    r = p["in_flight"][0]
    assert r["run_id"] == 7 and r["in_flight"] is True and r["status"] is None
    assert r["elapsed_s"] == 30.0
    assert r["queued_iso"] == ts(t_queued) and r["queue_position"] == 2
    assert p["assignments"] == {"masoudghanbarii/R#30": {
        "run_id": 7, "issue": 30, "repo": "masoudghanbarii/R",
        "event": "issues", "action": "opened",
        "started_iso": ts(t_started), "elapsed_s": 30.0}}


def test_pair_finished():
    t0, t1, t2 = 100.0, 110.0, 111.5
    p = build([[run_line(t0, 2), exit_line(t1, code=0, duration=10.0),
                finish_line(t2, 2, duration=12.0)]], now=t2 + 1)
    r = p["recent_runs"][0]
    assert r["run_id"] == 2 and r["status"] == "success"
    assert r["in_flight"] is False and r["flagged"] is None
    assert r["exit_code"] == 0 and r["exit_iso"] == ts(t1)
    assert r["finished_iso"] == ts(t2) and r["duration_s"] == 12.0
    assert p["in_flight"] == []


def test_pair_exited_not_recorded():
    t0, t1, now = 100.0, 110.0, 200.0
    p = build([[run_line(t0, 3), exit_line(t1, code=1)]], now=now)
    r = p["recent_runs"][0]
    assert r["flagged"] == "exited_not_recorded"
    assert r["in_flight"] is False and r["status"] is None
    assert r["exit_code"] == 1 and r["exit_iso"] == ts(t1)
    assert r["exit_duration_s"] == 10.0
    assert p["assignments"] == {}


def test_model_retry_chain():
    t0 = 100.0
    p = build([[run_line(t0, 4),
                exit_line(t0 + 5, code=1, model="ollama-cloud/m"),
                retry_line(t0 + 6, 4, model="ollama-cloud/m", exit_code=1),
                retry_line(t0 + 8, 4, model="llamacpp/q", exit_code=3),
                exit_line(t0 + 20, code=0, model="llamacpp/q"),
                finish_line(t0 + 21, 4, status="success")]], now=t0 + 25)
    r = p["recent_runs"][0]
    assert [m["model"] for m in r["model_retries"]] == \
        ["ollama-cloud/m", "llamacpp/q"]
    assert [m["exit_code"] for m in r["model_retries"]] == [1, 3]
    assert len(r["exits"]) == 2 and r["exit_code"] == 0  # last attempt wins
    # ledger models_tried merge when the log lacks retries
    ledger = {"runs": [{"ts": ts(t0 + 21), "ts_epoch": t0 + 21, "run_id": 5,
                        "repo": "masoudghanbarii/R", "issue": 31,
                        "status": "success",
                        "models_tried": [{"model": "a", "exit_code": 1},
                                         {"model": "b", "exit_code": 0}],
                        "session": "ses_l", "duration_s": 30.0}]}
    p2 = build([[run_line(200.0, 5, issue=31)]], ledger=ledger, now=201.0)
    r2 = [x for x in p2["recent_runs"] if x["run_id"] == 5][0]
    assert r2["status"] == "success" and len(r2["models_tried"]) == 2
    assert r2["session"] == "ses_l"


def test_pair_run_id_collisions():
    # real-data shape (2026-12-08 issue-24): run_id reused 4x by restarts;
    # only the last one actually ran, and only it must close
    lines = [
        run_line(10.0, 1),
        run_line(20.0, 1),
        run_line(30.0, 1),
        run_line(40.0, 1, issue=24),
        json.dumps({"ts": ts(45.0), "kind": "started", "version": 1,
                    "repos": 1, "model_chain": ["m"], "pid": 1}),
        exit_line(70.0, issue=24, code=0, duration=30.0),
        finish_line(71.0, 1),
    ]
    p = build([lines], now=80.0)
    runs = p["recent_runs"]
    closed = [r for r in runs if r["status"] == "success"]
    assert len(closed) == 1 and closed[0]["issue"] == 24
    assert closed[0]["started_iso"] == ts(40.0)   # the run that actually ran
    assert closed[0]["finished_iso"] == ts(71.0)
    assert closed[0]["exit_code"] == 0
    flags = sorted(r["flagged"] for r in runs if r["status"] is None)
    assert flags == ["stale_restart", "stale_restart", "stale_restart"]


def test_pair_finished_without_started_and_stale_restart():
    lines = [
        finish_line(50.0, 99),
        run_line(10.0, 5),
        json.dumps({"ts": ts(60.0), "kind": "started", "version": 1,
                    "repos": 1, "model_chain": ["m"], "pid": 2}),
    ]
    p = build([lines], now=70.0)
    flagged = {r["run_id"]: r["flagged"] for r in p["recent_runs"]}
    assert flagged[99] == "finished_without_started"
    assert flagged[5] == "stale_restart"          # died with the daemon below
    assert p["in_flight"] == []


def test_runner_crashed_never_becomes_in_flight():
    lines = [
        run_line(10.0, 8),
        json.dumps({"ts": ts(11.0), "kind": "runner_crash", "repo":
                    "masoudghanbarii/R", "detail": "KeyError('n')"}),
    ]
    p = build([lines], now=50.0)
    r = p["recent_runs"][0]
    assert r["flagged"] == "runner_crashed" and r["in_flight"] is False


# --------------------------------------------------------- queue snapshot

def test_queue_ordered_position_dedupe():
    lines = [
        seen_line(100.0, "d1"),
        queued_line(101.0, "d1", issue=38, size=1),
        queued_line(102.0, "duplicate-me", issue=39, size=2),
        queued_line(103.0, "duplicate-me", issue=39, size=3),  # dedupe: keep
        queued_line(104.0, "d2", issue=40, size=4),
        # a dispatched queue item + its run_started drops out of the list
        queued_line(105.0, "d3", issue=41, size=5),
        run_line(106.0, 9, issue=41),
    ]
    p = build([lines], now=200.0)
    q = p["queue"]
    assert [e["issue"] for e in q] == [38, 39, 40]   # FIFO oldest-first
    assert q[0]["position"] == 1
    assert q[1]["issue"] == 39 and q[1]["position"] == 3  # dedupe kept the last
    assert q[2]["issue"] == 40 and q[2]["position"] == 4
    assert all(e["issue"] != 41 for e in q)          # dispatched -> excluded
    assert p["recent_runs"][0]["run_id"] == 9 and \
        p["recent_runs"][0]["queue_position"] == 5
    assert q[1]["delivery"] == "duplicate-me"


def test_queue_stale_flags_prior_daemon_generation():
    lines = [
        queued_line(10.0, "old", issue=1, size=1),   # pre-restart, lost
        json.dumps({"ts": ts(20.0), "kind": "started", "version": 1,
                    "repos": 1, "model_chain": ["m"], "pid": 3}),
        queued_line(30.0, "new", issue=2, size=1),
    ]
    p = build([lines], now=60.0)
    stale_by = {e["issue"]: e["stale"] for e in p["queue"]}
    assert stale_by == {2: False, 1: True}


def test_queue_drops_recorded():
    lines = [
        json.dumps({"ts": ts(1.0), "kind": "queue_full_drop",
                    "repo": "masoudghanbarii/R", "issue": 2}),
        json.dumps({"ts": ts(2.0), "kind": "queue_full_drop",
                    "repo": "masoudghanbarii/R", "issue": 3}),
    ]
    p = build([lines], now=10.0)
    assert [d["issue"] for d in p["queue_drops"]] == [3, 2]  # newest first


# ---------------------------------------------------------- assignment map

def test_assignment_map_only_in_flight():
    lines = [
        run_line(100.0, 1, issue=10),
        run_line(110.0, 2, issue=11),
        exit_line(120.0, issue=10),   # no finish -> exited_not_recorded
    ]
    p = build([lines], now=130.0)
    assert set(p["assignments"]) == {"masoudghanbarii/R#11"}
    assert p["assignments"]["masoudghanbarii/R#11"]["run_id"] == 2


# ------------------------------------------------------------ stream health

def _smee_lines():
    return [
        json.dumps({"ts": ts(1000.0), "kind": "smee_stream_open"}),
        json.dumps({"ts": ts(1005.0), "kind": "smee_ready"}),
        json.dumps({"ts": ts(1060.0), "kind": "smee_stream_error",
                    "error": "ConnectionResetError(54)"}),
        json.dumps({"ts": ts(1060.0), "kind": "smee_stream_closed",
                    "retry_in": 1}),
        json.dumps({"ts": ts(1080.0), "kind": "smee_stream_open"}),
    ]


def test_stream_gap_open_error_open():
    entries, errs, _ = core.parse_logs(["\n".join(_smee_lines()) + "\n"])
    s = core.stream_health(entries, now=2000.0)
    assert s["health"] == "up"
    assert s["last_open"] == ts(1080.0)
    assert s["last_error"] == ts(1060.0)
    # contract: gap_s = last_open - last_error
    assert s["gap_s"] == 20.0
    assert "20s" in s["missed_window"] and "→" in s["missed_window"]


def test_stream_down_no_marker_kind():
    lines = [
        json.dumps({"ts": ts(100.0), "kind": "smee_stream_open"}),
        json.dumps({"ts": ts(160.0), "kind": "smee_stream_error",
                    "error": "gaierror(8)"}),
        json.dumps({"ts": ts(160.0), "kind": "smee_reconnect",
                    "error": "gaierror(8)", "retry_in": 4.0}),
    ]
    entries, _, _ = core.parse_logs(["\n".join(lines) + "\n"])
    s = core.stream_health(entries, now=200.0)
    assert s["health"] == "down"
    assert s["gap_s"] == 40.0                      # now - last_error (ongoing)
    assert "ongoing" in s["missed_window"] and "gaierror" in s["missed_window"]
    assert s["reconnects"] == 1
    assert s["last_error_detail"]["kind"] == "smee_reconnect"


def test_stream_no_data_and_tolerated_recovered():
    p = build([["{\"ts\": \"%s\", \"kind\": \"ping\"}" % ts(1.0)]], now=10.0)
    assert p["stream"]["health"] == "no-data"
    assert p["stream"]["last_open"] is None and p["stream"]["gap_s"] is None
    p_empty = build([[""]], now=10.0)
    assert p_empty["stream"]["health"] == "no-data"
    # tolerates a future smee_recovered marker kind
    lines = _smee_lines() + [json.dumps(
        {"ts": ts(1090.0), "kind": "smee_recovered", "gap_s": 20.0,
         "missed_window": "20s"})]
    p_rec = build([lines], now=1100.0)
    assert p_rec["stream"]["health"] == "up"
    assert p_rec["stream"]["last_recovered"]["gap_s"] == 20.0


# -------------------------------------------------------------- daemon info

def test_daemon_info_uptime_and_chain():
    lines = [
        json.dumps({"ts": ts(70.0), "kind": "started", "version": 1,
                    "repos": 7, "model_chain": [None, "llamacpp/q"],
                    "pid": 4242}),
        json.dumps({"ts": ts(71.0), "kind": "startup_env", "path": "/x"}),
    ]
    p = build([lines], now=120.0)
    d = p["daemon"]
    assert d["pid"] == 4242 and d["version"] == 1
    assert d["model_chain"] == ["opencode-default", "llamacpp/q"]
    assert d["uptime_s"] == 50.0 and d["repos"] == 7


# ------------------------------------------------- robustness + contract

def test_malformed_lines_count_and_skip():
    text = "\n".join([
        "not json at all",
        "{\"kind\": \"event_seen\", \"ts\": \"%s\"}" % ts(1.0),
        "[1,2,3]",
        "",
        "   ",
        "{}",
    ]) + "\n"
    p = build([text], None, now=2.0)
    assert p["parse_errors"] == 3       # 4 non-blank lines, 1 parsed
    assert not p["queue"] and not p["recent_runs"]


def test_missing_sources_no_data():
    p = build([], None, now=123.0)
    assert p["in_flight"] == [] and p["queue"] == [] and p["recent_runs"] == []
    assert p["stream"]["health"] == "no-data"
    assert p["daemon"] is None and p["parse_errors"] == 0
    assert core.build_lifecycle(None, None, now=1.0)["stream"]["health"] == \
        "no-data"


def test_huge_log_tailed_to_last_5000():
    lines = [json.dumps({"ts": ts(float(i)), "kind": "run_finished",
                         "run_id": i, "status": "failed",
                         "duration_s": 1.0}) for i in range(6000)]
    p = build(["\n".join(lines) + "\n"], None, now=7000.0)
    rids = {r["run_id"] for r in p["recent_runs"]}
    assert len(rids) == 25
    assert 5999 in rids and 999 not in rids
    assert p["recent_runs"][0]["run_id"] == 5999          # newest first
    per_source = p["log_sources"][0]
    assert per_source["lines_considered"] == core.DEFAULT_TAIL


def test_contract_keys():
    lines = [
        run_line(100.0, 1),
        queued_line(101.0, "d", size=1),
        json.dumps({"ts": ts(99.0), "kind": "started", "version": 1,
                    "repos": 2, "model_chain": ["a"], "pid": 9}),
        exit_line(110.0), finish_line(111.0, 1),
    ]
    p = build([lines], ledger={"deliveries": {"x": 1}, "runs": []},
              now=200.0, ledger_sources=[{"path": "/s/ledger.json",
                                          "exists": True, "used": True}])
    for key in ("in_flight", "queue", "recent_runs", "stream", "daemon",
                "parse_errors"):
        assert key in p
    for key in ("health", "last_open", "last_error", "gap_s"):
        assert key in p["stream"]
    for key in ("pid", "version", "model_chain", "uptime_s"):
        assert key in p["daemon"]
    assert p["ledger_sources"] == [{"path": "/s/ledger.json", "exists": True,
                                    "used": True}]
    assert p["ledger_stats"]["runs_recorded"] == 0


def test_build_never_raises_on_garbage_inputs():
    garbage = [42, None, {"not": "a list"}, "\x00\xff\xfe junk bytes"]
    p = build([str(garbage)], "not-a-dict", now=None)
    assert p["parse_errors"] >= 0
    assert "in_flight" in p
