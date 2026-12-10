"""Single-machine timing harness for CCDA_OMOP_Conversion_Package.
usage: python3 harness.py <package_src_dir> <xml_dir> [--workers N] [--no-typeguard] [--log-warnings]
Maps are SYNTHETIC: built from codes found in the sample files, domain guessed by code system."""
import sys, os, glob, time, types, logging, re, argparse
from collections import defaultdict
from multiprocessing import Pool
from lxml import etree

ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('xmldir')
ap.add_argument('--workers', type=int, default=1)
ap.add_argument('--no-typeguard', action='store_true')
ap.add_argument('--log-warnings', action='store_true')
a = ap.parse_args()

if a.no_typeguard:
    tg = types.ModuleType('typeguard'); tg.typechecked = lambda f=None, **k: f if f else (lambda g: g)
    sys.modules['typeguard'] = tg
ft = types.ModuleType('foundry.transforms'); ft.Dataset = object
sys.modules['foundry'] = types.ModuleType('foundry'); sys.modules['foundry.transforms'] = ft
sys.path.insert(0, a.src)
if not a.log_warnings:
    logging.disable(logging.WARNING)
from prototype_2 import layer_datasets as LD

DOMAIN = {'2.16.840.1.113883.6.1':'Measurement','2.16.840.1.113883.6.96':'Condition',
          '2.16.840.1.113883.6.88':'Drug','2.16.840.1.113883.6.12':'Procedure',
          '2.16.840.1.113883.6.90':'Condition','2.16.840.1.113883.12.292':'Drug'}
files = sorted(glob.glob(a.xmldir + '/**/*.xml', recursive=True))
codes = set()
for f in files:
    try:
        for el in etree.parse(f).iter():
            c, s = el.get('code'), el.get('codeSystem')
            if c and s: codes.add((s, c))
    except Exception: pass
cm, vs, vm = defaultdict(list), defaultdict(list), defaultdict(list)
for i, (s, c) in enumerate(codes, start=1000000):
    d = DOMAIN.get(s, 'Observation')
    cm[(s, c)].append({'source_concept_id': i, 'target_domain_id': d, 'target_concept_id': i})
    vs[(s, c)].append({'source_concept_id': None, 'target_domain_id': d, 'target_concept_id': str(i)})
    vm[(s, c)].append({'source_concept_id': None, 'target_domain_id': 'Visit', 'target_concept_id': str(i)})
cm[('2.16.840.1.113883.6.96','608837004')] = [{'source_concept_id':1,'target_domain_id':'Drug','target_concept_id':1340204}]
vs[('2.16.840.1.113883.6.238','2106-3')] = [{'source_concept_id':None,'target_domain_id':'Race','target_concept_id':'8527'}]
vm[('2.16.840.1.113883.6.259','1026-4')] = [{'source_concept_id':None,'target_domain_id':'Visit','target_concept_id':'9201'}]
mspi = {f: 'm' + str(i) for i, f in enumerate(files)}; partner = {f: 1 for f in files}
docre = re.compile(r'(<ClinicalDocument.*?</ClinicalDocument>)', re.DOTALL)

def work(f):
    txt = open(f, 'rb').read().decode('utf-8', 'replace')
    rows = errs = 0
    for m in docre.finditer(txt):
        try:
            d = LD.process_string_to_dict(m.group(1), f, False, cm, vm, vs, mspi, partner)
            rows += sum(len(v) for v in d.values() if v)
        except Exception as e:
            errs += 1
    return rows, errs

if __name__ == '__main__':
    mb = sum(os.path.getsize(f) for f in files) / 1e6
    t = time.perf_counter()
    if a.workers == 1: res = list(map(work, files))
    else:
        with Pool(a.workers) as p: res = p.map(work, files, chunksize=4)
    dt = time.perf_counter() - t
    rows = sum(r for r, _ in res); errs = sum(e for _, e in res)
    print(f"files={len(files)} MB={mb:.1f} codes={len(codes)} workers={a.workers} typeguard={'off' if a.no_typeguard else 'on'} "
          f"seconds={dt:.1f} MB/s={mb/dt:.2f} s/file={dt/len(files):.3f} rows={rows} doc_errors={errs}")
