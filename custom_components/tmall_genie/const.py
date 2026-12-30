"""天猫精灵集成的常量（不依赖 Home Assistant，便于离线校验）.

协议来源：天猫精灵 App 8.28.0（包名 ``com.alibaba.ailabs.tg``）反编译结果：

* 登录复用淘宝账号（``com.ali.user.mobile`` SDK），走 mtop 网关的
  ``mloginService`` 系列接口：短信下发 → 短信登录，或账号密码登录；
* 登录成功后用 ``mtop.alibaba.aicloud.auth.getAuthInfo`` 换 IoT 侧的
  ``accessToken``（就是 App 里各处携带的 ``authInfo``）；
* 「精灵家-全部设备」= ``mtop.alibaba.aicloud.iot.getAllDevicesV3``
  （需带 ``appInfo`` 与 ``params="{}"``；老接口 ``getUserDeviceList`` 仅兜底）；
* 设备状态 = ``device.getListDeviceBaseInfoWithStatus`` / ``device.getstatus``；
* 设备控制 = ``iot.deviceControl``，``params`` 是属性字典的 JSON 字符串；
* 设备档案 = ``iot.getDeviceDetail``（``properties`` 是动作能力清单），
  ``device.getProductInfo`` 兜底。
"""
from __future__ import annotations

from typing import Final

DOMAIN: Final = "tmall_genie"
DEFAULT_NAME: Final = "天猫精灵"

# ---------------------------------------------------------------- 淘宝 / mtop
# App 在 AndroidManifest 里通过 阿里云移动API 声明的 appKey（天猫精灵）
APPKEY: Final = "23699722"
APP_VERSION: Final = "8.28.0"
TTID: Final = f"{APPKEY}@baichuan_android_{APP_VERSION}"
# h5 网关：与 App 的 acs.m.taobao.com 相比不需要 SecurityGuard 的
# x-sgext / x-sign / x-umt 协议头，签名规则完全一致，实测可返回业务错误码。
H5_GATEWAY: Final = "https://h5api.m.taobao.com/h5/{api}/{version}/"
JSV: Final = "2.5.1"
USER_AGENT: Final = (
    "Mozilla/5.0 (Linux; Android 13; zh-CN; PGZ110 Build/TP1A.220905.001; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/110.0.5481.154 "
    f"Mobile Safari/537.36 AliApp(TmallGenie/{APP_VERSION})"
)
REFERER: Final = "https://h5.m.taobao.com/"
# 账号密码登录用的 RSA 公钥（com.ali.user.mobile.rpc.safe.RSAKey.DEFAULT_RSA_KEY）
LOGIN_RSA_PUBKEY: Final = (
    "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQC8H6Gp7XP6UvEQzvUgGnt9nPX4exn1aNlmeyloMl6g2rEggeTNMp7I3iLPzQDbt6yedCru971fducKc2Dg"
    "F/y2CcwAdqaKdxm0dSI2Zs4QLNYbKwWJ65wkgUh8+TJBnk+PGTgoxZ2wzvhJyRGjGhsFvLmZkUYPPxAPSNfjB3+/4wIDAQAB"
)

# ---------------------------------------------------------------- 接口名
API_SMS_SEND: Final = "mtop.taobao.mloginService.smsSend"
API_SMS_LOGIN: Final = "mtop.taobao.mloginService.smsLogin"
API_PASSWORD_LOGIN: Final = "mtop.taobao.commonuse.mloginService.login"
API_GET_AUTH_INFO: Final = "mtop.alibaba.aicloud.auth.getAuthInfo"
API_REFRESH_TOKEN: Final = "mtop.alibaba.aicloud.user.refreshtoken"
API_DEVICE_LIST: Final = "mtop.alibaba.aicloud.iot.getUserDeviceList"
API_DEVICE_LIST_V3: Final = "mtop.alibaba.aicloud.iot.getAllDevicesV3"
API_LIST_STATUS: Final = "mtop.alibaba.aicloud.device.getListDeviceBaseInfoWithStatus"
API_DEVICE_STATUS: Final = "mtop.alibaba.aicloud.device.getstatus"
API_DEVICE_CONTROL: Final = "mtop.alibaba.aicloud.iot.deviceControl"
API_PRODUCT_INFO: Final = "mtop.alibaba.aicloud.device.getProductInfo"
# 设备档案（走 App 的 iot.getDeviceDetail，返回 properties/status/extensions 等）
API_DEVICE_DETAIL: Final = "mtop.alibaba.aicloud.iot.getDeviceDetail"

