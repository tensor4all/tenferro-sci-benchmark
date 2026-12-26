//! `solvers <minimize|interpolate> <input.json>`: runs every item of the input (written by
//! scripts/solver_suite.py) with tsci-optimize and argmin, or tsci-interpolate, and prints one JSON
//! row per line. The objectives are those of tsci-optimize's reference tests at the pin.

use std::cell::Cell;
use std::hint::black_box;
use std::time::Instant;

use argmin::core::{CostFunction, Error, Executor, Gradient, State};
use argmin::solver::linesearch::MoreThuenteLineSearch;
use argmin::solver::quasinewton::{BFGS, LBFGS};
use serde_json::{json, Value};
use tsci_interpolate::{c64, Aaa, AaaConfig, Scalar};
use tsci_optimize::{bfgs, lbfgs, lbfgsb};

/// Protocol §6: time-based priming, then `reps` repetitions of at least `min_rep_s`.
struct Timing {
    prime_s: f64,
    reps: usize,
    min_rep_s: f64,
}

impl Timing {
    /// ns per call of `f`, one sample per repetition.
    fn sample(&self, mut f: impl FnMut()) -> Vec<f64> {
        let t = Instant::now();
        while t.elapsed().as_secs_f64() < self.prime_s {
            f();
        }
        (0..self.reps)
            .map(|_| {
                let t = Instant::now();
                let mut calls = 0u64;
                while calls == 0 || t.elapsed().as_secs_f64() < self.min_rep_s {
                    f();
                    calls += 1;
                }
                t.elapsed().as_secs_f64() * 1e9 / calls as f64
            })
            .collect()
    }
}

fn floats(v: &Value) -> Vec<f64> {
    v.as_array()
        .map(|a| {
            a.iter()
                .map(|x| match x.as_str() {
                    Some(s) => s.parse().expect("float"),
                    None => x.as_f64().expect("float"),
                })
                .collect()
        })
        .unwrap_or_default()
}

struct Problem {
    name: String,
    a: Vec<f64>,
    b: Vec<f64>,
}

impl Problem {
    /// The value; the gradient into `g`.
    fn eval(&self, x: &[f64], g: &mut [f64]) -> f64 {
        match self.name.as_str() {
            "rosen2" | "rosen5" => {
                g.fill(0.0);
                let mut f = 0.0;
                for i in 0..x.len() - 1 {
                    let (t, u) = (x[i + 1] - x[i] * x[i], 1.0 - x[i]);
                    f += 100.0 * t * t + u * u;
                    g[i] += -400.0 * x[i] * t - 2.0 * u;
                    g[i + 1] += 200.0 * t;
                }
                f
            }
            "himmelblau" => {
                let a = x[0] * x[0] + x[1] - 11.0;
                let b = x[0] + x[1] * x[1] - 7.0;
                g[0] = 4.0 * a * x[0] + 2.0 * b;
                g[1] = 2.0 * a + 4.0 * b * x[1];
                a * a + b * b
            }
            "beale" => {
                let (mut f, mut g0, mut g1) = (0.0, 0.0, 0.0);
                for (i, c) in [1.5, 2.25, 2.625].iter().enumerate() {
                    let k = (i + 1) as i32;
                    let r = c - x[0] * (1.0 - x[1].powi(k));
                    f += r * r;
                    g0 += 2.0 * r * -(1.0 - x[1].powi(k));
                    g1 += 2.0 * r * (x[0] * k as f64 * x[1].powi(k - 1));
                }
                g[0] = g0;
                g[1] = g1;
                f
            }
            "powell" => {
                g[0] = 2.0 * (x[0] + 10.0 * x[1]) + 40.0 * (x[0] - x[3]).powi(3);
                g[1] = 20.0 * (x[0] + 10.0 * x[1]) + 4.0 * (x[1] - 2.0 * x[2]).powi(3);
                g[2] = 10.0 * (x[2] - x[3]) - 8.0 * (x[1] - 2.0 * x[2]).powi(3);
                g[3] = -10.0 * (x[2] - x[3]) - 40.0 * (x[0] - x[3]).powi(3);
                (x[0] + 10.0 * x[1]).powi(2)
                    + 5.0 * (x[2] - x[3]).powi(2)
                    + (x[1] - 2.0 * x[2]).powi(4)
                    + 10.0 * (x[0] - x[3]).powi(4)
            }
            // ½|x − c|², the bounded problems of the L-BFGS-B data (`b` = c).
            "shifted_square" => {
                let mut f = 0.0;
                for i in 0..x.len() {
                    g[i] = x[i] - self.b[i];
                    f += g[i] * g[i];
                }
                0.5 * f
            }
            // ½xᵀAx − bᵀx, A row-major.
            _ => {
                let n = self.b.len();
                let mut f = 0.0;
                for i in 0..n {
                    let ax: f64 = (0..n).map(|j| self.a[i * n + j] * x[j]).sum();
                    g[i] = ax - self.b[i];
                    f += 0.5 * x[i] * ax - self.b[i] * x[i];
                }
                f
            }
        }
    }
}

