import json, time, hashlib, base64, urllib.parse, urllib.request, http.cookiejar

APPKEY = "23699722"
TTID = "23699722@baichuan_android_8.28.0"
UTDID = "AkQm9zXk1pADAKU7aXhZgY1c"
UA = ("Mozilla/5.0 (Linux; U; Android 13; zh-CN; PGZ110 Build/TP1A.220905.001) AppleWebKit/533.1 "
      "(KHTML, like Gecko) Version/4.0 UCBrowser/15.0.0.1201 U3/0.8.0 Mobile Safari/533.1 AliApp(TmallGenie/8.28.0)")
GW = "https://acs.m.taobao.com/gw/{api}/{v}/"

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def token():
    for c in cj:
        if c.name == "_m_h5_tk":
            return c.value.split("_")[0]
    return ""


def call(api, v="1.0", data=None, method="POST", extra_headers=None):
    t = str(int(time.time() * 1000))
    tk = token()
    d = json.dumps(data, separators=(",", ":"), ensure_ascii=False) if data is not None else "{}"
    sign = hashlib.md5(f"{tk}&{t}&{APPKEY}&{d}".encode()).hexdigest()
    q = {
        "jsv": "2.7.0", "appKey": APPKEY, "t": t, "sign": sign, "api": api, "v": v,
        "type": "originaljson", "dataType": "json", "H5Request": "true",
        "AntiCreep": "true", "AntiFlood": "true",
    }
    url = GW.format(api=api, v=v) + "?" + urllib.parse.urlencode(q)
    body = urllib.parse.urlencode({"data": d}).encode()
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("User-Agent", UA)
    req.add_header("Referer", "https://market.m.taobao.com/")
    req.add_header("Origin", "https://market.m.taobao.com")
    req.add_header("Content-Type", "application/x-www-form-urlencoded;charset=UTF-8")
    req.add_header("x-appkey", APPKEY)
    req.add_header("x-ttid", TTID)
    req.add_header("x-devid", UTDID)
    req.add_header("x-pv", "6.3")
    req.add_header("x-ua", base64.b64encode(UA.encode()).decode())
    req.add_header("m-pv", "1.0")
    req.add_header("x-features", "27")
    req.add_header("x-nettype", "WIFI")
    req.add_header("x-utdid", UTDID)
    if extra_headers:
        for k, v2 in extra_headers.items():
            req.add_header(k, v2)
    try:
        r = opener.open(req, timeout=25)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


print("=== probe getUserDeviceList ===")
s, b = call("mtop.alibaba.aicloud.iot.getUserDeviceList", data={"authInfo": "{}"})
print(s, b[:500])
print("cookies:", [(c.name, c.value[:50]) for c in cj])
print("=== retry ===")
s, b = call("mtop.alibaba.aicloud.iot.getUserDeviceList", data={"authInfo": "{}"})
print(s, b[:500])
print("cookies:", [(c.name, c.value[:50]) for c in cj])
