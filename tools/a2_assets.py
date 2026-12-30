import zipfile, os, re, json, sys
p=r"G:\智能家居集成\天猫精灵\天猫精灵.apk"
out=r"G:\智能家居集成\天猫精灵\tools\dump"
os.makedirs(out, exist_ok=True)
z=zipfile.ZipFile(p)
# extract assets list & interesting text files
texts=[]
for n in z.namelist():
    if n.startswith('assets/') or n.startswith('res/raw'):
        texts.append(n)
print("assets count", len(texts))
for n in texts:
    if n.endswith('/'): continue
    if re.search(r'\.(json|xml|txt|properties|cfg|ini|conf|js|html|yml|yaml)$', n, re.I) or '.' not in os.path.basename(n):
        try:
            data=z.read(n)
        except Exception as e:
            continue
        if len(data) < 2_000_000:
            try:
                txt=data.decode('utf-8')
                s=open(os.path.join(out,'assets_index.txt'),'a',encoding='utf-8')
                s.write("\n===== "+n+" =====\n"+txt[:200000]+"\n")
                s.close()
            except Exception:
                pass
print("done assets")
