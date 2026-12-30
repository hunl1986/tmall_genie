import logging, zipfile, os, sys, json
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX

APK = r"G:\智能家居集成\天猫精灵\天猫精灵.apk"
OUT = r"G:\智能家居集成\天猫精灵\tools\dump\xref"
os.makedirs(OUT, exist_ok=True)

targets = sys.argv[1:]
if not targets:
    print("need targets")
    sys.exit(1)

z = zipfile.ZipFile(APK)
dexnames = sorted([n for n in z.namelist() if n.endswith('.dex')])
hits = {}
total = 0
for n in dexnames:
    d = DEX(z.read(n))
    for c in d.get_classes():
        cn = c.get_name()
        for m in c.get_methods():
            try:
                ins = list(m.get_instructions())
            except Exception:
                continue
            strs = []
            hit = False
            for i in ins:
                nm = i.get_name()
                if nm.startswith('const-string'):
                    try:
                        s = i.get_output()
                    except Exception:
                        continue
                    s2 = s.strip('"')
                    strs.append(s2)
                    for t in targets:
                        if t in s2:
                            hit = True
            if hit:
                key = "%s->%s%s" % (cn, m.get_name(), m.get_descriptor())
                hits[key] = strs
    print("scanned", n, "classes so far", len(hits), flush=True)

with open(os.path.join(OUT, "hits_%s.json" % "_".join(t.replace('.', '_') for t in targets)[:80]), "w", encoding="utf-8") as f:
    json.dump(hits, f, ensure_ascii=False, indent=1)
print("total hits", len(hits))
for k, v in list(hits.items())[:200]:
    print("\n==", k)
    print("   ", " | ".join(v[:60]))
