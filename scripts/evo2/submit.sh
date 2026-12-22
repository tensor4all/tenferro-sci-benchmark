#!/usr/bin/env bash
# Submits a campaign of the minimize and interpolate suites on evo2: build, dry run, one job per
# cell (only after a successful dry run, one after another), then one collect job per suite.
#
#   scripts/evo2/submit.sh <campaign dir> <minimize cells> <interpolate cells>
#
# <campaign dir> holds repo/ (a clean checkout of this repository); cells/ and logs/ are made in it.
# `scripts/solver_suite.py cells <suite>` prints the cell counts; collect refuses a wrong one.
# Prints "<job id> <step>" per job.
set -euo pipefail
work=$(cd "$1" && pwd)
repo=$work/repo
mkdir -p "$work/cells" "$work/logs"

submit() { # name time dependency args...
    local name=$1 limit=$2 dep=$3
    shift 3
    sbatch --parsable --job-name="$name" --time="$limit" ${dep:+--dependency="$dep" --kill-on-invalid-dep=yes} \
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
