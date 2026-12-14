"""Conflation: compute confused with deployment (step 1).

The cost of the Spark design, on one machine with local files.

Four variants convert the same files with the same package code. Each adds one
feature of the CLAD production transform (omop_eav_dict.py):

  A  multiprocessing pool, one JSON line per record written to local disk  (baseline)
  B  pyspark local[N]: flatMap over file paths, one row per record, written as Parquet
  C  B with entity-attribute-value rows (one per field) and the per-table
     distinct()/groupBy pivot back to records
  D  C run in batches of --batch files, each batch a new Spark session that
     rebuilds and re-broadcasts the concept maps, as each incremental build did
  E  the alternative to C: B's flatMap, persisted once, then filtered per OMOP
     domain (table) and written with that table's own schema, one row per record,
     as a transform with one Output per table can do; no EAV rows and no pivot
  F  B with each batch picked as omop_eav_dict.py picked it: listing minus a
     record of previous files, then limit(--f-batch).checkpoint(); the limit
     leaves one partition, so each batch converts on one core (not in the default set)
  G  F with the fix: each batch repartitioned after the checkpoint, one file per task

usage: python3 step1/bench_step1.py --src <package src> --xml <dir> --concept <CONCEPT.csv>
                              [--cores N] [--batch 1000] [--variants ABCD] [--out DIR]
Prints one line per variant and writes results.csv in --out.
"""
import argparse, csv, json, os, shutil, sys, time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_common as bc

ap = argparse.ArgumentParser()
ap.add_argument('--src', required=True)
ap.add_argument('--xml', required=True)
ap.add_argument('--concept')
ap.add_argument('--cores', type=int, default=os.cpu_count())
ap.add_argument('--batch', type=int, default=1000)
ap.add_argument('--f-batch', type=int, default=32, help='files per batch in variant F')
ap.add_argument('--variants', default='ABCDE')
ap.add_argument('--out', default='/tmp/step1_out')
ap.add_argument('--driver-memory', default='4g')
args = ap.parse_args()

bc.load_package(args.src)   # fails here, not in every pool worker, if --src is wrong
FILES = bc.list_files(args.xml)
MB = sum(os.path.getsize(f) for f in FILES) / 1e6

# ---------- A: multiprocessing baseline ----------
_A = {}


def _a_init(src, concept_maps):
    _A['LD'] = bc.load_package(src)
    _A['maps'] = concept_maps


def _a_work(job):
    path, outdir = job
    n = 0
    lines = {}
    for cfg, rec in bc.convert_text(_A['LD'], bc.read_text(path), path, _A['maps']):
        lines.setdefault(cfg, []).append(json.dumps(rec, default=str))
        n += 1
    base = os.path.basename(path)
    for cfg, ls in lines.items():
        with open(os.path.join(outdir, f'{cfg}__{base}.jsonl'), 'w') as f:
            f.write('\n'.join(ls))
    return n


def run_a(outdir):
    maps = bc.build_maps(FILES, args.concept)
    with Pool(args.cores, initializer=_a_init, initargs=(args.src, maps)) as p:
        return sum(p.map(_a_work, [(f, outdir) for f in FILES], chunksize=1))

# ---------- Spark variants ----------


def spark_session():
    from pyspark.sql import SparkSession
    os.environ.setdefault('PYSPARK_PYTHON', sys.executable)  # workers use this script's Python, with its packages
    spark = (SparkSession.builder.master(f'local[{args.cores}]').appName('step1')
             .config('spark.driver.memory', args.driver_memory)
             .config('spark.ui.enabled', 'false')
             .config('spark.ui.showConsoleProgress', 'false')
             .config('spark.sql.shuffle.partitions', str(args.cores * 4))
             .getOrCreate())
    spark.sparkContext.addPyFile(bc.__file__)
    return spark


def records_rdd(spark, files, src, maps_b):
    def conv(path):
        LD = bc.load_package(src)
        for cfg, rec in bc.convert_text(LD, bc.read_text(path), path, maps_b.value):
            yield cfg, rec
    return spark.sparkContext.parallelize(files, len(files)).flatMap(conv)


