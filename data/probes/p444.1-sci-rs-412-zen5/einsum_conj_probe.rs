//! Paired timing and allocation probe for a conjugated two-operand einsum
//! (`ki,kj->ij`, lhs conjugated), the plain einsum on the same product, and a
//! direct dot_general with the conjugation flag on the same data.
//!
//! One process invocation measures one arm, product and thread count. It first
//! counts the allocations of one warmed call with an empty buffer pool, then
//! runs a warmup and a timed loop and writes JSON lines to stdout.

use std::alloc::{GlobalAlloc, Layout, System};
use std::env;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::time::Instant;

use num_complex::Complex64;
use tenferro_cpu::{CpuEngine, Pool};
use tenferro_einsum::{ConjMask, EinsumOps, EinsumOptions};
use tenferro_tensor::{
    Conj, DType, Dest, DotGeneralAccumulation, DotGeneralConfig, Tensor, TensorDot, TensorRead,
    TensorWrite,
};

struct Counting;

static COUNTING: AtomicBool = AtomicBool::new(false);
static ALLOCS: AtomicUsize = AtomicUsize::new(0);
static BYTES: AtomicUsize = AtomicUsize::new(0);
static MAX_SINGLE: AtomicUsize = AtomicUsize::new(0);

// SAFETY: forwards every call to `System` unchanged and only counts sizes.
unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        // SAFETY: the caller upholds `GlobalAlloc::alloc`'s contract.
        let ptr = unsafe { System.alloc(layout) };
        if !ptr.is_null() && COUNTING.load(Ordering::Relaxed) {
            ALLOCS.fetch_add(1, Ordering::SeqCst);
            BYTES.fetch_add(layout.size(), Ordering::SeqCst);
            MAX_SINGLE.fetch_max(layout.size(), Ordering::SeqCst);
        }
        ptr
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        // SAFETY: `ptr` came from `alloc` with this `layout`.
        unsafe { System.dealloc(ptr, layout) };
    }
}

#[global_allocator]
static ALLOCATOR: Counting = Counting;

#[derive(Clone, Copy, Debug)]
struct Stats {
    allocs: usize,
    bytes: usize,
    max_single: usize,
}

fn measure<R>(f: impl FnOnce() -> R) -> (R, Stats) {
    ALLOCS.store(0, Ordering::SeqCst);
    BYTES.store(0, Ordering::SeqCst);
    MAX_SINGLE.store(0, Ordering::SeqCst);
    COUNTING.store(true, Ordering::SeqCst);
    let result = f();
    COUNTING.store(false, Ordering::SeqCst);
    let stats = Stats {
        allocs: ALLOCS.load(Ordering::SeqCst),
        bytes: BYTES.load(Ordering::SeqCst),
        max_single: MAX_SINGLE.load(Ordering::SeqCst),
    };
    (result, stats)
}

fn c64_tensor(shape: &[usize], seed: usize) -> Tensor {
    let n: usize = shape.iter().product();
    let data = (0..n)
        .map(|i| {
            Complex64::new(
                ((i + seed) % 7) as f64 * 0.5 - 1.5,
                ((i * 3 + seed) % 5) as f64 * 0.25 - 0.5,
            )
        })
        .collect::<Vec<_>>();
    Tensor::from_vec_col_major(shape.to_vec(), data).expect("c64 tensor")
}

/// Run one contraction on this thread first: faer's x86 GEMM backend reserves
/// a thread-local page pool on a thread's first GEMM, once per thread and
/// independent of the contraction, which would mask the run.
fn warm_this_thread() {
    let a = c64_tensor(&[8, 8], 0);
    let b = c64_tensor(&[8, 8], 1);
    let mut engine = CpuEngine::serial();
    [&a, &b]
        .einsum("ij,jk->ik", &mut engine)
        .expect("warmup einsum");
}

