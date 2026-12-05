//! The arm contract of `docs/arm-contract.md`, implemented once for every Rust arm.
//!
//! An arm is a thin binary that builds a list of [`Entry`] values, one per
//! (canonical function, scalar type), each holding a closure that calls its library, and hands it
//! to [`main`]. The harness owns everything else: the command line, the file layout, the `eval`
//! loop, the `OUT.status` sidecar and the timed loops of `docs/protocol.md` §6. Every Rust arm
//! therefore runs the same loops; only the closure differs.
//!
//! Each entry is monomorphized: [`drive`] is generic over the closure type, so the library call is
//! inlined into the loop exactly as the compiler chooses for that function, and the only dynamic
//! dispatch is the one call that selects the entry.
//!
//! # Layout
//!
//! Inputs and outputs are raw little-endian binary64. `f64`: one value per point. `df64`: two
//! values per point, `hi` then `lo`. The `.status` sidecar holds one byte per point (0 ok, 1 an
//! out-of-band library error such as an `Err` result).
//!
//! # Panics in `eval`
//!
//! The arms are built with `panic = "abort"` (§6), and `eval` must not stop on a library error.
//! So `eval` evaluates in a child process (the same executable, hidden command `eval-child`). A
//! panicking input is an out-of-band library error: its result is written as NaN (both words for
//! `df64`) with status 1, and the `.status` sidecar is then written even for an entry without
//! other out-of-band errors; `eval` reports the counts on stderr. If the child panics:
//!
//! 1. If the arm has a panic probe, `bin/<arm>-panic-probe` (the same source built with the
//!    `eval-probe` profile, `panic = "unwind"`; hidden command `probe-panics`), it lists the
//!    inputs that panic, using `catch_unwind`. Up to 8 of them, spread over the list, are re-run
//!    one at a time in this (abort) binary and must panic there too, or `eval` fails. The other
//!    inputs are evaluated in one batch again. The probe only says which inputs panic; every
//!    value written comes from this binary.
//! 2. Otherwise (or if the batch still panics), the child runs in streaming mode: each record is
//!    written as soon as it is computed, so after an abort the records so far are kept, the next
//!    input is the one that panicked, and the child restarts after it.
//!
//! A child that fails without a panic message is an error of `eval` itself. Every value comes
//! from the same closure as in a plain batch, so it is identical to one.
//!
//! # Timing (`docs/protocol.md` §6)
//!
//! * The input is loaded and the output buffer allocated before the clock starts.
//! * Priming: whole passes over the input until `--prime-ms` of wall time has passed
//!   (`prime_ms_actual` is what it took, a whole number of passes). The priming rate fixes
//!   `passes_per_rep`, the smallest whole number of passes that reaches `--min-rep-ms` at that
//!   rate, so every repetition makes the same `calls_per_rep` calls.
//! * Each pass stores every result in the output buffer (in both modes), so the outputs of the
//!   last pass are the buffer itself and `outputs_sha256` hashes it in the `eval` layout.
//! * Throughput: the results are also summed into an accumulator (`hi` and `lo` words separately
//!   for `df64`) that goes through [`std::hint::black_box`] after every pass; the input slice
//!   goes through `black_box` before every pass, so no pass can be hoisted.
//! * Latency: input `i` is `from_bits(bits(x[i]) ^ (bits(f(previous)) & m))` (both words for
//!   `df64`), with `m = black_box(0)`: the compiler cannot see that `m` is zero, so the calls form
//!   one dependent chain, and a NaN or infinite result does not leak into the next input. With
//!   `m = 0` the inputs are exactly `x[i]`, so the outputs equal `eval`'s bit for bit.

use std::fs;
use std::hint::black_box;
use std::io::Write as _;
use std::path::Path;
use std::time::Instant;

use sha2::{Digest, Sha256};

/// A scalar type of the contract: `f64`, or a double-double as an (`hi`, `lo`) pair.
pub trait Scalar: Copy + 'static {
    /// The contract's type name (`f64` or `df64`).
    const TYPE: &'static str;
    /// Binary64 words per value.
    const WORDS: usize;
    /// The value from its words.
    fn read(words: &[f64]) -> Self;
    /// Appends the value's words, little-endian.
    fn write(self, out: &mut Vec<u8>);
    /// `from_bits(bits(x) ^ (bits(prev) & m))`, word by word.
    fn chain(x: Self, prev: Self, m: u64) -> Self;
    /// Adds the value to the throughput accumulator.
    fn accumulate(acc: &mut [f64; 2], y: Self);
    /// Positive zero.
    fn zero() -> Self;
}

impl Scalar for f64 {
    const TYPE: &'static str = "f64";
    const WORDS: usize = 1;
    #[inline(always)]
    fn read(w: &[f64]) -> Self {
        w[0]
    }
    #[inline(always)]
    fn write(self, out: &mut Vec<u8>) {
        out.extend_from_slice(&self.to_le_bytes());
    }
    #[inline(always)]
    fn chain(x: Self, prev: Self, m: u64) -> Self {
        f64::from_bits(x.to_bits() ^ (prev.to_bits() & m))
    }
    #[inline(always)]
    fn accumulate(acc: &mut [f64; 2], y: Self) {
        acc[0] += y;
    }
    #[inline(always)]
    fn zero() -> Self {
        0.0
    }
}

