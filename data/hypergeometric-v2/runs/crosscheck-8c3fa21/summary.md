# Arb oracle cross-checked against mpmath

Oracle of campaign `73d5b5c`; cross-check at `8c3fa21`; mpmath 1.4.1 (gmpy).

| set | function | region | type | compared | agree | disagree | mpmath unsettled | oracle unresolved | worst agreeing |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| R | hyp2f1 | abs-x-lt-0.5 | f64 | 4096 | 4096 | 0 | 0 | 0 | 4.56e-07 ulp |
| R | hyp2f1 | abs-x-lt-0.5 | df64 | 4096 | 4093 | 3 | 0 | 0 | 3.82e-37 rel |
| R | hyp2f1 | 0.5-x-0.9 | f64 | 4096 | 4030 | 66 | 0 | 0 | 7.87e-07 ulp |
| R | hyp2f1 | 0.5-x-0.9 | df64 | 4096 | 4029 | 67 | 0 | 0 | 3.38e-44 rel |
| R | hyp2f1 | 0.9-x-lt-1 | f64 | 4092 | 4092 | 0 | 0 | 4 | 2.28e-09 ulp |
| R | hyp2f1 | 0.9-x-lt-1 | df64 | 4091 | 4091 | 0 | 0 | 5 | 3.35e-49 rel |
| R | hyp2f1 | minus-1-x-minus-0.5 | f64 | 4096 | 4096 | 0 | 0 | 0 | 3.48e-07 ulp |
| R | hyp2f1 | minus-1-x-minus-0.5 | df64 | 4096 | 4096 | 0 | 0 | 0 | 3.04e-45 rel |
| R | hyp2f1 | x-lt-minus-1 | f64 | 4086 | 4086 | 0 | 0 | 10 | 8.03e-09 ulp |
| R | hyp2f1 | x-lt-minus-1 | df64 | 4086 | 4086 | 0 | 0 | 10 | 8.55e-46 rel |
| B | hyp2f1 | B | f64 | 361 | 361 | 0 | 0 | 0 | 2.22e-08 ulp |
| B | hyp2f1 | B | df64 | 433 | 433 | 0 | 0 | 0 | 3.41e-49 rel |
| R | hyp1f1 | x-minus-large | f64 | 4096 | 4096 | 0 | 0 | 0 | 4.38e-08 ulp |
| R | hyp1f1 | x-minus-large | df64 | 4096 | 4096 | 0 | 0 | 0 | 2.13e-44 rel |
| R | hyp1f1 | x-minus-mid | f64 | 4096 | 4096 | 0 | 0 | 0 | 2.47e-08 ulp |
| R | hyp1f1 | x-minus-mid | df64 | 4096 | 4096 | 0 | 0 | 0 | 1.67e-44 rel |
| R | hyp1f1 | x-near-zero | f64 | 4096 | 4096 | 0 | 0 | 0 | 6.77e-09 ulp |
| R | hyp1f1 | x-near-zero | df64 | 4096 | 4096 | 0 | 0 | 0 | 3.41e-49 rel |
| R | hyp1f1 | x-plus-mid | f64 | 4096 | 4096 | 0 | 0 | 0 | 2.59e-08 ulp |
| R | hyp1f1 | x-plus-mid | df64 | 4096 | 4096 | 0 | 0 | 0 | 3.81e-45 rel |
| R | hyp1f1 | x-plus-large | f64 | 4096 | 4095 | 1 | 0 | 0 | 2.11e-08 ulp |
| R | hyp1f1 | x-plus-large | df64 | 4096 | 4094 | 2 | 0 | 0 | 4.17e-44 rel |
| B | hyp1f1 | B | f64 | 245 | 245 | 0 | 0 | 6 | 2.11e-21 ulp |
| B | hyp1f1 | B | df64 | 281 | 281 | 0 | 0 | 10 | 2.97e-49 rel |
| R | hyperu | x-1e-6-1e-3 | f64 | 4096 | 4096 | 0 | 0 | 0 | 5.49e-20 ulp |
| R | hyperu | x-1e-6-1e-3 | df64 | 4096 | 4096 | 0 | 0 | 0 | 3.36e-49 rel |
| R | hyperu | x-1e-3-1e-1 | f64 | 4096 | 4096 | 0 | 0 | 0 | 2.55e-16 ulp |
| R | hyperu | x-1e-3-1e-1 | df64 | 4096 | 4096 | 0 | 0 | 0 | 3.41e-49 rel |
| R | hyperu | x-1e-1-10 | f64 | 4096 | 4096 | 0 | 0 | 0 | 1.81e-08 ulp |
| R | hyperu | x-1e-1-10 | df64 | 4096 | 4096 | 0 | 0 | 0 | 1.04e-44 rel |
| R | hyperu | x-10-40 | f64 | 4096 | 4096 | 0 | 0 | 0 | 1.08e-07 ulp |
| R | hyperu | x-10-40 | df64 | 4096 | 4096 | 0 | 0 | 0 | 1.55e-44 rel |
| R | hyperu | x-40-1e3 | f64 | 4096 | 4094 | 2 | 0 | 0 | 3.04e-08 ulp |
| R | hyperu | x-40-1e3 | df64 | 4096 | 4093 | 3 | 0 | 0 | 1.38e-38 rel |
| B | hyperu | B | f64 | 419 | 419 | 0 | 0 | 6 | 2.59e-08 ulp |
| B | hyperu | B | df64 | 594 | 594 | 0 | 0 | 10 | 3.06e-49 rel |

Totals: {"agree": 125040, "class": 111, "disagree": 144, "unresolved": 61}.
