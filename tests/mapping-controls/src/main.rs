//! Negative controls for the mapping check (docs/protocol.md §2): an arm whose adapters are
//! deliberately wrong in the ways a real adapter could be. Every entry must be reported as
//! `MAPPING` by `scripts/check_mapping.py --no-notes`. Not a campaign arm; never scored.
//!
//! | name listed | what it really computes | the mistake |
//! | --- | --- | --- |
//! | `spence` | `Li2(x) = specials::spence(1 - x)` | the other dilogarithm convention |
//! | `exp1` | `Ei(x)` | E1 against Ei |
//! | `expi` | `E1(x)` for `x > 0`, NaN below | the reverse |
//! | `k0e` | `K0(x)` | a missing scale factor |
//! | `i1e` | `I1(x)` | a missing scale factor |
//! | `lambertwm1` | `W0(x)` | the wrong branch |
//! | `yn` | `Y_{n+1}(x)` | an order off by one |
//! | `ci` | `Si(x)` | the wrong half of `sici` |
//! | `spence` (df64) | `Li2(x)` | as above, double-double |

use rust_harness::{main as arm_main, Arm, Entry};
use specials::Real;
use xprec::Df64;

fn main() {
    let v = vec![
        Entry::f64("spence", |x| specials::spence(1.0 - x)),
        Entry::f64("exp1", |x| specials::expi(x)),
        Entry::f64("expi", |x| specials::exp1(x)),
        Entry::f64("k0e", |x| specials::k0(x)),
        Entry::f64("i1e", |x| specials::i1(x)),
        Entry::f64("lambertwm1", |x| specials::lambertw(x, 0)),
        Entry::f64_order("yn", |n, x| specials::yn(n + 1, x)),
        Entry::f64("ci", |x| specials::sici(x).0),
        Entry::df64("spence", |hi, lo| {
            let y = specials::spence(Df64::from(1.0) - <Df64 as Real>::from_dd(hi, lo));
            (y.hi(), y.lo())
        }),
    ];
    arm_main(Arm { info_json: "{\"arm\": \"mapping-controls\", \"library\": \"specials (deliberately mis-mapped)\"}", entries: v })
}
