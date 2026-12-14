"""Shared setup for the step-1 benchmarks: load the conversion package, build the
concept maps, convert one document.

Maps come from a CONCEPT.csv (tab-separated, OMOP layout) when one is given, so
routing by domain follows the real vocabulary; codes not in it stay unmapped. With no
CONCEPT.csv the maps are synthetic, with domains guessed by code system."""
import glob, os, re, sys, types
from collections import defaultdict

DOC_RE = re.compile(r'(<ClinicalDocument.*?</ClinicalDocument>)', re.DOTALL)
V2O = {'SNOMED': '2.16.840.1.113883.6.96', 'RxNorm': '2.16.840.1.113883.6.88', 'LOINC': '2.16.840.1.113883.6.1',
       'ICD10CM': '2.16.840.1.113883.6.90', 'ICD9CM': '2.16.840.1.113883.6.103', 'CPT4': '2.16.840.1.113883.6.12',
       'HCPCS': '2.16.840.1.113883.6.14', 'CVX': '2.16.840.1.113883.12.292'}
GUESS = {'2.16.840.1.113883.6.1': 'Measurement', '2.16.840.1.113883.6.96': 'Condition',
         '2.16.840.1.113883.6.88': 'Drug', '2.16.840.1.113883.6.12': 'Procedure',
         '2.16.840.1.113883.6.90': 'Condition', '2.16.840.1.113883.12.292': 'Drug'}

_LD = None


def load_package(src):
    """Import layer_datasets from the conversion package's src folder, without Foundry."""
    global _LD
    if _LD is None:
        ft = types.ModuleType('foundry.transforms'); ft.Dataset = object
        sys.modules.setdefault('foundry', types.ModuleType('foundry'))
        sys.modules.setdefault('foundry.transforms', ft)
        if src not in sys.path:
            sys.path.insert(0, src)
        import logging
        logging.disable(logging.WARNING)
        try:                                   # before the April 2026 rename
            from prototype_2 import layer_datasets
        except ModuleNotFoundError:            # after it: src/ccda_to_omop
            from ccda_to_omop import layer_datasets
        _LD = layer_datasets
    return _LD


def config_domains(src):
    """Map each config name to its OMOP domain (expected_domain_id), so records can be
    grouped by OMOP table rather than by config."""
    load_package(src)
    try:
        from prototype_2 import metadata
    except ModuleNotFoundError:
        from ccda_to_omop import metadata
    return {k: v.get('root', {}).get('expected_domain_id') or k for k, v in metadata.get_meta_dict().items()}


def list_files(xml_dir):
    return sorted(glob.glob(os.path.join(xml_dir, '**', '*.xml'), recursive=True))


def build_maps(files, concept=None):
    """Return (codemap, visitmap, valueset, mspi, partner) dicts for these files."""
    from lxml import etree
    codes = set()
    for f in files:
        try:
            for el in etree.parse(f).iter():
                c, s = el.get('code'), el.get('codeSystem')
                if c and s:
                    codes.add((s, c))
        except Exception:
            pass
    real = None
    if concept:
        real = {}
        for line in open(concept):
            p = line.rstrip('\r\n').split('\t')
            if p[0] == 'concept_id' or len(p) < 7 or p[3] not in V2O:
                continue
            real[(V2O[p[3]], p[6])] = (int(p[0]), p[2])
    cm, vs, vm = defaultdict(list), defaultdict(list), defaultdict(list)
    for i, (s, c) in enumerate(sorted(codes), start=1000000):
        d = GUESS.get(s, 'Observation')
        if real is not None:
            if (s, c) not in real:
                continue
            i, d = real[(s, c)]
        cm[(s, c)].append({'source_concept_id': i, 'target_domain_id': d, 'target_concept_id': i})
        vs[(s, c)].append({'source_concept_id': None, 'target_domain_id': d, 'target_concept_id': str(i)})
        vm[(s, c)].append({'source_concept_id': None, 'target_domain_id': 'Visit', 'target_concept_id': str(i)})
    # The package checks for these three entries before it converts anything.
    cm[('2.16.840.1.113883.6.96', '608837004')] = [{'source_concept_id': 1, 'target_domain_id': 'Drug', 'target_concept_id': 1340204}]
    vs[('2.16.840.1.113883.6.238', '2106-3')] = [{'source_concept_id': None, 'target_domain_id': 'Race', 'target_concept_id': '8527'}]
    vm[('2.16.840.1.113883.6.259', '1026-4')] = [{'source_concept_id': None, 'target_domain_id': 'Visit', 'target_concept_id': '9201'}]
    mspi = {f: 'm' + str(i) for i, f in enumerate(files)}
    partner = {f: 1 for f in files}
    return dict(cm), dict(vm), dict(vs), mspi, partner


def convert_text(LD, text, path, maps):
    """Yield (config_name, record_dict) for every record in every document in text."""
    cm, vm, vs, mspi, partner = maps
    for m in DOC_RE.finditer(text):
        try:
            d = LD.process_string_to_dict(m.group(1), path, False, cm, vm, vs, mspi, partner)
        except Exception:
            continue
        for cfg, recs in d.items():
            for r in recs or []:
                yield cfg, r


def read_text(path):
    with open(path, 'rb') as f:
        return f.read().decode('utf-8', 'replace')
