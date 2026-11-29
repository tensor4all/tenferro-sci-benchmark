"""Timing regimes and timed arrays (docs/protocol.md §6 "Regimes" and "Checked cells").

A *regime* of a (function, order, type) is a magnitude band of its R inputs in which the measured
library (`specials` at the pin) takes one algorithm branch, plus one `mixed` regime over the
whole domain. The bands are derived from `data/instances/switch_points.yaml` by one rule:

* **Cuts.** Every switch-point entry of the function whose `type` is the code path of the type
  (f64: the xsf kernels; df64: the generic code) and whose `orders` (when present) contain the
  order gives one cut at its `value`, and a second one at `-value` when it is `mirror`ed.
  `special-return` entries count: returning a special value is a branch too (§4 lists them as
  switch points as well). Duplicate values give one cut.
* **Key.** The band of a point is decided on its high word (`x` for f64, `hi` for Df64). When
  the function's R inputs are signed (`Func.signed_r`) and every cut is mirrored, the code
  works on `|x|` (`x = |x|` in every kernel) and the key is `|hi|`: one band holds both signs.
  Otherwise the key is the signed `hi`.
* **Sign cut.** Comparisons with 0 are not switch points (the YAML header), but in `expi` the
  sign itself selects the formula (`x < 0` evaluates `-E1(-x)`: xsf/expint.rs:52 and
  generic/expint.rs:122 at b26ba74), so `expi` gets a cut at 0 (`SIGN_SPLIT`). No other function
  in scope branches on the sign without a listed switch point (the others work on `|x|`, have
  only one sign in R, or treat both signs with one formula: exprel, Lambert W's series).
* **Bands.** The sorted cuts `c_1 < ... < c_k` give the half-open bands `(-inf, c_1)`,
  `[c_1, c_2)`, ..., `[c_k, +inf)` on the key; bands holding no R point are dropped. The side a
  switch value itself falls on (`<` against `<=` in the code) is not modelled: an R point equal to
  a cut is counted (`on_cut`, 0 in every file at the pin) and goes to the upper band.

The array of a band holds `ARRAY_POINTS` (4096) inputs, all from R, with their indices into the R
file, so the outputs of a timed pass can be compared bit for bit with `eval`'s outputs on R:

* a band with at least 4096 R points: 4096 of them drawn without replacement;
* a band with `m < 4096` R points: every point `4096 // m` times, plus `4096 % m` of them drawn
  without replacement, the whole shuffled. So the array keeps 4096 inputs (the size §6 fixes,
  inside L1d) and uses each of the band's points equally often (at most once more); its
  `distinct` count is recorded and shown next to every timing of the band;
* `mixed`: 4096 points of the whole R file drawn without replacement (in random order, so the
  branches of all regimes are interleaved).

Every draw is a PCG64 stream seeded from the campaign seed and the array's name
(`rng_for("T/<stem>/<regime>")`), so the arrays are a function of R and the switch points only.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import numpy as np

from benchlib.functions import FUNCS

SEED = 20261128
ARRAY_POINTS = 4096
SIGN_SPLIT = frozenset({"expi"})
MIXED = "mixed"


def rng_for(key: str) -> np.random.Generator:
    """The same construction as scripts/gen_inputs.py, on a timing-specific key."""
    words = hashlib.sha256(key.encode()).digest()
    ints = [int.from_bytes(words[i : i + 4], "little") for i in range(0, 16, 4)]
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([SEED, *ints])))


@dataclass
class Bands:
    function: str
    order: int | None
    type: str
    key: str  # "abs" or "signed"
    cuts: list[float]
    entries: list[str] = field(default_factory=list)  # "file:line expr" of each contributing entry

    def edges(self) -> list[tuple[float, float]]:
        lo = [-np.inf, *self.cuts]
        hi = [*self.cuts, np.inf]
        return list(zip(lo, hi))

    def keys_of(self, hi_words: np.ndarray) -> np.ndarray:
        return np.abs(hi_words) if self.key == "abs" else hi_words

    def assign(self, hi_words: np.ndarray) -> np.ndarray:
        """Band number (0 .. len(cuts)) of every point; NaN keys go to -1."""
        k = self.keys_of(hi_words)
        b = np.searchsorted(np.asarray(self.cuts, dtype=np.float64), k, side="right")
        return np.where(np.isnan(k), -1, b)

    def on_cut(self, hi_words: np.ndarray) -> int:
        return int(np.isin(self.keys_of(hi_words), np.asarray(self.cuts, dtype=np.float64)).sum())


def applicable(entry: dict, function: str, order: int | None, typ: str) -> bool:
    if entry["function"] != function or entry["type"] != typ:
        return False
    orders = entry.get("orders")
    return not orders or order in orders


def bands_for(entries: list[dict], function: str, order: int | None, typ: str) -> Bands:
    used = [e for e in entries if applicable(e, function, order, typ)]
    f = FUNCS[function]
    all_mirror = bool(used) and all(e.get("mirror") for e in used)
    key = "abs" if f.signed_r and all_mirror and function not in SIGN_SPLIT else "signed"
    cuts: set[float] = set()
    for e in used:
        v = float.fromhex(e["value"])
        if key == "abs":
            cuts.add(abs(v))
        else:
            cuts.add(v)
            if e.get("mirror"):
                cuts.add(-v)
    if function in SIGN_SPLIT:
        cuts.add(0.0)
    # -0.0 and 0.0 are one cut.
    cuts = {0.0 if c == 0 else c for c in cuts}
    return Bands(function, order, typ, key, sorted(cuts), [f"{e['file']}:{e['line']} {e['expr']}" for e in used])


def hi_words(raw: np.ndarray, typ: str) -> np.ndarray:
    return raw if typ == "f64" else raw[0::2]


def sample_indices(population: np.ndarray, rng: np.random.Generator, n: int = ARRAY_POINTS) -> np.ndarray:
    """`n` indices from `population` (sorted R indices): without replacement when it has at
    least `n`, else every index `n // m` times plus `n % m` drawn without replacement, shuffled."""
    m = len(population)
    if m == 0:
        raise ValueError("empty band")
    if m >= n:
        return population[rng.choice(m, size=n, replace=False)]
    reps, rest = divmod(n, m)
    extra = population[rng.choice(m, size=rest, replace=False)] if rest else population[:0]
    out = np.concatenate([np.repeat(population, reps), extra])
    return out[rng.permutation(n)]


@dataclass
class Array:
    regime: str
    lo: float | None
    hi: float | None
    r_points: int
    indices: np.ndarray

    @property
    def distinct(self) -> int:
        return int(len(np.unique(self.indices)))


def arrays_for(bands: Bands, raw: np.ndarray, stem: str) -> list[Array]:
    """The band arrays (only bands with R points) and the mixed array of one R file."""
    h = hi_words(raw, bands.type)
    which = bands.assign(h)
    out: list[Array] = []
    for b, (lo, hi) in enumerate(bands.edges()):
        pop = np.flatnonzero(which == b)
        if len(pop) == 0:
            continue
        name = f"b{b}"
        idx = sample_indices(pop, rng_for(f"T/{stem}/{name}"))
        out.append(Array(name, None if np.isinf(lo) else float(lo), None if np.isinf(hi) else float(hi), len(pop), idx))
    allpts = np.arange(len(h))
    out.append(Array(MIXED, None, None, len(h), sample_indices(allpts, rng_for(f"T/{stem}/{MIXED}"))))
    return out


def gather(raw: np.ndarray, typ: str, idx: np.ndarray) -> np.ndarray:
    """The input (or output) words at R indices `idx`, in the eval layout."""
    if typ == "f64":
        return raw[idx]
    return raw.reshape(-1, 2)[idx].reshape(-1)


def expected_sha256(eval_out: np.ndarray, typ: str, idx: np.ndarray) -> str:
    """SHA-256 of `eval`'s outputs at `idx`, in the eval layout: what `time` must report."""
    return hashlib.sha256(np.ascontiguousarray(gather(eval_out, typ, idx)).astype("<f8").tobytes()).hexdigest()


def band_label(bands: Bands, lo: float | None, hi: float | None) -> str:
    v = "|x|" if bands.key == "abs" else "x"
    a = ("0" if bands.key == "abs" else "-inf") if lo is None else repr(lo)
    b = "inf" if hi is None else repr(hi)
    return f"{v} in [{a}, {b})"
