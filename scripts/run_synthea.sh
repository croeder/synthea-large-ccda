#!/usr/bin/env bash
# Generate large C-CDA documents with Synthea.
# usage: scripts/run_synthea.sh [patients] [age-range] [seed]
set -euo pipefail
cd "$(dirname "$0")/.."
N=${1:-50}; AGES=${2:-70-95}; SEED=${3:-42}
JAR=synthea-with-dependencies.jar
if [ ! -f "$JAR" ]; then
  curl -sSL -o "$JAR" https://github.com/synthetichealth/synthea/releases/download/master-branch-latest/synthea-with-dependencies.jar
fi
# years_of_history is set in synthea.properties: the command-line flag has been reported not to apply.
java -jar "$JAR" -c synthea.properties -s "$SEED" -cs "$SEED" -p "$N" -a "$AGES" Massachusetts
python3 scripts/size_report.py output/ccda
