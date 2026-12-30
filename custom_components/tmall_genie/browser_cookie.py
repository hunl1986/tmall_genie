"""本机浏览器淘宝登录态自动读取（解决「x5sec 要人手动复制」的问题）.

淘宝 x5 风控的放行票（``x5sec``）只存在于**发起验证的那个浏览器会话**里：
浏览器过完滑块后，服务端把票种到 ``.taobao.com`` 的 Cookie 上，并伴随
``_m_h5_tk``（mtop 签名 token）、``sgcookie`` / ``unb`` / ``cookie2`` 等会话标记。

**设备指纹不动**（v1.4.2 回滚）：浏览器还有一枚 ``cna``（浏览器设备号，等价 utdid），
但实测把发请求的 utdid 换成它会一直被「拒绝服务」，所以这里读到 ``cna`` 也**不返回**，
只返回票据与签名 token；设备指纹始终用集成自己那套（见 ``api.MtopClient``）。

HA 跑在用户自己电脑上时，浏览器 Cookie 库就是一个本地 SQLite 文件，
后端进程完全能直接读——所以这里做的是**自动读取**，不需要用户复制粘贴：

* Firefox：``Profiles/*/cookies.sqlite``，值是明文；
* Chrome / Edge / Brave（Chromium 系）：``User Data/*/Network/Cookies``，
  Windows 上值是 DPAPI + AES-256-GCM 加密（``v10`` 前缀），本机用户态可解；
  新版 Chrome 的 ``v20``（App-Bound 加密）暂不支持，会明确提示改用 Firefox。

读不到（例如 HA 装在 Docker / 别的机器上）就返回空，由调用方退回手工粘贴。
"""
from __future__ import annotations

import base64
import glob
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

# 只关心这几个域：放行票在 .taobao.com，设备号/签名 token 分散在上面几个域
TAOBAO_HOSTS = (
    ".taobao.com",
    "taobao.com",
    "h5api.m.taobao.com",
    ".tmall.com",
    "tmall.com",
    ".tmall.hk",
    ".login.taobao.com",
    "login.taobao.com",
)

# 决定「是不是同一个会话」的关键项，顺序也决定了拼接串的观感
# 注意：浏览器设备号 cna 故意不在此列，也不返回——它会代表另一台设备（见模块说明）
COOKIE_ORDER = (
    "_m_h5_tk",
    "_m_h5_tk_enc",
    "sgcookie",
    "unb",
    "cookie2",
    "_tb_token_",
    "t",
    "lgc",
    "tracknick",
    "x5sec",
)

# 票通常几小时内有效；超过这个时长就只当「参考值」预填，不自动重放
FRESH_SECONDS = 8 * 3600


# --------------------------------------------------------------------------- 路径
def _firefox_dirs() -> list[Path]:
    home = Path.home()
    if sys.platform.startswith("win"):
        roots = [Path(os.environ.get("APPDATA", home)) / "Mozilla" / "Firefox"]
    elif sys.platform == "darwin":
        roots = [home / "Library" / "Application Support" / "Firefox"]
    else:
        roots = [home / ".mozilla" / "firefox", home / "snap" / "firefox" / "common" / ".mozilla" / "firefox"]
    return [root / "Profiles" for root in roots if root.exists()]


def _chromium_dirs() -> list[tuple[str, Path]]:
    home = Path.home()
    found: list[tuple[str, Path]] = []
    if sys.platform.startswith("win"):
        local = Path(os.environ.get("LOCALAPPDATA", home))
        candidates = [
            ("Chrome", local / "Google" / "Chrome" / "User Data"),
            ("Edge", local / "Microsoft" / "Edge" / "User Data"),
            ("Brave", local / "BraveSoftware" / "Brave-Browser" / "User Data"),
        ]
    elif sys.platform == "darwin":
        app = home / "Library" / "Application Support"
        candidates = [
            ("Chrome", app / "Google" / "Chrome"),
            ("Edge", app / "Microsoft Edge"),
            ("Brave", app / "BraveSoftware" / "Brave-Browser"),
        ]
    else:
        cfg = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
        candidates = [
            ("Chrome", cfg / "google-chrome"),
            ("Chromium", cfg / "chromium"),
            ("Edge", cfg / "microsoft-edge"),
            ("Brave", cfg / "BraveSoftware" / "Brave-Browser"),
        ]
    for name, root in candidates:
        if root.exists():
            found.append((name, root))
    return found


