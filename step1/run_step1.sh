#!/usr/bin/env bash
# Step 1 on this machine: generate Synthea C-CDA documents, then time variants A-D.
# usage: step1/run_step1.sh [patients] [variants]
#   patients  Synthea patients aged 70-95 to generate (default 50; about 9 MB of C-CDA each)
#   variants  any of ABCDE (default ABCDE)
# NARRATIVE=0.5 sets the narrative share of each file (0 keeps Synthea's own, about 15%)
set -euo pipefail
cd "$(dirname "$0")/.."
N=${1:-50}; VARIANTS=${2:-ABCDE}
NARRATIVE=${NARRATIVE:-0.5}   # narrative share of each file after padding; 0 to skip padding
SRC=${SRC:-$HOME/git_projects/tislab-clad/CCDA_OMOP_Conversion_Package/src}
SLIM=${SLIM:-$HOME/git/_to_delete/concept_slim.tsv}
CORES=${CORES:-$( (sysctl -n hw.ncpu 2>/dev/null || nproc) )}
OUT=${OUT:-$PWD/step1_out}

if [ -z "${JAVA_HOME:-}" ] && [ -d "$HOME/homebrew/opt/openjdk@17" ]; then
  export JAVA_HOME="$HOME/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home"
fi

# Python environment for the package and pyspark
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q pyspark==4.0.1 lxml pandas numpy python-dateutil typeguard
fi
PY=.venv/bin/python

# Input documents: Synthea output, then narrative padded to the target share
RAW=data/p${N}_raw
if [ ! -d "$RAW" ]; then
  rm -rf output
  scripts/run_synthea.sh "$N" 70-95 42
  mkdir -p data && mv output/ccda "$RAW"
fi
DATA=data/p${N}_n${NARRATIVE}
if [ ! -d "$DATA" ]; then
  if [ "$NARRATIVE" = "0" ]; then cp -R "$RAW" "$DATA"
  else $PY scripts/pad_narrative.py "$RAW" "$DATA" --share "$NARRATIVE"; fi
fi

# Real domains for the codes in these documents
CONCEPT=data/CONCEPT_p${N}.csv
if [ ! -f "$CONCEPT" ]; then
  $PY step1/make_real_concept.py "$SLIM" "$CONCEPT" "$DATA"
fi

# About 50 batches, the count the production job needed for 50,000 files at 1,000 per build
FILES=$(ls "$DATA"/*.xml | wc -l | tr -d ' ')
BATCH=$(( FILES / 50 )); [ "$BATCH" -lt 1 ] && BATCH=1

echo "files=$FILES cores=$CORES batch=$BATCH"
$PY step1/bench_step1.py --src "$SRC" --xml "$DATA" --concept "$CONCEPT" \
    --cores "$CORES" --batch "$BATCH" --variants "$VARIANTS" --out "$OUT" 2> "$OUT.stderr.log"
echo "results: $OUT/results.csv   spark log: $OUT.stderr.log"
