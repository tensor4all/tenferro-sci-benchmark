//! Line-selective FFT probe for tenferro-sci-rs#402 / PR #403.
//!
//! Measures the 27^3 and 132^3 plane-wave boxes of the issue table with the
//! public in-place batched C2C API, for the full path and (on the head build
//! with `--cfg probe_lines`) the line-selected path. The same source is built
//! on base main without the `probe_lines` cfg, so the full path can also be
//! compared before/after.
//!
//! Buffer placement is shifted by `--offset` elements inside a padded caller
//! allocation, so an outer ABBA sequence can vary it and record it per row.

#![allow(unexpected_cfgs)]

use std::collections::BTreeSet;
use std::time::Instant;

use num_complex::{Complex32, Complex64};
use tenferro_cpu::{CpuEngine, Pool};
use tenferro_fft::{FftExecutor, FftNorm, FftnOptions};
#[cfg(probe_lines)]
use tenferro_fft::FftLines;
use tenferro_tensor::{TypedTensorViewMut, TypedTensorWrite};

const BOHR_TO_ANGSTROM: f64 = 0.529_177_210_903;
const SI_LATTICE_ANGSTROM: f64 = 5.43;
const PI: f64 = std::f64::consts::PI;

struct Case {
    name: &'static str,
    dims: [usize; 3],
    edge: usize,
    cutoff_ha: f64,
    expected_n_g: usize,
    expected_sticks: usize,
    expected_slabs: usize,
    g_vecs: Vec<[i32; 3]>,
    box_indices: Vec<usize>,
    sticks: Vec<usize>,
    active_i2: usize,
}

fn cell_lattice(supercell_edge: usize) -> [[f64; 3]; 3] {
    let a_bohr = SI_LATTICE_ANGSTROM / BOHR_TO_ANGSTROM;
    let half = 0.5 * a_bohr;
    let s = supercell_edge as f64;
    [
        [0.0, s * half, s * half],
        [s * half, 0.0, s * half],
        [s * half, s * half, 0.0],
    ]
}

fn reciprocal(lattice: &[[f64; 3]; 3]) -> [[f64; 3]; 3] {
    let a = lattice[0];
    let b = lattice[1];
    let c = lattice[2];
    let det = a[0] * (b[1] * c[2] - b[2] * c[1])
        - a[1] * (b[0] * c[2] - b[2] * c[0])
        + a[2] * (b[0] * c[1] - b[1] * c[0]);
    let inv = [
        [
            (b[1] * c[2] - b[2] * c[1]) / det,
            (a[2] * c[1] - a[1] * c[2]) / det,
            (a[1] * b[2] - a[2] * b[1]) / det,
        ],
        [
            (b[2] * c[0] - b[0] * c[2]) / det,
            (a[0] * c[2] - a[2] * c[0]) / det,
            (a[2] * b[0] - a[0] * b[2]) / det,
        ],
        [
            (b[0] * c[1] - b[1] * c[0]) / det,
            (a[1] * c[0] - a[0] * c[1]) / det,
            (a[0] * b[1] - a[1] * b[0]) / det,
        ],
    ];
    let mut out = [[0.0f64; 3]; 3];
    for i in 0..3 {
        for j in 0..3 {
            out[i][j] = 2.0 * PI * inv[j][i];
        }
    }
    out
}

