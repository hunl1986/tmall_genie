import json, time, hashlib, base64, urllib.parse, urllib.request, http.cookiejar, uuid
exec(open(r"G:\智能家居集成\天猫精灵\tools\probe_mtop2.py").read().split("print(\"=== probe")[0])

tests = []
def show(label, api, data, method="POST", hdrs=None, params=None):
    global GW
    print("=== ", label, api)
    s, b = call2(api, data=data, method=method, hdrs=hdrs, params=params)
    print(s, b.replace("\n", " ")[:400])
    print("cookies:", [(c.name, c.value[:30]) for c in cj])


def call2(api, v="1.0", data=None, method="POST", hdrs=None, params=None):
    t = str(int(time.time() * 1000))
    tk = token()
    d = json.dumps(data, separators=(",", ":"), ensure_ascii=False) if data is not None else "{}"
    sign = hashlib.md5(f"{tk}&{t}&{APPKEY}&{d}".encode()).hexdigest()
    q = {"jsv": "2.7.0", "appKey": APPKEY, "t": t, "sign": sign, "api": api, "v": v,
         "type": "originaljson", "dataType": "json", "H5Request": "true"}
    if params:
        q.update(params)
    url = GW.format(api=api, v=v) + "?" + urllib.parse.urlencode(q)
    body = urllib.parse.urlencode({"data": d}).encode()
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("User-Agent", UA)
    req.add_header("Referer", "https://market.m.taobao.com/")
    req.add_header("Content-Type", "application/x-www-form-urlencoded;charset=UTF-8")
    req.add_header("x-appkey", APPKEY)
    req.add_header("x-ttid", TTID)
    req.add_header("x-devid", UTDID)
    req.add_header("x-pv", "6.3")
    req.add_header("x-ua", base64.b64encode(UA.encode()).decode())
    req.add_header("m-pv", "1.0")
    req.add_header("x-features", "27")
    req.add_header("x-utdid", UTDID)
    if hdrs:
        for k, v2 in hdrs.items():
            req.add_header(k, v2)
    try:
        r = opener.open(req, timeout=25)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


show("country(public)", "mtop.taobao.countryservice.country.get", {"ext": "{}"})
show("getAuthInfo", "mtop.alibaba.aicloud.auth.getAuthInfo", {"tbId": "", "nick": "", "utdId": UTDID, "bizType": "AILABS", "appType": "ANDROID"})
show("listdevices", "mtop.alibaba.aicloud.user.listdevices", {"authInfo": "{}"})
show("getAllDevices", "mtop.alibaba.aicloud.iot.getAllDevices", {"authInfo": "{}", "appInfo": "{}", "deviceInfo": "{}", "params": "{}"})
