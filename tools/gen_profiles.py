import json, os

OUT = r"G:\智能家居集成\天猫精灵\custom_components\tmall_genie\profiles"
os.makedirs(OUT, exist_ok=True)

POWER = {"property": "powerstate", "on": ["on", "1", "true", "open"], "off": ["off", "0", "false", "close"]}

profiles = {}

profiles["light"] = {
    "id": "light",
    "name": "灯",
    "priority": 50,
    "match": {
        "dev_type_en": ["light", "lightbulb", "lamp", "lightstrip", "colorbulb"],
        "dev_type": ["灯", "灯泡", "吸顶灯", "台灯", "灯带", "筒灯", "射灯", "氛围灯"],
        "keywords": ["灯"],
    },
    "entities": [
        {
            "platform": "light",
            "key": "main",
            "primary": True,
            "on_off": POWER,
            "brightness": {"property": "brightness", "min": 1, "max": 100},
            "color_temp": {"property": "colorTemperature", "min": 1000, "max": 10000},
            "color": {"property": "color"},
            "effects": {"property": "mode"},
        }
    ],
}

profiles["switch"] = {
    "id": "switch",
    "name": "开关/插座",
    "priority": 40,
    "match": {
        "dev_type_en": ["switch", "plug", "socket", "relay", "outlet"],
        "dev_type": ["开关", "插座", "继电器", "排插", "墙壁开关"],
        "keywords": ["开关", "插座"],
    },
    "entities": [
        {"platform": "switch", "key": "main", "primary": True, "on_off": POWER},
        {
            "platform": "sensor",
            "key": "power",
            "name": "功率",
            "property": "power",
            "unit": "W",
            "device_class": "power",
            "optional": True,
        },
        {
            "platform": "sensor",
            "key": "energy",
            "name": "电量统计",
            "property": "energy",
            "unit": "kWh",
            "device_class": "energy",
            "optional": True,
        },
    ],
}

profiles["climate"] = {
    "id": "climate",
    "name": "空调",
    "priority": 50,
    "match": {
        "dev_type_en": ["airconditioner", "air_conditioner", "aircondition", "climate", "acpartner"],
        "dev_type": ["空调", "空调伴侣", "空气调节器"],
        "keywords": ["空调"],
    },
    "entities": [
        {
            "platform": "climate",
            "key": "main",
            "primary": True,
            "on_off": POWER,
            "target_temp": {"property": "temperature", "min": 16, "max": 32, "step": 1},
            "current_temp": {"property": "currentTemperature"},
            "mode": {
                "property": "mode",
                "options": {
                    "cool": ["cool", "cold", "制冷", "1"],
                    "heat": ["heat", "hot", "制热", "2"],
                    "auto": ["auto", "自动", "0"],
                    "dry": ["dry", "dehumidify", "除湿", "3"],
                    "fan_only": ["fan", "wind", "送风", "4"],
                },
            },
            "fan_mode": {
                "property": "windspeed",
                "options": {
                    "auto": ["auto", "自动", "0"],
                    "low": ["low", "1", "低", "低风"],
                    "middle": ["middle", "mid", "2", "中", "中风"],
                    "high": ["high", "3", "高", "高风"],
                },
            },
            "swing": {"property": "swing"},
        }
    ],
}

profiles["cover"] = {
    "id": "cover",
    "name": "窗帘",
    "priority": 50,
    "match": {
        "dev_type_en": ["curtain", "windowcovering", "blind", "shutter", "clothesrack"],
        "dev_type": ["窗帘", "卷帘", "百叶窗", "晾衣架", "开合帘"],
        "keywords": ["窗帘", "帘", "晾衣"],
    },
    "entities": [
        {
            "platform": "cover",
            "key": "main",
            "primary": True,
            "position": {"property": "position", "min": 0, "max": 100, "closed": 0, "opened": 100},
            "on_off": POWER,
        }
    ],
}