/// A double-double as the contract stores it: `hi`, then `lo`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Dd {
    /// The high word.
    pub hi: f64,
    /// The low word.
    pub lo: f64,
}

impl Scalar for Dd {
    const TYPE: &'static str = "df64";
    const WORDS: usize = 2;
    #[inline(always)]
    fn read(w: &[f64]) -> Self {
        Dd { hi: w[0], lo: w[1] }
    }
    #[inline(always)]
    fn write(self, out: &mut Vec<u8>) {
        out.extend_from_slice(&self.hi.to_le_bytes());
        out.extend_from_slice(&self.lo.to_le_bytes());
    }
    #[inline(always)]
    fn chain(x: Self, prev: Self, m: u64) -> Self {
        Dd {
            hi: f64::from_bits(x.hi.to_bits() ^ (prev.hi.to_bits() & m)),
            lo: f64::from_bits(x.lo.to_bits() ^ (prev.lo.to_bits() & m)),
        }
    }
    #[inline(always)]
    fn accumulate(acc: &mut [f64; 2], y: Self) {
        acc[0] += y.hi;
        acc[1] += y.lo;
    }
    #[inline(always)]
    fn zero() -> Self {
        Dd { hi: 0.0, lo: 0.0 }
    }
}

/// The two timing modes of §6.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    /// Independent calls, results summed into an opaque accumulator.
    Throughput,
    /// One dependent chain through the bit mask.
    Latency,
}

/// The options of `time`.
#[derive(Clone, Copy, Debug)]
pub struct TimeOpts {
    /// The mode.
    pub mode: Mode,
    /// Priming wall time in milliseconds.
    pub prime_ms: f64,
    /// Timed repetitions.
    pub reps: usize,
    /// Minimum wall time per repetition in milliseconds.
    pub min_rep_ms: f64,
    /// The latency mask before `black_box`. It is 0 in every real run; the tests set it to show
    /// that the chain is real (a nonzero mask changes the outputs).
    pub mask: u64,
}

/// What `time` measured.
#[derive(Clone, Debug)]
pub struct TimeResult {
    /// ns per call, one per repetition.
    pub ns_per_call: Vec<f64>,
    /// Wall time of each repetition in ms.
    pub rep_ms: Vec<f64>,
    /// Calls per repetition (`passes_per_rep * points`).
    pub calls_per_rep: u64,
    /// Passes over the input per repetition.
    pub passes_per_rep: u64,
    /// Points in the input.
    pub points: usize,
    /// Priming wall time actually spent, in ms.
    pub prime_ms_actual: f64,
    /// Passes made while priming.
    pub prime_passes: u64,
    /// SHA-256 of the last pass's outputs in the `eval` layout.
    pub outputs_sha256: String,
    /// Library error flags raised during the last pass (status entries only).
    pub status_errors_last_pass: u64,
}