# 调用时随请求上报的「客户端信息」，App 里由 AppInfoUtils.getAppInfo 生成；
# getAllDevicesV3 / getDeviceDetail 这类接口缺了它会被网关判为缺少业务参数。
APP_DEVICE_MODEL: Final = "PGT-AN10"
APP_OS_VERSION: Final = "14"
APP_PLATFORM: Final = "Android"

# ---------------------------------------------------------------- 配置项
CONF_MOBILE: Final = "mobile"
CONF_COOKIES: Final = "cookies"
CONF_UTDID: Final = "utdid"
CONF_NICK: Final = "nick"
CONF_USER_ID: Final = "user_id"
CONF_SID: Final = "sid"
CONF_AUTH_INFO: Final = "auth_info"
CONF_TOKEN_EXPIRE: Final = "token_expire"
CONF_DEVICES: Final = "devices"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_AUTO_SENSORS: Final = "auto_sensors"
CONF_LABEL_STYLE: Final = "label_style"

DEFAULT_SCAN_INTERVAL: Final = 30
MIN_SCAN_INTERVAL: Final = 15
MAX_SCAN_INTERVAL: Final = 600

# 设备名后缀风格：别名（型号）
LABEL_STYLE_ALIAS_MODEL: Final = "alias_model"
LABEL_STYLE_ALIAS: Final = "alias"
LABEL_STYLE_MODEL: Final = "model"
LABEL_STYLES: Final = (
    LABEL_STYLE_ALIAS_MODEL,
    LABEL_STYLE_ALIAS,
    LABEL_STYLE_MODEL,
)

# ---------------------------------------------------------------- 设备属性
# 天猫精灵 IoT 属性名（App 内 native 代码读取的键）
PROP_POWER: Final = "powerstate"
PROP_ONLINE: Final = "onlinestate"
PROP_BRIGHTNESS: Final = "brightness"
PROP_COLOR_TEMP: Final = "colorTemperature"
PROP_COLOR: Final = "color"
PROP_MODE: Final = "mode"
PROP_FAN_SPEED: Final = "windspeed"
PROP_TARGET_TEMP: Final = "temperature"
PROP_CURRENT_TEMP: Final = "currentTemperature"
PROP_HUMIDITY: Final = "humidity"
PROP_POSITION: Final = "position"
PROP_BATTERY: Final = "batteryPercentage"
PROP_VOLUME: Final = "volume"

POWER_ON_VALUES: Final = ("on", "1", "true", "open", "yes")
POWER_OFF_VALUES: Final = ("off", "0", "false", "close", "no")

# 控制指令里 on/off 的写法：天猫精灵设备统一用 "on" / "off"
POWER_CMD_ON: Final = "on"
POWER_CMD_OFF: Final = "off"

# ---------------------------------------------------------------- 平台清单
PLATFORMS: Final = [
    "switch",
    "light",
    "climate",
    "cover",
    "fan",
    "humidifier",
    "vacuum",
    "lock",
    "media_player",
    "water_heater",
    "sensor",
    "binary_sensor",
    "number",
    "select",
    "button",
]

# 每个配置条目最多管理的设备数（防止一次选择过多把面板撑爆）
MAX_DEVICES_PER_ENTRY: Final = 120