def _copy_sqlite(src: Path) -> Path:
    """浏览器正在跑时库被独占，先复制一份再读（含 -wal/-shm）."""
    tmp = Path(tempfile.gettempdir()) / f"tg_{src.parent.name}_{src.name}"
    for suffix in ("", "-wal", "-shm"):
        part = Path(str(src) + suffix)
        if part.exists():
            try:
                shutil.copy2(part, Path(str(tmp) + suffix))
            except OSError:
                pass
    return tmp


def _query(db: Path, sql: str, args: tuple = ()) -> list[tuple]:
    for target in (db, _copy_sqlite(db)):
        try:
            con = sqlite3.connect(f"file:{target}?mode=ro", uri=True, timeout=1.5)
            try:
                return con.execute(sql, args).fetchall()
            finally:
                con.close()
        except sqlite3.Error:
            continue
    return []


# ------------------------------------------------------------------- Chromium 解密
def _dpapi_unprotect(blob: bytes) -> bytes | None:
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:  # pragma: no cover
        return None

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def _blob(data: bytes) -> DATA_BLOB:
        buf = ctypes.create_string_buffer(data, len(data))
        return DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    src, out = _blob(blob), DATA_BLOB()
    if not crypt32.CryptUnprotectData(
        ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)
    ):
        return None
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def _chromium_key(user_data: Path) -> bytes | None:
    state = user_data / "Local State"
    if not state.exists():
        return None
    try:
        data = json.loads(state.read_text(encoding="utf-8", errors="ignore"))
        raw = base64.b64decode(data["os_crypt"]["encrypted_key"])
    except (OSError, KeyError, ValueError):
        return None
    if raw.startswith(b"DPAPI"):
        raw = raw[5:]
    return _dpapi_unprotect(raw)


def _chromium_decrypt(value: bytes, key: bytes | None) -> str | None:
    if not value:
        return None
    if value[:3] in (b"v10", b"v11"):
        if not key:
            return None
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError:  # pragma: no cover
            return None
        body = value[3:]
        nonce, cipher = body[:12], body[12:]
        try:
            return AESGCM(key).decrypt(nonce, cipher, None).decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001 - 解密失败就是拿不到，退回手工
            return None
    if value[:3] == b"v20":
        return None
    # 早期明文（Linux 未启用 keyring 时）
    try:
        return value.decode("utf-8", "ignore")
    except UnicodeDecodeError:  # pragma: no cover
        return None


# --------------------------------------------------------------------- 组装读取
def _pick(jar: dict[str, str], rows: list[tuple]) -> None:
    for name, value in rows:
        if not name or name in jar or not value:
            continue
        jar[name] = value


def _firefox_jar() -> tuple[dict[str, str], str | None]:
    best: tuple[dict[str, str], str] | None = None
    for profiles in _firefox_dirs():
        for db in sorted(glob.glob(str(profiles / "*" / "cookies.sqlite"))):
            placeholders = ",".join("?" * len(TAOBAO_HOSTS))
            rows = _query(
                Path(db),
                f"SELECT name, value FROM moz_cookies WHERE host IN ({placeholders})",
                TAOBAO_HOSTS,
            )
            if not rows:
                continue
            jar: dict[str, str] = {}
            _pick(jar, rows)
            name = Path(db).parent.name
            if jar.get("x5sec"):
                return jar, f"Firefox（{name}）"
            # 有 Cookie 没票：先记下来（界面能预填），但继续找有没有带票的 profile
            if jar and (best is None or len(jar) > len(best[0])):
                best = (jar, f"Firefox（{name}，无 x5sec）")
    return best if best is not None else ({}, None)


