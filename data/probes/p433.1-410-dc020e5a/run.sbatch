#!/usr/bin/env bash
# One evo2 Slurm job for the p433.1 tenferro-sci-rs#410/#411 probe (head dc020e5a).
#
#   run.sbatch build
#   run.sbatch cell <1|4>
#
# P433_REHEARSAL=1 runs the same steps on the worker host; the cell writes
# rehearsal record files under the work directory.
#SBATCH --partition=perf
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=29000M
#SBATCH --exclusive
#SBATCH --time=00:30:00

set -euo pipefail
cd "$SLURM_SUBMIT_DIR"

SCRIPT_DIR="$SLURM_SUBMIT_DIR"
WORK=${P433_WORK_DIR:-$SLURM_SUBMIT_DIR}
SLOT=${P433_SLOT_ROOT:-$WORK/slot}
CHECKOUTS=${P433_CHECKOUTS_DIR:-$SLOT/checkouts}
TARGET_ROOT=${P433_TARGET_ROOT:-$SLOT/targets}
BUILD_DIR=${P433_BUILD_DIR:-$WORK/build}
RESULTS=${P433_RESULTS_DIR:-$WORK/results}
LOGS=${P433_LOGS_DIR:-$WORK/logs}
REHEARSAL=${P433_REHEARSAL:-0}
export PATH="$HOME/.cargo/bin:$PATH"
mkdir -p "$WORK" "$BUILD_DIR" "$RESULTS" "$LOGS"

mode=${1:-}
case "$mode" in
    build)
        export P433_CHECKOUTS_DIR="$CHECKOUTS"
        export P433_TARGET_ROOT="$TARGET_ROOT"
        export P433_BUILD_DIR="$BUILD_DIR"
        export P433_SCRIPT_DIR="$SCRIPT_DIR"
        export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-8}"
        bash "$SCRIPT_DIR/build_paired.sh" > "$LOGS/build-${SLURM_JOB_ID:-rehearsal}.log" 2>&1
        sync
        echo "build done: $(date -u -Is) job=${SLURM_JOB_ID:-rehearsal}"
        ;;
    cell)
        THREADS=${2:?cell needs a thread count}
        [[ "$THREADS" == "1" || "$THREADS" == "4" ]] || {
            echo "bad thread count $THREADS (want 1 or 4)" >&2
            exit 2
        }
        [[ -f "$BUILD_DIR/binaries.json" ]] || {
            echo "missing $BUILD_DIR/binaries.json" >&2
            exit 2
        }
        if [[ "$THREADS" == "1" ]]; then
            CPU_SET=${P433_CPU_SET:-0}
        else
            CPU_SET=${P433_CPU_SET:-0-3}
        fi
        OBSERVER_CPUS=${P433_OBSERVER_CPUS:-8-15}

        OUTER_ROUNDS=${P433_OUTER_ROUNDS:-4}
        ITERS_SMALL=${P433_ITERS_SMALL:-2000}
        ITERS_WIDE=${P433_ITERS_WIDE:-500}
        WARMUP=${P433_WARMUP:-100}
        PRODUCTS=${P433_PRODUCTS:-400x12x4,400x60x60}
        COMMON=(--rehearsal)
        if [[ "$REHEARSAL" != "1" ]]; then
            COMMON=()
        else
            OUTER_ROUNDS=${P433_REHEARSAL_OUTER_ROUNDS:-1}
            ITERS_SMALL=${P433_REHEARSAL_ITERS_SMALL:-100}
            ITERS_WIDE=${P433_REHEARSAL_ITERS_WIDE:-20}
            WARMUP=${P433_REHEARSAL_WARMUP:-10}
        fi

        read -r BASE_PROBE BASE_PROBE_SHA HEAD_PROBE HEAD_PROBE_SHA < <(
            python3 - "$BUILD_DIR/binaries.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
b, h = d["binaries"]["base"]["bins"], d["binaries"]["head"]["bins"]
print(b["einsum_conj_probe"]["path"], b["einsum_conj_probe"]["sha256"],
      h["einsum_conj_probe"]["path"], h["einsum_conj_probe"]["sha256"])
PY
        )
        echo "cell start threads=$THREADS job=${SLURM_JOB_ID:-rehearsal} host=$(hostname) cpu_set=$CPU_SET observer=$OBSERVER_CPUS rehearsal=$REHEARSAL products=$PRODUCTS rounds=$OUTER_ROUNDS iters_small=$ITERS_SMALL iters_wide=$ITERS_WIDE"

        python3 "$SCRIPT_DIR/einsum_paired.py" "${COMMON[@]}" \
            --threads "$THREADS" --cpu-set "$CPU_SET" --observer-cpus "$OBSERVER_CPUS" \
            --before-bin "$BASE_PROBE" --after-bin "$HEAD_PROBE" \
            --before-sha "$BASE_PROBE_SHA" --after-sha "$HEAD_PROBE_SHA" \
            --out-dir "$WORK" --label "dc020e5a" \
            --products "$PRODUCTS" --outer-rounds "$OUTER_ROUNDS" \
            --iters-small "$ITERS_SMALL" --iters-wide "$ITERS_WIDE" \
            --warmup "$WARMUP"

        if [[ "$REHEARSAL" == "1" ]]; then
            python3 - "$WORK" "$THREADS" "$CPU_SET" "$OBSERVER_CPUS" <<'PY'
import json, pathlib, sys, socket
from datetime import datetime, timezone
work, threads, cpu_set, observer = sys.argv[1:]
work = pathlib.Path(work)
files = sorted(work.glob(f"results/{threads}T/**/rehearsal.json"))
if not files:
    raise SystemExit("rehearsal: no rehearsal.json outputs found")
record = {
    "kind": "rehearsal",
    "threads": int(threads),
    "cpu_set": cpu_set,
    "observer_cpus": observer,
    "host": socket.gethostname(),
    "finished_utc": datetime.now(timezone.utc).isoformat(),
    "outputs": [str(p.relative_to(work)) for p in files],
}
path = work / f"rehearsal-cell-{threads}T.json"
path.write_text(json.dumps(record, indent=2) + "\n")
print(f"rehearsal record: {path} ({len(files)} outputs)")
PY
        fi
        sync
        echo "cell done threads=$THREADS job=${SLURM_JOB_ID:-rehearsal}"
        ;;
    *)
        echo "usage: $0 build | cell <1|4>" >&2
        exit 2
        ;;
esac
