//! The harness through its command line, on the toy arm `harness-selftest`.

use std::path::{Path, PathBuf};
use std::process::Command;

fn exe() -> &'static str {
    env!("CARGO_BIN_EXE_harness-selftest")
}

fn tmpdir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("rust-harness-test-{}-{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn write_f64(p: &Path, v: &[f64]) {
    let b: Vec<u8> = v.iter().flat_map(|x| x.to_le_bytes()).collect();
    std::fs::write(p, b).unwrap();
}

fn read_f64(p: &Path) -> Vec<f64> {
    std::fs::read(p)
        .unwrap()
        .chunks_exact(8)
        .map(|c| f64::from_le_bytes(c.try_into().unwrap()))
        .collect()
}

fn run(args: &[&str]) -> (i32, String, String) {
    let o = Command::new(exe()).args(args).output().unwrap();
    (
        o.status.code().unwrap_or(-1),
        String::from_utf8(o.stdout).unwrap(),
        String::from_utf8(o.stderr).unwrap(),
    )
}

fn eval(dir: &Path, f: &str, ty: &str, order: Option<&str>, x: &[f64]) -> PathBuf {
    let inp = dir.join(format!("{f}.{ty}.bin"));
    let out = dir.join(format!("{f}.{ty}.out"));
    write_f64(&inp, x);
    let mut a = vec![
        "eval",
        "--function",
        f,
        "--type",
        ty,
        "--input",
        inp.to_str().unwrap(),
        "--output",
        out.to_str().unwrap(),
    ];
    if let Some(n) = order {
        a.extend(["--order", n]);
    }
    let (c, _, e) = run(&a);
    assert_eq!(c, 0, "{e}");
    out
}

fn time_json(
    dir: &Path,
    f: &str,
    ty: &str,
    order: Option<&str>,
    mode: &str,
    mask: Option<&str>,
) -> String {
    let inp = dir.join(format!("{f}.{ty}.bin"));
    let mut a = vec![
        "time",
        "--function",
        f,
        "--type",
        ty,
        "--input",
        inp.to_str().unwrap(),
        "--mode",
        mode,
        "--prime-ms",
        "5",
        "--reps",
        "3",
        "--min-rep-ms",
        "2",
    ];
    if let Some(n) = order {
        a.extend(["--order", n]);
    }
    if let Some(m) = mask {
        a.extend(["--latency-mask-for-test", m]);
    }
    let (c, o, e) = run(&a);
    assert_eq!(c, 0, "{e}");
    o
}

fn field<'a>(json: &'a str, key: &str) -> &'a str {
    let k = format!("\"{key}\":");
    let i = json
        .find(&k)
        .unwrap_or_else(|| panic!("{key} not in {json}"))
        + k.len();
    let rest = &json[i..];
    let end = if rest.starts_with('[') {
        rest.find(']').unwrap() + 1
    } else {
        rest.find([',', '}']).unwrap()
    };
    rest[..end].trim_matches('"')
}

fn sha_file(p: &Path) -> String {
    rust_harness::sha256_hex(&std::fs::read(p).unwrap())
}

const XS: [f64; 7] = [0.5, -3.0, 0.0, -0.0, 1e300, f64::INFINITY, 2.0];

#[test]
fn info_is_one_line_and_list_has_every_entry() {
    let (c, o, _) = run(&["info"]);
    assert_eq!(c, 0);
    assert_eq!(o.lines().count(), 1);
    assert!(o.contains("\"arm\": \"harness-selftest\""));
    let (c, o, _) = run(&["list"]);
    assert_eq!(c, 0);
    let lines: Vec<&str> = o.lines().collect();
    assert_eq!(lines.len(), 9);
    assert_eq!(lines[0], "{\"function\":\"sq\",\"type\":\"f64\",\"derived\":false,\"order\":false,\"arity\":1,\"status\":false}");
    assert!(lines.iter().any(|line| line
        .contains("\"function\":\"ddn\",\"type\":\"df64\",\"derived\":true,\"order\":true")));
    assert!(lines.iter().any(
        |line| line.contains("\"function\":\"dot2\",\"type\":\"f64\"")
            && line.contains("\"arity\":2")
    ));
}

