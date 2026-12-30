import logging,sys,zipfile
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX
from androguard.decompiler.decompiler import DecompilerDAD
p=r"G:\智能家居集成\天猫精灵\天猫精灵.apk"
z=zipfile.ZipFile(p)
target="Lcom/ali/user/mobile/data/LoginComponent;"
found=None
for n in z.namelist():
    if not n.endswith('.dex'): continue
    d=DEX(z.read(n))
    for c in d.get_classes():
        if c.get_name()==target:
            found=(d,c); break
    if found: break
d,c=found
print("class",c.get_name(),"methods",len(list(c.get_methods())))
out=open(r"G:\智能家居集成\天猫精灵\tools\dump\LoginComponent.txt","w",encoding="utf-8")
for m in c.get_methods():
    out.write("\n\n######## "+m.get_name()+m.get_descriptor()+"\n")
    try:
        for i in m.get_instructions():
            out.write(i.get_name()+" "+i.get_output()+"\n")
    except Exception as e:
        out.write("ERR "+str(e)+"\n")
out.close()
print("written")
