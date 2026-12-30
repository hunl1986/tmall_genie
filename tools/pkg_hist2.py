import logging, zipfile, collections, sys
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX
prefix = sys.argv[1]
depth = int(sys.argv[2]) if len(sys.argv) > 2 else 4
z = zipfile.ZipFile(r"G:\智能家居集成\天猫精灵\天猫精灵.apk")
cnt = collections.Counter()
for n in z.namelist():
    if not n.endswith('.dex'):
        continue
    d = DEX(z.read(n))
    for c in d.get_classes():
        cn = c.get_name()
        if not cn.startswith('L' + prefix):
            continue
        parts = cn[1:].split('/')
        d2 = min(depth, len(parts))
        cnt['/'.join(parts[:d2])] += 1
for k, v in cnt.most_common(120):
    print(v, k)
