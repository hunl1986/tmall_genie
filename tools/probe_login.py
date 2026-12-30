import json, time, hashlib, base64, urllib.parse, urllib.request, http.cookiejar

APPKEY = "23699722"
TTID = "23699722@baichuan_android_8.28.0"
UTDID = "AkQm9zXk1pADAKU7aXhZgY1c"
UA = ("Mozilla/5.0 (Linux; Android 13; zh-CN; PGZ110 Build/TP1A.220905.001; wv) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Version/4.0 Chrome/110.0.5481.154 Mobile Safari/537.36 AliApp(TmallGenie/8.28.0)")
H5 = "https://h5api.m.taobao.com/h5/{api}/{v}/"
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def token():
    for c in cj:
        if c.name == "_m_h5_tk":
            return c.value.split("_")[0]
    return ""


def call(api, v="1.0", data=None, method="GET"):
    t = str(int(time.time() * 1000))
    d = json.dumps(data, separators=(",", ":"), ensure_ascii=False) if data is not None else "{}"
    sign = hashlib.md5(f"{token()}&{t}&{APPKEY}&{d}".encode()).hexdigest()
    q = {"jsv": "2.5.1", "appKey": APPKEY, "t": t, "sign": sign, "api": api, "v": v,
         "type": "originaljson", "dataType": "json", "H5Request": "true", "data": d}
    url = H5.format(api=api, v=v) + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, method=method)
    req.add_header("User-Agent", UA)
    req.add_header("Referer", "https://h5.m.taobao.com/")
    try:
        r = opener.open(req, timeout=25)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


ext = json.dumps({"apiVersion": "2.0", "deviceName": "PGZ110"}, separators=(",", ":"))
login = {"loginId": "10690000000", "countryCode": "86", "phoneCode": "86", "appName": APPKEY,
         "appVersion": "8.28.0", "deviceId": UTDID, "utdid": UTDID, "ttid": TTID, "site": 0, "locale": "zh_CN"}
payload = {"ext": ext, "loginInfo": json.dumps(login, separators=(",", ":")), "riskControlInfo": "{}"}
for attempt in (1, 2):
    s, b = call("mtop.taobao.mloginService.smsSend", data=payload)
    print("== attempt", attempt, s, b.replace("\n", " ")[:500])
    print("   cookies:", [(c.name, c.value[:40]) for c in cj])

payload2 = {"ext": ext, "loginInfo": json.dumps({"loginId": "10690000000", "password": "x", "pwdEncrypted": False}, separators=(",", ":")), "riskControlInfo": "{}"}
s, b = call("mtop.taobao.commonuse.mloginService.login", data=payload2)
print("== password:", s, b.replace("\n", " ")[:500])
