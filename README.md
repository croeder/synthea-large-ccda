# synthea-large-ccda

Generates large synthetic C-CDA documents with Synthea, to time C-CDA to OMOP conversion at production document sizes (about 6 MB per file on average in the CLAD data) without using real patient records.

## How it works

Synthea already exports C-CDA. `synthea.properties` turns C-CDA export on, the other exporters off, and sets `exporter.years_of_history = 0` so each record keeps the patient's whole history. Older patients (default ages 70-95) then produce long documents.

```
scripts/run_synthea.sh 50 70-95 42        # patients, age range, seed
python3 scripts/combine_docs.py output/ccda combined 3   # optional: several documents per file
python3 scripts/harness.py <CCDA_OMOP_Conversion_Package/src> output/ccda
```

`pad_narrative.py` enlarges each file's human-readable narrative (`<section>/<text>`) to a target share. Synthea's narrative is about 15% of each file; EHR documents can carry roughly half. It clones each section's own narrative rows into an extra table, without their `ID` attributes, and leaves coded entries alone:

```
python3 scripts/pad_narrative.py output/ccda padded --share 0.5
```

`harness.py` times `process_string_to_dict` from the conversion package over a folder of files. Its concept, value-set and visit maps are synthetic, built from the codes found in the input, with domains guessed by code system; swap in real maps for production-like row counts. Flags: `--workers N`, `--no-typeguard`, `--log-warnings`.

Requires Java 17+ for Synthea and Python 3 with lxml, pandas, numpy, python-dateutil and typeguard for the harness.

## First results (2026-12-10)

Ten patients aged 70-95, seed 42, gave 16 documents (deceased patients included) from 2.0 to 34.8 MB, median 3.9 MB.

Conversion throughput, one core, code as published, synthetic maps:

| Document | Rows produced | Time | Throughput |
| --- | --- | --- | --- |
| 2.0 MB | 871 | 7.2 s | 0.28 MB/s |
| 7.0 MB | 3,988 | 30.4 s | 0.23 MB/s |
| 14.0 MB | 10,716 | 63.2 s | 0.22 MB/s |

Throughput levels off near 0.22 MB/s above 7 MB, so cost grows roughly linearly with size at these sizes. It is about a third of the 0.8 MB/s measured on the small CCDA-data samples (average 95 KB). XML parsing alone took 0.04 s for the 2 MB file.

At 0.22-0.25 MB/s, 300 GB is roughly 330-380 core-hours, about 5-6 hours on 64 cores, against the 25-50 hours observed in production.

Caveat: Synthea's C-CDA templates and entry density differ from HIE documents, so these are a size proxy, not a content match.

## Narrative padding (2026-12-10)

Padding the 16 documents from 14% to 50% narrative took them from 148.8 to 255.7 MB. For the 14 MB document, padded to 24.6 MB:

| | Unpadded 14.0 MB | Padded 24.6 MB |
| --- | --- | --- |
| Python conversion, one core | 62.3 s | 52.8 s |
| Go conversion, one core | 1.85 s | 3.84 s |
| lxml parse alone | | 0.28 s |

Rows produced were identical (12,411). Python's time follows the coded entries, not the bytes, so its per-MB rate rises with narrative; Go builds the whole tree before mapping and slows with the extra bytes. Narrative is bytes that every storage, network and parse step carries and no mapping step uses.
