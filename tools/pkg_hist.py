import logging, zipfile, collections, sys
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX
z = zipfile.ZipFile(r"G:\智能家居集成\天猫精灵\天猫精灵.apk")
cnt = collections.Counter()
for n in z.namelist():
    if not n.endswith('.dex'):
        continue
    d = DEX(z.read(n))
    for c in d.get_classes():
        cn = c.get_name()
        if cn.startswith('L'):
            parts = cn[1:].split('/')
            depth = 3 if len(parts) > 3 else len(parts)
            cnt['/'.join(parts[:depth])] += 1
for k, v in cnt.most_common(80):
    print(v, k)
