#!/usr/bin/env bash
# One evo2 Slurm job for the p414.1 tenferro-sci-rs#403 probe.
#
#   run.sbatch build
#   run.sbatch cell <1|8>
#
# P414_REHEARSAL=1 runs the same steps on the worker host; the cell writes
# rehearsal record files under the work directory.
#SBATCH --partition=perf
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=29000M
#SBATCH --exclusive
#SBATCH --time=00:45:00

set -euo pipefail
cd "$SLURM_SUBMIT_DIR"

SCRIPT_DIR="$SLURM_SUBMIT_DIR"
WORK=${P414_WORK_DIR:-$SLURM_SUBMIT_DIR}
SLOT=${P414_SLOT_ROOT:-$WORK/slot}
CHECKOUTS=${P414_CHECKOUTS_DIR:-$SLOT/checkouts}
TARGET_ROOT=${P414_TARGET_ROOT:-$SLOT/targets}
BUILD_DIR=${P414_BUILD_DIR:-$WORK/build}
RESULTS=${P414_RESULTS_DIR:-$WORK/results}
LOGS=${P414_LOGS_DIR:-$WORK/logs}
REHEARSAL=${P414_REHEARSAL:-0}
export PATH="$HOME/.cargo/bin:$PATH"
mkdir -p "$WORK" "$BUILD_DIR" "$RESULTS" "$LOGS"

