#!/usr/bin/env bash
# Submit the p444.1 tenferro-sci-rs#412 probe on evo2 from the work folder.
# Class B: nice = 20000 + 100 * minutes, partition perf, --exclusive.
set -euo pipefail
work=$(pwd)
mkdir -p "$work/logs"

build=$(sbatch --parsable --job-name=B-p444.1-build --time=00:30:00 --nice=23000 \
    --output=logs/%j-build.log run.sbatch build)
echo "$build build"

cell1=$(sbatch --parsable --job-name=B-p444.1-cell-1t --time=00:20:00 --nice=22000 \
    --dependency="afterok:$build" --kill-on-invalid-dep=yes \
    --output=logs/%j-cell-1t.log run.sbatch cell 1)
echo "$cell1 1T"

cell4=$(sbatch --parsable --job-name=B-p444.1-cell-4t --time=00:20:00 --nice=22000 \
    --dependency="afterok:$build,afterany:$cell1" --kill-on-invalid-dep=yes \
    --output=logs/%j-cell-4t.log run.sbatch cell 4)
echo "$cell4 4T"

printf 'kind\tcell\tjob_id\tdependency\n' > jobs.tsv
printf 'build\tbuild\t%s\tnone\n' "$build" >> jobs.tsv
printf 'cell\t1T\t%s\tafterok:%s\n' "$cell1" "$build" >> jobs.tsv
printf 'cell\t4T\t%s\tafterok:%s,afterany:%s\n' "$cell4" "$build" "$cell1" >> jobs.tsv