struct Counted<'a> {
    p: &'a Problem,
    cost: &'a Cell<usize>,
    grad: &'a Cell<usize>,
}

impl CostFunction for Counted<'_> {
    type Param = Vec<f64>;
    type Output = f64;
    fn cost(&self, x: &Vec<f64>) -> Result<f64, Error> {
        self.cost.set(self.cost.get() + 1);
        let mut g = vec![0.0; x.len()];
        Ok(self.p.eval(x, &mut g))
    }
}

impl Gradient for Counted<'_> {
    type Param = Vec<f64>;
    type Gradient = Vec<f64>;
    fn gradient(&self, x: &Vec<f64>) -> Result<Vec<f64>, Error> {
        self.grad.set(self.grad.get() + 1);
        let mut g = vec![0.0; x.len()];
        self.p.eval(x, &mut g);
        Ok(g)
    }
}

struct Solve {
    x: Vec<f64>,
    nit: usize,
    nfev: usize,
    njev: usize,
    termination: String,
}

struct Options {
    x0: Vec<f64>,
    gtol: f64,
    maxiter: usize,
    maxfun: usize,
    bounds: Option<Vec<lbfgsb::Bound>>,
}

fn tsci(p: &Problem, method: &str, o: &Options) -> Solve {
    let f = |_: &mut (), x: &Vec<f64>, g: &mut Vec<f64>| p.eval(x, g);
    if method == "BFGS" {
        let cfg = bfgs::BfgsConfig::new(o.gtol, 0.0, 1e-4, 0.9, o.maxiter).expect("config");
        let r = bfgs::minimize(f, o.x0.clone(), &cfg, &mut ());
        return Solve {
            x: r.x,
            nit: r.iterations,
            nfev: r.evaluations,
            njev: r.evaluations,
            termination: format!("{:?}", r.termination),
        };
    }
    let opt = lbfgs::LbfgsConfig::new(10, o.gtol, 0.0, o.maxiter, o.maxfun, 20, lbfgs::H0::ScaledGamma)
        .expect("config");
    let bounds = o.bounds.clone().unwrap_or_else(|| vec![(None, None); o.x0.len()]);
    let cfg = lbfgsb::LbfgsbConfig::new(lbfgsb::Bounds::new(bounds).expect("bounds"), opt);
    let r = lbfgsb::minimize(f, o.x0.clone(), &cfg, &mut ()).expect("minimize");
    Solve {
        x: r.x,
        nit: r.iterations,
        nfev: r.evaluations,
        njev: r.evaluations,
        termination: format!("{:?}", r.termination),
    }
}

/// argmin's BFGS and L-BFGS (no bounds) with the same gtol; argmin tests the L2 norm of the
/// gradient (the others the infinity norm), and its cost-change test is switched off.
fn argmin_solve(p: &Problem, method: &str, o: &Options) -> Result<Solve, Error> {
    let (cost, grad) = (Cell::new(0), Cell::new(0));
    let problem = Counted { p, cost: &cost, grad: &grad };
    let ls = MoreThuenteLineSearch::new().with_c(1e-4, 0.9)?;
    let n = o.x0.len();
    macro_rules! run {
        ($solver:expr, $conf:expr) => {{
            let res = Executor::new(problem, $solver).configure($conf).run()?;
            let s = res.state();
            Ok(Solve {
                x: s.get_param().or(s.get_best_param()).cloned().unwrap_or_default(),
                nit: s.get_iter() as usize,
                nfev: cost.get(),
                njev: grad.get(),
                termination: format!("{:?}", s.get_termination_status()),
            })
        }};
    }
    if method == "BFGS" {
        let id: Vec<Vec<f64>> = (0..n)
            .map(|i| (0..n).map(|j| f64::from(u8::from(i == j))).collect())
            .collect();
        let solver = BFGS::new(ls).with_tolerance_grad(o.gtol)?.with_tolerance_cost(0.0)?;
        run!(solver, |s| s.param(o.x0.clone()).inv_hessian(id).max_iters(o.maxiter as u64))
    } else {
        let solver = LBFGS::new(ls, 10).with_tolerance_grad(o.gtol)?.with_tolerance_cost(0.0)?;
        run!(solver, |s| s.param(o.x0.clone()).max_iters(o.maxiter as u64))
    }
}