profiles["fan"] = {
    "id": "fan",
    "name": "风扇/净化器",
    "priority": 45,
    "match": {
        "dev_type_en": ["fan", "airsupply", "purifier", "airpurifier", "freshair"],
        "dev_type": ["风扇", "塔扇", "循环扇", "净化器", "空气净化器", "新风机"],
        "keywords": ["风扇", "净化", "新风"],
    },
    "entities": [
        {
            "platform": "fan",
            "key": "main",
            "primary": True,
            "on_off": POWER,
            "percentage": {"property": "brightness", "min": 1, "max": 100},
            "preset": {
                "property": "windspeed",
                "options": {
                    "sleep": ["sleep", "睡眠", "1"],
                    "nature": ["nature", "自然风", "2"],
                    "strong": ["strong", "强劲", "3"],
                },
            },
        },
        {
            "platform": "sensor",
            "key": "pm25",
            "name": "PM2.5",
            "property": "pm25",
            "unit": "µg/m³",
            "device_class": "pm25",
            "optional": True,
        },
        {
            "platform": "sensor",
            "key": "filter",
            "name": "滤芯寿命",
            "property": "filterLife",
            "unit": "％",
            "optional": True,
        },
    ],
}

profiles["humidifier"] = {
    "id": "humidifier",
    "name": "加湿器",
    "priority": 45,
    "match": {
        "dev_type_en": ["humidifier", "dehumidifier"],
        "dev_type": ["加湿器", "除湿机", "加湿"],
        "keywords": ["加湿", "除湿"],
    },
    "entities": [
        {
            "platform": "humidifier",
            "key": "main",
            "primary": True,
            "on_off": POWER,
            "target_humidity": {"property": "humidity", "min": 30, "max": 80, "step": 5},
            "current_humidity": {"property": "currentHumidity"},
        }
    ],
}

profiles["vacuum"] = {
    "id": "vacuum",
    "name": "扫地机",
    "priority": 50,
    "match": {
        "dev_type_en": ["vacuum", "robotcleaner", "sweeper", "cleaner", "robot"],
        "dev_type": ["扫地机器人", "扫地机", "扫拖机器人", "擦窗机器人"],
        "keywords": ["扫地", "扫拖"],
    },
    "entities": [
        {
            "platform": "vacuum",
            "key": "main",
            "primary": True,
            "on_off": POWER,
            "status": {"property": "workStatus"},
            "fan_speed": {"property": "cleanMode"},
        },
        {
            "platform": "sensor",
            "key": "battery",
            "name": "电量",
            "property": "batteryPercentage",
            "unit": "％",
            "device_class": "battery",
            "optional": True,
        },
    ],
}

profiles["lock"] = {
    "id": "lock",
    "name": "门锁",
    "priority": 50,
    "match": {
        "dev_type_en": ["lock", "smartlock", "doorlock"],
        "dev_type": ["门锁", "智能锁", "门锁"],
        "keywords": ["门锁", "锁"],
    },
    "entities": [
        {
            "platform": "lock",
            "key": "main",
            "primary": True,
            "on_off": POWER,
            "locked": ["on", "1", "lock", "locked"],
            "unlocked": ["off", "0", "unlock", "unlocked"],
        },
        {
            "platform": "sensor",
            "key": "battery",
            "name": "电量",
            "property": "batteryPercentage",
            "unit": "％",
            "device_class": "battery",
            "optional": True,
        },
    ],
}

profiles["media_player"] = {
    "id": "media_player",
    "name": "音箱/电视",
    "priority": 30,
    "match": {
        "dev_type_en": ["speaker", "tv", "television", "mediaplayer", "soundbar", "projector"],
        "dev_type": ["音箱", "智能音箱", "电视", "投影仪", "回音壁"],
        "keywords": ["音箱", "电视", "投影"],
    },
    "entities": [
        {
            "platform": "media_player",
            "key": "main",
            "primary": True,
            "on_off": POWER,
            "volume": {"property": "volume", "min": 0, "max": 100},
            "mute": {"property": "mute"},
        }
    ],
}

profiles["water_heater"] = {
    "id": "water_heater",
    "name": "热水器",
    "priority": 50,
    "match": {
        "dev_type_en": ["waterheater", "water_heater", "heater"],
        "dev_type": ["热水器", "电热水器", "燃气热水器"],
        "keywords": ["热水器"],
    },
    "entities": [
        {
            "platform": "water_heater",
            "key": "main",
            "primary": True,
            "on_off": POWER,
            "target_temp": {"property": "temperature", "min": 30, "max": 75, "step": 1},
            "current_temp": {"property": "currentTemperature"},
        }
    ],
}

