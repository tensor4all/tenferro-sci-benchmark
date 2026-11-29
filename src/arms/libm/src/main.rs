//! Arm `libm`: the `libm` crate (rust-lang/compiler-builtins, a port of musl's libm, itself from
//! FreeBSD msun / Sun fdlibm), f64 only.
//!
//! Provided canonical functions and their mapping (`libm` 0.2.16, `src/math/j0.rs`, `j1.rs`,
//! `jn.rs`):
//!
//! | canonical | call |
//! | --- | --- |
//! | `j0 j1 y0 y1` | `libm::{j0, j1, y0, y1}(x)` |
//! | `yn` | `libm::yn(n as i32, x)`, `n = --order` (the orders in use are 0..=1000) |
//!
//! Nothing else in scope: `libm` has `jn` (no canonical function), `expm1` and `exp`, but no
//! modified Bessel functions, exponential or trigonometric integrals, `exprel`, `spence` or
//! Lambert W (an adapter-made `expm1(x)/x` would be an identity, not the library). No entry is
//! derived. Errors are in the value only (the C `errno`/fenv signals of the original are not
//! reproduced by the Rust port), so there is no status sidecar.

use rust_harness::{main as arm_main, Arm, Entry};

fn main() {
    let v = vec![
        Entry::f64("j0", libm::j0),
        Entry::f64("j1", libm::j1),
        Entry::f64("y0", libm::y0),
        Entry::f64("y1", libm::y1),
        Entry::f64_order("yn", |n, x| libm::yn(i32::try_from(n).expect("order fits i32"), x)),
    ];
    arm_main(Arm { info_json: include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/build-info.json")), entries: v })
}
