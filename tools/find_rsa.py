import logging,zipfile
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX
z=zipfile.ZipFile(r"G:\智能家居集成\天猫精灵\天猫精灵.apk")
names=[]
for n in z.namelist():
    if not n.endswith('.dex'): continue
    d=DEX(z.read(n))
    for c in d.get_classes():
        cn=c.get_name()
        if 'login4android' in cn and ('Rsa' in cn or 'RSA' in cn or 'Security' in cn or 'Pwd' in cn or 'Encrypt' in cn):
            names.append(cn)
print(len(names))
for x in names[:40]: print(x)