fn vector_norm(v: [f64; 3]) -> f64 {
    (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt()
}

fn build_case(
    name: &'static str,
    dims: [usize; 3],
    edge: usize,
    cutoff_ha: f64,
    expected_n_g: usize,
    expected_sticks: usize,
    expected_slabs: usize,
) -> Case {
    let lattice = cell_lattice(edge);
    let recip = reciprocal(&lattice);
    let two_e = 2.0 * cutoff_ha;
    let tolerance = 1.0e-12 * two_e.max(1.0);
    let q_bound = two_e.sqrt();
    let mut ranges = [(0i32, 0i32); 3];
    for axis in 0..3 {
        let bound = q_bound * vector_norm(lattice[axis]) / (2.0 * PI);
        ranges[axis] = ((-bound).floor() as i32, bound.ceil() as i32);
    }
    let mut g_vecs = Vec::new();
    for g2 in ranges[2].0..=ranges[2].1 {
        for g1 in ranges[1].0..=ranges[1].1 {
            for g0 in ranges[0].0..=ranges[0].1 {
                let v = [g0 as f64, g1 as f64, g2 as f64];
                let mut q = [0.0f64; 3];
                for (coeff, row) in v.iter().zip(recip.iter()) {
                    q[0] += coeff * row[0];
                    q[1] += coeff * row[1];
                    q[2] += coeff * row[2];
                }
                let norm2 = q[0] * q[0] + q[1] * q[1] + q[2] * q[2];
                if norm2 <= two_e + tolerance {
                    g_vecs.push([g0, g1, g2]);
                }
            }
        }
    }
    g_vecs.sort_by(|a, b| (a[2], a[1], a[0]).cmp(&(b[2], b[1], b[0])));

    let [n0, n1, n2] = dims;
    let mut sticks = BTreeSet::new();
    let mut i2s = BTreeSet::new();
    let mut box_indices = Vec::with_capacity(g_vecs.len());
    for &[g0, g1, g2] in &g_vecs {
        let i0 = g0.rem_euclid(n0 as i32) as usize;
        let i1 = g1.rem_euclid(n1 as i32) as usize;
        let i2 = g2.rem_euclid(n2 as i32) as usize;
        sticks.insert(i1 + n1 * i2);
        i2s.insert(i2);
        box_indices.push(i0 + n0 * (i1 + n1 * i2));
    }
    let slabs = n0 * i2s.len();
    if g_vecs.len() != expected_n_g
        || sticks.len() != expected_sticks
        || slabs != expected_slabs
    {
        panic!(
            "{}: sphere counts n_g={} sticks={} slabs={} (expected {}/{}/{})",
            name,
            g_vecs.len(),
            sticks.len(),
            slabs,
            expected_n_g,
            expected_sticks,
            expected_slabs
        );
    }
    Case {
        name,
        dims,
        edge,
        cutoff_ha,
        expected_n_g,
        expected_sticks,
        expected_slabs,
        g_vecs,
        box_indices,
        sticks: sticks.into_iter().collect(),
        active_i2: i2s.len(),
    }
}

fn lcg(seed: &mut u64) -> f64 {
    *seed = seed
        .wrapping_mul(6_364_136_223_846_793_005)
        .wrapping_add(1_442_695_040_888_963_407);
    let bits = (*seed >> 11) as f64 / ((1u64 << 53) as f64);
    bits * 2.0 - 1.0
}

fn parse_list<T: std::str::FromStr>(value: &str) -> Vec<T>
where
    T::Err: std::fmt::Debug,
{
    value
        .split(',')
        .map(|part| part.trim().parse::<T>().unwrap())
        .collect()
}

fn strides_for(dims: [usize; 3], bands: usize) -> Vec<isize> {
    let [n0, n1, n2] = dims;
    let box_len = n0 * n1 * n2;
    let _ = bands;
    vec![
        1,
        n0 as isize,
        (n0 * n1) as isize,
        box_len as isize,
        box_len as isize,
    ]
}

fn median(values: &mut [f64]) -> f64 {
    values.sort_by(f64::total_cmp);
    let mid = values.len() / 2;
    if values.len().is_multiple_of(2) {
        0.5 * (values[mid - 1] + values[mid])
    } else {
        values[mid]
    }
}

fn max_abs_diff(a: &[Complex64], b: &[Complex64]) -> f64 {
    a.iter()
        .zip(b.iter())
        .map(|(x, y)| (*x - *y).norm())
        .fold(0.0f64, f64::max)
}

fn max_abs_diff32(a: &[Complex32], b: &[Complex32]) -> f64 {
    a.iter()
        .zip(b.iter())
        .map(|(x, y)| {
            let re = x.re as f64 - y.re as f64;
            let im = x.im as f64 - y.im as f64;
            (re * re + im * im).sqrt()
        })
        .fold(0.0f64, f64::max)
}

fn run_transform_c64(
    executor: &mut FftExecutor,
    engine: &mut CpuEngine,
    shape: Vec<usize>,
    strides: Vec<isize>,
    offset: usize,
    storage: &mut [Complex64],
    options: &FftnOptions,
    inverse: bool,
) {
    let view =
        TypedTensorViewMut::from_slice(shape, strides, offset as isize, storage).unwrap();
    let data = TypedTensorWrite::from_view(view).into_tensor_write();
    if inverse {
        executor.ifftn_in_place(data, options, engine).unwrap();
    } else {
        executor.fftn_in_place(data, options, engine).unwrap();
    }
}

fn run_transform_c32(
    executor: &mut FftExecutor,
    engine: &mut CpuEngine,
    shape: Vec<usize>,
    strides: Vec<isize>,
    offset: usize,
    storage: &mut [Complex32],
    options: &FftnOptions,
    inverse: bool,
) {
    let view =
        TypedTensorViewMut::from_slice(shape, strides, offset as isize, storage).unwrap();
    let data = TypedTensorWrite::from_view(view).into_tensor_write();
    if inverse {
        executor.ifftn_in_place(data, options, engine).unwrap();
    } else {
        executor.fftn_in_place(data, options, engine).unwrap();
    }
}

fn options_for(
    case: &Case,
    dir: &str,
    side: &str,
    #[cfg(probe_lines)] sticks: &[usize],
) -> FftnOptions {
    let axes: Vec<isize> = if dir == "r->G" {
        // needed_output names the last executed axis (axis 0), so execute
        // [2, 1, 0]; the full arm keeps the existing [0, 1, 2] order.
        if side == "selected" {
            vec![2, 1, 0]
        } else {
            vec![0, 1, 2]
        }
    } else {
        vec![0, 1, 2]
    };
    let mut options = FftnOptions::default().axes(axes).norm(FftNorm::Forward);
    #[cfg(probe_lines)]
    if side == "selected" {
        let lines = if dir == "G->r" {
            FftLines::nonzero_input(sticks.to_vec())
        } else {
            FftLines::needed_output(sticks.to_vec())
        };
        options = options.lines(Some(lines));
    }
    let _ = (case, side);
    options
}

fn main() {
    let mut side = "full".to_owned();
    let mut threads = 1usize;
    let mut offset = 0usize;
    let mut boxes = vec!["27".to_owned(), "132".to_owned()];
    let mut dtypes = vec!["c64".to_owned(), "c32".to_owned()];
    let mut bands_list = vec![1usize, 4, 16];
    let mut warmup = 1usize;
    let mut iters27 = 50usize;
    let mut iters132 = 5usize;
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        let (key, value) = arg.split_once('=').unwrap_or((&arg, ""));
        match key {
            "--side" => side = value.to_owned(),
            "--threads" => threads = value.parse().unwrap(),
            "--offset" => offset = value.parse().unwrap(),
            "--boxes" => boxes = value.split(',').map(str::to_owned).collect(),
            "--dtypes" => dtypes = value.split(',').map(str::to_owned).collect(),
            "--bands" => bands_list = parse_list(value),
            "--warmup" => warmup = value.parse().unwrap(),
            "--iters27" => iters27 = value.parse().unwrap(),
            "--iters132" => iters132 = value.parse().unwrap(),
            "--bench" => {}
            _ => panic!("unknown argument {arg}"),
        }
    }
    if side != "full" && side != "selected" {
        panic!("--side must be full or selected");
    }
    if side == "selected" && !cfg!(probe_lines) {
        panic!("--side selected requires the head build with --cfg probe_lines");
    }
    let mut engine = if threads == 1 {
        CpuEngine::serial()
    } else {
        CpuEngine::new(Pool::builder().threads(threads).build().unwrap())
    };
    let mut executor = FftExecutor::default();

    for box_name in &boxes {
        let case = match box_name.as_str() {
            "27" => build_case(
                "27",
                [27, 27, 27],
                1,
                12.5,
                537,
                85,
                297,
            ),
            "132" => build_case(
                "132",
                [132, 132, 132],
                4,
                25.0,
                103_379,
                2_905,
                8_580,
            ),
            other => panic!("unknown box {other}"),
        };
        let [n0, n1, n2] = case.dims;
        let box_len = n0 * n1 * n2;
        let iters = if n0 == 27 { iters27 } else { iters132 };
        for dtype in &dtypes {
            for &bands in &bands_list {
                let total_len = box_len * bands;
                let shape = vec![n0, n1, n2, 1usize, bands];
                let strides = strides_for(case.dims, bands);
                for dir in ["G->r", "r->G"] {
                    let inverse = dir == "G->r";
                    // Deterministic input: sparse sphere for G->r, dense for r->G.
                    let mut input64 = vec![Complex64::new(0.0, 0.0); total_len];
                    let mut input32 = vec![Complex32::new(0.0, 0.0); total_len];
                    if dir == "G->r" {
                        for b in 0..bands {
                            for (g_idx, &box_idx) in case.box_indices.iter().enumerate() {
                                let mut seed = 0x5eed_9701u64
                                    ^ ((g_idx as u64) << 17)
                                    ^ (b as u64);
                                let re = lcg(&mut seed);
                                let im = lcg(&mut seed);
                                input64[box_idx + box_len * b] = Complex64::new(re, im);
                                input32[box_idx + box_len * b] =
                                    Complex32::new(re as f32, im as f32);
                            }
                        }
                    } else {
                        for i in 0..total_len {
                            let re = ((i * 17 + 3) % 257) as f64 / 257.0 - 0.5;
                            let im = ((i * 29 + 5) % 263) as f64 / 263.0 - 0.5;
                            input64[i] = Complex64::new(re, im);
                            input32[i] = Complex32::new(re as f32, im as f32);
                        }
                    }

                    let mut storage64 =
                        vec![Complex64::new(-7.0, 3.0); offset + total_len + 2];
                    let mut storage32 =
                        vec![Complex32::new(-7.0, 3.0); offset + total_len + 2];
                    let base_addr = if dtype == "c64" {
                        storage64.as_ptr() as usize
                    } else {
                        storage32.as_ptr() as usize
                    };
                    let offset_bytes = offset
                        * if dtype == "c64" {
                            std::mem::size_of::<Complex64>()
                        } else {
                            std::mem::size_of::<Complex32>()
                        };

                    let mut diff = 0.0f64;
                    if side == "selected" {
                        // Reference full transform (not timed).
                        if dtype == "c64" {
                            storage64[offset..offset + total_len].copy_from_slice(&input64);
                            let opts = options_for(&case, dir, "full");
                            run_transform_c64(
                                &mut executor,
                                &mut engine,
                                shape.clone(),
                                strides.clone(),
                                offset,
                                &mut storage64,
                                &opts,
                                inverse,
                            );
                        } else {
                            storage32[offset..offset + total_len].copy_from_slice(&input32);
                            let opts = options_for(&case, dir, "full");
                            run_transform_c32(
                                &mut executor,
                                &mut engine,
                                shape.clone(),
                                strides.clone(),
                                offset,
                                &mut storage32,
                                &opts,
                                inverse,
                            );
                        }
                        let full64 = if dtype == "c64" {
                            Some(storage64[offset..offset + total_len].to_vec())
                        } else {
                            None
                        };
                        let full32 = if dtype == "c32" {
                            Some(storage32[offset..offset + total_len].to_vec())
                        } else {
                            None
                        };
                        // Selected transform once for correctness.
                        if dtype == "c64" {
                            storage64[offset..offset + total_len].copy_from_slice(&input64);
                            let opts = options_for(&case, dir, "selected", &case.sticks);
                            run_transform_c64(
                                &mut executor,
                                &mut engine,
                                shape.clone(),
                                strides.clone(),
                                offset,
                                &mut storage64,
                                &opts,
                                inverse,
                            );
                            let got = &storage64[offset..offset + total_len];
                            let full = full64.as_ref().unwrap();
                            if dir == "G->r" {
                                diff = max_abs_diff(got, full);
                            } else {
                                let mut worst = 0.0f64;
                                for b in 0..bands {
                                    for &stick in &case.sticks {
                                        for i0 in 0..n0 {
                                            let idx = i0 + n0 * stick + box_len * b;
                                            let d = (got[idx] - full[idx]).norm();
                                            worst = worst.max(d);
                                        }
                                    }
                                }
                                diff = worst;
                            }
                        } else {
                            storage32[offset..offset + total_len].copy_from_slice(&input32);
                            let opts = options_for(&case, dir, "selected", &case.sticks);
                            run_transform_c32(
                                &mut executor,
                                &mut engine,
                                shape.clone(),
                                strides.clone(),
                                offset,
                                &mut storage32,
                                &opts,
                                inverse,
                            );
                            let got = &storage32[offset..offset + total_len];
                            let full = full32.as_ref().unwrap();
                            if dir == "G->r" {
                                diff = max_abs_diff32(got, full);
                            } else {
                                let mut worst = 0.0f64;
                                for b in 0..bands {
                                    for &stick in &case.sticks {
                                        for i0 in 0..n0 {
                                            let idx = i0 + n0 * stick + box_len * b;
                                            let x = got[idx];
                                            let y = full[idx];
                                            let re = x.re as f64 - y.re as f64;
                                            let im = x.im as f64 - y.im as f64;
                                            worst = worst.max((re * re + im * im).sqrt());
                                        }
                                    }
                                }
                                diff = worst;
                            }
                        }
                    }

                    let mut times = Vec::with_capacity(iters);
                    for iter in 0..(warmup + iters) {
                        let start = if iter >= warmup {
                            Some(Instant::now())
                        } else {
                            None
                        };
                        if dtype == "c64" {
                            storage64[offset..offset + total_len].copy_from_slice(&input64);
                            let opts = options_for(
                                &case,
                                dir,
                                &side,
                                #[cfg(probe_lines)]
                                &case.sticks,
                            );
                            run_transform_c64(
                                &mut executor,
                                &mut engine,
                                shape.clone(),
                                strides.clone(),
                                offset,
                                &mut storage64,
                                &opts,
                                inverse,
                            );
                        } else {
                            storage32[offset..offset + total_len].copy_from_slice(&input32);
                            let opts = options_for(
                                &case,
                                dir,
                                &side,
                                #[cfg(probe_lines)]
                                &case.sticks,
                            );
                            run_transform_c32(
                                &mut executor,
                                &mut engine,
                                shape.clone(),
                                strides.clone(),
                                offset,
                                &mut storage32,
                                &opts,
                                inverse,
                            );
                        }
                        if let Some(start) = start {
                            times.push(start.elapsed().as_secs_f64() * 1.0e3);
                        }
                    }
                    let min_ms = times.iter().copied().fold(f64::INFINITY, f64::min);
                    let mut sorted = times.clone();
                    let med_ms = median(&mut sorted);
                    let ns_per_elem = |ms: f64| ms * 1.0e6 / total_len as f64;
                    println!(
                        "{{\"case\":\"{}\",\"dtype\":\"{}\",\"threads\":{},\"bands\":{},\"dir\":\"{}\",\"side\":\"{}\",\"offset_elems\":{},\"offset_bytes\":{},\"buf_addr\":\"0x{:x}\",\"len\":{},\"warmup\":{},\"iters\":{},\"min_ms\":{:.6},\"median_ms\":{:.6},\"min_ns_per_elem\":{:.6},\"median_ns_per_elem\":{:.6},\"max_abs_diff\":{:.6e},\"n_g\":{},\"sticks\":{},\"slabs\":{},\"counts_expected\":\"{}/{}/{}\"}}",
                        case.name,
                        dtype,
                        threads,
                        bands,
                        dir,
                        side,
                        offset,
                        offset_bytes,
                        base_addr,
                        total_len,
                        warmup,
                        iters,
                        min_ms,
                        med_ms,
                        ns_per_elem(min_ms),
                        ns_per_elem(med_ms),
                        diff,
                        case.g_vecs.len(),
                        case.sticks.len(),
                        n0 * case.active_i2,
                        case.expected_n_g,
                        case.expected_sticks,
                        case.expected_slabs,
                    );
                    let tol = if dtype == "c64" { 1.0e-9 } else { 1.0e-3 };
                    if side == "selected" && diff > tol {
                        panic!(
                            "{} {} {} bands {} {} max_abs_diff={:.3e} > {:.1e}",
                            case.name, dtype, bands, dir, side, diff, tol
                        );
                    }
                    let _ = (base_addr, offset_bytes, shape, strides);
                }
            }
        }
    }
}
