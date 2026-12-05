//! Arm `specials`: the measured library, `specials` of tenferro-sci-rs at the pinned commit
//! (`pins/tenferro-sci-rs.rev`), for `f64` and `xprec::Df64`.
//!
//! Every canonical function of docs/arm-contract.md is provided, for both types. The crate's
//! public API is generic (`pub fn f<T: Real>(..) -> T`); `f64` runs its xsf kernels and `Df64` its
//! double-double algorithms (`crates/tsci-specials/src/lib.rs`; `crates/specials` before tenferro-sci-rs f9c6ad7). Mapping, canonical name -> call:
//!
//! | canonical | call |
//! | --- | --- |
//! | `j0 j1 y0 y1` | `specials::{j0, j1, y0, y1}(x)` |
//! | `i0 i1 i0e i1e` | `specials::{i0, i1, i0e, i1e}(x)` |
//! | `k0 k1 k0e k1e` | `specials::{k0, k1, k0e, k1e}(x)` |
//! | `kn`, `yn` | `specials::kn(n, x)`, `specials::yn(n, x)`, `n = --order` (`i64`) |
//! | `exp1 expi scaled_exp1` | `specials::{exp1, expi, scaled_exp1}(x)` (E1, Ei, `x e^x E1(x)`) |
//! | `expn` | `specials::expn(n, x)`, `n = --order` |
//! | `si`, `ci` | `specials::sici(x).0`, `.1` (the API returns the pair; `Ci(x<0)` is the real part) |
//! | `shi`, `chi` | `specials::shichi(x).0`, `.1` |
//! | `spence` | `specials::spence(x)` (SciPy's convention, `Li2(1 - x)`: the canonical one) |
//! | `exprel` | `specials::exprel(x)` |
//! | `lambertw0`, `lambertwm1` | `specials::lambertw(x, 0)`, `specials::lambertw(x, -1)` |
//! | `hyp2f1` | `specials::hyp2f1(a, b, c, x)` |
//! | `hyp1f1` | `specials::hyp1f1(a, b, x)` |
//! | `hyperu` | `specials::hyperu(a, b, x)` |
//!
//! No entry is `derived`: each is a public function of the crate (`sici`/`shichi` return both
//! integrals; the adapter keeps one of them). The library reports errors in the value only
//! ("There is no global error flag"), so no entry has a status sidecar.
//!
//! `Df64`: the input pair goes through `<Df64 as specials::Real>::from_dd(hi, lo)` (the crate's
//! own constructor: `Df64::new_full(hi, lo)` for finite `hi`, `Df64::new(hi)` otherwise); the
//! result is written as `(y.hi(), y.lo())`, as the library returns it.

use rust_harness::{main as arm_main, Arm, Entry};
use specials::Real;
use xprec::Df64;

#[inline(always)]
fn d(hi: f64, lo: f64) -> Df64 {
    <Df64 as Real>::from_dd(hi, lo)
}

#[inline(always)]
fn w(y: Df64) -> (f64, f64) {
    (y.hi(), y.lo())
}

/// One function of `x`, both types: `$call` is a closure body generic in the argument's type.
macro_rules! both {
    ($v:ident, $name:literal, |$x:ident| $body:expr) => {
        $v.push(Entry::f64($name, |$x: f64| $body));
        $v.push(Entry::df64($name, |hi, lo| {
            let $x = d(hi, lo);
            w($body)
        }));
    };
}

/// One function of `(n, x)`, both types.
macro_rules! both_n {
    ($v:ident, $name:literal, |$n:ident, $x:ident| $body:expr) => {
        $v.push(Entry::f64_order($name, |$n: i64, $x: f64| $body));
        $v.push(Entry::df64_order($name, |$n: i64, hi, lo| {
            let $x = d(hi, lo);
            w($body)
        }));
    };
}

fn main() {
    let mut v = Vec::new();
    both!(v, "j0", |x| specials::j0(x));
    both!(v, "j1", |x| specials::j1(x));
    both!(v, "y0", |x| specials::y0(x));
    both!(v, "y1", |x| specials::y1(x));
    both!(v, "i0", |x| specials::i0(x));
    both!(v, "i1", |x| specials::i1(x));
    both!(v, "i0e", |x| specials::i0e(x));
    both!(v, "i1e", |x| specials::i1e(x));
    both!(v, "k0", |x| specials::k0(x));
    both!(v, "k1", |x| specials::k1(x));
    both!(v, "k0e", |x| specials::k0e(x));
    both!(v, "k1e", |x| specials::k1e(x));
    both_n!(v, "kn", |n, x| specials::kn(n, x));
    both_n!(v, "yn", |n, x| specials::yn(n, x));
    both!(v, "exp1", |x| specials::exp1(x));
    both!(v, "expi", |x| specials::expi(x));
    both!(v, "scaled_exp1", |x| specials::scaled_exp1(x));
    both_n!(v, "expn", |n, x| specials::expn(n, x));
    both!(v, "si", |x| specials::sici(x).0);
    both!(v, "ci", |x| specials::sici(x).1);
    both!(v, "shi", |x| specials::shichi(x).0);
    both!(v, "chi", |x| specials::shichi(x).1);
    both!(v, "spence", |x| specials::spence(x));
    both!(v, "exprel", |x| specials::exprel(x));
    both!(v, "lambertw0", |x| specials::lambertw(x, 0));
    both!(v, "lambertwm1", |x| specials::lambertw(x, -1));
    v.push(Entry::tuple_f64("hyp2f1", 4, |x| {
        specials::hyp2f1(x[0], x[1], x[2], x[3])
    }));
    v.push(Entry::tuple_df64("hyp2f1", 4, |x| {
        w(specials::hyp2f1(
            d(x[0].hi, x[0].lo),
            d(x[1].hi, x[1].lo),
            d(x[2].hi, x[2].lo),
            d(x[3].hi, x[3].lo),
        ))
    }));
    v.push(Entry::tuple_f64("hyp1f1", 3, |x| {
        specials::hyp1f1(x[0], x[1], x[2])
    }));
    v.push(Entry::tuple_df64("hyp1f1", 3, |x| {
        w(specials::hyp1f1(
            d(x[0].hi, x[0].lo),
            d(x[1].hi, x[1].lo),
            d(x[2].hi, x[2].lo),
        ))
    }));
    v.push(Entry::tuple_f64("hyperu", 3, |x| {
        specials::hyperu(x[0], x[1], x[2])
    }));
    v.push(Entry::tuple_df64("hyperu", 3, |x| {
        w(specials::hyperu(
            d(x[0].hi, x[0].lo),
            d(x[1].hi, x[1].lo),
            d(x[2].hi, x[2].lo),
        ))
    }));
    arm_main(Arm {
        info_json: include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/build-info.json")),
        entries: v,
    })
}
