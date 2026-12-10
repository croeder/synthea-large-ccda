"""Print the size distribution of the C-CDA files in a directory."""
import sys, glob, os, statistics
sizes = sorted(os.path.getsize(f) / 1e6 for f in glob.glob(os.path.join(sys.argv[1], '*.xml')))
if not sizes:
    sys.exit('no xml files found')
print(f"{len(sizes)} files, total {sum(sizes):.1f} MB, median {statistics.median(sizes):.1f} MB, max {sizes[-1]:.1f} MB")
for cut in (1, 5, 10, 20):
    print(f"  >= {cut:>2} MB: {sum(s >= cut for s in sizes)}")