/// One task for an entry.
pub enum Task<'a> {
    /// Evaluate every point once.
    Eval(&'a [f64]),
    /// Evaluate every point once, writing each record (`WORDS` values, then the status byte) to
    /// the file unbuffered, so that the records before a panic survive an abort.
    EvalStream(&'a [f64], &'a Path),
    /// Time the loops of §6.
    Time(&'a [f64], TimeOpts),
}

/// What a task produced.
pub enum Outcome {
    /// Output bytes (eval layout) and one status byte per point.
    Eval(Vec<u8>, Vec<u8>),
    /// The timing record.
    Time(TimeResult),
}

type Runner = Box<dyn Fn(Option<i64>, &Task) -> Result<Outcome, String>>;

/// One (function, type) an arm provides.
pub struct Entry {
    /// The canonical function name.
    pub function: &'static str,
    /// `f64` or `df64`.
    pub ty: &'static str,
    /// Whether the function takes `--order`.
    pub has_order: bool,
    /// Number of scalar arguments stored per input point.
    pub arity: usize,
    /// The library documents the identity used as its own API (docs/arm-contract.md).
    pub derived: bool,
    /// The library reports errors out of band; `eval` writes the `.status` sidecar.
    pub status: bool,
    run: Runner,
}

fn need_order(order: Option<i64>) -> Result<i64, String> {
    order.ok_or_else(|| "this function needs --order".to_string())
}

fn no_order(order: Option<i64>) -> Result<(), String> {
    match order {
        None => Ok(()),
        Some(_) => Err("this function takes no --order".to_string()),
    }
}

impl Entry {
    fn new(
        function: &'static str,
        ty: &'static str,
        has_order: bool,
        arity: usize,
        status: bool,
        run: Runner,
    ) -> Self {
        Entry {
            function,
            ty,
            has_order,
            arity,
            derived: false,
            status,
            run,
        }
    }

    /// `f64 -> f64`, errors in the value only.
    pub fn f64(function: &'static str, f: impl Fn(f64) -> f64 + 'static) -> Self {
        Self::new(
            function,
            "f64",
            false,
            1,
            false,
            Box::new(move |o, t| {
                no_order(o)?;
                Ok(drive::<f64, _>(&|x| (f(x), false), t))
            }),
        )
    }

    /// `f64 -> (value, error flag)`, for a library with out-of-band errors.
    pub fn f64_status(function: &'static str, f: impl Fn(f64) -> (f64, bool) + 'static) -> Self {
        Self::new(
            function,
            "f64",
            false,
            1,
            true,
            Box::new(move |o, t| {
                no_order(o)?;
                Ok(drive::<f64, _>(&f, t))
            }),
        )
    }

    /// `(n, f64) -> f64`.
    pub fn f64_order(function: &'static str, f: impl Fn(i64, f64) -> f64 + 'static) -> Self {
        Self::new(
            function,
            "f64",
            true,
            1,
            false,
            Box::new(move |o, t| {
                let n = need_order(o)?;
                Ok(drive::<f64, _>(&|x| (f(n, x), false), t))
            }),
        )
    }

    /// `(n, f64) -> (value, error flag)`.
    pub fn f64_order_status(
        function: &'static str,
        f: impl Fn(i64, f64) -> (f64, bool) + 'static,
    ) -> Self {
        Self::new(
            function,
            "f64",
            true,
            1,
            true,
            Box::new(move |o, t| {
                let n = need_order(o)?;
                Ok(drive::<f64, _>(&|x| f(n, x), t))
            }),
        )
    }

    /// `(hi, lo) -> (hi, lo)`.
    pub fn df64(function: &'static str, f: impl Fn(f64, f64) -> (f64, f64) + 'static) -> Self {
        Self::new(
            function,
            "df64",
            false,
            1,
            false,
            Box::new(move |o, t| {
                no_order(o)?;
                Ok(drive::<Dd, _>(
                    &|x: Dd| {
                        let (hi, lo) = f(x.hi, x.lo);
                        (Dd { hi, lo }, false)
                    },
                    t,
                ))
            }),
        )
    }

    /// `(n, hi, lo) -> (hi, lo)`.
    pub fn df64_order(
        function: &'static str,
        f: impl Fn(i64, f64, f64) -> (f64, f64) + 'static,
    ) -> Self {
        Self::new(
            function,
            "df64",
            true,
            1,
            false,
            Box::new(move |o, t| {
                let n = need_order(o)?;
                Ok(drive::<Dd, _>(
                    &|x: Dd| {
                        let (hi, lo) = f(n, x.hi, x.lo);
                        (Dd { hi, lo }, false)
                    },
                    t,
                ))
            }),
        )
    }

    /// A fixed-arity `f64` function. Input files store `arity` interleaved words per point.
    pub fn tuple_f64(
        function: &'static str,
        arity: usize,
        f: impl Fn(&[f64]) -> f64 + 'static,
    ) -> Self {
        assert!(arity > 1, "tuple entries need at least two arguments");
        Self::new(
            function,
            "f64",
            false,
            arity,
            false,
            Box::new(move |o, t| {
                no_order(o)?;
                if matches!(t, Task::Time(_, opts) if opts.mode == Mode::Latency) {
                    return Err("tuple functions support throughput timing only".to_string());
                }
                Ok(drive_tuple::<f64, _>(&|xs| (f(xs), false), arity, t))
            }),
        )
    }

    /// A fixed-arity `f64` function whose library reports errors out of band.
    pub fn tuple_f64_status(
        function: &'static str,
        arity: usize,
        f: impl Fn(&[f64]) -> (f64, bool) + 'static,
    ) -> Self {
        assert!(arity > 1, "tuple entries need at least two arguments");
        Self::new(
            function,
            "f64",
            false,
            arity,
            true,
            Box::new(move |o, t| {
                no_order(o)?;
                if matches!(t, Task::Time(_, opts) if opts.mode == Mode::Latency) {
                    return Err("tuple functions support throughput timing only".to_string());
                }
                Ok(drive_tuple::<f64, _>(&f, arity, t))
            }),
        )
    }

    /// A fixed-arity double-double function. Each argument is stored as `hi, lo`.
    pub fn tuple_df64(
        function: &'static str,
        arity: usize,
        f: impl Fn(&[Dd]) -> (f64, f64) + 'static,
    ) -> Self {
        assert!(arity > 1, "tuple entries need at least two arguments");
        Self::new(
            function,
            "df64",
            false,
            arity,
            false,
            Box::new(move |o, t| {
                no_order(o)?;
                if matches!(t, Task::Time(_, opts) if opts.mode == Mode::Latency) {
                    return Err("tuple functions support throughput timing only".to_string());
                }
                Ok(drive_tuple::<Dd, _>(
                    &|xs| {
                        let (hi, lo) = f(xs);
                        (Dd { hi, lo }, false)
                    },
                    arity,
                    t,
                ))
            }),
        )
    }

    /// Marks the entry `derived`: the library documents the identity as its own API.
    pub fn derived(mut self) -> Self {
        self.derived = true;
        self
    }

    /// Runs a task.
    pub fn run(&self, order: Option<i64>, task: &Task) -> Result<Outcome, String> {
        (self.run)(order, task)
    }
}

/// The generic driver: one monomorphized copy per entry closure.
pub fn drive<S: Scalar, F: Fn(S) -> (S, bool)>(f: &F, task: &Task) -> Outcome {
    match task {
        Task::Eval(words) => {
            let xs = to_points::<S>(words);
            let mut out = Vec::with_capacity(xs.len() * 8 * S::WORDS);
            let mut status = Vec::with_capacity(xs.len());
            for &x in &xs {
                let (y, e) = f(x);
                y.write(&mut out);
                status.push(e as u8);
            }
            Outcome::Eval(out, status)
        }
        Task::EvalStream(words, path) => {
            let mut file = fs::File::create(path).expect("create the stream file");
            let mut rec = Vec::with_capacity(8 * S::WORDS + 1);
            for x in to_points::<S>(words) {
                rec.clear();
                let (y, e) = f(x);
                y.write(&mut rec);
                rec.push(e as u8);
                file.write_all(&rec).expect("write the stream file");
            }
            Outcome::Eval(Vec::new(), Vec::new())
        }
        Task::Time(words, opts) => Outcome::Time(time_points(f, &to_points::<S>(words), opts)),
    }
}

/// Drives a fixed-arity entry. `xs` contains each point's scalar arguments contiguously.
fn drive_tuple<S: Scalar, F: Fn(&[S]) -> (S, bool)>(f: &F, arity: usize, task: &Task) -> Outcome {
    match task {
        Task::Eval(words) => {
            let xs = to_points::<S>(words);
            let points = xs.len() / arity;
            let mut out = Vec::with_capacity(points * 8 * S::WORDS);
            let mut status = Vec::with_capacity(points);
            for args in xs.chunks_exact(arity) {
                let (y, e) = f(args);
                y.write(&mut out);
                status.push(e as u8);
            }
            Outcome::Eval(out, status)
        }
        Task::EvalStream(words, path) => {
            let mut file = fs::File::create(path).expect("create the stream file");
            let mut rec = Vec::with_capacity(8 * S::WORDS + 1);
            for args in to_points::<S>(words).chunks_exact(arity) {
                rec.clear();
                let (y, e) = f(args);
                y.write(&mut rec);
                rec.push(e as u8);
                file.write_all(&rec).expect("write the stream file");
            }
            Outcome::Eval(Vec::new(), Vec::new())
        }
        Task::Time(words, opts) => {
            Outcome::Time(time_tuple_points(f, &to_points::<S>(words), arity, opts))
        }
    }
}

#[inline(never)]
fn pass_tuple_throughput<S: Scalar, F: Fn(&[S]) -> (S, bool)>(
    f: &F,
    xs: &[S],
    arity: usize,
    out: &mut [S],
    acc: &mut [f64; 2],
    errs: &mut u64,
) {
    let xs = black_box(xs);
    let mut a = *acc;
    let mut e = 0u64;
    for (o, args) in out.iter_mut().zip(xs.chunks_exact(arity)) {
        let (y, err) = f(args);
        *o = y;
        S::accumulate(&mut a, y);
        e += err as u64;
    }
    *acc = black_box(a);
    *errs = black_box(e);
}

fn time_tuple_points<S: Scalar, F: Fn(&[S]) -> (S, bool)>(
    f: &F,
    xs: &[S],
    arity: usize,
    opts: &TimeOpts,
) -> TimeResult {
    let n = xs.len() / arity;
    let mut out = vec![S::zero(); n];
    let mut acc = [0.0f64; 2];
    let mut errs = 0u64;
    let mut pass = |out: &mut [S]| pass_tuple_throughput(f, xs, arity, out, &mut acc, &mut errs);

    let t0 = Instant::now();
    let mut prime_passes = 0u64;
    loop {
        pass(&mut out);
        prime_passes += 1;
        if t0.elapsed().as_secs_f64() * 1e3 >= opts.prime_ms {
            break;
        }
    }
    let prime_ms_actual = t0.elapsed().as_secs_f64() * 1e3;
    let per_pass_ms = prime_ms_actual / prime_passes as f64;
    let passes = if per_pass_ms > 0.0 {
        ((opts.min_rep_ms / per_pass_ms).ceil() as u64).max(1)
    } else {
        1
    };

    let mut ns_per_call = Vec::with_capacity(opts.reps);
    let mut rep_ms = Vec::with_capacity(opts.reps);
    for _ in 0..opts.reps {
        let t = Instant::now();
        for _ in 0..passes {
            pass(&mut out);
        }
        let e = t.elapsed();
        ns_per_call.push(e.as_nanos() as f64 / (passes as f64 * n.max(1) as f64));
        rep_ms.push(e.as_secs_f64() * 1e3);
    }
    drop(pass);
    black_box(acc);
    let mut bytes = Vec::with_capacity(n * 8 * S::WORDS);
    for &y in &out {
        y.write(&mut bytes);
    }
    TimeResult {
        ns_per_call,
        rep_ms,
        calls_per_rep: passes * n as u64,
        passes_per_rep: passes,
        points: n,
        prime_ms_actual,
        prime_passes,
        outputs_sha256: sha256_hex(&bytes),
        status_errors_last_pass: errs,
    }
}

fn to_points<S: Scalar>(words: &[f64]) -> Vec<S> {
    words.chunks_exact(S::WORDS).map(S::read).collect()
}

#[inline(never)]
fn pass_throughput<S: Scalar, F: Fn(S) -> (S, bool)>(
    f: &F,
    x: &[S],
    out: &mut [S],
    acc: &mut [f64; 2],
    errs: &mut u64,
) {
    let x = black_box(x);
    let mut a = *acc;
    let mut e = 0u64;
    for (o, &xi) in out.iter_mut().zip(x) {
        let (y, err) = f(xi);
        *o = y;
        S::accumulate(&mut a, y);
        e += err as u64;
    }
    *acc = black_box(a);
    *errs = black_box(e);
}

#[inline(never)]
fn pass_latency<S: Scalar, F: Fn(S) -> (S, bool)>(
    f: &F,
    x: &[S],
    out: &mut [S],
    m: u64,
    prev: &mut S,
    errs: &mut u64,
) {
    let x = black_box(x);
    let mut p = *prev;
    let mut e = 0u64;
    for (o, &xi) in out.iter_mut().zip(x) {
        let (y, err) = f(S::chain(xi, p, m));
        *o = y;
        p = y;
        e += err as u64;
    }
    *prev = p;
    *errs = black_box(e);
}

fn time_points<S: Scalar, F: Fn(S) -> (S, bool)>(f: &F, xs: &[S], opts: &TimeOpts) -> TimeResult {
    let n = xs.len();
    let mut out = vec![S::zero(); n];
    let mut acc = [0.0f64; 2];
    let mut errs = 0u64;
    let mut prev = S::zero();
    let m = black_box(opts.mask);
    let mode = opts.mode;
    let mut pass = |out: &mut [S]| match mode {
        Mode::Throughput => pass_throughput(f, xs, out, &mut acc, &mut errs),
        Mode::Latency => pass_latency(f, xs, out, m, &mut prev, &mut errs),
    };

    let t0 = Instant::now();
    let mut prime_passes = 0u64;
    loop {
        pass(&mut out);
        prime_passes += 1;
        if t0.elapsed().as_secs_f64() * 1e3 >= opts.prime_ms {
            break;
        }
    }
    let prime_ms_actual = t0.elapsed().as_secs_f64() * 1e3;
    let per_pass_ms = prime_ms_actual / prime_passes as f64;
    let passes = if per_pass_ms > 0.0 {
        ((opts.min_rep_ms / per_pass_ms).ceil() as u64).max(1)
    } else {
        1
    };

    let mut ns_per_call = Vec::with_capacity(opts.reps);
    let mut rep_ms = Vec::with_capacity(opts.reps);
    for _ in 0..opts.reps {
        let t = Instant::now();
        for _ in 0..passes {
            pass(&mut out);
        }
        let e = t.elapsed();
        ns_per_call.push(e.as_nanos() as f64 / (passes as f64 * n.max(1) as f64));
        rep_ms.push(e.as_secs_f64() * 1e3);
    }
    drop(pass);
    black_box(acc);

    let mut bytes = Vec::with_capacity(n * 8 * S::WORDS);
    for &y in &out {
        y.write(&mut bytes);
    }
    TimeResult {
        ns_per_call,
        rep_ms,
        calls_per_rep: passes * n as u64,
        passes_per_rep: passes,
        points: n,
        prime_ms_actual,
        prime_passes,
        outputs_sha256: sha256_hex(&bytes),
        status_errors_last_pass: errs,
    }
}

/// Lower-case hex SHA-256.
pub fn sha256_hex(bytes: &[u8]) -> String {
    Sha256::digest(bytes)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

/// Reads a raw little-endian binary64 file.
pub fn read_words(path: &Path) -> Result<Vec<f64>, String> {
    let b = fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    if b.len() % 8 != 0 {
        return Err(format!(
            "{}: {} bytes is not a whole number of f64",
            path.display(),
            b.len()
        ));
    }
    Ok(b.chunks_exact(8)
        .map(|c| f64::from_le_bytes(c.try_into().unwrap()))
        .collect())
}

/// An arm: its embedded build record and its entries.
pub struct Arm {
    /// The `build-info.json` the build wrote (one JSON object), printed by `info`.
    pub info_json: &'static str,
    /// What the arm provides.
    pub entries: Vec<Entry>,
}

impl Arm {
    /// The entry for a function and type.
    pub fn find(&self, function: &str, ty: &str) -> Option<&Entry> {
        self.entries
            .iter()
            .find(|e| e.function == function && e.ty == ty)
    }
}

fn json_f64s(v: &[f64]) -> String {
    let parts: Vec<String> = v.iter().map(|x| format!("{x:?}")).collect();
    format!("[{}]", parts.join(","))
}

fn parse_args(args: &[String]) -> Result<std::collections::HashMap<String, String>, String> {
    let mut m = std::collections::HashMap::new();
    let mut i = 0;
    while i < args.len() {
        let k = args[i]
            .strip_prefix("--")
            .ok_or_else(|| format!("unexpected argument {}", args[i]))?;
        let v = args
            .get(i + 1)
            .ok_or_else(|| format!("--{k} needs a value"))?;
        m.insert(k.to_string(), v.clone());
        i += 2;
    }
    Ok(m)
}

fn get<'a>(m: &'a std::collections::HashMap<String, String>, k: &str) -> Result<&'a str, String> {
    m.get(k)
        .map(|s| s.as_str())
        .ok_or_else(|| format!("missing --{k}"))
}

