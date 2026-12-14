#!/usr/bin/env bash
# Step 1 with the Java converter: the same documents as run_step1.sh, variants JA, JB, JE, JF.
# usage: step1/run_step1_java.sh [patients] [variants]
#   patients  must match a run_step1.sh run, whose data/p{N}_n{NARRATIVE} documents are reused (default 50)
#   variants  any of ABEF (default ABEF)
# JAVA_REPO=~/git/ccda2omop-java  CORES=<all>  F_BATCH=32  DRIVER_MEMORY=4g  OUT=$PWD/step1_out_java
set -euo pipefail
cd "$(dirname "$0")/.."
N=${1:-50}; VARIANTS=${2:-ABEF}
NARRATIVE=${NARRATIVE:-0.5}
JAVA_REPO=${JAVA_REPO:-$HOME/git/ccda2omop-java}
CORES=${CORES:-$( (sysctl -n hw.ncpu 2>/dev/null || nproc) )}
F_BATCH=${F_BATCH:-32}
DRIVER_MEMORY=${DRIVER_MEMORY:-4g}
OUT=${OUT:-$PWD/step1_out_java}

if [ -z "${JAVA_HOME:-}" ] && [ -d "$HOME/homebrew/opt/openjdk@17" ]; then
  export JAVA_HOME="$HOME/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home"
fi
PY=.venv/bin/python
export SPARK_HOME=$($PY -c 'import os, pyspark; print(os.path.dirname(pyspark.__file__))')

DATA=data/p${N}_n${NARRATIVE}
CONCEPT=data/CONCEPT_p${N}.csv
[ -d "$DATA" ] || { echo "no $DATA: run step1/run_step1.sh $N first"; exit 1; }

# the jars, built against the Spark inside .venv's pyspark
"$JAVA_REPO/build.sh"
"$JAVA_REPO/spark/build.sh"

# lookup files in the production column layout, from the same concept table as the Python runs
MAPS=data/maps_java_p${N}
[ -f "$MAPS/codemap.csv" ] || $PY "$JAVA_REPO/tools/make_maps.py" "$DATA" "$MAPS" "$CONCEPT"

mkdir -p "$OUT"
"$SPARK_HOME/bin/spark-submit" --master "local[$CORES]" --driver-memory "$DRIVER_MEMORY" \
    --class ccda2omop.spark.Step1 "$JAVA_REPO/build/ccda2omop-spark.jar" \
    --xml "$DATA" --config "$JAVA_REPO/config/metadata.json" \
    --codemap "$MAPS/codemap.csv" --partner "$MAPS/partner.csv" --mspi "$MAPS/mspi.csv" \
    --cores "$CORES" --variants "$VARIANTS" --f-batch "$F_BATCH" --out "$OUT" 2> "$OUT.stderr.log"
echo "results: $OUT/results.csv   spark log: $OUT.stderr.log"
