#!/usr/bin/env bash
# Builds the independently executable candidate arms declared in arms.yaml.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [ "$#" -gt 0 ]; then
  arms=("$@")
else
  arms=(specials xsf scipy gsl boost scirs2-special hypergeometric numra-special mathru julia-hypergeometric slatec toms707)
fi
for arm in "${arms[@]}"; do
  case "$arm" in
    specials) src/arms/specials/build.sh ;;
    xsf) cpp/arms/xsf/build.sh ;;
    scipy) scripts/scipy_arm/build.sh ;;
    gsl) cpp/arms/gsl/build.sh ;;
    boost) cpp/arms/boost/build.sh ;;
    scirs2-special) src/arms/scirs2-special/build.sh ;;
    hypergeometric) src/arms/hypergeometric-v2/build.sh ;;
    numra-special) src/arms/numra-special/build.sh ;;
    mathru) src/arms/mathru/build.sh ;;
    julia-hypergeometric) scripts/julia/julia-hypergeometric/build.sh ;;
    slatec) cpp/arms/slatec/build.sh ;;
    toms707) cpp/arms/toms707/build.sh ;;
    *) echo "unknown v2 arm: $arm" >&2; exit 2 ;;
  esac
done
