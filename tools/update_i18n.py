"""把 strings.json 与三份 translations 统一成「全中文 + 新登录流程」的版本。

用法：python tools\\update_i18n.py
可重复执行（幂等）。
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "tmall_genie"
FILES = ["strings.json", "translations/zh-Hans.json", "translations/zh-CN.json", "translations/en.json"]

USER_STEP = {
    "title": "添加天猫精灵账号",
    "description": (
        "选择登录方式。验证码登录与账号密码登录完全按天猫精灵 App 的流程走："
        "先输入手机号 → 天猫精灵下发短信 → 再填验证码。\n"
        "若淘宝风控拦下这次登录，下一页会给出处理办法；也可以直接粘贴设备令牌或导入淘宝 Cookie。"
    ),
    "menu_options": {
        "sms": "短信验证码登录",
        "password": "账号密码登录",
        "authinfo": "粘贴设备令牌（authInfo）",
        "cookie": "导入淘宝 Cookie",
    },
}

SMS_STEP = {
    "title": "短信验证码登录（第 1 步，共 2 步）",
    "description": "输入天猫精灵 App 登录用的手机号，提交后天猫精灵会下发 6 位短信验证码。\n当前手机号：{mobile}",
    "data": {"mobile": "手机号码"},
    "data_description": {"mobile": "11 位手机号，例如 13800138000"},
}

SMS_CODE_STEP = {
    "title": "短信验证码登录（第 2 步，共 2 步）",
    "description": (
        "验证码已下发到 {mobile}，把收到的 6 位数字填进来提交即可完成登录。\n"
        "没收到就返回上一步重新获取（验证码 5 分钟内有效）。"
    ),
    "data": {"code": "短信验证码"},
    "data_description": {"code": "手机收到的 6 位数字"},
}

PASSWORD_STEP = {
    "title": "账号密码登录",
    "description": (
        "手机号 + 淘宝登录密码。密码按 App 的做法 RSA 加密后提交，不会明文保存。\n"
        "当前手机号：{mobile}"
    ),
    "data": {"mobile": "手机号码", "password": "登录密码"},
    "data_description": {"mobile": "11 位手机号", "password": "淘宝 / 天猫精灵账号的登录密码"},
}

AUTHINFO_STEP = {
    "title": "粘贴设备令牌（authInfo）",
    "description": (
        "为什么要这一步：淘宝登录只说明「你是谁」，天猫精灵的设备接口还需要一份 IoT 令牌 authInfo。"
        "该令牌由官方 App 内的 getAuthInfo 接口签发，网页 / 服务器侧调用会被判为「未授权入口」"
        "（FAIL_SYS_UNAUTHORIZED_ENTRANCE），因此只能从 App 取一次、之后长期复用。\n\n"
        "取法（任选一种）：\n"
        "1）模拟器（推荐，本项目自带脚本）：雷电模拟器装天猫精灵并登录 → 运行 tools\\emulator 下的内存扫描脚本 → 得到 authinfo.json；\n"
        "2）手机抓包：手机与电脑同一 WiFi，代理指向电脑上的 mitmproxy / Charles，App 打开「精灵家-全部设备」刷新后，"
        "找 mtop.alibaba.aicloud.auth.getAuthInfo，复制响应里的 data.model；\n"
        "3）已有文件：直接粘贴之前保存的 authinfo.json 全文。\n\n"
        "粘贴内容可以是 data.model、整个响应 JSON 或 data 对象，集成会自动取里层。"
        "令牌过期后在这里重贴一次即可，已添加的设备不会丢。\n手机号：{mobile}"
    ),
    "data": {"mobile": "手机号码", "authinfo_text": "设备令牌（authInfo JSON）"},
    "data_description": {
        "mobile": "11 位手机号，用作条目名称",
        "authinfo_text": "粘贴包含 accessToken 的 JSON，例如 {\"accessToken\":\"…\",\"userId\":\"…\"}",
    },
}

COOKIE_STEP = {
    "title": "导入淘宝 Cookie",
    "description": (
        "把浏览器里已登录淘宝的 Cookie 整段粘贴进来（需包含 cookie2 或 unb）。\n"
        "这相当于 App 的「淘宝快捷登录」在服务端的等价做法：能拿到设备列表与状态，"
        "但控制仍受 App 端签名（ecode）限制。"
    ),
    "data": {"mobile": "手机号码", "cookie_text": "淘宝 Cookie"},
    "data_description": {
        "mobile": "11 位手机号，用作条目名称",
        "cookie_text": "浏览器开发者工具 → 网络请求 → 请求头里的 cookie 一整段",
    },
}

ERRORS = {
    "invalid_mobile": "手机号格式不对，请填 11 位手机号",
    "sms_failed": "验证码下发失败，请稍后重试，或改用账号密码 / 设备令牌登录",
    "empty_code": "请填写短信验证码",
    "empty_password": "请填写登录密码",
    "code_sent": "验证码已发送，请填写收到的验证码后提交",
    "invalid_code": "验证码错误或已过期，请重新获取",
    "invalid_auth": "手机号或密码不对，也可以改用短信验证码登录",
    "invalid_cookie": "Cookie 无效或已失效，请重新获取",
    "cannot_connect": "连接淘宝 / 天猫精灵服务器失败，请检查网络后重试",
    "no_device": "至少选择一台设备",
    "too_many_devices": "一次选择的设备太多，请分批添加",
    "verify_not_done": "请先在浏览器完成验证，再勾选「已完成验证」",
    "need_verify": "登录态需要完成淘宝安全验证，请重新登录",
    "invalid_auth_info": "设备令牌不可用，请确认粘贴的是 getAuthInfo 响应里的 data.model",
    "need_auth_info": "淘宝登录成功，但设备令牌只能由官方 App 签发，请在下面粘贴一次",
}


def patch(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    config = data.setdefault("config", {})
    steps = config.setdefault("step", {})
    steps["user"] = USER_STEP
    steps["sms"] = SMS_STEP
    steps["sms_code"] = SMS_CODE_STEP
    steps["password"] = PASSWORD_STEP
    steps["authinfo"] = AUTHINFO_STEP
    steps["cookie"] = COOKIE_STEP
    steps.pop("manual", None)
    errors = config.setdefault("error", {})
    errors.update(ERRORS)
    if "menu_options" in steps.get("verify", {}):
        steps["verify"].pop("menu_options")
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已更新 {path.name}：steps={sorted(steps)}")


def main() -> int:
    for name in FILES:
        target = ROOT / name
        if target.exists():
            patch(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
