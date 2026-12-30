import json, time, hashlib, urllib.parse, urllib.request, http.cookiejar, sys

APPKEY = "23699722"
GW = "https://acs.m.taobao.com/gw/{api}/{v}/"
UA = ("Mozilla/5.0 (Linux; U; Android 13; zh-CN; PGZ110 Build/TP1A.220905.001) AppleWebKit/533.1 "
      "(KHTML, like Gecko) Version/4.0 UCBrowser/15.0.0.1201 U3/0.8.0 Mobile Safari/533.1 AliApp(TmallGenie/8.28.0)")

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def token():
    for c in cj:
        if c.name == "_m_h5_tk":
            return c.value.split("_")[0]
    return ""


def call(api, v="1.0", data=None, extra=None, method="GET"):
    t = str(int(time.time() * 1000))
    tk = token()
    d = json.dumps(data, separators=(",", ":"), ensure_ascii=False) if data is not None else "{}"
    sign = hashlib.md5(f"{tk}&{t}&{APPKEY}&{d}".encode()).hexdigest()
    q = {
        "jsv": "2.7.0",
        "appKey": APPKEY,
        "t": t,
        "sign": sign,
        "api": api,
        "v": v,
        "type": "originaljson",
        "dataType": "json",
        "H5Request": "true",
        "AntiCreep": "true",
        "AntiFlood": "true",
    }
    if extra:
        q.update(extra)
    url = GW.format(api=api, v=v) + "?" + urllib.parse.urlencode(q)
    body = None
    if method == "POST":
        body = urllib.parse.urlencode({"data": d}).encode()
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("User-Agent", UA)
    req.add_header("Referer", "https://market.m.taobao.com/")
    req.add_header("Origin", "https://market.m.taobao.com")
    if method == "POST":
        req.add_header("Content-Type", "application/x-www-form-urlencoded;charset=UTF-8")
    try:
        r = opener.open(req, timeout=25)
        raw = r.read().decode("utf-8", "replace")
        return r.status, raw
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


print("=== step1 getTimestamp ===")
s, b = call("mtop.common.getTimestamp")
print(s, b[:400])

print("=== step2 probe getUserDeviceList (expect TOKEN_EMPTY) ===")
s, b = call("mtop.alibaba.aicloud.iot.getUserDeviceList", data={"authInfo": "{}"})
print(s, b[:600])
print("cookies:", [(c.name, c.value[:40]) for c in cj])

print("=== step3 retry with token ===")
s, b = call("mtop.alibaba.aicloud.iot.getUserDeviceList", data={"authInfo": "{}"})
print(s, b[:600])