fn projected_gnorm_inf(x: &[f64], g: &[f64], bounds: Option<&[(Option<f64>, Option<f64>)]>) -> f64 {
    let Some(bounds) = bounds else {
        return g.iter().fold(0.0f64, |m, v| m.max(v.abs()));
    };
    x.iter().zip(g).zip(bounds).fold(0.0f64, |m, ((&xi, &gi), &(lo, hi))| {
        let projected = if lo.is_some() && hi.is_some() && lo == hi {
            0.0
        } else if gi > 0.0 {
            match lo {
                Some(l) => gi.min(xi - l),
                None => gi,
            }
        } else if gi < 0.0 {
            match hi {
                Some(u) => gi.max(xi - u),
                None => gi,
            }
        } else {
            0.0
        };
        m.max(projected.abs())
    })
}

fn row(p: &Problem, id: &str, arm: &str, method: &str, s: &Solve, samples: Vec<f64>,
       bounds: Option<&[(Option<f64>, Option<f64>)]>) -> Value {
    let mut g = vec![0.0; s.x.len()];
    let f = if s.x.is_empty() { f64::NAN } else { p.eval(&s.x, &mut g) };
    let mut doc = json!({"arm": arm, "id": id, "method": method, "nit": s.nit, "nfev": s.nfev, "njev": s.njev,
           "f": f, "gnorm_inf": g.iter().fold(0.0f64, |m, v| m.max(v.abs())),
           "termination": s.termination, "solve_ns": samples});
    if bounds.is_some() {
        doc["gnorm_projected_inf"] = json!(projected_gnorm_inf(&s.x, &g, bounds));
    }
    doc
}

fn minimize(input: &Value, t: &Timing) {
    for item in input["items"].as_array().expect("items") {
        let id = item["id"].as_str().expect("id");
        let p = Problem {
            name: item["objective"].as_str().expect("objective").to_string(),
            a: floats(&item["A"]),
            b: floats(&item["b"]),
        };
        let method = item["method"].as_str().expect("method");
        let bounds = item["bounds"].as_array().map(|b| {
            b.iter()
                .map(|c| (c[0].as_f64(), c[1].as_f64()))
                .collect::<Vec<_>>()
        });
        let o = Options {
            x0: floats(&item["x0"]),
            gtol: item["gtol"].as_f64().expect("gtol"),
            maxiter: item["maxiter"].as_u64().expect("maxiter") as usize,
            maxfun: item["maxfun"].as_u64().expect("maxfun") as usize,
            bounds,
        };
        let s = tsci(&p, method, &o);
        let samples = t.sample(|| {
            black_box(tsci(&p, method, black_box(&o)).nit);
        });
        println!("{}", row(&p, id, "tsci-optimize", method, &s, samples, o.bounds.as_deref()));
        if o.bounds.is_some() {
            continue; // argmin has no bound-constrained quasi-Newton solver
        }
        match argmin_solve(&p, method, &o) {
            Ok(s) => {
                let samples = t.sample(|| {
                    black_box(argmin_solve(&p, method, black_box(&o)).map(|s| s.nit).ok());
                });
                println!("{}", row(&p, id, "argmin", method, &s, samples, None));
            }
            Err(e) => println!(
                "{}",
                json!({"arm": "argmin", "id": id, "method": method, "error": e.to_string()})
            ),
        }
    }
}