def _chromium_jar() -> tuple[dict[str, str], str | None]:
    best: tuple[dict[str, str], str] | None = None
    for label, root in _chromium_dirs():
        key = _chromium_key(root)
        for db in sorted(
            glob.glob(str(root / "*" / "Network" / "Cookies"))
            + glob.glob(str(root / "Default" / "Cookies"))
        ):
            placeholders = ",".join("?" * len(TAOBAO_HOSTS))
            rows = _query(
                Path(db),
                f"SELECT host_key, name, value, encrypted_value FROM cookies "
                f"WHERE host_key IN ({placeholders})",
                TAOBAO_HOSTS,
            )
            if not rows:
                continue
            jar: dict[str, str] = {}
            locked = False
            for _host, name, plain, enc in rows:
                if plain:
                    _pick(jar, [(name, plain)])
                    continue
                text = _chromium_decrypt(enc, key)
                if text:
                    _pick(jar, [(name, text)])
                elif enc:
                    locked = True
            if jar.get("x5sec"):
                return jar, f"{label}（{Path(db).parent.parent.name}）"
            if locked and len(jar) < 3:
                # 新版加密读不出来：说明原因，交给用户改用手工/换浏览器
                return {}, f"{label} 用了新版加密（v20），读不出来，请改用 Firefox"
            if jar and (best is None or len(jar) > len(best[0])):
                best = (jar, f"{label}（{Path(db).parent.parent.name}，无 x5sec）")
    return best if best is not None else ({}, None)


def collect_taobao_cookies() -> tuple[dict[str, str], str]:
    """读本机浏览器的淘宝会话票据.

    返回 ``(jar, note)``：jar 里可能没有 ``x5sec``（说明浏览器还没过滑块）；
    ``cna`` 会被剔除（它是浏览器设备号，带进请求等于换设备指纹）；
    note 是给界面显示的中文说明，读不到时是空字符串。
    """
    for reader in (_firefox_jar, _chromium_jar):
        try:
            jar, label = reader()
        except Exception:  # noqa: BLE001 - 读浏览器失败绝不能拖垮配置流程
            continue
        if jar and label:
            ordered = {name: jar[name] for name in COOKIE_ORDER if name in jar}
            for name, value in jar.items():
                if (name or "").strip().lower() == "cna":
                    continue
                ordered.setdefault(name, value)
            return ordered, label
        if label:  # 有说明没 Cookie（比如 v20 加密）
            return {}, label
    return {}, ""


def cookie_string(jar: dict[str, str]) -> str:
    """拼成 ``name=value; name=value`` 形式，方便直接塞进表单/请求头."""
    return "; ".join(f"{name}={value}" for name, value in jar.items() if value)


def x5sec_issued_at(value: str) -> float | None:
    """x5sec 的值是十六进制编码的 JSON，里面有签发时间戳 ``t``."""
    if not value:
        return None
    try:
        payload = json.loads(bytes.fromhex(value.strip()).decode("utf-8", "ignore"))
    except (ValueError, json.JSONDecodeError):
        return None
    stamp = payload.get("t") if isinstance(payload, dict) else None
    if not isinstance(stamp, (int, float)):
        return None
    return stamp / 1000 if stamp > 1e12 else float(stamp)


def is_fresh(jar: dict[str, str], max_age: int = FRESH_SECONDS) -> bool:
    issued = x5sec_issued_at(jar.get("x5sec", ""))
    return issued is not None and (time.time() - issued) <= max_age


def describe(jar: dict[str, str], note: str) -> str:
    """给界面用的一句话说明：来源 + 票的新鲜度."""
    if not jar:
        return note or "没在本机找到浏览器 Cookie"
    issued = x5sec_issued_at(jar.get("x5sec", ""))
    if issued is None:
        return f"已从 {note} 读到 {len(jar)} 项票据，但没有 x5sec（还没过滑块）"
    age = max(0, int((time.time() - issued) / 60))
    when = time.strftime("%m-%d %H:%M", time.localtime(issued))
    tail = "" if is_fresh(jar) else "，已偏旧请重新过滑块"
    return f"已从 {note} 读到 {len(jar)} 项票据，x5sec 签发于 {when}（{age} 分钟前{tail}）"
