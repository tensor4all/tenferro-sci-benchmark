#!/usr/bin/env bash
# Submits a campaign of the minimize and interpolate suites on a bench host (default evo2):
# build, dry run, one job per cell (only after a successful dry run, one after another), then
# one collect job per suite.
#
#   scripts/evo2/submit.sh [--host NAME] <campaign dir> <minimize cells> <interpolate cells>
#
# --host selects an entry from campaign_toolkit/hosts.yaml (default: the table default, evo2);
# the local hostname is checked against that entry and <campaign dir> must lie under the host's
# work root. <campaign dir> holds repo/ (a clean checkout of this repository); cells/ and logs/
# are made in it. `scripts/solver_suite.py cells <suite>` prints the cell counts; collect refuses
# a wrong one. Prints "<job id> <step>" per job.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=scripts/evo2/host_env.sh
source "$SCRIPT_DIR/host_env.sh"

host_arg="${BENCH_HOST:-}"
while (( $# > 0 )); do
    case "$1" in
        --host) [[ $# -ge 2 && -n "$2" ]] || { echo "ERROR: --host needs a host name" >&2; exit 2; }
                host_arg="$2"; shift 2 ;;
        --host=*) host_arg="${1#*=}"; shift ;;
        -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
        -*) echo "ERROR: unknown argument '$1'" >&2; exit 2 ;;
        *) break ;;
    esac
done
[[ $# -eq 3 ]] || { echo "usage: scripts/evo2/submit.sh [--host NAME] <campaign dir> <minimize cells> <interpolate cells>" >&2; exit 2; }

evo2_resolve_host "$host_arg" || exit $?
observed_hostname="$(hostname)" || { echo "ERROR: cannot read the local hostname" >&2; exit 2; }
evo2_check_hostname "$RESOLVED_HOST_NAME" "$observed_hostname" || {
    echo "ERROR: refusing to submit on $observed_hostname: host '$RESOLVED_HOST_NAME' expects '$RESOLVED_EXPECTED_HOSTNAME'" >&2
    exit 2
}

work=$(cd "$1" && pwd -P)
work_root="$RESOLVED_WORK_ROOT_EXPANDED"
if [[ -z "$work_root" || "$work_root" == "~"* || "$work_root" == *'$HOME'* ]]; then
    echo "ERROR: host '$RESOLVED_HOST_NAME' work root '$RESOLVED_WORK_ROOT' cannot be expanded (HOME unset?)" >&2
    exit 2
fi
if [[ "$work_root" != /* ]]; then
    [[ -n "${HOME:-}" ]] || {
        echo "ERROR: HOME is not set; cannot resolve relative host work root '$RESOLVED_WORK_ROOT'" >&2
        exit 2
    }
    work_root="$HOME/$work_root"
fi
work_root="$(realpath -m -- "$work_root")"
if [[ "$work" != "$work_root/"* ]]; then
    echo "ERROR: campaign dir $work must be under the $RESOLVED_HOST_NAME work root $work_root ($RESOLVED_WORK_ROOT)" >&2
    exit 2
fi
repo=$work/repo
mkdir -p "$work/cells" "$work/logs"

# The job script runs on the same host; pass the selected host entry through Slurm.
export BENCH_HOST="$RESOLVED_HOST_NAME"

submit() { # name time dependency args...
    local name=$1 limit=$2 dep=$3
    shift 3
    sbatch --parsable --job-name="$name" --time="$limit" ${dep:+--dependency="$dep" --kill-on-invalid-dep=yes} \
        --export=ALL,BENCH_HOST="$RESOLVED_HOST_NAME" \
        --output="$work/logs/%j-$name.log" "$repo/scripts/evo2/job.sbatch" "$repo" "$@"
}

build=$(submit tsci-build 00:25:00 "" build)
echo "$build build"
dry=$(submit tsci-dry 00:10:00 "afterok:$build" dry "$work/cells")
echo "$dry dry-run"
prev=$dry
for suite_cells in "minimize $2" "interpolate $3"; do
    read -r suite n <<<"$suite_cells"
    for ((k = 0; k < n; k++)); do
        prev=$(submit "tsci-$suite-$k" 00:10:00 "afterok:$dry,afterany:$prev" cell "$suite" "$k" "$work/cells")
        echo "$prev $suite $k"
    done
    prev=$(submit "tsci-collect-$suite" 00:05:00 "afterany:$prev" collect "$suite" "$work/cells")
    echo "$prev collect $suite"
done