fn aaa<T: Scalar>(id: &str, x: Vec<T>, y: Vec<T>, z: Vec<T>, cfg: &AaaConfig, t: &Timing) {
    let fit = match Aaa::fit_best_effort(&x, &y, cfg) {
        Ok(f) => f,
        Err(e) => {
            println!("{}", json!({"arm": "tsci-interpolate", "id": id, "error": e.to_string()}));
            return;
        }
    };
    let fit_ns = t.sample(|| {
        black_box(Aaa::fit_best_effort(black_box(&x), black_box(&y), cfg).ok());
    });
    let points = z.len() as f64;
    let eval_ns: Vec<f64> = t
        .sample(|| {
            black_box(fit.eval(black_box(&z)));
        })
        .iter()
        .map(|ns| ns / points)
        .collect();
    println!(
        "{}",
        json!({"arm": "tsci-interpolate", "id": id, "samples": x.len(), "eval_points": z.len(),
               "terms": fit.support_points().len(), "max_error": fit.report().max_error,
               "fit_ns": fit_ns, "eval_ns_per_point": eval_ns})
    );
}

fn interpolate(input: &Value, t: &Timing) {
    for item in input["items"].as_array().expect("items") {
        let id = item["id"].as_str().expect("id");
        let cfg = AaaConfig {
            rtol: item["rtol"].as_f64(),
            max_terms: item["max_terms"].as_u64().expect("max_terms") as usize,
            clean_up: item["clean_up"].as_bool().expect("clean_up"),
            clean_up_tol: item["clean_up_tol"].as_f64().expect("clean_up_tol"),
        };
        let re = |k: &str| floats(&item[k]);
        if item["dtype"] == "complex" {
            let c = |a: &str, b: &str| -> Vec<c64> {
                re(a).into_iter().zip(re(b)).map(|(r, i)| c64::new(r, i)).collect()
            };
            aaa(id, c("x_re", "x_im"), c("y_re", "y_im"), c("z_re", "z_im"), &cfg, t);
        } else {
            aaa(id, re("x_re"), re("y_re"), re("z_re"), &cfg, t);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::projected_gnorm_inf;

    #[test]
    fn projected_norm_clips_by_bound_distance_like_lbfgsb() {
        let x = [0.5, -1.0];
        let g = [-1.5, 0.0];
        assert_eq!(projected_gnorm_inf(&x, &g, Some(&[(None, Some(0.5)), (None, None)])), 0.0);
        let x = [0.0, 0.0];
        let g = [2.0, -3.0];
        assert_eq!(projected_gnorm_inf(&x, &g, Some(&[(Some(0.0), None), (None, None)])), 3.0);
        let x = [0.5, 0.0];
        let g = [1.5, -0.2];
        assert_eq!(projected_gnorm_inf(&x, &g, Some(&[(None, Some(0.5)), (None, None)])), 1.5);
        let x = [0.1];
        let g = [2.0];
        assert_eq!(projected_gnorm_inf(&x, &g, Some(&[(Some(0.0), Some(1.0))])), 0.1);
        let x = [0.3, -0.4];
        let g = [0.1, -0.9];
        assert_eq!(projected_gnorm_inf(&x, &g, Some(&[(Some(-2.0), Some(2.0)), (Some(-2.0), Some(2.0))])), 0.9);
        let x = [1.0, 1.0];
        let g = [-4.0, 0.5];
        assert_eq!(projected_gnorm_inf(&x, &g, Some(&[(Some(0.0), Some(2.0)), (Some(0.0), Some(3.0))])), 1.0);
        let x = [1.0, 1.0];
        let g = [-4.0, 0.5];
        assert_eq!(projected_gnorm_inf(&x, &g, None), 4.0);
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    assert!(args.len() == 3, "usage: solvers <minimize|interpolate> <input.json>");
    let input: Value = serde_json::from_str(&std::fs::read_to_string(&args[2]).expect("input"))
        .expect("json");
    let t = Timing {
        prime_s: input["timing"]["prime_ms"].as_f64().expect("prime_ms") / 1e3,
        reps: input["timing"]["reps"].as_u64().expect("reps") as usize,
        min_rep_s: input["timing"]["min_rep_ms"].as_f64().expect("min_rep_ms") / 1e3,
    };
    match args[1].as_str() {
        "minimize" => minimize(&input, &t),
        "interpolate" => interpolate(&input, &t),
        other => panic!("unknown suite {other}"),
    }
}