profiles["sensor_climate"] = {
    "id": "sensor_climate",
    "name": "温湿度传感器",
    "priority": 45,
    "match": {
        "dev_type_en": ["temphumiditysensor", "thsensor", "temperaturesensor", "humiditysensor", "sensor"],
        "dev_type": ["温湿度传感器", "温湿度计", "温度传感器", "湿度传感器"],
        "keywords": ["温湿度", "温度计"],
    },
    "entities": [
        {
            "platform": "sensor",
            "key": "temp",
            "name": "温度",
            "property": "currentTemperature",
            "unit": "°C",
            "device_class": "temperature",
            "optional": True,
        },
        {
            "platform": "sensor",
            "key": "humidity",
            "name": "湿度",
            "property": "currentHumidity",
            "unit": "％",
            "device_class": "humidity",
            "optional": True,
        },
        {
            "platform": "sensor",
            "key": "battery",
            "name": "电量",
            "property": "batteryPercentage",
            "unit": "％",
            "device_class": "battery",
            "optional": True,
        },
    ],
}

profiles["sensor_motion"] = {
    "id": "sensor_motion",
    "name": "人体传感器",
    "priority": 46,
    "match": {
        "dev_type_en": ["motionsensor", "motion", "pirsensor", "humanpresence"],
        "dev_type": ["人体传感器", "红外传感器", "人体感应"],
        "keywords": ["人体"],
    },
    "entities": [
        {
            "platform": "binary_sensor",
            "key": "motion",
            "name": "有人移动",
            "primary": True,
            "property": "motion",
            "device_class": "motion",
            "on": ["1", "on", "true", "motion", "detected"],
        },
        {
            "platform": "sensor",
            "key": "battery",
            "name": "电量",
            "property": "batteryPercentage",
            "unit": "％",
            "device_class": "battery",
            "optional": True,
        },
    ],
}

profiles["sensor_contact"] = {
    "id": "sensor_contact",
    "name": "门窗传感器",
    "priority": 46,
    "match": {
        "dev_type_en": ["contactsensor", "doorwindow", "magnet", "doorsensor"],
        "dev_type": ["门窗传感器", "门磁", "门窗"],
        "keywords": ["门窗", "门磁"],
    },
    "entities": [
        {
            "platform": "binary_sensor",
            "key": "contact",
            "name": "开合状态",
            "primary": True,
            "property": "contact",
            "device_class": "door",
            "on": ["1", "on", "true", "open"],
        },
        {
            "platform": "sensor",
            "key": "battery",
            "name": "电量",
            "property": "batteryPercentage",
            "unit": "％",
            "device_class": "battery",
            "optional": True,
        },
    ],
}

profiles["sensor_smoke"] = {
    "id": "sensor_smoke",
    "name": "烟雾/燃气报警器",
    "priority": 46,
    "match": {
        "dev_type_en": ["smokesensor", "smoke", "gassensor", "gasdetector"],
        "dev_type": ["烟雾报警器", "燃气报警器", "烟感"],
        "keywords": ["烟雾", "燃气", "烟感"],
    },
    "entities": [
        {
            "platform": "binary_sensor",
            "key": "alarm",
            "name": "报警",
            "primary": True,
            "property": "alarm",
            "device_class": "smoke",
            "on": ["1", "on", "true", "alarm"],
        },
        {
            "platform": "sensor",
            "key": "battery",
            "name": "电量",
            "property": "batteryPercentage",
            "unit": "％",
            "device_class": "battery",
            "optional": True,
        },
    ],
}

profiles["sensor_water"] = {
    "id": "sensor_water",
    "name": "水浸传感器",
    "priority": 46,
    "match": {
        "dev_type_en": ["watersensor", "waterleak", "floodsensor"],
        "dev_type": ["水浸传感器", "漏水传感器"],
        "keywords": ["水浸", "漏水"],
    },
    "entities": [
        {
            "platform": "binary_sensor",
            "key": "leak",
            "name": "漏水",
            "primary": True,
            "property": "waterLeak",
            "device_class": "moisture",
            "on": ["1", "on", "true", "leak"],
        },
        {
            "platform": "sensor",
            "key": "battery",
            "name": "电量",
            "property": "batteryPercentage",
            "unit": "％",
            "device_class": "battery",
            "optional": True,
        },
    ],
}

profiles["generic"] = {
    "id": "generic",
    "name": "通用设备",
    "priority": -100,
    "match": {"keywords": []},
    "entities": [
        {"platform": "switch", "key": "main", "primary": True, "on_off": POWER},
        {
            "platform": "sensor",
            "key": "status",
            "name": "运行状态",
            "property": "workStatus",
            "optional": True,
        },
    ],
}

for pid, data in profiles.items():
    path = os.path.join(OUT, pid + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("wrote", path)
print("total", len(profiles))