def run_b(outdir, files):
    from pyspark.sql import Row
    spark = spark_session()
    maps_b = spark.sparkContext.broadcast(bc.build_maps(files, args.concept))
    rows = records_rdd(spark, files, args.src, maps_b).map(lambda cr: Row(cfg=cr[0], record=json.dumps(cr[1], default=str)))
    df = spark.createDataFrame(rows, 'cfg string, record string')
    df.write.mode('overwrite').partitionBy('cfg').parquet(os.path.join(outdir, 'records'))
    n = spark.read.parquet(os.path.join(outdir, 'records')).count()
    spark.stop()
    return n


def eav_and_pivot(spark, files, outdir, maps):
    """One row per field, then the per-table pivot, as omop_eav_dict.py and its table transforms do."""
    from pyspark.sql import Row, functions as F
    maps_b = spark.sparkContext.broadcast(maps)

    def flatten(cr):
        cfg, rec = cr
        key = json.dumps([str(rec.get(k)) for k in sorted(rec)])  # stands in for the record's key
        for field, value in rec.items():
            yield Row(domain_name=cfg, key_value=key, field_name=field,
                      field_value=None if value is None else str(value))

    eav = spark.createDataFrame(records_rdd(spark, files, args.src, maps_b).flatMap(flatten),
                                'domain_name string, key_value string, field_name string, field_value string')
    eav_path = os.path.join(outdir, 'eav')
    eav.write.mode('append').parquet(eav_path)
    return eav_path


def pivot_tables(spark, eav_path, outdir):
    from pyspark.sql import functions as F
    eav = spark.read.parquet(eav_path)
    n = 0
    for (cfg,) in eav.select('domain_name').distinct().collect():
        t = (eav.filter(F.col('domain_name') == cfg).distinct()
             .groupBy('key_value').pivot('field_name').agg(F.first('field_value')))
        t.write.mode('overwrite').parquet(os.path.join(outdir, 'tables', cfg))
        n += spark.read.parquet(os.path.join(outdir, 'tables', cfg)).count()
    return n


def run_c(outdir, files):
    spark = spark_session()
    eav_path = eav_and_pivot(spark, files, outdir, bc.build_maps(files, args.concept))
    n = pivot_tables(spark, eav_path, outdir)
    spark.stop()
    return n


def run_d(outdir, files):
    eav_path = None
    for i in range(0, len(files), args.batch):
        batch = files[i:i + args.batch]
        spark = spark_session()                      # a new build: new session
        maps = bc.build_maps(batch, args.concept)    # maps rebuilt and broadcast again
        eav_path = eav_and_pivot(spark, batch, outdir, maps)
        spark.stop()
    spark = spark_session()
    n = pivot_tables(spark, eav_path, outdir)
    spark.stop()
    return n


def run_e(outdir, files):
    """Persist the converted (config, record) RDD once, then write each config's
    records as their own typed table. Locally each table is a Parquet folder; in
    Foundry each would be its own Output."""
    from pyspark import StorageLevel
    from pyspark.sql import Row
    from pyspark.sql.types import StructType, StructField, StringType
    spark = spark_session()
    maps_b = spark.sparkContext.broadcast(bc.build_maps(files, args.concept))
    domain_of = bc.config_domains(args.src)
    recs = records_rdd(spark, files, args.src, maps_b) \
        .map(lambda cr: (domain_of.get(cr[0], cr[0]), {k: None if v is None else str(v) for k, v in cr[1].items()})) \
        .persist(StorageLevel.MEMORY_AND_DISK)
    # the conversion runs once, in this pass, which also gathers each table's columns and row count
    stats = dict(recs.map(lambda cr: (cr[0], (frozenset(cr[1]), 1)))
                 .reduceByKey(lambda a, b: (a[0] | b[0], a[1] + b[1])).collect())
    n = 0
    for table_name, (cols, count) in sorted(stats.items()):
        cols = sorted(cols)
        schema = StructType([StructField(c, StringType(), True) for c in cols])
        table = recs.filter(lambda cr, t=table_name: cr[0] == t).map(lambda cr, cols=cols: tuple(cr[1].get(c) for c in cols))
        spark.createDataFrame(table, schema).write.mode('overwrite').parquet(os.path.join(outdir, 'tables', table_name))
        n += count
    recs.unpersist()
    spark.stop()
    return n


