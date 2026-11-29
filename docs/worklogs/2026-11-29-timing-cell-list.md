# 2026-11-29: cell list of the first formal timing run (decided before any formal timing)

Moved unchanged from `docs/worklog.md` on 2026-11-29 (one file per workstream). Paths are those of the time: `runs/<id>`, `inputs/`, `oracle/`, `arms/<arm>`, `benchlib/`; [docs/results.md](../results.md) maps each to where it is now. Commands written as run through the host's job gate (`ai-run build`/`ai-run measure`) record how this host ran them; the repository does not depend on that tool ([docs/timing-policy.md](../timing-policy.md)).


The user chose, from workstream H's cost table: the nine orders {0, 1, 2, 5, 10, 31, 32, 100, 1000}
for `kn`, `yn` and `expn`; latency on the `mixed` array only (throughput on every regime); `mpfr106`
and `arb106` not timed (accuracy references only). Small bands are kept (no `--min-band-points`).
Suite A's medians are reported, suite B is the A/A replicate. Recorded in `docs/protocol.md` §6 as a
pre-run note before the plan was made. The §7 "same accuracy class" for follow-up candidates is still
open and is defined before the timing tables are read as issue candidates.
