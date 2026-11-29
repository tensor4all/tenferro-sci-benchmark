# 2026-11-28: workstream D, the Julia arms and the SciPy arm

Moved unchanged from `docs/worklog.md` on 2026-11-29 (one file per workstream). Paths are those of the time: `runs/<id>`, `inputs/`, `oracle/`, `arms/<arm>`, `benchlib/`; [docs/results.md](../results.md) maps each to where it is now. Commands written as run through the host's job gate (`ai-run build`/`ai-run measure`) record how this host ran them; the repository does not depend on that tool ([docs/timing-policy.md](../timing-policy.md)).


Built (commits 5dcee72..HEAD; no timing was run, and no number below is a speed):

- **Shared Julia harness** (`arms/julia-harness`, package `BenchHarness`, 5dcee72). The arm contract
  with the same rules as the Rust and C++ harnesses: `info` (build-info.json, read at precompile
  time and baked into the arm's package image), `list` (same JSON line), `eval` (input order, eval
  layout, the `.status` sidecar), `time` (same priming rule, `passes_per_rep` from the priming rate,
  a store of every result per pass, the throughput accumulator, hi and lo separately, made opaque
  after every pass, the input pointer made opaque before every pass, the latency chain
  `reinterpret(Float64, bits(x) ⊻ (bits(prev) & m))`, `outputs_sha256` of the last pass, SHA stdlib).
  Entries are `Entry{S,F}` and the `@noinline` pass functions are generic over `F`, so each library
  call is inlined into its own copy of the loops. Opacity: an empty LLVM inline-asm statement through
  `Base.llvmcall` (`call i64 asm sideeffect "", "=r,0"`, with a `~{memory}` clobber for the
  accumulator), the counterpart of the C++ `asm volatile`; `sideeffect` asm cannot be removed and its
  output is unknown, so a pass cannot be hoisted, the sum cannot be dropped, and the compiler cannot
  see that the mask is 0. The mask itself is loaded from a global `Ref` (protocol §6) and then made
  opaque. `Base.donotdelete` was not used: it prevents dead-code elimination but does not hide a
  value. Library errors are exceptions (`DomainError`, `AmosException`): `eval` catches per call
  (NaN, status 1, count and first message on stderr), so every Julia entry is a status entry and
  the sidecar is always written; the timed loops do not catch (`time` fails), as in the other
  harnesses. JIT: each arm package runs `BenchHarness.workload` at precompile time, so the eval and
  timed loops are compiled into its package image; `time` reports `compile_ns_priming` and
  `compile_ns_timed` (from `Base.cumulative_compile_timing`) and `gc_ns_timed`/`allocd_bytes_timed`.
  On the real arms both compile fields were 0 in the checks below; `--trace-compile` of an `eval`
  shows only the argument-parsing closure and the error printing compiling at run time, not the loops.
