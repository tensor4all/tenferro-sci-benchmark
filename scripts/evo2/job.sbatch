#!/usr/bin/env bash
# One step of the minimize and interpolate suites on a bench host (default evo2), as an
# exclusive Slurm job.
#
#   sbatch ... scripts/evo2/job.sbatch <checkout> build
#   sbatch ... scripts/evo2/job.sbatch <checkout> dry <cells dir>
#   sbatch ... scripts/evo2/job.sbatch <checkout> cell <suite> K <cells dir>
#   sbatch ... scripts/evo2/job.sbatch <checkout> collect <suite> <cells dir>
#
# Every step but the build refuses to start unless the local hostname matches the bench host
# entry (campaign_toolkit/hosts.yaml, selected by BENCH_HOST; default evo2), boost is off, every
# governor is performance and the host has 16 logical CPUs.
#SBATCH --partition=perf
#SBATCH --nodes=1
#SBATCH --exclusive
#SBATCH --ntasks=1
set -euo pipefail
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
PROFILE=evo2-zen5-16c-smt-off
CPU=8
cd "$1"
step=$2
shift 2

guard() {
    local boost governors observed
    local -a host_args=()
    [[ -n "${BENCH_HOST:-}" ]] && host_args=(--host "$BENCH_HOST")
    boost=$(cat /sys/devices/system/cpu/cpufreq/boost)
    governors=$(cat /sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor | sort -u)
    [ "$boost" = 0 ] || { echo "guard: boost is on" >&2; exit 1; }
    [ "$governors" = performance ] || { echo "guard: governors: $governors" >&2; exit 1; }
    [ "$(nproc --all)" = 16 ] || { echo "guard: $(nproc --all) logical CPUs" >&2; exit 1; }
    observed="$(hostname)" || { echo "guard: cannot read the hostname" >&2; exit 1; }
    uv run --python 3.12 python -I -m campaign_toolkit.hosts "${host_args[@]}" \
        --check-hostname "$observed" >/dev/null \
        || { echo "guard: hostname $observed does not match bench host '${BENCH_HOST:-default}' in campaign_toolkit/hosts.yaml" >&2; exit 1; }
}

suite() { uv run --python 3.12 python -I scripts/solver_suite.py "$@"; }

echo "job $SLURM_JOB_ID on $(hostname), nproc $(nproc --all), commit $(git rev-parse HEAD), pin $(cat pins/tenferro-sci-rs.rev)"
case $step in
    build)
        uv sync --locked
        uv sync --locked --project scripts/scipy_arm
        src/solvers/build.sh
        ;;
    dry)
        guard
        for s in minimize interpolate; do
            suite smoke "$s"
            suite cells "$s"
            taskset -c $CPU uv run --python 3.12 python -I scripts/solver_suite.py cell "$s" 0 --dry-run \
                --profile $PROFILE --out "$1"
        done
        ;;
    cell)
        guard
        taskset -c $CPU uv run --python 3.12 python -I scripts/solver_suite.py cell "$1" "$2" \
            --profile $PROFILE --out "$3"
        ;;
    collect)
        guard
        suite collect "$1" --profile $PROFILE --out "$2"
        ;;
    *)
        echo "unknown step $step" >&2
        exit 2
        ;;
esac
