use mathru::special::hypergeometric::Hypergeometric;
use rust_harness::{main as arm_main, Arm, Entry};

fn main() {
    let entries = vec![Entry::tuple_f64("hyp2f1", 4, |x| {
        x[0].f21(x[1], x[2], x[3])
    })];
    arm_main(Arm {
        info_json: include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/build-info.json")),
        entries,
    })
}
