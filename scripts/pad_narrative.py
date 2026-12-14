"""Enlarge the human-readable narrative (<section>/<text>) of Synthea C-CDA files
until it makes up a target share of each file.

Synthea writes narrative tables, but they are about 15% of each file; documents from
EHRs often carry far more, up to roughly half of the file. This script appends to each
section's <text> extra tables made by cloning that section's own narrative rows (with ID
attributes removed, so entry references still resolve to the originals), spreading the
added bytes across sections in proportion to their existing narrative. Coded entries are
untouched.

usage: python3 pad_narrative.py <in_dir> <out_dir> [--share 0.5]
"""
import argparse, copy, glob, os
from lxml import etree

NS = {'h': 'urn:hl7-org:v3'}
H = '{urn:hl7-org:v3}'

ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('dst')
ap.add_argument('--share', type=float, default=0.5, help='target narrative share of the file, 0-1')
a = ap.parse_args()
os.makedirs(a.dst, exist_ok=True)


def size(el):
    return len(etree.tostring(el))


def strip_ids(el):
    for e in el.iter():
        if 'ID' in e.attrib:
            del e.attrib['ID']
    return el


before = after = narr_before = narr_after = 0
for f in sorted(glob.glob(os.path.join(a.src, '*.xml'))):
    tree = etree.parse(f)
    texts = tree.xpath('//h:section/h:text', namespaces=NS)
    total = size(tree.getroot())
    narr = sum(size(t) for t in texts)
    before += total; narr_before += narr
    # extra bytes E so that (narr + E) / (total + E) = share
    extra = max(0.0, (a.share * total - narr) / (1 - a.share)) if a.share < 1 else 0.0
    # a cloned row serialized on its own repeats the namespace declarations; subtract them
    ns_overhead = size(etree.Element(H + 'tr', nsmap=tree.getroot().nsmap)) - len(b'<tr/>')
    paddable = [t for t in texts if t.xpath('.//h:tr', namespaces=NS)]
    base = sum(size(t) for t in paddable)
    for t in paddable:
        rows = t.xpath('.//h:tr', namespaces=NS)
        want = extra * size(t) / base
        table = etree.SubElement(t, H + 'table', border='1', width='100%')
        etree.SubElement(etree.SubElement(table, H + 'caption'), H + 'content').text = 'Detail (repeated for size)'
        tbody = etree.SubElement(table, H + 'tbody')
        added, i = 0, 0
        while added < want:
            r = strip_ids(copy.deepcopy(rows[i % len(rows)]))
            tbody.append(r)
            added += size(r) - ns_overhead
            i += 1
    out = os.path.join(a.dst, os.path.basename(f))
    tree.write(out, xml_declaration=True, encoding='UTF-8')
    t2 = etree.parse(out)
    after += size(t2.getroot())
    narr_after += sum(size(t) for t in t2.xpath('//h:section/h:text', namespaces=NS))

print(f"narrative {narr_before/1e6:.1f} of {before/1e6:.1f} MB ({100*narr_before/max(before,1):.0f}%) -> "
      f"{narr_after/1e6:.1f} of {after/1e6:.1f} MB ({100*narr_after/max(after,1):.0f}%)")
