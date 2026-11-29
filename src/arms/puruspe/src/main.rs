//! Arm `puruspe`: the `puruspe` crate ("PURe RUSt SPEcial function library"), f64 only.
//!
//! `puruspe` 0.4.4 has Bessel functions of integer order only as `Jn(n: u32, x)`, `Yn`, `In`,
//! `Kn` (`src/bessel.rs`); for `n = 0` and `n = 1` each dispatches to its own private `j0`,
//! `j1`, `y0`, ... kernels (bessel.rs:29-38, 107-112, 142-149, 197-202), so the order-0 and
//! order-1 functions are the library's own. Mapping:
//!
//! | canonical | call |
//! | --- | --- |
//! | `j0`, `j1` | `puruspe::Jn(0, x)`, `puruspe::Jn(1, x)` |
//! | `y0`, `y1` | `puruspe::Yn(0, x)`, `puruspe::Yn(1, x)` |
//! | `i0`, `i1` | `puruspe::In(0, x)`, `puruspe::In(1, x)` |
//! | `k0`, `k1` | `puruspe::Kn(0, x)`, `puruspe::Kn(1, x)` |
//! | `kn`, `yn` | `puruspe::Kn(n as u32, x)`, `puruspe::Yn(n as u32, x)`, `n = --order >= 0` |
//!
//! Not provided: the scaled `i0e i1e k0e k1e` (no scaled API), the exponential and trigonometric
//! integrals, `spence`, `exprel`. Lambert W: `puruspe` re-exports `lambert_w::{lambert_w0,
//! lambert_wm1}` from the `lambert_w` crate (lib.rs:5, `lambert_w` 1.x as its dependency); that
//! is not puruspe's own code, and the current `lambert_w` release is its own arm, so it is left
//! out here. No entry is derived; errors are in the value only (no status sidecar).

use rust_harness::{main as arm_main, Arm, Entry};

fn order(n: i64) -> u32 {
    u32::try_from(n).expect("order >= 0 and fits u32")
}

fn main() {
    let v = vec![
        Entry::f64("j0", |x| puruspe::Jn(0, x)),
        Entry::f64("j1", |x| puruspe::Jn(1, x)),
        Entry::f64("y0", |x| puruspe::Yn(0, x)),
        Entry::f64("y1", |x| puruspe::Yn(1, x)),
        Entry::f64("i0", |x| puruspe::In(0, x)),
        Entry::f64("i1", |x| puruspe::In(1, x)),
        Entry::f64("k0", |x| puruspe::Kn(0, x)),
        Entry::f64("k1", |x| puruspe::Kn(1, x)),
        Entry::f64_order("kn", |n, x| puruspe::Kn(order(n), x)),
        Entry::f64_order("yn", |n, x| puruspe::Yn(order(n), x)),
    ];
    arm_main(Arm { info_json: include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/build-info.json")), entries: v })
}
