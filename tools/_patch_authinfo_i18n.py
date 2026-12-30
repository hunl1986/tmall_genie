"""给 verify/manual/authinfo 三个步骤补文案（中/英）。"""
import collections
import io
import json

AUTHINFO_DESC_ZH = (
    "天猫精灵的 IoT 凭据（authInfo）只对 App 网关开放，网页端网关不给，所以"
    "用手机 App 抓包取一次是最稳的办法：\n\n"
    "1. 手机与电脑连同一 WiFi，电脑跑抓包代理（mitmproxy / Charles / HttpCanary 都行），"
    "手机 WiFi 代理指向电脑；\n"
    "2. 手机上打开天猫精灵 App →「精灵家」→ 全部设备，让它刷新一次；\n"
    "3. 抓包工具里找 `mtop.alibaba.aicloud.auth.getAuthInfo` 这个请求，复制**响应**里的 "
    "`data.model`（整段 JSON 对象）；\n"
    "4. 粘贴到下面（连同 {} 一起），填 {mobile} 提交。\n\n"
    "放进来的可以是 data.model、整个响应 JSON 或 data 对象，集成会自动取里层；"
    "凭据过期后在这里重新贴一次即可，已添加的设备不会丢。"
)
AUTHINFO_DESC_EN = (
    "Tmall Genie IoT credentials (authInfo) are only issued to the app gateway, not to the "
    "web gateway, so capture it once from the phone app:\n\n"
    "1. Phone and PC on the same Wi-Fi, run a capture proxy (mitmproxy / Charles / HttpCanary) "
    "on the PC and point the phone Wi-Fi proxy at it;\n"
    "2. In the Tmall Genie app open the device list so it refreshes;\n"
    "3. Find the request `mtop.alibaba.aicloud.auth.getAuthInfo` and copy `data.model` from the "
    "**response** (the whole JSON object);\n"
    "4. Paste it below (keep the braces) with {mobile} and submit.\n\n"
    "The whole response, `data`, or `data.model` all work. When it expires, paste a new one in "
    "the entry options; existing devices stay."
)
DATA_ZH = {
    "mobile": "手机号码",
    "authinfo_text": "authInfo（data.model）",
    "use_import": "改用 Cookie / authInfo 导入",
    "use_cookie": "改用 Cookie 导入登录态",
    "use_authinfo": "改用 authInfo 导入",
    "verified": "已完成验证",
    "code": "短信验证码",
    "password": "账号密码（可选）",
}
DATA_EN = {
    "mobile": "Mobile number",
    "authinfo_text": "authInfo (data.model)",
    "use_import": "Import cookie / authInfo instead",
    "use_cookie": "Use cookie instead",
    "use_authinfo": "Use authInfo instead",
    "verified": "Verification done",
    "code": "SMS code",
    "password": "Password (optional)",
}

MANUAL_ZH = {
    "title": "手动导入登录凭据",
    "description": "两种方式任选：Cookie 走网页登录态（能拿到设备列表但可能拿不到 IoT 凭据）；authInfo 是 App 抓包得到的凭据（最稳）。",
    "menu_options": {"cookie": "导入淘宝 Cookie", "authinfo": "粘贴 authInfo"},
}
MANUAL_EN = {
    "title": "Import credentials manually",
    "description": "Cookie reuses your web login; authInfo comes from the app capture and is the most reliable.",
    "menu_options": {"cookie": "Import Taobao cookie", "authinfo": "Paste authInfo"},
}

ERR_ZH = {"invalid_auth_info": "authInfo 不可用：请确认粘贴的是 getAuthInfo 响应的 data.model"}
ERR_EN = {"invalid_auth_info": "authInfo not usable: paste data.model from the getAuthInfo response"}

files = {
    "custom_components/tmall_genie/strings.json": ("zh", DATA_ZH, MANUAL_ZH, AUTHINFO_DESC_ZH, ERR_ZH),
    "custom_components/tmall_genie/translations/zh-Hans.json": ("zh", DATA_ZH, MANUAL_ZH, AUTHINFO_DESC_ZH, ERR_ZH),
    "custom_components/tmall_genie/translations/zh-CN.json": ("zh", DATA_ZH, MANUAL_ZH, AUTHINFO_DESC_ZH, ERR_ZH),
    "custom_components/tmall_genie/translations/en.json": ("en", DATA_EN, MANUAL_EN, AUTHINFO_DESC_EN, ERR_EN),
}

for path, (_, data, manual, auth_desc, errs) in files.items():
    with io.open(path, encoding="utf-8") as f:
        doc = json.load(f, object_pairs_hook=collections.OrderedDict)
    cfg = doc.setdefault("config", collections.OrderedDict())
    steps = cfg.setdefault("step", collections.OrderedDict())
    errors = cfg.setdefault("error", collections.OrderedDict())

    # 登录屏：加「改用导入」开关
    steps["user"]["data"] = collections.OrderedDict(data)
    # 风控屏
    steps["verify"]["data"] = collections.OrderedDict(
        {k: data[k] for k in ("use_cookie", "use_authinfo", "verified", "code", "password")}
    )
    # 手动导入菜单
    steps["manual"] = collections.OrderedDict(manual)
    # authInfo 屏
    steps["authinfo"] = collections.OrderedDict(
        {
            "title": "粘贴 authInfo" if auth_desc is AUTHINFO_DESC_ZH else "Paste authInfo",
            "description": auth_desc,
            "data": collections.OrderedDict(
                {"mobile": data["mobile"], "authinfo_text": data["authinfo_text"]}
            ),
        }
    )
    errors.update(errs)

    # 选项流程的菜单与 authInfo 屏
    opt = doc.setdefault("options", collections.OrderedDict())
    osteps = opt.setdefault("step", collections.OrderedDict())
    init = osteps.setdefault("init", collections.OrderedDict())
    init["menu_options"] = collections.OrderedDict(
        {
            "settings": "常规设置" if data is DATA_ZH else "Settings",
            "devices": "增删设备" if data is DATA_ZH else "Select devices",
            "relogin": "重新登录" if data is DATA_ZH else "Re-login",
            "authinfo": "更新 authInfo" if data is DATA_ZH else "Update authInfo",
        }
    )
    osteps["authinfo"] = collections.OrderedDict(
        {
            "title": "更新 authInfo" if data is DATA_ZH else "Update authInfo",
            "description": auth_desc,
            "data": collections.OrderedDict({"authinfo_text": data["authinfo_text"]}),
        }
    )
    opt.setdefault("error", collections.OrderedDict()).update(errs)

    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("updated", path)