fn num<T: std::str::FromStr>(
    m: &std::collections::HashMap<String, String>,
    k: &str,
    default: Option<T>,
) -> Result<T, String> {
    match m.get(k) {
        Some(s) => s.parse().map_err(|_| format!("bad --{k} {s}")),
        None => default.ok_or_else(|| format!("missing --{k}")),
    }
}

fn sibling(output: &Path, suffix: &str) -> std::path::PathBuf {
    let mut p = output.as_os_str().to_owned();
    p.push(suffix);
    std::path::PathBuf::from(p)
}

fn write_indices(path: &Path, idx: &[usize]) -> Result<(), String> {
    let b: Vec<u8> = idx.iter().flat_map(|&i| (i as u64).to_le_bytes()).collect();
    fs::write(path, b).map_err(|e| format!("{}: {e}", path.display()))
}

fn read_indices(path: &Path) -> Result<Vec<usize>, String> {
    let b = fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(b.chunks_exact(8)
        .map(|c| u64::from_le_bytes(c.try_into().unwrap()) as usize)
        .collect())
}

/// One `eval-child` run on the inputs `todo`; returns (success, records written, stderr).
fn run_child(
    exe: &Path,
    child_args: &[String],
    todo: &[usize],
    idx_file: &Path,
    part: &Path,
    stream: bool,
) -> Result<(bool, Vec<u8>, String), String> {
    write_indices(idx_file, todo)?;
    let _ = fs::remove_file(part);
    let o = std::process::Command::new(exe)
        .arg("eval-child")
        .args(child_args)
        .args(["--indices", idx_file.to_str().ok_or("non-UTF-8 path")?])
        .args(["--part", part.to_str().ok_or("non-UTF-8 path")?])
        .args(["--stream", if stream { "1" } else { "0" }])
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::piped())
        .output()
        .map_err(|e| format!("spawn eval-child: {e}"))?;
    let bytes = fs::read(part).unwrap_or_default();
    Ok((
        o.status.success(),
        bytes,
        String::from_utf8_lossy(&o.stderr).into_owned(),
    ))
}