fn warm_dot(
    engine: &mut CpuEngine,
    lhs: &Tensor,
    rhs: &Tensor,
    config: &DotGeneralConfig,
    out_shape: &[usize],
) {
    let out_len: usize = out_shape.iter().product();
    for (lhs_conj, rhs_conj) in [(false, false), (true, false), (false, true), (true, true)] {
        let out = engine
            .dot_general_with_conj_read(
                TensorRead::from_tensor(lhs),
                TensorRead::from_tensor(rhs),
                config,
                lhs_conj,
                rhs_conj,
            )
            .expect("warm dot");
        let mut into =
            Tensor::from_vec_col_major(out_shape.to_vec(), vec![Complex64::new(0.0, 0.0); out_len])
                .expect("warm out");
        let mut accumulation = DotGeneralAccumulation::overwrite(DType::C64).expect("overwrite");
        accumulation.lhs_conj = lhs_conj;
        accumulation.rhs_conj = rhs_conj;
        engine
            .dot_general_read_into_accum(
                TensorRead::from_tensor(lhs),
                TensorRead::from_tensor(rhs),
                config,
                accumulation,
                TensorWrite::from_tensor(&mut into),
            )
            .expect("warm dot into");
        drop(out);
    }
}

fn warm_plans(engine: &mut CpuEngine, lhs: &Tensor, rhs: &Tensor) {
    let config = DotGeneralConfig {
        lhs_contracting_dims: tinyvec::tiny_vec![0],
        rhs_contracting_dims: tinyvec::tiny_vec![0],
        lhs_batch_dims: Default::default(),
        rhs_batch_dims: Default::default(),
    };
    warm_dot(engine, lhs, rhs, &config, &[lhs.shape()[1], rhs.shape()[1]]);
    warm_dot(engine, rhs, lhs, &config, &[rhs.shape()[1], lhs.shape()[1]]);
    engine.reset_buffer_pool();
}

