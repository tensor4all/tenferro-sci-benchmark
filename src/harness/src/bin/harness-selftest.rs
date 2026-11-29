//! A toy arm for the harness's own tests (tests/cli.rs). Not an arm of the campaign.

use rust_harness::{main as arm_main, Arm, Entry};

fn main() {
    arm_main(Arm {
        info_json: "{\n\"arm\": \"harness-selftest\",\n\"library\": \"none\"\n}\n",
        entries: vec![
            // sq(x) = x*x + 1/4: never zero, so a nonzero latency mask changes the next input.
            Entry::f64("sq", |x| x * x + 0.25),
            // sqrt with an out-of-band error flag for x < 0 (value NaN, as returned).
            Entry::f64_status("sqrt_status", |x| (x.sqrt(), x < 0.0)),
            // lin(n, x) = n x + 1/2.
            Entry::f64_order("lin", |n, x| n as f64 * x + 0.5),
            // dd(hi, lo) = (2 hi + 1, 3 lo): distinguishes the two words.
            Entry::df64("dd", |hi, lo| (2.0 * hi + 1.0, 3.0 * lo)),
            Entry::df64_order("ddn", |n, hi, lo| (hi + n as f64, lo)).derived(),
            // Panics at x = 13 (a library assertion); x + 1 elsewhere.
            Entry::f64("panic13", |x| {
                assert!(x != 13.0, "thirteen");
                x + 1.0
            }),
            Entry::df64("panic13", |hi, lo| {
                assert!(hi != 13.0, "thirteen");
                (hi + 1.0, lo)
            }),
        ],
    })
}
