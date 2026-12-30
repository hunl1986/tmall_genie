import json, time, hashlib, base64, urllib.parse, urllib.request, http.cookiejar

APPKEY = "23699722"
UA = ("Mozilla/5.0 (Linux; Android 13; zh-CN; PGZ110 Build/TP1A.220905.001; wv) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Version/4.0 Chrome/110.0.5481.154 Mobile Safari/537.36 AliApp(TmallGenie/8.28.0)")
H5 = "https://h5api.m.taobao.com/h5/{api}/{v}/"

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def token(cookiejar=None):
    for c in (cookiejar or cj):
        if c.name == "_m_h5_tk":
            return c.value.split("_")[0]
    return ""


def call(api, v="1.0", data=None, appkey=APPKEY, method="GET"):
    t = str(int(time.time() * 1000))
    tk = token()
    d = json.dumps(data, separators=(",", ":"), ensure_ascii=False) if data is not None else "{}"
    sign = hashlib.md5(f"{tk}&{t}&{appkey}&{d}".encode()).hexdigest()
    q = {"jsv": "2.5.1", "appKey": appkey, "t": t, "sign": sign, "api": api, "v": v,
         "type": "originaljson", "dataType": "json", "H5Request": "true"}
    if method == "POST":
        q["data"] = d
    else:
        q["data"] = d
    url = H5.format(api=api, v=v) + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, method=method)
    req.add_header("User-Agent", UA)
    req.add_header("Referer", "https://h5.m.taobao.com/")
    try:
        r = opener.open(req, timeout=25)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


for api, data in [
    ("mtop.taobao.countryservice.country.get", {"ext": "{}"}),
    ("mtop.alibaba.aicloud.auth.getAuthInfo", {"tbId": "", "nick": "", "utdId": "x", "bizType": "AILABS", "appType": "ANDROID"}),
    ("mtop.alibaba.aicloud.iot.getUserDeviceList", {"authInfo": "{}"}),
]:
    s, b = call(api, data=data)
    print("==", api, s, b.replace("\n", " ")[:300])
    print("   cookies:", [(c.name, c.value[:40]) for c in cj])
    s, b = call(api, data=data)
    print("   retry:", s, b.replace("\n", " ")[:300])
    print("   cookies:", [(c.name, c.value[:40]) for c in cj])