#[test]
fn eval_f64_is_in_input_order_one_value_per_input() {
    let d = tmpdir("f64");
    let out = eval(&d, "sq", "f64", None, &XS);
    let y = read_f64(&out);
    let want: Vec<f64> = XS.iter().map(|x| x * x + 0.25).collect();
    assert_eq!(y.len(), XS.len());
    for (a, b) in y.iter().zip(&want) {
        assert_eq!(a.to_bits(), b.to_bits());
    }
    assert!(
        !out.with_extension("out.status").exists(),
        "no sidecar for an entry without status"
    );
}

#[test]
fn eval_with_order() {
    let d = tmpdir("order");
    let y = read_f64(&eval(&d, "lin", "f64", Some("3"), &[1.0, 2.0, -1.0]));
    assert_eq!(y, vec![3.5, 6.5, -2.5]);
    let inp = d.join("lin.f64.bin");
    let outp = d.join("missing-order.out");
    let (c, _, e) = run(&[
        "eval",
        "--function",
        "lin",
        "--type",
        "f64",
        "--input",
        inp.to_str().unwrap(),
        "--output",
        outp.to_str().unwrap(),
    ]);
    assert_eq!(c, 2);
    assert!(!outp.exists());
    assert!(e.contains("--order"), "{e}");
}

#[test]
fn status_sidecar_one_byte_per_input() {
    let d = tmpdir("status");
    let out = eval(&d, "sqrt_status", "f64", None, &XS);
    let y = read_f64(&out);
    assert!(
        y[1].is_nan(),
        "the value is written as the library returns it"
    );
    assert_eq!(y[0], 0.5f64.sqrt());
    let st = std::fs::read(d.join("sqrt_status.f64.out.status")).unwrap();
    assert_eq!(st, vec![0, 1, 0, 0, 0, 0, 0]);
}

#[test]
fn df64_layout_hi_then_lo() {
    let d = tmpdir("df64");
    let x = [1.0, 1e-20, -2.0, -3e-17, 0.0, -0.0];
    let y = read_f64(&eval(&d, "dd", "df64", None, &x));
    assert_eq!(y.len(), 6);
    let want: [f64; 6] = [
        2.0 * 1.0 + 1.0,
        3.0 * 1e-20,
        2.0 * -2.0 + 1.0,
        3.0 * -3e-17,
        1.0,
        3.0 * -0.0,
    ];
    assert_eq!(
        y.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
        want.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
    );
    assert!(y[5].is_sign_negative());
    let y = read_f64(&eval(&d, "ddn", "df64", Some("2"), &x));
    assert_eq!(y, vec![3.0, 1e-20, 0.0, -3e-17, 2.0, -0.0]);
}

#[test]
fn tuple_inputs_preserve_argument_order_and_time_all_points() {
    let d = tmpdir("tuple");
    let out = eval(&d, "dot2", "f64", None, &[1.0, 10.0, 2.0, 20.0, -3.0, 4.0]);
    assert_eq!(read_f64(&out), vec![21.0, 42.0, 5.0]);
    let j = time_json(&d, "dot2", "f64", None, "throughput", None);
    assert_eq!(field(&j, "points"), "3");
    assert_eq!(field(&j, "outputs_sha256"), sha_file(&out));

    let (c, _, e) = run(&[
        "time",
        "--function",
        "dot2",
        "--type",
        "f64",
        "--input",
        d.join("dot2.f64.bin").to_str().unwrap(),
        "--mode",
        "latency",
    ]);
    assert_eq!(c, 2);
    assert!(e.contains("throughput timing only"), "{e}");

    let bad = d.join("bad-tuple.bin");
    write_f64(&bad, &[1.0, 2.0, 3.0]);
    let (c, _, e) = run(&[
        "eval",
        "--function",
        "dot2",
        "--type",
        "f64",
        "--input",
        bad.to_str().unwrap(),
        "--output",
        d.join("bad.out").to_str().unwrap(),
    ]);
    assert_eq!(c, 2);
    assert!(e.contains("whole number of 2-argument"), "{e}");

    let out = eval(
        &d,
        "dd2",
        "df64",
        None,
        &[1.0, 0.125, 10.0, 0.25, 2.0, 0.25, 20.0, 0.5],
    );
    let y = read_f64(&out);
    assert_eq!(y, vec![21.0, 0.625, 42.0, 1.25]);
}

