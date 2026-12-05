use hypergeometric::{hyp1f1, hyp2f1, hyperu};
use rust_harness::{main as arm_main, Arm, Entry};

fn main() {
    let entries = vec![
        Entry::tuple_f64("hyp2f1", 4, |x| hyp2f1(x[0], x[1], x[2], x[3])),
        Entry::tuple_f64("hyp1f1", 3, |x| hyp1f1(x[0], x[1], x[2])),
        Entry::tuple_f64("hyperu", 3, |x| hyperu(x[0], x[1], x[2])),
    ];
    arm_main(Arm {
        info_json: include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/build-info.json")),
        entries,
    })
}