- **Environment.** Julia 1.12.7 (commit 6d172b025e4, LLVM 18.1.7; `bin/julia` SHA-256
  `582718c20c563d824b88a08e2a9d0afcf5015b3053f425697cecc79ec4e9ea36`), the juliaup installation
  `/root/.julia/juliaup/julia-1.12.7+0.x64.linux.gnu`. Depot `arms/_deps/julia-depot` (gitignored)
  plus the installation's own `share/julia` (stdlib caches), `JULIA_LOAD_PATH=@:@stdlib`; nothing is
  read from or written to `~/.julia`'s package depot. Each arm is a package with an exact compat pin
  and a committed `Manifest.toml` (every package by version and git tree hash; `BenchHarness` a path
  dependency); `build.sh` runs `Pkg.instantiate()`, writes build-info.json
  (`arms/julia-harness/scripts/write_info.jl`: versioninfo(), the binaries' SHA-256, flags, CPU,
  threads, every Manifest package with tree hash and licence file, the shared libraries the library
  loads with SHA-256, the sources' SHA-256, the campaign commit), precompiles with the run flags and
  checks `Base.isprecompiled`, and writes `bin/<arm>`, a shell wrapper (its comment lines carry the
  SHA-256 of build-info.json and of the package image, so run_eval's binary hash covers them). Flags:
  `--startup-file=no --history-file=no --color=no --threads=1,0 --gcthreads=1 -O2 --check-bounds=auto
  --compiled-modules=yes --pkgimages=yes`, `OPENBLAS_NUM_THREADS=1` (SpecialFunctions loads
  LinearAlgebra through LogExpFunctions). The default CPU target is the host (`znver3`): see decision 2.
- **Arms** (b6c9be4, 3921cd2):

  | Arm | Library, version | Pin | Licence | Provides (f64 only) |
  | --- | --- | --- | --- | --- |
  | `julia-specialfunctions` | SpecialFunctions.jl 2.9.2; AMOS in OpenSpecFun_jll 0.5.6+0; OpenLibm_jll 0.8.7+0 (stdlib) | tree `d1a08b3cb5d1470a2b6dc98ba644f1436d5a740f`; OpenSpecFun_jll tree `1346c9208249809840c91b26703912dff463d335`, `libopenspecfun.so` SHA-256 `12c3a3b62eb99ea6…`; `libopenlibm.so` `38395d1ab83bf1ef…` | MIT; AMOS public domain, Faddeeva MIT (OpenSpecFun LICENSE.md); OpenLibm BSD-style/MIT/ISC | j0 j1 y0 y1 i0 i1 i0e i1e k0 k1 k0e k1e kn yn exp1 expi expn si ci (19) |
  | `julia-bessels` | Bessels.jl 0.2.8 (pure Julia) | tree `4435559dc39793d53a9e3d278e185e920b4619ef` | MIT | j0 j1 y0 y1 i0 i1 i0e i1e k0 k1 k0e k1e kn yn (14) |
  | `julia-lambertw` | LambertW.jl 1.0.0 | tree `c6cd4fe119e21ebb1ca8adfaf32c989465c8d920` | MIT | lambertw0 lambertwm1 |
  | `scipy` | SciPy 1.16.3, numpy 2.5.5 (wheels), CPython 3.12.16; xsf `33768a09623689efdf7bcaf0afa167341dda0758` vendored | wheels `scipy-1.16.3-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl` SHA-256 `72d1717fd3b5e6ec747327ce9bda32d5463f472c9dce9f54499e81fbd50245a1`, `numpy-2.5.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl` `704d819265e5d1064d932968e9ee85fff2103ccc78c05b878c06943ba27b8507` (uv.lock, verified by `uv sync --frozen`) | BSD-3-Clause (the wheels bundle libgfortran/libquadmath, GPL-3.0 with the runtime exception, and OpenBLAS) | all but scaled_exp1 (25) |

  Mapping (each module's header and `arms/scipy/arm.py`): SpecialFunctions `besselj0/j1`,
  `bessely0/1` (OpenLibm), `besseli/besselix/besselk/besselkx(0|1, x)` (AMOS; the package has no
  order-0/1 functions), `besselk(n, x)` (AMOS at the real order `float(n)`, as SciPy's `kn`),
  `bessely(n, x)` (an integer order dispatches to OpenLibm `yn`), `expint(x)` (E1), `expinti(x)`
  (Ei), `expint(n, x)` (argument order (ν, z), as documented), `sinint`, `cosint` (documented and
  defined for x > 0 only). Not provided: `scaled_exp1` (`expintx(x)` is `e^x E1(x)`, without the
  factor x), shi, chi, spence, exprel, Lambert W. Bessels: the order-0/1 functions and the integer-
  order methods of `besselk(n, x)`, `bessely(n, x)`. LambertW: `lambertw(x, 0)`, `lambertw(x, -1)`
  (real methods, default `maxits = 1000`). SciPy: the public ufuncs (`kn`, `yn`, `expn` through the
  `ld->d` loop; `sici`/`shichi` with one output kept; `lambertw(x, k).real`, as in the xsf arm);
  `scaled_exp1` exists only as the private `scipy.special._ufuncs._scaled_exp1` and is not provided.
  No entry is `derived`. No Df64 arm: none of the three packages documents DoubleFloats' Double64
  (Bessels' extended-precision code is for BigFloat, LambertW and SpecialFunctions document Real,
  Complex and BigFloat).
- **SciPy arm.** Its own uv project `arms/scipy/pyproject.toml` + `uv.lock` (scipy==1.16.3,
  numpy==2.5.5, the oracle's numpy): adding scipy to the root project would add a package to the
  oracle's uv.lock (its versions unchanged, but its hash, which describes the oracle's environment,
  would change). `eval`: one ufunc call over the whole input (`out=`), errors ignored. Status: SciPy's
  documented mechanism is `scipy.special.errstate`/`seterr`; `raise` raises once per call without
  the element, so each input is evaluated again alone under `errstate(all="raise")` and has status
  1 when that raises; the one-element value is compared with the array value (0 mismatches on every
  file of the run). `time`: throughput only, one call of the public function over the array per pass
  (same priming, reps, `passes_per_rep`, `outputs_sha256` of the last pass; no accumulator, Python
  neither eliminates nor hoists a call); `--mode latency` is a usage error (a chain needs one ufunc
  call per element, which times Python's dispatch). `build.sh` checks that all 111 files of
  `subprojects/xsf/include` in the pinned sdist equal xsf 33768a0 (the v1.16.3 submodule commit from
  the GitHub tree API) and records SciPy's build configuration (gcc 10.2.1 for C, C++ and Fortran)
  and numpy's BLAS (scipy-openblas 0.3.34, irrelevant: no special function calls BLAS).
- **Contracts.** `julia-lambertw` 2 rules (the docstring's jldoctest: `lambertw(-1/MathConstants.e,
  0|-1) == -1.0`, at `-0x1.78b56362cef38p-2`; 0 mismatches in the run); `julia-specialfunctions`,
  `julia-bessels`, `scipy` none (domains in prose only; SciPy's stated real parts of Ci and Chi for
  x < 0 are the canonical convention).
- **Mapping check** (`docs/mapping-check-d.md`, 908a9b5): 172 cells, **0 unexplained**:
  `julia-specialfunctions` 60 ok + 1 explained (ci: `cosint` is documented for x > 0 and throws
  for x < 0, `src/sincosint.jl:105-106`; the four x > 0 points agree to 1.2e-15), `julia-bessels` 42
  ok, `julia-lambertw` 2 ok, `scipy` 63 ok + 4 explained (kn n = 100, 200, 500, 1000: values within
  2.6e-13 and bit-identical to the xsf arm at all 32 points, status 1 from SciPy's mapping of the
  floating-point exception flags, `xsf/numpy.h:35-48` at 33768a0). **Negative controls**
  (`tests/mapping-controls-julia`, `docs/mapping-controls-julia.md`): `expint(x, n)` for E_n(x)
  (swapped arguments), `expinti` for E1, `bessely(n + 1, x)`, `sinint` for Ci, Bessels `besselk0`
  for K0e and `besseli1` for I1e, `lambertw(x, 0)` for W-1: **35 of 35 cells are MAPPING** with
  `--no-notes`.
- **Tests.** `uv run --python 3.12 python -I -m pytest arms/julia-harness/tests arms/scipy/tests
  arms/cxx-harness/tests` under `ai-run build`: **34 passed** (Julia harness 11: info and list, eval
  order and layout, the order argument (missing and unexpected), the status sidecar from a thrown
  `DomainError`, the Df64 hi/lo layout and an odd word count, `outputs_sha256` equal to hashlib's
  SHA-256 of `eval`'s output in both modes for f64, order and Df64 entries with NaN and -inf inputs,
  `compile_ns_timed == 0`, the latency chain (mask 0 equals `eval`, mask 1 changes the outputs,
  both Df64 words, throughput ignores the mask), a usage error, an exception (NaN with status 1 in
  `eval`, `time` fails), the SHA-256 at block-boundary sizes up to 100,003 points, and the optimized
  IR of both pass functions containing the asm barriers; SciPy 13: list, eval equal to direct
  scipy.special calls bit for bit for 9 functions including the sici/shichi halves and lambertw's
  real part, the orders, per-element status, time hash equal to eval hash and latency refused; C++
  harness 10, unchanged). The root suite: 522 passed. On the real arms
  (`arms/cxx-harness/tests/time_vs_eval.py`, extended with `--modes` and `--drop-status`): Julia
  arms 210 cells equal bit for bit, 0 differ, 0 failed (4096 R points per entry and order, the
  72,198 inputs that throw left out, since a timed loop does not catch); SciPy 67 cells equal
  (throughput).
- **Eval run** `runs/2026-11-28-eval-d` (61aa3a3): `scripts/run_eval.py --jobs 6` in one
  `ai-run build --mem 6G --jobs 6`, every R and B file of what the four arms list: **344 files, 0
  failed, 0 skipped**, 1.44 GB raw output (not committed). A 1/64 sample first predicted under two
  minutes; the job took 58 s wall and `score.py` 78 s (costs, not measurements). Committed:
  `manifest.json` (campaign commit 908a9b5 clean), `score/score.json`, `tables.md`, `summary.md`.
  `scripts/max_table.py` gained `--arms` (columns) and `--best LABEL=ARM,...` (the smallest maximum
  among a group, with the arm's name; ties go to the first listed).

Maximum error over R and B and all orders (f64 in ulps, condition-aware max/κ in parentheses where
§5 defines it; – not provided). `specials` from eval-b, `xsf` and the best C/C++/Fortran arm (boost,
boost-nopromote, glibc, gsl, specfun, veberic-lambertw, voigt-li2, xsf, xsf-real) from eval-c, the
rest from eval-d. Points whose class differs from the oracle's (for example a NaN where the value is
finite) are not in these maxima; they are counted in `summary.md`.

| function | specials | xsf | scipy | julia-specialfunctions | julia-bessels | julia-lambertw | best C/C++ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| j0 | 1.70e+16 (4.25) | 1.70e+16 (4.25) | 1.87e+23 (58.3) | 4.50e+14 (2.3) | 2.50e+16 (1.85) | – | 5.21e+12 (0.501) boost |
| j1 | 4.23e+15 (3.91) | 4.23e+15 (3.91) | 4.85e+21 (554) | 1.10e+15 (2.17) | 2.15e+17 (1.82) | – | 2.56e+13 (0.5) boost |
| y0 | 1.05e+16 (7.33) | 1.05e+16 (7.33) | 3.03e+21 (75.1) | 1.42e+15 (2.62) | 5.21e+16 (7.37) | – | 7.80e+12 (0.501) boost |
| y1 | 2.34e+16 (6.78) | 2.34e+16 (6.78) | 2.22e+21 (501) | 5.56e+15 (2.82) | 2.96e+17 (7.09) | – | 5.23e+12 (0.501) boost |
| i0 | 4.16 | 4.16 | 4.16 | 5.83 | 4.18 | – | 0.5 boost |
| i1 | 12.6 | 12.6 | 12.6 | 510 | 4.46 | – | 0.5 boost |
| i0e | 7.54 | 7.54 | 7.54 | 6.08 | 3.08 | – | 6.31 gsl |
| i1e | 9.01 | 9.01 | 9.01 | 510 | 2.89 | – | 7.02 specfun |
| k0 | 2.53e+12 | 2.53e+12 | 2.53e+12 | 467 | 3.93 | – | 0.501 boost |
| k1 | 5.76 | 5.76 | 5.76 | 424 | 3.8 | – | 0.5 boost |
| k0e | 2.53e+12 | 2.53e+12 | 2.53e+12 | 52.1 | 2.84 | – | 3.08 gsl |
| k1e | 4.63 | 4.63 | 4.63 | 16.1 | 3.53 | – | 2.66 gsl |
| kn | 2.53e+12 | 3.86e+03 | 3.86e+03 | 4.96e+03 | 2.69e+03 | – | 0.512 boost |
| yn | 9.93e+05 (24.1) | 9.93e+05 (24.1) | 1.01e+23 (1.04e+04) | 8.70e+05 (8.28) | 1.11e+14 (84.7) | – | 7.12e+03 (0.501) boost |
| exp1 | 10.6 | 10.6 | 10.6 | 34.4 | – | – | 0.616 boost |
| expi | 376 (5.03) | 376 (5.03) | 376 (5.03) | 472 (32.9) | – | – | 0.858 (0.508) boost |
| scaled_exp1 | 8.9 | 8.9 | – | – | – | – | 8.9 xsf |
| expn | 513 | 8.58e+09 | 8.58e+09 | 1.01e+04 | – | – | 0.595 boost |
| si | 3.24 | 3.24 | 3.24 | 4.62 | – | – | 2.07 gsl |
| ci | 5.16e+03 (5.91) | 5.16e+03 (5.91) | 5.16e+03 (5.91) | 1.84e+12 (1.84e+12) | – | – | 5.16e+03 (5.91) xsf |
| shi | 14.9 | 14.9 | 14.9 | – | – | – | 5.04 gsl |
| chi | 679 (1.89) | 679 (1.89) | 679 (1.89) | – | – | – | 191 (5.6) gsl |
| spence | 21.7 | 21.7 | 21.7 | – | – | – | 9.67 gsl |
| exprel | 1.49 | 1.49 | 1.49 | – | – | – | 1.49 xsf |
| lambertw0 | 1.86e+07 | 1.86e+07 | 4.21e+07 | – | – | 4.08e+10 | 1.86e+07 xsf |
| lambertwm1 | 9.31e+06 | 9.31e+06 | 4.50e+11 | – | – | 1.04e+08 | 9.31e+06 gsl |

Findings about the new arms (facts from this run; nothing in any library was changed):

1. **SpecialFunctions.jl.** J0, J1, Y0, Y1, Y_n are OpenLibm (fdlibm lineage): the same plain
   maxima as the Rust `libm` arm for j0, j1, yn (4.50e14, 1.10e15, 8.70e5 ulp), condition-aware at
   most 8.28. The AMOS functions throw instead of returning a limit: `AmosException(2)` (overflow)
   for I0/I1 beyond |x| ~ 713 and for K at tiny x, and `AmosException(4)` for every |x| > 2^30 in
   `besselix`, `besselk`, `besselkx`, where the values are finite or 0; those points are NaN with
   status 1 (for example 496,295 of the R points of i0e and 528,255 of k0e are class mismatches). I1
   and I1e underflow to 0 for tiny |x| (31,923 R points of i1 where the value is finite), and lose up
   to 510 ulp at |x| ~ 2^-862; K0 and K1 lose up to 467 and 424 ulp at x ~ 668 and 676. `expint(x)`
   returns NaN without an exception for x above about 4.5e61, where E1 underflows to +0 (409,610 R
   points; `expinti(-x)` the same, 204,873), and `expinti(x)` returns +Inf for x > 710 where Ei is
   finite up to x ~ 716 (`src/expint.jl:578`). Ci at the smallest subnormal is off by 1.84e12 ulp. E_n
   reaches 1.01e4 ulp (n = 200).
2. **Bessels.jl** is within 4.5 ulp for every I and K function over all points (k0 3.93 at
   subnormal x, where specials and xsf have 2.53e12), and kn at most 2.69e3 (n = 1000). Few class
   mismatches: K0, K1, K0e, K1e at x = ±0 (`besselk0(0)` throws, "x must be nonnegative"; the value
   is +inf), I1 underflowing to ±0 at tiny |x| (268 R points), Y1 and yn(1, .) returning -inf for x
   in about 3.5e-309..5.5e-309 (391 and 348 R points, the band of workstream B's finding 2 for
   specials), and kn overflowing to +inf near the overflow threshold (3 to 27 R points per order
   n >= 31). Its J and Y maxima on R (7.5e6 to 5.4e7 ulp) are near zeros: condition-aware at most
   7.37; Y_n reaches 1.11e14 ulp at n = 500 (84.7 condition-aware).
3. **LambertW.jl.** W0 stops after one Halley step for x above about 1.6e307:
   `lambertw(0x1.3a25a9bcf091ep+1022, 0)` = 702.042462497494 against 702.0471020043188 (4.08e10 ulp;
   the iteration reports convergence). W-1 next to the branch point: 1.04e8 ulp at
   next_up(next_up(RN(-1/e))) (-1.0000000000000007 against -1.0000000231518922).
4. **SciPy 1.16.3** equals the `xsf` arm bit for bit wherever the code path is the same, and is worse
   wherever xsf changed after 33768a0 (below): j0 j1 y0 y1 yn lose all digits at large x (j0 1.87e23
   ulp at x = 0x1.a961bbf434534p+1015), W-1 reaches 4.50e11 ulp near the branch point, I0/I1/Ei
   overflow prematurely, E_n returns 0 where the value is subnormal. Status: SciPy also reports the
   floating-point exception flags of a loop (overflow, underflow, invalid, divide), so its status
   counts (for example 539,591 of the j0 R points) are not comparable with the xsf arm's; at 33768a0
   the overflow and underflow labels of that mapping are swapped (`xsf/numpy.h:39-45`, fixed in
   xsf 1a98056, #475).

**SciPy against xsf** (`docs/scipy-vs-xsf.md`, generated by `scripts/scipy_vs_xsf.py`, 4f6d1bd).
SciPy 1.16.3 vendors xsf **33768a0** (xsf 0.1.3, 2025-10-10), not the xsf arm's 31177fd
(2026-11-21), which is 336 commits later; the comparison is therefore between two commits. On R,
58,534,981 of 70,254,592 points (83.32 %) are bit-identical. 100 % bit-identical on R: i0e i1e k0 k1
k0e k1e kn (all orders, AMOS) exp1 si ci shi chi spence exprel (on B every one of these is 100 % the
same value; the bit differences are NaN payloads). Since the code paths are unchanged there, gcc 10.2.1
(the wheel) and g++ 11.4 -O2 (the arm) produce the same results. The differences, each explained by
xsf commits on the function's own headers (listed in the report):

- j0, y0 (51.4 %, 51.3 % identical on R), j1 (18.6 %), y1 (51.3 %), yn (51.4 %): xsf 839af78
  "Fix j0 for large arguments (#131)", 139b7e8 (#140, y0), a2162b3 (#143, j1), 46cecef (#231, y1)
  replace `cos(x - pi/4)` by an expansion in `cos(x)`, `sin(x)` for x >= 10 (`cephes/j0.h:189-195`, `:234-240` at
  31177fd), and 3e98753 (#162), 2eaad73 (#152) change tiny x. The xsf arm is closer to the oracle at
  508,616 of the 509,245 differing j0 points (SciPy at 629).
- i0, i1 (4 R points each), expi (5): premature overflow fixed in 1254d0e (#240) and
  08e785e (#581); SciPy returns +inf where the value is below 2^1024.
- expn (427 R points over the 15 orders, 45 B): 57f3866 (#536) returns subnormal results for
  x > MAXLOG; SciPy returns 0 or a less accurate subnormal (up to 1.6e12 ulp), the xsf arm <= 0.5 ulp
  at those points.
- lambertw0 (34.6 %), lambertwm1 (4.0 %): at 31177fd the complex `lambertw` shortcuts to the new real
  minimax method (Fukushima) for real z in the real domain (f5a4b15, #119; checked: the complex
  function's body is otherwise the same apart from the `std` to `cxx` rename and 3cd4366's
  `cevalpoly` to `evalpoly`); SciPy 1.16.3 runs the Halley iteration with `tol = 1e-8`. Neither wins
  everywhere (W0: SciPy closer at 351,976, xsf at 333,303 differing R points), but the maxima are
  4.21e7/4.50e11 (SciPy) against 1.86e7/9.31e6 (xsf).

So the xsf arm (and specials, ported from 31177fd) is the newer xsf, and the `scipy` arm is what a
SciPy 1.16.3 user gets.

Decisions and open points (for the user):

1. *Real-order calls for integer orders.* SpecialFunctions has no integer-order K: `kn` is
   `besselk(n, x)`, AMOS at the real order `float(n)` (as SciPy's own `kn`, which the xsf arm follows),
   and `i0`..`k1e` are `besseli/besselix/besselk/besselkx(0|1, x)` because the package has no
   dedicated order-0/1 functions. Workstream B's rule (decision 5) left out `scirs2_special::kv(n as
   f64, x)` for `kn`; here the instructions named `besselk` at integer n. If B's rule is to hold
   everywhere, `kn` (and arguably the order-0/1 entries) of `julia-specialfunctions` should be marked
   not provided; `bessely(n, x)` dispatches to an integer-order `yn` and is unaffected.
2. *Julia's default compilation targets the host CPU.* Protocol §6 says "Julia uses its default
   compilation"; the default JIT and package-image target is `native` (`znver3` here), so `muladd`
   and `evalpoly` in Bessels.jl, LambertW.jl and the pure-Julia parts of SpecialFunctions may compile
   to FMA, while the Rust and C/C++ arms are built for generic x86-64 (OpenLibm and AMOS are prebuilt
   binaries and are unaffected). The accuracy of those Julia arms is therefore that of this CPU; a
   run with `-C x86-64` would be a second table. Recorded in each build-info (`julia.cpu_name`).
3. *Status of the Julia arms* is "the call threw": DomainError, AmosException for AMOS ierr 1, 2, 4,
   5. SpecialFunctions accepts AMOS ierr 3 (half the digits lost) silently, and `expint` returns NaN
   without throwing, so status 0 does not mean an accurate value. The SciPy status includes the
   floating-point flags (finding 4). The status columns are comparable across neither.
4. *SciPy's status per element* re-evaluates every input alone under `errstate(all="raise")`
   (about 1 µs of Python per point; the whole run took 58 s). The values written are always the
   array call's.
5. *SciPy `time`* times the public function, so it includes Python's call and ufunc dispatch once
   per 4096 values, and `lambertw` (a Python wrapper without `out=`) allocates its complex result
   every pass. No latency mode.
6. *Which xsf is "SciPy"*: the `scipy` column is xsf 33768a0 compiled by SciPy's build. If the
   campaign wants an xsf column at the SciPy commit built with the campaign's flags, that would be a
   further arm (`xsf` at 33768a0); the bit-identical functions above suggest it would equal `scipy`.
7. *Bessels' `besseli0x`/`besseli1x`* are documented as `I(x) e^{-x}` but scale by `exp(-abs(x))`
   (`src/besseli.jl:79-90`), the canonical `e^{-|x|} I(x)`; the arm provides them as i0e/i1e (the
   mapping check agrees at x < 0). Arb's scaled I was left out in workstream C for a documented
   `e^{-z} I(z)` whose values do differ for x < 0.
8. *SciPy's `scaled_exp1`* exists only as the private `_ufuncs._scaled_exp1`, so it is not provided
   (the xsf arm calls `xsf::scaled_exp1` directly).
9. *The Julia executable* is a shell wrapper (`bin/<arm>`); its SHA-256 in the run manifest covers
   build-info.json and the package image through comment lines, and the package image embeds
   build-info.json (`info`). Each `eval` process starts Julia (about 0.2 s here), which is why the
   per-file cost does not matter at this run's size.
10. *The General registry* in the depot is whatever Pkg fetched on 2026-11-28; it only resolves
    package locations, since every package is fixed by its Manifest tree hash.