/// What `eval` did about panics, for its stderr line.
struct PanicReport {
    total: usize,
    by_probe: usize,
    verified: usize,
    by_stream: usize,
    first: String,
}

/// Runs `eval-child` until every input has a record (see "Panics in `eval`").
fn supervise_eval(
    args: &[String],
    n: usize,
    output_words: usize,
    output: &Path,
) -> Result<(Vec<u8>, Vec<u8>, PanicReport), String> {
    let exe = std::env::current_exe().map_err(|e| format!("current_exe: {e}"))?;
    let (part, idx_file, probe_file) = (
        sibling(output, ".part"),
        sibling(output, ".idx"),
        sibling(output, ".probe"),
    );
    let rec = 8 * output_words + 1;
    let mut out: Vec<u8> = std::iter::repeat(f64::NAN.to_le_bytes())
        .take(n * output_words)
        .flatten()
        .collect();
    let mut status = vec![0u8; n];
    let mut rep = PanicReport {
        total: 0,
        by_probe: 0,
        verified: 0,
        by_stream: 0,
        first: String::new(),
    };
    // The child gets the same arguments; it ignores --output.
    let child_args: Vec<String> = args[1..].to_vec();
    let mut todo: Vec<usize> = (0..n).collect();
    let (mut stream, mut probed) = (false, false);
    let fill = |out: &mut Vec<u8>, status: &mut Vec<u8>, idx: &[usize], bytes: &[u8]| {
        for (&i, r) in idx.iter().zip(bytes.chunks_exact(rec)) {
            out[i * 8 * output_words..(i + 1) * 8 * output_words].copy_from_slice(&r[..rec - 1]);
            status[i] = r[rec - 1];
        }
    };
    let mark_panic = |status: &mut Vec<u8>, i: usize, rep: &mut PanicReport| {
        status[i] = 1; // `out` already holds NaN there
        rep.total += 1;
    };
    while !todo.is_empty() {
        let (ok, bytes, err) = run_child(&exe, &child_args, &todo, &idx_file, &part, stream)?;
        if ok {
            if bytes.len() != todo.len() * rec {
                return Err(format!(
                    "eval-child wrote {} bytes, expected {}",
                    bytes.len(),
                    todo.len() * rec
                ));
            }
            fill(&mut out, &mut status, &todo, &bytes);
            break;
        }
        if !err.contains("panicked") {
            return Err(format!("eval-child failed: {}", err.trim()));
        }
        if rep.first.is_empty() {
            rep.first = err.lines().take(2).collect::<Vec<_>>().join(" ");
        }
        if !stream {
            // The batch results are lost with the abort. First ask the panic probe, if this arm
            // has one, which inputs panic; then evaluate the others in one batch again.
            if !probed {
                probed = true;
                let probe = sibling(&exe, "-panic-probe");
                if probe.exists() {
                    let _ = fs::remove_file(&probe_file);
                    let o = std::process::Command::new(&probe)
                        .arg("probe-panics")
                        .args(&child_args)
                        .args(["--part", probe_file.to_str().ok_or("non-UTF-8 path")?])
                        .stdout(std::process::Stdio::null())
                        .stderr(std::process::Stdio::piped())
                        .output()
                        .map_err(|e| format!("spawn panic probe: {e}"))?;
                    if !o.status.success() {
                        return Err(format!(
                            "panic probe failed: {}",
                            String::from_utf8_lossy(&o.stderr).trim()
                        ));
                    }
                    let found = read_indices(&probe_file)?;
                    let _ = fs::remove_file(&probe_file);
                    // Check a spread of the predicted inputs in this (abort) binary: each must panic.
                    let k = found.len().min(8);
                    for j in 0..k {
                        let i = if k == 1 {
                            found[0]
                        } else {
                            found[j * (found.len() - 1) / (k - 1)]
                        };
                        let (ok1, _, e1) =
                            run_child(&exe, &child_args, &[i], &idx_file, &part, true)?;
                        if ok1 || !e1.contains("panicked") {
                            return Err(format!("the panic probe predicts a panic at input {i}, this binary does not panic there"));
                        }
                        rep.verified += 1;
                    }
                    let set: std::collections::HashSet<usize> = found.iter().copied().collect();
                    for &i in &found {
                        mark_panic(&mut status, i, &mut rep);
                    }
                    rep.by_probe = found.len();
                    todo.retain(|i| !set.contains(i));
                    if !found.is_empty() {
                        continue;
                    }
                }
            }
            stream = true;
            continue;
        }
        let done = bytes.len() / rec;
        fill(&mut out, &mut status, &todo[..done], &bytes[..done * rec]);
        mark_panic(&mut status, todo[done], &mut rep);
        rep.by_stream += 1;
        todo.drain(..=done);
    }
    for p in [&part, &idx_file, &probe_file] {
        let _ = fs::remove_file(p);
    }
    Ok((out, status, rep))
}

