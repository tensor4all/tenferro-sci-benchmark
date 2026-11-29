//! Arm `lambert_w`: the `lambert_w` crate (Fukushima's piecewise minimax rational approximations,
//! `dw0c` and `dwm1c`, "50 bits of accuracy"), f64 only, default features (`libm` for `ln` and
//! `sqrt`).
//!
//! | canonical | call |
//! | --- | --- |
//! | `lambertw0` | `lambert_w::lambert_w0(x)` (src/dw0c.rs:69) |
//! | `lambertwm1` | `lambert_w::lambert_wm1(x)` (src/dwm1c.rs:73) |
//!
//! Not used: `sp_lambert_w0`/`sp_lambert_wm1` (24 bits), the `f32` versions, and the complex
//! `lambert_w(k, re, im, tol)`. Nothing else is in scope. No entry is derived; errors are NaN
//! in the value (no status sidecar).

use rust_harness::{main as arm_main, Arm, Entry};

fn main() {
    let v = vec![
        Entry::f64("lambertw0", lambert_w::lambert_w0),
        Entry::f64("lambertwm1", lambert_w::lambert_wm1),
    ];
    arm_main(Arm { info_json: include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/build-info.json")), entries: v })
}
