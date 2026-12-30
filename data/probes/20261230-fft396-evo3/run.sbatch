#!/usr/bin/env bash
# One evo2 Slurm job for the p389.3 strided_width repeat chain (tenferro-sci-rs#396).
#
#   run.sbatch build
#   run.sbatch cell <a|b>
#
# a: strided_width shape 128:128:128 c64 16T 4K
# b: strided_width shape 36864:192:1 c32 1T 4K
#
# P389_REHEARSAL=1 runs the same real cell steps on the worker host.
#SBATCH --partition=perf
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=29000M
#SBATCH --exclusive
#SBATCH --time=01:00:00

set -euo pipefail

SCRIPT_DIR=${P389_SCRIPT_DIR:-/home/shinaoka/work/p389.3-tenferro-sci396}
SLOT=${P389_SLOT_ROOT:-$HOME/work/p389.3-tenferro-sci396/slot}
WORK=${P389_WORK_DIR:-$HOME/work/p389.3-tenferro-sci396}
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
        KIND=${2:?cell needs a|b}
        case "$KIND" in
            a)
                THREADS=16
                SHAPE=128:128:128
                DTYPE=c64
                if [[ "$REHEARSAL" == "1" ]]; then
                    CPU_SET=${P389_CPU_SET:-4-11}
                else
                    CPU_SET=${P389_CPU_SET:-0-15}
                fi
                ;;
            b)
                THREADS=1
                SHAPE=36864:192:1
                DTYPE=c32
                CPU_SET=${P389_CPU_SET:-4}
                ;;
            *)
                echo "bad cell kind $KIND (want a|b)" >&2
                exit 2
                ;;
        esac
        [[ -f "$BUILD_DIR/binaries.json" ]] || {
            echo "missing $BUILD_DIR/binaries.json" >&2
            exit 2
        }
        ROUNDS=${P389_ROUNDS:-7}
        OUTER_ROUNDS=${P389_OUTER_ROUNDS:-6}
        WIDTHS=${P389_WIDTHS:-1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16}

        read -r BEFORE_STRIDED BEFORE_STRIDED_SHA AFTER_STRIDED AFTER_STRIDED_SHA < <(
            python3 - "$BUILD_DIR/binaries.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
b, h = d["binaries"]["base"]["bins"], d["binaries"]["head"]["bins"]
print(b["strided_width"]["path"], b["strided_width"]["sha256"],
      h["strided_width"]["path"], h["strided_width"]["sha256"])
PY
        )

        COMMON=(--rehearsal)
        if [[ "$REHEARSAL" != "1" ]]; then
            COMMON=()
        fi
        echo "cell start kind=$KIND threads=$THREADS shape=$SHAPE dtype=$DTYPE page=4k job=${SLURM_JOB_ID:-rehearsal} host=$(hostname) cpu_set=$CPU_SET rehearsal=$REHEARSAL"

        python3 "$SCRIPT_DIR/fft_paired.py" "${COMMON[@]}" \
            --suite strided_width --threads "$THREADS" --cpu-set "$CPU_SET" \
            --before-bin "$BEFORE_STRIDED" --after-bin "$AFTER_STRIDED" \
            --before-sha "$BEFORE_STRIDED_SHA" --after-sha "$AFTER_STRIDED_SHA" \
            --out-dir "$WORK" --page-mode 4k \
            --sizes 128 --shapes "$SHAPE" --dtypes "$DTYPE" --rounds "$ROUNDS" \
            --widths "$WIDTHS" --outer-rounds "$OUTER_ROUNDS"

        if [[ "$REHEARSAL" == "1" ]]; then
            python3 - "$WORK" "$KIND" "$THREADS" "$SHAPE" "$DTYPE" "$CPU_SET" "$ROUNDS" "$OUTER_ROUNDS" <<'PY'
import json, pathlib, socket, sys
from datetime import datetime, timezone
work, kind, threads, shape, dtype, cpu_set, rounds, outer = sys.argv[1:]
work = pathlib.Path(work)
files = sorted(work.glob(f"results/{threads}T/strided_width/4k/rehearsal.json"))
if not files:
    raise SystemExit("rehearsal: no rehearsal.json outputs found")
record = {
    "kind": "rehearsal",
    "cell_kind": kind,
    "threads": int(threads),
    "shape": shape,
    "dtype": dtype,
    "cpu_set": cpu_set,
    "rounds": int(rounds),
    "outer_rounds": int(outer),
    "host": socket.gethostname(),
    "finished_utc": datetime.now(timezone.utc).isoformat(),
    "outputs": [str(p.relative_to(work)) for p in files],
}
path = work / f"rehearsal-cell-{kind}.json"
path.write_text(json.dumps(record, indent=2) + "\n")
print(f"rehearsal record: {path} ({len(files)} outputs)")
PY
        fi
        echo "cell done kind=$KIND threads=$THREADS job=${SLURM_JOB_ID:-rehearsal}"
        ;;
    *)
        echo "usage: $0 build | cell <a|b>" >&2
        exit 2
        ;;
esac
