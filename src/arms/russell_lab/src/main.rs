//! Arm `russell_lab`: `russell_lab::math` (the Russell project's numerical library), f64 only,
//! default features (its native Rust BLAS/LAPACK; no system library is linked, build.rs).
//!
//! | canonical | call (`russell_lab` 5.6.0, `src/math/`) |
//! | --- | --- |
//! | `j0 j1 y0 y1` | `math::{bessel_j0, bessel_j1, bessel_y0, bessel_y1}(x)` (bessel_0.rs, bessel_1.rs) |
//! | `i0 i1 k0 k1` | `math::{bessel_i0, bessel_i1, bessel_k0, bessel_k1}(x)` (bessel_mod.rs) |
//! | `kn` | `math::bessel_kn(n as i32, x)` (bessel_mod.rs:266) |
//! | `yn` | `math::bessel_yn(n as i32, x)` (bessel_n.rs:276) |
//!
//! Not provided: the scaled `i0e i1e k0e k1e` (`bessel_mod.rs` has private `exp(x)`-factored
//! helpers, not public API), the exponential and trigonometric integrals, `spence`, `exprel`,
//! Lambert W. No entry is derived; errors are in the value (no status sidecar).

use russell_lab::math;
use rust_harness::{main as arm_main, Arm, Entry};

fn order(n: i64) -> i32 {
    i32::try_from(n).expect("order fits i32")
}

fn main() {
    let v = vec![
        Entry::f64("j0", math::bessel_j0),
        Entry::f64("j1", math::bessel_j1),
        Entry::f64("y0", math::bessel_y0),
        Entry::f64("y1", math::bessel_y1),
        Entry::f64("i0", math::bessel_i0),
        Entry::f64("i1", math::bessel_i1),
        Entry::f64("k0", math::bessel_k0),
        Entry::f64("k1", math::bessel_k1),
        Entry::f64_order("kn", |n, x| math::bessel_kn(order(n), x)),
        Entry::f64_order("yn", |n, x| math::bessel_yn(order(n), x)),
    ];
    arm_main(Arm { info_json: include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/build-info.json")), entries: v })
}