#[test]
fn time_hash_equals_eval_hash_in_both_modes() {
    let d = tmpdir("hash");
    let mut xs: Vec<f64> = (0..4096).map(|i| (i as f64 - 2048.0) * 0.37).collect();
    xs[5] = f64::NAN;
    xs[6] = -f64::INFINITY;
    let cases: [(&str, &str, Option<&str>, Vec<f64>); 4] = [
        ("sq", "f64", None, xs.clone()),
        ("sqrt_status", "f64", None, xs.clone()),
        ("lin", "f64", Some("7"), xs.clone()),
        (
            "dd",
            "df64",
            None,
            xs.iter().flat_map(|&x| [x, x * 1e-17]).collect(),
        ),
    ];
    for (f, ty, n, x) in cases {
        let out = eval(&d, f, ty, n, &x);
        let h = sha_file(&out);
        for mode in ["throughput", "latency"] {
            let j = time_json(&d, f, ty, n, mode, None);
            assert_eq!(field(&j, "outputs_sha256"), h, "{f} {ty} {mode}: {j}");
            assert_eq!(field(&j, "latency_mask_nonzero"), "false");
            let calls: u64 = field(&j, "calls_per_rep").parse().unwrap();
            let passes: u64 = field(&j, "passes_per_rep").parse().unwrap();
            assert_eq!(
                calls,
                passes * (x.len() / if ty == "df64" { 2 } else { 1 }) as u64
            );
            assert_eq!(
                field(&j, "ns_per_call").matches(',').count(),
                2,
                "3 repetitions"
            );
            let prime: f64 = field(&j, "prime_ms_actual").parse().unwrap();
            assert!(prime >= 5.0, "primed at least --prime-ms: {prime}");
        }
    }
}

#[test]
fn latency_chain_is_real_and_the_zero_mask_leaves_outputs_unchanged() {
    // With the mask 0 (the default) the hash equals eval's (previous test). A nonzero mask must
    // change the outputs: the previous result really feeds the next input.
    let d = tmpdir("mask");
    let xs: Vec<f64> = (1..=4096).map(|i| i as f64 * 0.001).collect();
    let h = sha_file(&eval(&d, "sq", "f64", None, &xs));
    let j0 = time_json(&d, "sq", "f64", None, "latency", None);
    assert_eq!(field(&j0, "outputs_sha256"), h);
    let j1 = time_json(&d, "sq", "f64", None, "latency", Some("0x0000000000000001"));
    assert_eq!(field(&j1, "latency_mask_nonzero"), "true");
    assert_ne!(
        field(&j1, "outputs_sha256"),
        h,
        "a nonzero mask must perturb the chain"
    );
    // Throughput ignores the mask.
    let jt = time_json(&d, "sq", "f64", None, "throughput", Some("0x1"));
    assert_eq!(field(&jt, "outputs_sha256"), h);
    // df64: both words are chained.
    let xd: Vec<f64> = xs.iter().flat_map(|&x| [x, x * 1e-18]).collect();
    let hd = sha_file(&eval(&d, "dd", "df64", None, &xd));
    assert_eq!(
        field(
            &time_json(&d, "dd", "df64", None, "latency", None),
            "outputs_sha256"
        ),
        hd
    );
    assert_ne!(
        field(
            &time_json(&d, "dd", "df64", None, "latency", Some("0x1")),
            "outputs_sha256"
        ),
        hd
    );
}

#[test]
fn unknown_function_is_a_usage_error() {
    let (c, _, e) = run(&[
        "eval",
        "--function",
        "nope",
        "--type",
        "f64",
        "--input",
        "x",
        "--output",
        "y",
    ]);
    assert_eq!(c, 2);
    assert!(e.contains("not provided"), "{e}");
}