fn dot_config() -> DotGeneralConfig {
    DotGeneralConfig {
        lhs_contracting_dims: tinyvec::tiny_vec![0],
        rhs_contracting_dims: tinyvec::tiny_vec![0],
        lhs_batch_dims: Default::default(),
        rhs_batch_dims: Default::default(),
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Mode {
    EinsumConj,
    EinsumPlain,
    DotConj,
}

impl Mode {
    fn parse(s: &str) -> Mode {
        match s {
            "einsum_conj" => Mode::EinsumConj,
            "einsum_plain" => Mode::EinsumPlain,
            "dot_conj" => Mode::DotConj,
            other => panic!("unknown mode {other}"),
        }
    }
    fn as_str(self) -> &'static str {
        match self {
            Mode::EinsumConj => "einsum_conj",
            Mode::EinsumPlain => "einsum_plain",
            Mode::DotConj => "dot_conj",
        }
    }
}

#[derive(Clone, Copy, Debug)]
struct Product {
    label: &'static str,
    k: usize,
    m: usize,
    n: usize,
}

impl Product {
    fn parse(s: &str) -> Product {
        match s {
            "400x12x4" => Product { label: "400x12x4", k: 400, m: 12, n: 4 },
            "400x60x60" => Product { label: "400x60x60", k: 400, m: 60, n: 60 },
            other => panic!("unknown product {other}"),
        }
    }
}

struct Arm {
    mode: Mode,
    conj_options: EinsumOptions,
    plain_options: EinsumOptions,
    config: DotGeneralConfig,
    accumulation: DotGeneralAccumulation,
}

impl Arm {
    fn new(mode: Mode) -> Arm {
        let mut accumulation =
            DotGeneralAccumulation::overwrite(DType::C64).expect("overwrite");
        accumulation.lhs_conj = true;
        Arm {
            mode,
            conj_options: EinsumOptions::default()
                .conj(ConjMask::new([Conj::Yes, Conj::No])),
            plain_options: EinsumOptions::default(),
            config: dot_config(),
            accumulation,
        }
    }

    fn run(
        &self,
        engine: &mut CpuEngine,
        lhs: &Tensor,
        rhs: &Tensor,
        out: &mut Tensor,
    ) -> tenferro_tensor::Result<()> {
        match self.mode {
            Mode::EinsumConj => [lhs, rhs].einsum_into(
                "ki,kj->ij",
                &self.conj_options,
                engine,
                Dest::overwrite(out),
            ),
            Mode::EinsumPlain => [lhs, rhs].einsum_into(
                "ki,kj->ij",
                &self.plain_options,
                engine,
                Dest::overwrite(out),
            ),
            Mode::DotConj => engine.dot_general_read_into_accum(
                TensorRead::from_tensor(lhs),
                TensorRead::from_tensor(rhs),
                &self.config,
                self.accumulation,
                TensorWrite::from_tensor(out),
            ),
        }
    }
}

fn expected_lhs(
    lhs: &Tensor,
    rhs: &Tensor,
    product: Product,
    conjugate_lhs: bool,
) -> Vec<Complex64> {
    let a = lhs.as_slice::<Complex64>().expect("lhs slice");
    let b = rhs.as_slice::<Complex64>().expect("rhs slice");
    let mut out = vec![Complex64::new(0.0, 0.0); product.m * product.n];
    for j in 0..product.n {
        for i in 0..product.m {
            let mut sum = Complex64::new(0.0, 0.0);
            for k in 0..product.k {
                let av = a[k + product.k * i];
                let av = if conjugate_lhs { av.conj() } else { av };
                let bv = b[k + product.k * j];
                sum += av * bv;
            }
            out[i + product.m * j] = sum;
        }
    }
    out
}

fn max_abs_diff(out: &Tensor, expected: &[Complex64]) -> f64 {
    let got = out.as_slice::<Complex64>().expect("out slice");
    got.iter()
        .zip(expected.iter())
        .map(|(g, e)| (g - e).norm())
        .fold(0.0_f64, f64::max)
}

fn median(sorted: &[u64]) -> f64 {
    let n = sorted.len();
    if n == 0 {
        return 0.0;
    }
    if n % 2 == 1 {
        sorted[n / 2] as f64
    } else {
        (sorted[n / 2 - 1] as f64 + sorted[n / 2] as f64) / 2.0
    }
}

fn percentile(sorted: &[u64], p: f64) -> f64 {
    if sorted.is_empty() {
        return 0.0;
    }
    let idx = ((sorted.len() - 1) as f64 * p).round() as usize;
    sorted[idx] as f64
}

fn cpus_allowed_list() -> String {
    if let Ok(text) = std::fs::read_to_string("/proc/self/status") {
        for line in text.lines() {
            if let Some(rest) = line.strip_prefix("Cpus_allowed_list:") {
                return rest.trim().to_string();
            }
        }
    }
    String::new()
}

fn env_value(name: &str) -> String {
    match env::var(name) {
        Ok(v) => format!("SET={v}"),
        Err(_) => "UNSET".to_string(),
    }
}

fn thread_env() -> serde_json::Value {
    let mut map = serde_json::Map::new();
    for name in [
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "RAYON_NUM_THREADS",
        "RAYON_RS_NUM_THREADS",
        "BLIS_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "TENFERRO_NUM_THREADS",
    ] {
        map.insert(name.to_string(), serde_json::Value::String(env_value(name)));
    }
    serde_json::Value::Object(map)
}

fn host_name() -> String {
    std::fs::read_to_string("/proc/sys/kernel/hostname")
        .map(|s| s.trim().to_string())
        .unwrap_or_default()
}

fn affinity_count() -> usize {
    std::thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(0)
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let mut mode_s = String::new();
    let mut product_s = String::new();
    let mut threads: usize = 1;
    let mut iters: usize = 2000;
    let mut warmup: usize = 100;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--mode" => { i += 1; mode_s = args[i].clone(); }
            "--product" => { i += 1; product_s = args[i].clone(); }
            "--threads" => { i += 1; threads = args[i].parse().expect("threads"); }
            "--iters" => { i += 1; iters = args[i].parse().expect("iters"); }
            "--warmup" => { i += 1; warmup = args[i].parse().expect("warmup"); }
            other => panic!("unknown argument {other}"),
        }
        i += 1;
    }
    let mode = Mode::parse(&mode_s);
    let product = Product::parse(&product_s);
    let arm = Arm::new(mode);

    let lhs = c64_tensor(&[product.k, product.m], 1);
    let rhs = c64_tensor(&[product.k, product.n], 2);
    let expected = expected_lhs(&lhs, &rhs, product, mode != Mode::EinsumPlain);
    let out_shape = vec![product.m, product.n];
    let mut out = Tensor::from_vec_col_major(
        out_shape.clone(),
        vec![Complex64::new(0.0, 0.0); product.m * product.n],
    )
    .expect("out tensor");

    warm_this_thread();
    let pool = Pool::builder().threads(threads).build().expect("pool");
    let mut engine = CpuEngine::try_new(pool).expect("engine team reservation");
    let engine_threads = engine.num_threads();
    assert_eq!(
        engine_threads, threads,
        "requested {threads} threads but engine has {engine_threads}"
    );
    warm_plans(&mut engine, &lhs, &rhs);

    let cpus = cpus_allowed_list();
    let host = host_name();
    let nproc_affinity = affinity_count();
    let nproc_all = std::fs::read_to_string("/proc/cpuinfo")
        .map(|t| t.lines().filter(|l| l.starts_with("processor")).count())
        .unwrap_or(0);
    let env_snapshot = thread_env();

    engine.reset_buffer_pool();
    let (result, stats) = measure(|| arm.run(&mut engine, &lhs, &rhs, &mut out));
    result.expect("count call");
    let diff = max_abs_diff(&out, &expected);
    assert!(diff < 1e-6, "value mismatch: max_abs_diff={diff:e}");
    let count_record = serde_json::json!({
        "kind": "count",
        "mode": mode.as_str(),
        "product": product.label,
        "threads": threads,
        "engine_threads": engine_threads,
        "allocs": stats.allocs,
        "bytes": stats.bytes,
        "max_single": stats.max_single,
        "max_abs_diff": diff,
        "host": host,
        "nproc_affinity": nproc_affinity,
        "nproc_all": nproc_all,
        "cpus_allowed_list": cpus,
        "thread_env": env_snapshot,
    });
    println!("{count_record}");

    // Warm up the measured arm on the actual engine/pool, then time.
    engine.reset_buffer_pool();
    for _ in 0..warmup {
        arm.run(&mut engine, &lhs, &rhs, &mut out).expect("warmup arm");
    }
    let mut durations: Vec<u64> = Vec::with_capacity(iters);
    for _ in 0..iters {
        let t0 = Instant::now();
        arm.run(&mut engine, &lhs, &rhs, &mut out).expect("timed arm");
        durations.push(t0.elapsed().as_nanos() as u64);
    }
    let first = out.as_slice::<Complex64>().expect("out slice")[0];
    std::hint::black_box(first);
    let mut sorted = durations.clone();
    sorted.sort_unstable();
    let total: u64 = durations.iter().sum();
    let mean_ns = total as f64 / iters as f64;
    let time_record = serde_json::json!({
        "kind": "time",
        "mode": mode.as_str(),
        "product": product.label,
        "threads": threads,
        "engine_threads": engine_threads,
        "iterations": iters,
        "total_ns": total,
        "mean_ns": mean_ns,
        "median_ns": median(&sorted),
        "min_ns": *sorted.first().unwrap() as f64,
        "p10_ns": percentile(&sorted, 0.10),
        "p90_ns": percentile(&sorted, 0.90),
        "max_ns": *sorted.last().unwrap() as f64,
        "max_abs_diff": diff,
        "host": host,
        "nproc_affinity": nproc_affinity,
        "nproc_all": nproc_all,
        "cpus_allowed_list": cpus,
        "thread_env": env_snapshot,
    });
    println!("{time_record}");
}