mode=${1:-}
case "$mode" in
    build)
        export P414_CHECKOUTS_DIR="$CHECKOUTS"
        export P414_TARGET_ROOT="$TARGET_ROOT"
        export P414_BUILD_DIR="$BUILD_DIR"
        export P414_SCRIPT_DIR="$SCRIPT_DIR"
        export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-8}"
        bash "$SCRIPT_DIR/build_paired.sh" > "$LOGS/build-${SLURM_JOB_ID:-rehearsal}.log" 2>&1
        echo "build done: $(date -u -Is) job=${SLURM_JOB_ID:-rehearsal}"
        ;;
    cell)
        THREADS=${2:?cell needs a thread count}
        [[ "$THREADS" == "1" || "$THREADS" == "8" ]] || {
            echo "bad thread count $THREADS (want 1 or 8)" >&2
            exit 2
        }
        [[ -f "$BUILD_DIR/binaries.json" ]] || {
            echo "missing $BUILD_DIR/binaries.json" >&2
            exit 2
        }
        if [[ "$THREADS" == "1" ]]; then
            CPU_SET=${P414_CPU_SET:-0}
        else
            CPU_SET=${P414_CPU_SET:-0-7}
        fi
        OBSERVER_CPUS=${P414_OBSERVER_CPUS:-8-15}

        LINE_BOXES=${P414_LINE_BOXES:-27,132}
        LINE_DTYPES=${P414_LINE_DTYPES:-c64,c32}
        LINE_BANDS=${P414_LINE_BANDS:-1,4,16}
        LINE_WARMUP=${P414_LINE_WARMUP:-1}
        LINE_ITERS27=${P414_LINE_ITERS27:-50}
        LINE_ITERS132=${P414_LINE_ITERS132:-5}
        LINE_OUTER=${P414_LINE_OUTER_ROUNDS:-4}
        LINE_PLACEMENTS=${P414_LINE_PLACEMENTS:-0,1,8,4096}

        FFT_PAGES=${P414_FFT_PAGES:-"4k 2m"}
        FFT_SIZES=${P414_FFT_SIZES:-24,128,192,200,256}
        FFT_DTYPES=${P414_FFT_DTYPES:-c64,c32}
        FFT_ROUNDS=${P414_FFT_ROUNDS:-5}
        FFT_OUTER=${P414_FFT_OUTER_ROUNDS:-4}
        FFT_PADS=${P414_FFT_PADS:-0,4096,65536,262144}

        read -r BASE_PROBE BASE_PROBE_SHA HEAD_PROBE HEAD_PROBE_SHA \
                BASE_CUBES BASE_CUBES_SHA HEAD_CUBES HEAD_CUBES_SHA < <(
            python3 - "$BUILD_DIR/binaries.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
b, h = d["binaries"]["base"]["bins"], d["binaries"]["head"]["bins"]
print(b["fft_probe"]["path"], b["fft_probe"]["sha256"],
      h["fft_probe"]["path"], h["fft_probe"]["sha256"],
      b["fft_cubes"]["path"], b["fft_cubes"]["sha256"],
      h["fft_cubes"]["path"], h["fft_cubes"]["sha256"])
PY
        )

        COMMON=(--rehearsal)
        if [[ "$REHEARSAL" != "1" ]]; then
            COMMON=()
        fi
        echo "cell start threads=$THREADS job=${SLURM_JOB_ID:-rehearsal} host=$(hostname) cpu_set=$CPU_SET observer=$OBSERVER_CPUS rehearsal=$REHEARSAL"

        python3 "$SCRIPT_DIR/fft_paired.py" "${COMMON[@]}" \
            --suite lines --label head-full-vs-selected \
            --threads "$THREADS" --cpu-set "$CPU_SET" --observer-cpus "$OBSERVER_CPUS" \
            --before-bin "$HEAD_PROBE" --after-bin "$HEAD_PROBE" \
            --before-sha "$HEAD_PROBE_SHA" --after-sha "$HEAD_PROBE_SHA" \
            --before-side full --after-side selected \
            --out-dir "$WORK" --page-mode 4k \
            --placement-list "$LINE_PLACEMENTS" --outer-rounds "$LINE_OUTER" \
            --boxes "$LINE_BOXES" --dtypes "$LINE_DTYPES" --bands "$LINE_BANDS" \
            --warmup "$LINE_WARMUP" --iters27 "$LINE_ITERS27" --iters132 "$LINE_ITERS132"

        python3 "$SCRIPT_DIR/fft_paired.py" "${COMMON[@]}" \
            --suite lines --label base-vs-head-full \
            --threads "$THREADS" --cpu-set "$CPU_SET" --observer-cpus "$OBSERVER_CPUS" \
            --before-bin "$BASE_PROBE" --after-bin "$HEAD_PROBE" \
            --before-sha "$BASE_PROBE_SHA" --after-sha "$HEAD_PROBE_SHA" \
            --before-side full --after-side full \
            --out-dir "$WORK" --page-mode 4k \
            --placement-list "$LINE_PLACEMENTS" --outer-rounds "$LINE_OUTER" \
            --boxes "$LINE_BOXES" --dtypes "$LINE_DTYPES" --bands "$LINE_BANDS" \
            --warmup "$LINE_WARMUP" --iters27 "$LINE_ITERS27" --iters132 "$LINE_ITERS132"

        for PAGE in $FFT_PAGES; do
            python3 "$SCRIPT_DIR/fft_paired.py" "${COMMON[@]}" \
                --suite fft_cubes --label base-vs-head --page-mode "$PAGE" \
                --threads "$THREADS" --cpu-set "$CPU_SET" --observer-cpus "$OBSERVER_CPUS" \
                --before-bin "$BASE_CUBES" --after-bin "$HEAD_CUBES" \
                --before-sha "$BASE_CUBES_SHA" --after-sha "$HEAD_CUBES_SHA" \
                --before-side full --after-side full \
                --out-dir "$WORK" --placement-list "$FFT_PADS" --outer-rounds "$FFT_OUTER" \
                --sizes "$FFT_SIZES" --dtypes "$FFT_DTYPES" --rounds "$FFT_ROUNDS"
        done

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
        echo "cell done threads=$THREADS job=${SLURM_JOB_ID:-rehearsal}"
        ;;
    *)
        echo "usage: $0 build | cell <1|8>" >&2
        exit 2
        ;;
esac
