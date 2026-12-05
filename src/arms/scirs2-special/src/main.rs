//! Arm `scirs2-special`: the `scirs2-special` crate (SciRS2), f64 only, default features.
//!
//! Mapping (`scirs2-special` 0.6.5):
//!
//! | canonical | call |
//! | --- | --- |
//! | `j0 j1 y0 y1` | `scirs2_special::{j0, j1, y0, y1}(x)` (generic `F: Float`, used at `f64`) |
//! | `i0 i1 i0e i1e` | `scirs2_special::{i0, i1, i0e, i1e}(x)` |
//! | `k0 k1 k0e k1e` | `scirs2_special::{k0, k1, k0e, k1e}(x)` |
//! | `yn` | `scirs2_special::yn(n as i32, x)` |
//! | `exp1` | `scirs2_special::exp1(x)` (src/scipy_compat.rs:47, `Result`) |
//! | `expn` | `scirs2_special::expn(n as i32, x)` (src/scipy_compat.rs:164, `Result`) |
//! | `si ci shi chi` | `scirs2_special::{si, ci, shi, chi}(x)` (src/logint.rs, `Result`) |
//! | `spence` | `scirs2_special::spence(x)` (src/logint.rs:938, `Result`; its doc states SciPy's convention `spence(x) = Li2(1 - x)`, spence(0) = pi^2/6, spence(1) = 0) |
//! | `exprel` | `scirs2_special::exprel(x)` (src/utility.rs:386) |
//! | `lambertw0` | `scirs2_special::lambert_w_real(x, 1e-8)` (src/lambert.rs:226, `Result`; `tol` is the documented default, 1e-8) |
//! | `hyp2f1 hyp1f1 hyperu` | `scirs2_special::{hyp2f1, hyp1f1, hyperu}` with positional arguments |
//!
//! Functions returning `SpecialResult` report errors out of band: an `Err` is written as NaN
//! (there is no value) with status 1 in the `.status` sidecar; `Ok(v)` is written as `v`.
//!
//! Choices (recorded for the user in docs/worklogs/2026-11-28-workstream-b-rust-arms.md):
//! * `exp1`/`expn` are the SciPy-named functions of `scipy_compat`. The crate also has
//!   `logint::e1` and `logint::expint` (different code: e1 returns fixed constants within 1e-3
//!   of 0.1, 0.5, 1, 2 and 5, src/logint.rs:304-314); they are not measured.
//! * `si ci shi chi` are the single functions; `sici`/`shichi` (logint.rs:871, 899) call them.
//! * Not provided: `expi` and `scaled_exp1` (no such API), `kn` (only the real-order `kv`; the
//!   arm does not substitute `kv(n as f64, x)`), `lambertwm1` (only the complex
//!   `lambert_w(z, k, tol)`; the arm does not take the real part of the complex branch). No
//!   entry is derived.
//! * No `Df64`: the crate's `double_double` sources are not declared in lib.rs, so they are not
//!   part of the published API.

use rust_harness::{main as arm_main, Arm, Entry};
use scirs2_special as s;

#[inline(always)]
fn r(v: s::SpecialResult<f64>) -> (f64, bool) {
    match v {
        Ok(y) => (y, false),
        Err(_) => (f64::NAN, true),
    }
}

fn order(n: i64) -> i32 {
    i32::try_from(n).expect("order fits i32")
}

fn main() {
    let v = vec![
        Entry::f64("j0", |x| s::j0(x)),
        Entry::f64("j1", |x| s::j1(x)),
        Entry::f64("y0", |x| s::y0(x)),
        Entry::f64("y1", |x| s::y1(x)),
        Entry::f64("i0", |x| s::i0(x)),
        Entry::f64("i1", |x| s::i1(x)),
        Entry::f64("i0e", |x| s::i0e(x)),
        Entry::f64("i1e", |x| s::i1e(x)),
        Entry::f64("k0", |x| s::k0(x)),
        Entry::f64("k1", |x| s::k1(x)),
        Entry::f64("k0e", |x| s::k0e(x)),
        Entry::f64("k1e", |x| s::k1e(x)),
        Entry::f64_order("yn", |n, x| s::yn(order(n), x)),
        Entry::f64_status("exp1", |x| r(s::exp1(x))),
        Entry::f64_order_status("expn", |n, x| r(s::expn(order(n), x))),
        Entry::f64_status("si", |x| r(s::si(x))),
        Entry::f64_status("ci", |x| r(s::ci(x))),
        Entry::f64_status("shi", |x| r(s::shi(x))),
        Entry::f64_status("chi", |x| r(s::chi(x))),
        Entry::f64_status("spence", |x| r(s::spence(x))),
        Entry::f64("exprel", |x| s::exprel(x)),
        Entry::f64_status("lambertw0", |x| r(s::lambert_w_real(x, 1e-8))),
        Entry::tuple_f64_status("hyp2f1", 4, |x| r(s::hyp2f1(x[0], x[1], x[2], x[3]))),
        Entry::tuple_f64_status("hyp1f1", 3, |x| r(s::hyp1f1(x[0], x[1], x[2]))),
        Entry::tuple_f64_status("hyperu", 3, |x| r(s::hyperu(x[0], x[1], x[2]))),
    ];
    arm_main(Arm {
        info_json: include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/build-info.json")),
        entries: v,
    })
}
