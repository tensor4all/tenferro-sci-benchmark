# 2026-11-28: campaign started

Moved unchanged from `docs/worklog.md` on 2026-11-29 (one file per workstream). Paths are those of the time: `runs/<id>`, `inputs/`, `oracle/`, `arms/<arm>`, `benchlib/`; [docs/results.md](../results.md) maps each to where it is now. Commands written as run through the host's job gate (`ai-run build`/`ai-run measure`) record how this host ran them; the repository does not depend on that tool ([docs/timing-policy.md](../timing-policy.md)).


- Scope: the functions of tenferro-sci-rs#10 and #12 (both on local branches,
  PRs held until this campaign's results). Arms: permissive C/C++/Fortran,
  Rust crates, Julia and SciPy, and GSL (GPL, separate executable).
- No existing tenferro-sci benchmark in any tensor4all repository: code search
  over the organisation for `tenferro-sci`, `specials`, `tenferro-special`,
  `besselj`, `lambertw`, `expint` found only design and paper documents. The
  only adjacent hit is tenferro-benchmark's `public_api_coverage.yaml`, which
  uses `jax.scipy.special.erf` as the counterpart of tenferro's core `erf` op.
- Location: created as `tensor4all/tenferro-sci-benchmark`, in the shape of
  tlinalg-benchmark. Moving the recording onto campaign-toolkit is open: the
  toolkit is built around timing, and this campaign also records accuracy.
- Measured revision: `pins/tenferro-sci-rs.rev`, written by `scripts/pin.sh`.
  The first pin, `8560122`, is the local branch `specials-integration`
  (`specials-bessel-int-12` with `specials-expint-10` merged in). It is not on
  GitHub yet, because the #10 and #12 PRs wait for this campaign. Until the
  branches are pushed, a reader cannot fetch that commit; the run manifests
  record it anyway.
- Oracle: Arb through python-flint 0.9.0, and MPFR 4.2.2 through gmpy2 2.3.2,
  both checked to cover every function in scope. python-flint's argument
  order is `arb(x).expint(n)` for `E_n(x)`; it was first called the other way
  round in the feasibility check, and the generator must test it.
- Not mpmath: `mpmath.expint(200, 400)` returns different negative values at
  300 and 400 bits (found in the #10 review).
- Host: WSL2 guest, AMD Ryzen 9 6900HX (8 cores, 16 threads, SMT pairs
  (0,1)…(14,15), one shared 16 MiB L3). `ai-run` measures on CPUs 8–15
  (physical cores 4–7) and builds on 0–7 (physical cores 0–3).
