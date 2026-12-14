# Step 1: the cost of the Spark design on one machine

Times the CLAD conversion package four ways on the same local files:

| Variant | Adds |
| --- | --- |
| A | multiprocessing pool, JSON lines out (baseline) |
| B | pyspark `local[N]`, `flatMap` over file paths, one row per record, Parquet out |
| C | entity-attribute-value rows and the per-table `distinct()`/`groupBy` pivot |
| D | C in batches, each a new Spark session that rebuilds and re-broadcasts the maps |
| E | the alternative to C: B's conversion persisted once, then filtered per OMOP table and written with that table's own schema, one row per record, as a Foundry transform with one Output per table can do; no EAV rows, no pivot |

A to B is the base cost of Spark; B to C the EAV round trip; C to D repeated per-build setup; C against E the EAV design against typed per-table outputs.

```
step1/run_step1.sh 50 ABCDE
```

The script builds a virtualenv (pyspark 4.0.1, lxml, pandas, numpy, python-dateutil, typeguard),
generates Synthea documents, builds real-domain concept maps from `concept_slim.tsv`, and writes
`step1_out/results.csv`. Override `SRC`, `SLIM`, `CORES` or `OUT` in the environment.

Batch size is set so the run makes about 50 batches, the number of builds the production job
needed for 50,000 files at 1,000 files each. Batches are therefore much smaller than in
production; what D measures is the per-build overhead repeated about 50 times.

First check on a 2-core cloud VM, 41 small files (5.8 MB), batch 15:
A 10.4 s, B 31.5 s, C 32.0 s, D 32.5 s. At that size Spark start-up dominates; the
laptop run with more data is the measurement.