def run_f(outdir, files, repartition=False):
    """B's conversion, with each batch chosen the way omop_eav_dict.py chose it:
    the file listing, minus the files a record of previous files says are done
    (a leftanti join), then limit(--f-batch).checkpoint(eager=True). A limit that
    cuts rows leaves one partition, so the flatMap after it runs as one task.
    One Spark session for all batches, so only the batch selection differs from B."""
    from pyspark.sql import Row
    spark = spark_session()
    sc = spark.sparkContext
    sc.setCheckpointDir(os.path.join(outdir, 'checkpoint'))
    maps_b = sc.broadcast(bc.build_maps(files, args.concept))
    listing = os.path.join(outdir, 'listing.txt')   # read as a dataset, like input_fs.files(), so Spark can't see its row count; no leading _, which Spark skips
    with open(listing, 'w') as f:
        f.write('\n'.join(files))
    src = args.src

    def conv(row):
        LD = bc.load_package(src)
        for cfg, rec in bc.convert_text(LD, bc.read_text(row.path), row.path, maps_b.value):
            yield Row(cfg=cfg, record=json.dumps(rec, default=str))

    done_path = os.path.join(outdir, 'previous_files')
    out_path = os.path.join(outdir, 'records')
    while True:
        listed = spark.read.text(listing).withColumnRenamed('value', 'path').repartition(args.cores * 4)  # many partitions, as a large file listing has
        done = spark.read.parquet(done_path) if os.path.exists(done_path) else spark.createDataFrame([], 'path string')
        batch = listed.join(done, ['path'], 'leftanti').limit(args.f_batch).checkpoint(eager=True)
        k = batch.count()
        if k == 0:
            break
        if repartition:                        # variant G, the fix: one file per task
            batch = batch.repartition(k)
        print(f'{"G" if repartition else "F"} batch: files={k} partitions={batch.rdd.getNumPartitions()}', flush=True)
        spark.createDataFrame(batch.rdd.flatMap(conv), 'cfg string, record string') \
            .write.mode('append').partitionBy('cfg').parquet(out_path)
        batch.write.mode('append').parquet(done_path)
    n = spark.read.parquet(out_path).count()
    spark.stop()
    return n


RUN = {'A': lambda o: run_a(o), 'B': lambda o: run_b(o, FILES), 'C': lambda o: run_c(o, FILES), 'D': lambda o: run_d(o, FILES), 'E': lambda o: run_e(o, FILES), 'F': lambda o: run_f(o, FILES), 'G': lambda o: run_f(o, FILES, repartition=True)}

def write_results(results):
    cols = ['variant', 'files', 'MB', 'cores_used', 'batch', 'seconds', 'MB_per_s', 'records']
    with open(os.path.join(args.out, 'results.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(results)


if __name__ == '__main__':
    results = []
    for v in args.variants:
        outdir = os.path.join(args.out, v)
        shutil.rmtree(outdir, ignore_errors=True)
        os.makedirs(outdir)
        t = time.perf_counter()
        n = RUN[v](outdir)
        dt = time.perf_counter() - t
        results.append((v, len(FILES), round(MB, 1), args.cores, args.f_batch if v in 'FG' else args.batch, round(dt, 1), round(MB / dt, 2), n))
        print(f'{v}: files={len(FILES)} MB={MB:.1f} cores={args.cores} batch={args.f_batch if v in "FG" else args.batch} '
              f'seconds={dt:.1f} MB/s={MB / dt:.2f} records={n}', flush=True)
        write_results(results)  # after every variant, so a later failure keeps earlier timings
    print('results:', os.path.join(args.out, 'results.csv'))
