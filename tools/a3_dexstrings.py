import zipfile, re, os
p=r"G:\智能家居集成\天猫精灵\天猫精灵.apk"
out=r"G:\智能家居集成\天猫精灵\tools\dump\dex_strings.txt"
os.makedirs(os.path.dirname(out), exist_ok=True)
z=zipfile.ZipFile(p)
def uleb(b,i):
    r=0;s=0
    while True:
        x=b[i]; i+=1
        r |= (x&0x7f)<<s
        if not x&0x80: break
        s+=7
    return r,i
with open(out,'w',encoding='utf-8') as f:
    for name in sorted([n for n in z.namelist() if n.endswith('.dex')]):
        data=z.read(name)
        # parse string_ids
        string_ids_size=int.from_bytes(data[56:60],'little')
        string_ids_off=int.from_bytes(data[60:64],'little')
        for k in range(string_ids_size):
            off=int.from_bytes(data[string_ids_off+4*k:string_ids_off+4*k+4],'little')
            _,i=uleb(data,off)   # utf16 len
            j=i
            while data[j]!=0: j+=1
            try:
                s=data[i:j].decode('utf-8','replace')
            except Exception:
                continue
            if len(s)>=4:
                f.write(s+"\n")
print("ok", os.path.getsize(out))
