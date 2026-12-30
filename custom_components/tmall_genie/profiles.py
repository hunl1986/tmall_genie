"""设备档案（profile）：用数据描述「某类品类生成哪些实体、读写哪些属性」.

天猫精灵的设备列表里每台设备都带 ``devType`` / ``devTypeEn`` / ``productKey``，
状态接口返回属性字典（``powerstate`` / ``brightness`` / ``mode`` …）。不同品类
的实体形态差别很大，所以这里把「品类 → 实体」写成 JSON 档案：

* 内置档案在 ``profiles/*.json``；
* 用户覆盖放在 ``<HA 配置目录>/tmall_genie_profiles/*.json``，同 ``id`` 覆盖内置；
* 档案里只描述属性名与取值范围，平台代码只负责把属性翻译成 HA 实体。

本模块只依赖标准库，方便离线测试。
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

_LOGGER = logging.getLogger(__name__)

BUILTIN_PROFILE_DIR = Path(__file__).with_name("profiles")
CUSTOM_PROFILE_DIR_NAME = "tmall_genie_profiles"

SUPPORTED_PLATFORMS = (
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
)

# 属性名的中文标签（自动补传感器 / 属性展示都用它）
PROPERTY_LABELS: dict[str, str] = {
    "powerstate": "电源",
    "onlinestate": "在线状态",
    "brightness": "亮度",
    "colorTemperature": "色温",
    "color": "颜色",
    "mode": "模式",
    "windspeed": "风速",
    "windSpeed": "风速",
    "temperature": "目标温度",
    "currentTemperature": "当前温度",
    "targetTemperature": "目标温度",
    "humidity": "湿度",
    "currentHumidity": "当前湿度",
    "position": "开合度",
    "percent": "开合度",
    "batteryPercentage": "电量",
    "battery": "电量",
    "volume": "音量",
    "mute": "静音",
    "pm25": "PM2.5",
    "pm10": "PM10",
    "co2": "CO₂",
    "tvoc": "TVOC",
    "hcho": "甲醛",
    "aqi": "空气质量指数",
    "power": "功率",
    "voltage": "电压",
    "current": "电流",
    "energy": "电量统计",
    "filterLife": "滤芯寿命",
    "waterLevel": "水位",
    "status": "状态",
    "fault": "故障",
    "childLock": "童锁",
    "screenDisplay": "屏幕显示",
    "swing": "摆风",
    "sleepMode": "睡眠模式",
    "source": "输入源",
    "channel": "频道",
    "workStatus": "工作状态",
    "runMode": "运行模式",
    "autoMode": "自动模式",
    "chargeState": "充电状态",
    "cleanMode": "清扫模式",
    "fanLevel": "档位",
}

# 这些属性是设备自身的元信息 / 在线状态，不生成自动传感器
IGNORED_AUTO_PROPERTIES = {
    "onlinestate",
    "onlineState",
    "online",
    "status",
    "devId",
    "uuid",
    "deviceStatus",
    "icon",
    "desc",
    "powerstate",
}

# 单位推断：属性名里能看出来的直接给单位
PROPERTY_UNITS: dict[str, str] = {
    "currentTemperature": "°C",
    "targetTemperature": "°C",
    "temperature": "°C",
    "humidity": "％",
    "currentHumidity": "％",
    "batteryPercentage": "％",
    "battery": "％",
    "pm25": "µg/m³",
    "pm10": "µg/m³",
    "co2": "ppm",
    "tvoc": "mg/m³",
    "power": "W",
    "voltage": "V",
    "current": "A",
    "energy": "kWh",
    "volume": "％",
    "brightness": "％",
    "colorTemperature": "K",
    "position": "％",
    "percent": "％",
}

PROPERTY_DEVICE_CLASSES: dict[str, str] = {
    "currentTemperature": "temperature",
    "temperature": "temperature",
    "targetTemperature": "temperature",
    "humidity": "humidity",
    "currentHumidity": "humidity",
    "batteryPercentage": "battery",
    "battery": "battery",
    "pm25": "pm25",
    "pm10": "pm10",
    "co2": "carbon_dioxide",
    "tvoc": "volatile_organic_compounds",
    "power": "power",
    "voltage": "voltage",
    "current": "current",
    "energy": "energy",
}


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if str(v).strip()]
    return []


@dataclass
class EntitySpec:
    """一个待创建的实体."""

    platform: str
    key: str
    config: dict[str, Any] = field(default_factory=dict)
    name: str | None = None
    primary: bool = False

    @property
    def uid_suffix(self) -> str:
        return f"{self.platform}_{self.key}"

    def get(self, key: str, default: Any = None) -> Any:
        return self.config.get(key, default)


@dataclass
class Profile:
    """一份品类档案."""

    id: str
    name: str
    match_dev_type_en: list[str] = field(default_factory=list)
    match_dev_type: list[str] = field(default_factory=list)
    match_product_key: list[str] = field(default_factory=list)
    match_keywords: list[str] = field(default_factory=list)
    entities: list[dict[str, Any]] = field(default_factory=list)
    priority: int = 0
    auto_sensors: bool = True
    source: str = "builtin"

    # ------------------------------------------------------------ 匹配
    def score(self, device: dict[str, Any]) -> int:
        """返回匹配得分，0 表示不匹配；分数越高越优先."""
        dev_type_en = (device.get("dev_type_en") or "").lower()
        dev_type = (device.get("dev_type") or "").lower()
        product_key = (device.get("product_key") or "").lower()
        haystack = " ".join(
            str(device.get(k) or "")
            for k in ("dev_type", "dev_type_en", "dev_name", "alias", "model")
        ).lower()

        if product_key and product_key in {p.lower() for p in self.match_product_key}:
            return 1000 + self.priority
        for token in self.match_dev_type_en:
            token = token.lower()
            if token and dev_type_en == token:
                return 800 + self.priority
        for token in self.match_dev_type_en:
            token = token.lower()
            if token and token in dev_type_en:
                return 600 + self.priority
        for token in self.match_dev_type:
            if token and token.lower() in dev_type:
                return 500 + self.priority
        for token in self.match_keywords:
            if token and token.lower() in haystack:
                return 200 + self.priority
        return 0

    # ------------------------------------------------------------ 实体
    def build_specs(
        self,
        device: dict[str, Any],
        *,
        auto_sensors: bool = True,
        extra_properties: Iterable[str] = (),
    ) -> list[EntitySpec]:
        """按档案生成实体清单（自动补齐未被覆盖的属性传感器）."""
        specs: list[EntitySpec] = []
        used_properties: set[str] = set()

        for raw in self.entities:
            if not isinstance(raw, dict):
                continue
            platform = str(raw.get("platform") or "").strip()
            if platform not in SUPPORTED_PLATFORMS:
                _LOGGER.warning("档案 %s 里的平台 %s 不受支持，已跳过", self.id, platform)
                continue
            key = str(raw.get("key") or platform).strip()
            config = {k: v for k, v in raw.items() if k not in ("platform", "key", "name", "primary")}
            specs.append(
                EntitySpec(
                    platform=platform,
                    key=key,
                    config=config,
                    name=raw.get("name"),
                    primary=bool(raw.get("primary")),
                )
            )
            used_properties.update(_collect_property_names(config))

        if not auto_sensors or not self.auto_sensors:
            return specs

        props = dict(device.get("properties") or {})
        for name in list(props) + list(extra_properties):
            if name in used_properties or name in IGNORED_AUTO_PROPERTIES:
                continue
            value = props.get(name)
            if isinstance(value, (dict, list)):
                continue
            specs.append(
                EntitySpec(
                    platform="sensor",
                    key=f"prop_{name}",
                    config={
                        "property": name,
                        "auto": True,
                        "unit": PROPERTY_UNITS.get(name),
                        "device_class": PROPERTY_DEVICE_CLASSES.get(name),
                    },
                    name=PROPERTY_LABELS.get(name, name),
                )
            )
            used_properties.add(name)
        return specs


def _collect_property_names(config: Any) -> set[str]:
    """递归收集配置里出现的属性名（``property`` 键）."""
    found: set[str] = set()
    if isinstance(config, dict):
        for key, value in config.items():
            if key == "property" and isinstance(value, str) and value:
                found.add(value)
            else:
                found |= _collect_property_names(value)
    elif isinstance(config, list):
        for item in config:
            found |= _collect_property_names(item)
    return found


# ---------------------------------------------------------------- 加载
def _profile_from_dict(data: dict[str, Any], source: str) -> Profile | None:
    if not isinstance(data, dict):
        return None
    profile_id = str(data.get("id") or "").strip()
    if not profile_id:
        _LOGGER.warning("档案缺少 id，已跳过（来源 %s）", source)
        return None
    match = data.get("match") or {}
    entities = data.get("entities")
    if not isinstance(entities, list) or not entities:
        _LOGGER.warning("档案 %s 没有 entities，已跳过", profile_id)
        return None
    return Profile(
        id=profile_id,
        name=str(data.get("name") or profile_id),
        match_dev_type_en=_as_list(match.get("dev_type_en")),
        match_dev_type=_as_list(match.get("dev_type")),
        match_product_key=_as_list(match.get("product_key")),
        match_keywords=_as_list(match.get("keywords")),
        entities=[e for e in entities if isinstance(e, dict)],
        priority=int(_as_float(data.get("priority"), 0)),
        auto_sensors=bool(data.get("auto_sensors", True)),
        source=source,
    )


def load_profiles(custom_dir: Path | None = None) -> list[Profile]:
    """加载内置 + 用户覆盖档案，返回按优先级排序的列表."""
    profiles: dict[str, Profile] = {}

    def _load_dir(directory: Path, source: str) -> None:
        if not directory or not directory.is_dir():
            return
        for path in sorted(directory.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as err:
                _LOGGER.warning("读取档案 %s 失败：%s", path, err)
                continue
            profile = _profile_from_dict(data, source)
            if profile is None:
                continue
            profiles[profile.id] = profile

    _load_dir(BUILTIN_PROFILE_DIR, "builtin")
    if custom_dir is not None:
        _load_dir(Path(custom_dir), "custom")

    return sorted(profiles.values(), key=lambda p: (-p.priority, p.id))


def match_profile(device: dict[str, Any], profiles: list[Profile]) -> Profile | None:
    """给一台设备挑选最合适的档案."""
    best: Profile | None = None
    best_score = 0
    for profile in profiles:
        score = profile.score(device)
        if score > best_score:
            best, best_score = profile, score
    return best


def build_specs(
    device: dict[str, Any],
    profiles: list[Profile],
    *,
    auto_sensors: bool = True,
    extra_properties: Iterable[str] = (),
) -> list[EntitySpec]:
    """设备 → 实体清单；没有匹配档案时用 generic 兜底."""
    profile = match_profile(device, profiles)
    if profile is None:
        profile = next((p for p in profiles if p.id == "generic"), None)
    if profile is None:
        return []
    return profile.build_specs(
        device, auto_sensors=auto_sensors, extra_properties=extra_properties
    )


def property_label(name: str) -> str:
    return PROPERTY_LABELS.get(name, name)
