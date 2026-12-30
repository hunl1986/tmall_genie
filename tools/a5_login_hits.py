import logging, zipfile, io, re, sys
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX
p=r"G:\智能家居集成\天猫精灵\天猫精灵.apk"
z=zipfile.ZipFile(p)
targets=('Lcom/ali/user/mobile','Lcom/alibaba/ailabs/tg/login','Lcom/taobao/mtop')
dexes=[]
for n in z.namelist():
    if n.endswith('.dex'):
        dexes.append((n, DEX(z.read(n))))
print("loaded")
want_sms='mtop.taobao.mloginService.smsLogin'
want_send='mtop.taobao.mloginService.smsSend'
hits=[]
for n,d in dexes:
    for c in d.get_classes():
        cn=c.get_name()
        if not cn.startswith(tuple(targets)): continue
        for m in c.get_methods():
            try:
                ins=list(m.get_instructions())
            except Exception:
                continue
            strs=[]
            for i in ins:
                try:
                    if i.get_name()=='const-string':
                        strs.append(i.get_output())
                except Exception: pass
            if any(want_sms in s or want_send in s for s in strs):
                hits.append((cn,m.get_name(),m.get_descriptor(),strs))
print("hits",len(hits))
out=open(r"G:\智能家居集成\天猫精灵\tools\dump\login_hits.txt","w",encoding="utf-8")
for cn,mn,md,strs in hits:
    out.write(f"\n==== {cn} {mn}{md}\n")
    out.write("STRINGS: "+ " | ".join(s.strip('"') for s in strs[:200]) + "\n")
out.close()
print(open(r"G:\智能家居集成\天猫精灵\tools\dump\login_hits.txt",encoding="utf-8").read()[:3000])
