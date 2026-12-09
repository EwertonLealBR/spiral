# software_factory

Lifecycle visibility for the agent fleet (the `issue-agent` daemon on this
machine): which issues have agents **assigned**, where in the lifecycle each
run sits — `event_seen → queued → run_started → (model retries) → agent_exit →
run_finished` — plus stream health and a local, loopback-only dashboard.

Re-scoped out of the issue-agent visibility ship by explicit user decision
(2026-12-09): *"let's create a new repository named software_factory and
implement the UI there"* / *"push this new repo to remote"*.

## Run (local, loopback only)

```bash
python3 scripts/agent_dashboard.py --port 8321
# open http://127.0.0.1:8321
```

Reads the daemon's on-disk truth only (ledger file + `logs/launchd.out.log` +
`logs/runs/*.log` under the issue-agent checkout — paths configurable via CLI
flags/env; never writes them). Malformed lines degrade to a `parse_errors`
counter; the server never crashes on a bad line.

## Layout

- `scripts/agent_dashboard.py` — thin stdlib HTTP server (binds 127.0.0.1 only)
- `scripts/agent_dashboard_core.py` — pure lifecycle logic (pairing, queue
  snapshot, assignment map, smee gap math) — the testable seam
- `tests/` — pytest suite (CI-only; hardware rule keeps pytest off this Mac)
- `.github/workflows/ci.yml` — CI on GitHub-hosted runners
- `docs/handoffs/` — driving handoffs in the NyxProtocol house style

## Status

Ground floor seeded from the issue-agent prototype; completion ship in
progress (see `docs/handoffs/`).