/// `probe-panics`: the indices of the inputs whose evaluation panics. Only a build with
/// `panic = "unwind"` (the arm's `eval-probe` profile) can catch them.
fn probe_panics(
    entry: &Entry,
    order: Option<i64>,
    words: &[f64],
    input_words: usize,
    part: &Path,
) -> Result<(), String> {
    if !cfg!(panic = "unwind") {
        return Err("probe-panics needs a build with panic = \"unwind\"".to_string());
    }
    std::panic::set_hook(Box::new(|_| {}));
    let mut found = Vec::new();
    for (i, x) in words.chunks_exact(input_words).enumerate() {
        let r = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            entry.run(order, &Task::Eval(x))
        }));
        if r.is_err() {
            found.push(i);
        }
    }
    write_indices(part, &found)
}

/// Runs one command line (without the program name); returns the text for stdout.
pub fn run_command(arm: &Arm, args: &[String]) -> Result<String, String> {
    let cmd = args.first().ok_or("usage: <arm> info|list|eval|time ...")?;
    let rest = parse_args(&args[1..])?;
    match cmd.as_str() {
        "info" => Ok(arm.info_json.trim().replace('\n', " ") + "\n"),
        "list" => {
            let mut s = String::new();
            for e in &arm.entries {
                s += &format!(
                    "{{\"function\":\"{}\",\"type\":\"{}\",\"derived\":{},\"order\":{},\"arity\":{},\"status\":{}}}\n",
                    e.function, e.ty, e.derived, e.has_order, e.arity, e.status
                );
            }
            Ok(s)
        }
        "eval" | "eval-child" | "probe-panics" | "time" => {
            let function = get(&rest, "function")?;
            let ty = get(&rest, "type")?;
            let entry = arm
                .find(function, ty)
                .ok_or_else(|| format!("not provided: {function} {ty}"))?;
            let order: Option<i64> = match rest.get("order") {
                Some(s) => Some(s.parse().map_err(|_| format!("bad --order {s}"))?),
                None => None,
            };
            let input = Path::new(get(&rest, "input")?);
            let words = read_words(input)?;
            let scalar_words = if ty == "df64" { 2 } else { 1 };
            let input_words = scalar_words * entry.arity;
            if words.len() % input_words != 0 {
                return Err(format!(
                    "{}: {} words is not a whole number of {}-argument {} points",
                    input.display(),
                    words.len(),
                    entry.arity,
                    ty
                ));
            }
            if cmd == "eval" {
                let output = Path::new(get(&rest, "output")?);
                let (out, status, rep) =
                    supervise_eval(args, words.len() / input_words, scalar_words, output)?;
                fs::write(output, &out).map_err(|e| format!("{}: {e}", output.display()))?;
                if entry.status || rep.total > 0 {
                    let p = sibling(output, ".status");
                    fs::write(&p, &status).map_err(|e| format!("{}: {e}", p.display()))?;
                }
                if rep.total > 0 {
                    eprintln!(
                        "eval: {} input(s) panicked in the library, written as NaN with status 1 \
                         ({} found by the panic probe, {} of them re-checked to panic in this binary; \
                         {} found streaming). First: {}",
                        rep.total, rep.by_probe, rep.verified, rep.by_stream, rep.first.trim()
                    );
                }
                Ok(String::new())
            } else if cmd == "probe-panics" {
                probe_panics(
                    entry,
                    order,
                    &words,
                    input_words,
                    Path::new(get(&rest, "part")?),
                )?;
                Ok(String::new())
            } else if cmd == "eval-child" {
                let part = Path::new(get(&rest, "part")?);
                let idx = read_indices(Path::new(get(&rest, "indices")?))?;
                let mut sel = Vec::with_capacity(idx.len() * input_words);
                for &i in &idx {
                    sel.extend_from_slice(
                        words
                            .get(i * input_words..(i + 1) * input_words)
                            .ok_or("index out of range")?,
                    );
                }
                if rest.get("stream").map(|s| s.as_str()) == Some("1") {
                    entry.run(order, &Task::EvalStream(&sel, part))?;
                } else {
                    match entry.run(order, &Task::Eval(&sel))? {
                        Outcome::Eval(out, status) => {
                            let mut recs = Vec::with_capacity(out.len() + status.len());
                            for (o, s) in out.chunks_exact(8 * scalar_words).zip(&status) {
                                recs.extend_from_slice(o);
                                recs.push(*s);
                            }
                            fs::write(part, &recs)
                                .map_err(|e| format!("{}: {e}", part.display()))?;
                        }
                        Outcome::Time(_) => unreachable!(),
                    }
                }
                Ok(String::new())
            } else {
                let mode = match get(&rest, "mode")? {
                    "throughput" => Mode::Throughput,
                    "latency" => Mode::Latency,
                    m => return Err(format!("bad --mode {m}")),
                };
                let mask = match rest.get("latency-mask-for-test") {
                    Some(s) => u64::from_str_radix(s.trim_start_matches("0x"), 16)
                        .map_err(|_| format!("bad --latency-mask-for-test {s}"))?,
                    None => 0,
                };
                let opts = TimeOpts {
                    mode,
                    prime_ms: num(&rest, "prime-ms", Some(500.0))?,
                    reps: num(&rest, "reps", Some(15))?,
                    min_rep_ms: num(&rest, "min-rep-ms", Some(200.0))?,
                    mask,
                };
                match entry.run(order, &Task::Time(&words, opts))? {
                    Outcome::Time(r) => Ok(format!(
                        "{{\"function\":\"{}\",\"type\":\"{}\",\"order\":{},\"mode\":\"{}\",\"points\":{},\
                         \"ns_per_call\":{},\"rep_ms\":{},\"calls_per_rep\":{},\"passes_per_rep\":{},\
                         \"prime_ms_actual\":{:?},\"prime_passes\":{},\"latency_mask_nonzero\":{},\
                         \"status_errors_last_pass\":{},\"outputs_sha256\":\"{}\"}}\n",
                        function,
                        ty,
                        order.map_or("null".to_string(), |n| n.to_string()),
                        if mode == Mode::Throughput { "throughput" } else { "latency" },
                        r.points,
                        json_f64s(&r.ns_per_call),
                        json_f64s(&r.rep_ms),
                        r.calls_per_rep,
                        r.passes_per_rep,
                        r.prime_ms_actual,
                        r.prime_passes,
                        mask != 0,
                        r.status_errors_last_pass,
                        r.outputs_sha256
                    )),
                    Outcome::Eval(..) => unreachable!(),
                }
            }
        }
        c => Err(format!("unknown command {c}")),
    }
}

/// The arm's `main`: runs the process's command line and exits with 0, or 2 on a usage error.
pub fn main(arm: Arm) -> ! {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run_command(&arm, &args) {
        Ok(s) => {
            let mut o = std::io::stdout().lock();
            let _ = o.write_all(s.as_bytes());
            let _ = o.flush();
            std::process::exit(0)
        }
        Err(e) => {
            eprintln!("error: {e}");
            std::process::exit(2)
        }
    }
}
