"""Concatenate several C-CDA documents into one file, the multi-document shape
the CLAD production transform handles (it loops over <ClinicalDocument> matches per file).
usage: python3 combine_docs.py <in_dir> <out_dir> <docs_per_file>"""
import sys, os, glob, re
src, dst, k = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(dst, exist_ok=True)
decl = re.compile(rb'^\s*<\?xml[^>]*\?>\s*')
files = sorted(glob.glob(os.path.join(src, '*.xml')))
for i in range(0, len(files), k):
    with open(os.path.join(dst, f'combined_{i // k:05d}.xml'), 'wb') as out:
        for f in files[i:i + k]:
            out.write(decl.sub(b'', open(f, 'rb').read()))
            out.write(b'\n')
print(f"wrote {(len(files) + k - 1) // k} files to {dst}")
