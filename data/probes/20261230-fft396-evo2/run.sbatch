#!/usr/bin/env bash
# One evo2 Slurm job for the tenferro-sci-rs#396 FFT before/after run.
#
#   run.sbatch build
#   run.sbatch cell <1|8|16>
#
# P389_REHEARSAL=1 runs the same steps on the worker host with small sizes.
#SBATCH --partition=perf
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=29000M
#SBATCH --exclusive
#SBATCH --time=00:50:00

set -euo pipefail

SCRIPT_DIR=${P389_SCRIPT_DIR:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}}
SLOT=${P389_SLOT_ROOT:-$HOME/projects/workers/evo-w11/p389.2}
WORK=${P389_WORK_DIR:-$HOME/work/p389.2-tenferro-sci396}
CHECKOUTS=${P389_CHECKOUTS_DIR:-$SLOT/checkouts}
TARGET_ROOT=${P389_TARGET_ROOT:-$SLOT/targets}
BUILD_DIR="$WORK/build"
RESULTS="$WORK/results"
LOGS="$WORK/logs"
REHEARSAL=${P389_REHEARSAL:-0}
export PATH="$HOME/.cargo/bin:$PATH"
mkdir -p "$WORK" "$BUILD_DIR" "$RESULTS" "$LOGS"

mode=${1:-}
case "$mode" in
    build)
        export P389_CHECKOUTS_DIR="$CHECKOUTS"
        export P389_TARGET_ROOT="$TARGET_ROOT"
        export P389_BUILD_DIR="$BUILD_DIR"
        export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-8}"
        "$SCRIPT_DIR/build_paired.sh" > "$LOGS/build-${SLURM_JOB_ID:-rehearsal}.log" 2>&1
        echo "build done: $(date -u -Is) job=${SLURM_JOB_ID:-rehearsal}"
        ;;
    cell)
        THREADS=${2:?cell needs a thread count}
        [[ "$THREADS" == "1" || "$THREADS" == "8" || "$THREADS" == "16" ]] || {
            echo "bad thread count $THREADS" >&2
            exit 2
        }
        [[ -f "$BUILD_DIR/binaries.json" ]] || {
            echo "missing $BUILD_DIR/binaries.json" >&2
            exit 2
        }
        if [[ "$REHEARSAL" == "1" ]]; then
            case "$THREADS" in
                1) CPU_SET=${P389_CPU_SET:-4} ;;
                8) CPU_SET=${P389_CPU_SET:-4-11} ;;
                16) CPU_SET=${P389_CPU_SET:-4-11} ;;
            esac
            FFT_SIZES=${P389_FFT_SIZES:-24}
            STRIDED_SIZES=${P389_STRIDED_SIZES:-24}
            FFT_ROUNDS=${P389_FFT_ROUNDS:-1}
            STRIDED_ROUNDS=${P389_STRIDED_ROUNDS:-1}
            STRIDED_WIDTHS=${P389_STRIDED_WIDTHS:-1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16}
        else
            case "$THREADS" in
                1) CPU_SET=${P389_CPU_SET:-4} ;;
                8) CPU_SET=${P389_CPU_SET:-0-7} ;;
                16) CPU_SET=${P389_CPU_SET:-0-15} ;;
            esac
            FFT_SIZES=${P389_FFT_SIZES:-24,128,192,200,256}
            STRIDED_SIZES=${P389_STRIDED_SIZES:-128,192,200}
            FFT_ROUNDS=${P389_FFT_ROUNDS:-5}
            STRIDED_ROUNDS=${P389_STRIDED_ROUNDS:-7}
            STRIDED_WIDTHS=${P389_STRIDED_WIDTHS:-1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16}
        fi
        OUTER_ROUNDS=${P389_OUTER_ROUNDS:-3}
        FFT_DTYPES=${P389_FFT_DTYPES:-c64,c32}

        read -r BEFORE_FFT BEFORE_FFT_SHA AFTER_FFT AFTER_FFT_SHA \
                BEFORE_STRIDED BEFORE_STRIDED_SHA AFTER_STRIDED AFTER_STRIDED_SHA < <(
            python3 - "$BUILD_DIR/binaries.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
b, h = d["binaries"]["base"]["bins"], d["binaries"]["head"]["bins"]
print(b["fft_cubes"]["path"], b["fft_cubes"]["sha256"],
      h["fft_cubes"]["path"], h["fft_cubes"]["sha256"],
      b["strided_width"]["path"], b["strided_width"]["sha256"],
      h["strided_width"]["path"], h["strided_width"]["sha256"])
PY
        )

        COMMON=(--rehearsal)
        if [[ "$REHEARSAL" != "1" ]]; then
            COMMON=()
        fi
        echo "cell start threads=$THREADS job=${SLURM_JOB_ID:-rehearsal} host=$(hostname) cpu_set=$CPU_SET rehearsal=$REHEARSAL"

        for PAGE in 4k 2m; do
            python3 "$SCRIPT_DIR/fft_paired.py" "${COMMON[@]}" \
                --suite fft_cubes --threads "$THREADS" --cpu-set "$CPU_SET" \
                --before-bin "$BEFORE_FFT" --after-bin "$AFTER_FFT" \
                --before-sha "$BEFORE_FFT_SHA" --after-sha "$AFTER_FFT_SHA" \
                --out-dir "$WORK" --page-mode "$PAGE" \
                --sizes "$FFT_SIZES" --dtypes "$FFT_DTYPES" --rounds "$FFT_ROUNDS" \
                --outer-rounds "$OUTER_ROUNDS"
        done

        if [[ "$THREADS" == "1" || "$THREADS" == "16" ]]; then
            python3 "$SCRIPT_DIR/fft_paired.py" "${COMMON[@]}" \
                --suite strided_width --threads "$THREADS" --cpu-set "$CPU_SET" \
                --before-bin "$BEFORE_STRIDED" --after-bin "$AFTER_STRIDED" \
                --before-sha "$BEFORE_STRIDED_SHA" --after-sha "$AFTER_STRIDED_SHA" \
                --out-dir "$WORK" --page-mode 4k \
                --sizes "$STRIDED_SIZES" --rounds "$STRIDED_ROUNDS" \
                --widths "$STRIDED_WIDTHS" --outer-rounds "$OUTER_ROUNDS"
        fi

        if [[ "$REHEARSAL" == "1" ]]; then
            python3 - "$WORK" "$THREADS" "$CPU_SET" "$FFT_SIZES" "$STRIDED_SIZES" \
                      "$FFT_ROUNDS" "$STRIDED_ROUNDS" "$OUTER_ROUNDS" <<'PY'
import json, pathlib, sys, subprocess, socket
from datetime import datetime, timezone
work, threads, cpu_set, fft_sizes, strided_sizes, fft_rounds, strided_rounds, outer = sys.argv[1:]
work = pathlib.Path(work)
files = sorted(work.glob(f"results/{threads}T/*/*/rehearsal.json"))
if not files:
    raise SystemExit("rehearsal: no rehearsal.json outputs found")
record = {
    "kind": "rehearsal",
    "threads": int(threads),
    "cpu_set": cpu_set,
    "fft_sizes": fft_sizes,
    "strided_sizes": strided_sizes,
    "fft_rounds": int(fft_rounds),
    "strided_rounds": int(strided_rounds),
    "outer_rounds": int(outer),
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
        echo "usage: $0 build | cell <1|8|16>" >&2
        exit 2
        ;;
esac
