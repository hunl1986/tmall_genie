"""一次性走完「短信验证码登录」的前半段：切页 -> 填手机号 -> 勾协议 -> 获取验证码。

用法：python sms_login_step1.py 13800138000
"""
import subprocess
import sys
import time

import android_ui as u


def click_id(rid: str) -> None:
    ns = u.dump_nodes()
    n = u.find(ns, rid=rid)
    if not n:
        raise SystemExit(f"not found: {rid}")
    x, y = u.center(n["bounds"])
    subprocess.run([u.ADB, "-s", u.SERIAL, "shell", f"input tap {x} {y}"], capture_output=True)
    print(f"tap {rid} @ {x},{y}")


def main() -> int:
    phone = sys.argv[1] if len(sys.argv) > 1 else "13800138000"
    ns = u.dump_nodes()
    if u.find(ns, rid="aliuser_login_switch_smslogin"):
        click_id("aliuser_login_switch_smslogin")
        time.sleep(2.5)
    click_id("aliuser_login_mobile_et")
    time.sleep(0.8)
    subprocess.run([u.ADB, "-s", u.SERIAL, "shell", f'input text "{phone}"'], capture_output=True)
    time.sleep(0.8)
    # 勾选协议（未勾才点）
    ns = u.dump_nodes()
    cb = u.find(ns, rid="aliuser_reg_checkbox")
    if cb and not cb["checked"]:
        x, y = u.center(cb["bounds"])
        subprocess.run([u.ADB, "-s", u.SERIAL, "shell", f"input tap {x} {y}"], capture_output=True)
        print("checkbox ticked")
        time.sleep(0.6)
    click_id("aliuser_login_send_smscode_btn")
    print("requested sms code for", phone)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
