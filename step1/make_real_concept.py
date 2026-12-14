"""Real-domain CONCEPT.csv subset for the codes found in the input dirs.
Reads a slim concept extract (concept_id, domain_id, vocabulary_id, standard_concept, concept_code, invalid_reason).
Non-standard concepts are written as standard with their own domain, because no CONCEPT_RELATIONSHIP is available.
usage: make_real_concept.py slim.tsv out.csv dir..."""
import sys, glob
from lxml import etree
VOC = {'2.16.840.1.113883.6.96':'SNOMED','2.16.840.1.113883.6.88':'RxNorm','2.16.840.1.113883.6.1':'LOINC',
       '2.16.840.1.113883.6.90':'ICD10CM','2.16.840.1.113883.6.103':'ICD9CM','2.16.840.1.113883.6.12':'CPT4',
       '2.16.840.1.113883.6.14':'HCPCS','2.16.840.1.113883.12.292':'CVX'}
want = set()
for d in sys.argv[3:]:
    for f in glob.glob(d + '/**/*.xml', recursive=True):
        try:
            for el in etree.parse(f).iter():
                c, s = el.get('code'), el.get('codeSystem')
                if c and s in VOC: want.add((VOC[s], c))
        except Exception: pass
found = {}
for line in open(sys.argv[1]):
    p = line.rstrip('\r\n').split('\t') + ['']; cid, dom, voc, std, code, inv = p[:6]
    if (voc, code) in want and not inv:
        found[(voc, code)] = (cid, dom, std)
with open(sys.argv[2], 'w') as out:
    out.write('concept_id\tconcept_name\tdomain_id\tvocabulary_id\tconcept_class_id\tstandard_concept\tconcept_code\tvalid_start_date\tvalid_end_date\tinvalid_reason\n')
    for (voc, code), (cid, dom, std) in sorted(found.items()):
        out.write(f'{cid}\t{voc} {code}\t{dom}\t{voc}\tX\tS\t{code}\t19700101\t20991231\t\n')
from collections import Counter
print(f"{len(want)} codes in inputs, {len(found)} found in CONCEPT;", dict(Counter(d for _, d, _ in found.values())))
missing = Counter(v for v, c in want - set(found)); print('not found by vocabulary:', dict(missing))
