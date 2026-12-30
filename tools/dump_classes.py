import logging, zipfile, os, sys, json
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX

APK = r"G:\智能家居集成\天猫精灵\天猫精灵.apk"
OUT = r"G:\智能家居集成\天猫精灵\tools\dump\classes"
os.makedirs(OUT, exist_ok=True)

PKGS = sys.argv[1:]

z = zipfile.ZipFile(APK)
dexnames = [n for n in z.namelist() if n.endswith('.dex')]
written = 0
index = []
for n in dexnames:
    d = DEX(z.read(n))
    for c in d.get_classes():
        cn = c.get_name()
        plain = cn[1:-1].replace('/', '.')
        if not any(plain.startswith(p) for p in PKGS):
            continue
        fname = os.path.join(OUT, plain + '.smali.txt')
        with open(fname, 'w', encoding='utf-8') as f:
            f.write("CLASS " + cn + "\nSUPER " + str(c.get_superclassname()) + "\n")
            f.write("INTERFACES " + str(c.get_interfaces()) + "\n")
            f.write("\n--- FIELDS ---\n")
            for fl in c.get_fields():
                f.write("%s : %s  (%s)\n" % (fl.get_name(), fl.get_descriptor(), fl.get_access_flags_string()))
            f.write("\n--- METHODS ---\n")
            for m in c.get_methods():
                f.write("\n### %s%s  flags=%s\n" % (m.get_name(), m.get_descriptor(), m.get_access_flags_string()))
                try:
                    for i in m.get_instructions():
                        f.write("  %s %s\n" % (i.get_name(), i.get_output()))
                except Exception as e:
                    f.write("  ERR %s\n" % e)
        index.append(plain)
        written += 1
print("written", written)