#[test]
fn a_panic_in_the_library_is_an_error_record_and_eval_goes_on() {
    let d = tmpdir("panic");
    let x = [1.0, 13.0, 2.0, 13.0, 13.0, 3.0, 13.0];
    let out = d.join("p.out");
    let inp = d.join("p.bin");
    write_f64(&inp, &x);
    let o = Command::new(exe())
        .args([
            "eval",
            "--function",
            "panic13",
            "--type",
            "f64",
            "--input",
            inp.to_str().unwrap(),
            "--output",
            out.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    assert!(String::from_utf8_lossy(&o.stderr).contains("4 input(s) panicked"));
    let y = read_f64(&out);
    assert_eq!(y.len(), 7);
    assert_eq!((y[0], y[2], y[5]), (2.0, 3.0, 4.0));
    assert!(y[1].is_nan() && y[3].is_nan() && y[4].is_nan() && y[6].is_nan());
    assert_eq!(
        std::fs::read(d.join("p.out.status")).unwrap(),
        vec![0, 1, 0, 1, 1, 0, 1]
    );
    assert!(!d.join("p.out.part").exists());
    // df64: both words NaN.
    let xd: Vec<f64> = [1.0, 13.0, 2.0]
        .iter()
        .flat_map(|&v| [v, 0.5e-16])
        .collect();
    let yd = read_f64(&eval(&d, "panic13", "df64", None, &xd));
    assert_eq!(yd.len(), 6);
    assert_eq!((yd[0], yd[1], yd[4], yd[5]), (2.0, 0.5e-16, 3.0, 0.5e-16));
    assert!(yd[2].is_nan() && yd[3].is_nan());
    assert_eq!(
        std::fs::read(d.join("panic13.df64.out.status")).unwrap(),
        vec![0, 1, 0]
    );
    // No panic: no sidecar for an entry without out-of-band errors.
    let out2 = eval(&d, "panic13", "f64", None, &[1.0, 2.0]);
    assert_eq!(read_f64(&out2), vec![2.0, 3.0]);
    assert!(!d.join("panic13.f64.out.status").exists());
}

#[test]
fn the_panic_probe_finds_the_panicking_inputs_when_the_build_can_unwind() {
    // Only a build with panic = "unwind" (the arms' eval-probe profile; here the test profile, if
    // it unwinds) can run probe-panics. The probe is found next to the arm executable.
    let d = tmpdir("probe");
    let x: Vec<f64> = (0..200)
        .map(|i| if i % 7 == 3 { 13.0 } else { i as f64 + 0.5 })
        .collect();
    let inp = d.join("p.bin");
    write_f64(&inp, &x);
    let part = d.join("p.idx");
    let o = Command::new(exe())
        .args([
            "probe-panics",
            "--function",
            "panic13",
            "--type",
            "f64",
            "--input",
            inp.to_str().unwrap(),
            "--part",
            part.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    if !o.status.success() {
        assert!(String::from_utf8_lossy(&o.stderr).contains("needs a build with panic"));
        eprintln!("this build aborts on panic: probe-panics not testable here");
        return;
    }
    let want: Vec<usize> = (0..200).filter(|i| i % 7 == 3).collect();
    let got: Vec<usize> = std::fs::read(&part)
        .unwrap()
        .chunks_exact(8)
        .map(|c| u64::from_le_bytes(c.try_into().unwrap()) as usize)
        .collect();
    assert_eq!(got, want);
    // eval with a probe next to the executable: found by the probe, values as without it.
    let arm = d.join("harness-selftest");
    std::fs::copy(exe(), &arm).unwrap();
    std::fs::copy(exe(), d.join("harness-selftest-panic-probe")).unwrap();
    let out = d.join("p.out");
    let o = Command::new(&arm)
        .args([
            "eval",
            "--function",
            "panic13",
            "--type",
            "f64",
            "--input",
            inp.to_str().unwrap(),
            "--output",
            out.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(o.status.success(), "{err}");
    assert!(
        err.contains(&format!("{} input(s) panicked", want.len())),
        "{err}"
    );
    assert!(
        err.contains(&format!(
            "{} found by the panic probe, 8 of them re-checked",
            want.len()
        )),
        "{err}"
    );
    let y = read_f64(&out);
    let st = std::fs::read(d.join("p.out.status")).unwrap();
    for (i, (&v, &s)) in y.iter().zip(&st).enumerate() {
        if i % 7 == 3 {
            assert!(v.is_nan() && s == 1);
        } else {
            assert_eq!((v, s), (x[i] + 1.0, 0));
        }
    }
}
