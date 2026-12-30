# 天猫精灵（Home Assistant 自定义集成）

把天猫精灵账户（App：`com.alibaba.ailabs.tg`，即「天猫精灵」/「精灵家」）接入 Home Assistant。
集成完全用 App 自身的云端接口通信，不走手机中转、不需要 root、不需要抓包逐条配实体。

> 登录方式与 App 一致：**手机号 + 短信验证码**（可选账号密码、也可导入已有淘宝登录态）。
> 一个淘宝账号 = 一个集成条目；该账号下的多台设备都挂在这个条目里。

---

## 功能一览

| 能力 | 说明 |
| --- | --- |
| 登录 | 手机号 + 短信验证码（主流程）、账号密码（RSA 加密）、Cookie 导入（等价「淘宝快捷登录」） |
| 登录态保存 | Cookie / `authInfo` / `utdid` 写回配置条目，重启 HA 免重登 |
| 设备列表 | 添加时列出「精灵家 — 全部设备」，可多选 |
| 条目结构 | `天猫精灵（登录手机号）` → 设备 → 实体，两级下钻 |
| 设备命名 | `别名（型号）`，与 App 显示一致，可在选项里改成只用别名或只用型号 |
| 品类专属实体 | 16 份内置档案：灯 / 开关插座 / 空调 / 窗帘 / 风扇净化器 / 加湿器 / 扫地机 / 门锁 / 音箱电视 / 热水器 / 温湿度 / 人体 / 门窗 / 烟感 / 水浸 / 通用 |
| 其它属性 | 档案没覆盖的属性自动补成传感器，不会丢数据 |
| 控制 | 属性下发 + 乐观更新 + 2 秒后回读校准；离线设备实体置灰 |
| 服务 | `tmall_genie.send_property`（下发任意属性）、`tmall_genie.refresh` |

## 安装

### HACS（推荐）

1. HACS → 集成 → 右上角菜单 → 自定义仓库
2. 仓库地址填 `https://github.com/hunl1986/tmall_genie`，类别选「集成」
3. 搜索「天猫精灵」安装，重启 Home Assistant

### 手动

把 `custom_components/tmall_genie` 整个目录拷到 HA 配置目录的 `custom_components/` 下，重启：

```
<HA 配置目录>/
└── custom_components/
    └── tmall_genie/
        ├── manifest.json
        ├── __init__.py
        ├── config_flow.py
        └── ...
```

## 添加集成

**设置 → 设备与服务 → 添加集成 → 搜索「天猫精灵」**

### 界面 1：登录（手机号 + 短信验证码）

- 只填**手机号**提交 → 集成会请求天猫精灵下发短信验证码，界面停在原处并提示「验证码已发送」；
- 再把收到的验证码填进「短信验证码」提交 → 登录成功，进入设备选择；
- 也可以直接填「账号密码」，走账号密码登录（密码按 App 的做法 RSA 加密后提交）。

### 界面 1.5：淘宝安全验证（按需出现）

新设备、异地登录时淘宝风控会要求人机校验。这个界面会告诉你当前是哪种风控：

**① 需要滑块/验证码**：界面给出验证地址，浏览器打开完成滑块，回到 HA 勾选「已完成验证」
并填好验证码或密码，再次提交即可。

**② 直接拒绝（`pureDenyWait`）**：页面只有「访问被拒绝」，没有滑块可点 —— 说明这次是
设备指纹 / IP 被判了硬拒绝，人工无法通过。此时：

- **首选勾选「改用 Cookie 导入登录态」**：在电脑浏览器登录 `taobao.com`，F12 → Network →
  任意请求 → 复制 `Cookie` 整段粘贴进去（需含 `cookie2` 或 `unb`）。这是 App「淘宝快捷登录」
  在服务端的等价做法，绕开登录接口的风控，成功率最高。
- 或者换网络（手机热点）+ 等 30~60 分钟冷却后再重新添加集成；
- **不要在同一网络连续重试**，每次失败都会延长冷却时间。

> Cookie 会过期（通常几天到几十天）。过期后 HA 会提示「需要重新认证」，重新登录或再贴一次
> Cookie 即可，已添加的设备不会丢。

### 界面 1.6：粘贴 authInfo（IoT 凭据）

淘宝登录态**不够**。天猫精灵的 IoT 凭据 `authInfo`（accessToken）由
`mtop.alibaba.aicloud.auth.getAuthInfo` 下发，这个接口只对 App 网关（`acs` + SecurityGuard
`x-sgext / x-sign / x-umt`）开放；网页端网关固定回 `FAIL_SYS_UNAUTHORIZED_ENTRANCE`。
也就是说：Cookie 能过登录，但拿不到 authInfo，就列不出设备。集成会在这种时候直接跳到
「粘贴 authInfo」界面（也可在登录屏勾「改用 Cookie / authInfo 导入」进入）。

**抓一次 authInfo（一次性，之后可长期用）：**

1. 手机和电脑连同一个 WiFi；电脑上跑抓包代理（mitmproxy / Charles / HttpCanary 均可），
   手机 WiFi 代理指向电脑，装好证书；
2. 手机打开天猫精灵 App →「精灵家」→ 全部设备，刷新一次列表；
3. 在抓包工具里找 `mtop.alibaba.aicloud.auth.getAuthInfo` 的**响应**，复制 `data.model`
   整段 JSON；
4. 粘进「authInfo」输入框，填手机号提交。

粘贴内容可以是 `data.model`、整个响应 JSON、`data` 对象，甚至 `data=` 前缀的 URL 编码串，
集成会自动取里层。凭据过期后：条目 → 配置 → **更新 authInfo**，贴新的即可，设备与实体不受影响。

> 已验证：H5 网关下 `iot.getUserDeviceList`、`device.getListDeviceBaseInfoWithStatus`、
> `device.getstatus`、`iot.deviceControl` 都通；只有 `auth.getAuthInfo` 与
> `device.getProductInfo` 未开放（前者用上面的方式解决，后者缺失只影响「按档案自动补品类」，
> 集成会退回按 `devTypeEn` 匹配内置的 16 份档案）。

### 界面 2：选择设备

列出该账号「精灵家 — 全部设备」，**可多选**（离线设备标注「（离线）」）。
提交后：

- 首次添加 → 创建条目 `天猫精灵（手机号）`；
- 同手机号再次添加 → 新选的设备并入**原有条目**，不会产生重复条目。

### 条目结构

```
天猫精灵（13800000000）        ← 一个账号一个条目
├── 客厅灯（智能球泡灯）        ← 设备（名称 = 别名（型号））
│   ├── light.keting_deng      ← 实体
│   ├── number.keting_deng_liangdu
│   └── sensor.keting_deng_moshi
├── 卧室空调（美的 KFR-35）
│   ├── climate.woshi_kongtiao
│   └── sensor.woshi_kongtiao_dangqian_wendu
└── 门锁（智能门锁 Pro）
    ├── lock.men_suo
    └── sensor.men_suo_dianliang
```

点条目看设备列表，点设备进它的实体页 —— 与 App 的「账号 → 设备 → 功能」层级一致。

## 一键登录（推荐，含自动过滑块）

淘宝风控是这套协议最大的不确定性：同一条登录请求，可能在服务端被判成「机器」而回一个
带滑块的验证页。集成里已经把能自动做的都做了（换设备指纹自动重试一次、中文提示、
一键转 authInfo），真正需要「像人一样拖滑块」的那一步，交给一个本地脚本完成：

```powershell
# 电脑上（装了雷电模拟器的这台）执行，全程自动，只有短信验证码要你从手机上看一眼
cd G:\智能家居集成\天猫精灵
powershell -ExecutionPolicy Bypass -File .\tools\login_helper.ps1
```

不需要先把 `python` 加进 PATH，也不需要关心 adb 序列号（`127.0.0.1:5555` 还是 `emulator-5554`）——
脚本会自动找本机 python、自动 `adb connect` 并挑出已连上的设备。**App 如果已经登录，脚本第一步就直接
取凭证跳过登录**；已经拿到过凭证只是想刷新一次，同样跑这一条即可。

| 参数 | 用途 |
| --- | --- |
| `-Mobile 13800138000` | 指定手机号（默认就是它） |
| `-Code 123456` | 预先给出验证码，省掉交互输入 |
| `-Password xxx` | 停在密码登录页时自动填密码 |
| `-Force` | 已登录也强制重新走一遍登录（会重新弹验证码/滑块） |
| `-Serial emulator-5554` | 手动指定设备，一般不用 |
| `-Python D:\Python312\python.exe` | 手动指定 python，一般不用 |

实测输出（App 已登录时，约 2–5 分钟，主要是内存扫描）：

```
==> 使用 python：...\python\python.exe
==> 等待 adb 连上 127.0.0.1:5555 …
==> 模拟器已就绪
==> 使用设备：127.0.0.1:5555
==> 先试一次：若已登录，直接取凭证
==> 从 App 内存抓 authInfo
==> 完成：authInfo 已导出并复制到剪贴板
```

脚本做的事与 App 完全一致：

1. 启动/连接雷电模拟器，打开天猫精灵 App；
2. 填手机号、下发短信验证码（对应 App 的「手机号登录」页）；
3. 你输入验证码后自动提交；若弹「向右滑动验证」，用拟人轨迹（带弧度、先慢后快再减速、
   末端小回弹）自动拖过——这条轨迹是实测能过风控的那一组参数；
4. 登录成功进入「精灵家」后，从 App 运行时内存里抓 `authInfo`；
5. 把 `authInfo` 写到 `%TEMP%\tg_app\authinfo.json` 并**复制到剪贴板**。

然后回 Home Assistant：添加集成 → 天猫精灵 → 「粘贴设备令牌（authInfo）」→ Ctrl+V → 完成。
之后设备列表、设备档案（`properties` 能力清单）、状态都能直接用。

只想重新取一次令牌（App 已登录）时，可以单独跑：

```powershell
python tools\emulator\grab_authinfo.py            # 抓取 + 复制到剪贴板
python tools\emulator\grab_authinfo.py --keep-chunks   # 保留内存分块便于排查
```

### 这个脚本的常见报错

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `device '127.0.0.1:5555' not found` | 雷电的 adb 端口没连上，或只认 `emulator-5554` | 已内置自动检测；仍失败就手动 `C:\leidian\LDPlayer14\adb.exe connect 127.0.0.1:5555` |
| `找不到可用的 python` | 本机 python 不在 PATH | 加 `-Python <python.exe 完整路径>` |
| 中文变乱码 / 报 `Unexpected token` | `.ps1` 被存成无 BOM 的 UTF-8，Windows PowerShell 5.1 按 GBK 读 | 本仓库脚本已统一存为 UTF-8 with BOM，自己改脚本时别丢掉 BOM |
| 卡在「请输入短信验证码」 | 正常，等你去手机看短信 | 或提前用 `-Code 123456` |

### 集成里的登录方式（三选一，界面全中文）

| 方式 | 适用 | 说明 |
| --- | --- | --- |
| 账号密码登录（默认第一个） | 绝大多数情况 | 手机号 + 密码，密码按 App 的 RSA 方案加密；被风控时自动换指纹重试一次 |
| 短信验证码登录 | 不想给密码 | 两屏：手机号下发验证码 → 填 6 位数字 |
| 粘贴设备令牌（authInfo） | 前两种被风控硬拒 | 用上面的 `login_helper.ps1` 自动拿，粘一次可长期用 |

界面文案已全部中文化，`strings.json` 与 `translations\{zh-Hans,zh-CN,en}.json` 是同一份中文，
无论 Home Assistant 设成哪种语言都显示中文。

### 风控流程（v1.4.1 起：票据全自动读取）

被风控拦下后仍然只有两屏：**没有验证码输入、没有密码输入、也没有 Cookie / authInfo 的导入勾选项**。

**第一屏「需要完成淘宝安全验证」**

```
▶ 点此在新页面打开淘宝安全验证          ← 按钮式链接，点开就是浏览器新标签页

当前手机号：134****6510　验证类型：需要滑块/验证码

[ ] 已完成验证
```

- 点链接 → 新标签页打开服务端返回的 `punish` 页（`bixi.alicdn.com/...` 或带 `x5referer`），拖滑块 / 点验证；
- 过完回到这一屏勾上「已完成验证」→ 提交。**提交之后不需要再粘任何东西**。

**第二屏「自动读取验证票据，完成登录」——正常流程里会自动跳过它**

勾选提交后，集成会：

1. 读**本机浏览器**的 Cookie 库，只取淘宝域的**会话票据**
   （`x5sec` 放行票 + `_m_h5_tk` 签名 token + `sgcookie` / `unb` / `cookie2` …）；
2. **设备指纹保持集成自己那套 `utdid` 不动**——浏览器的 `cna`（浏览器设备号）一律丢弃，
   绝不写进请求，也绝不覆盖 `utdid`（原因见下面的「v1.4.2 回滚」）；
3. 用**同一个** client 重放登录 → 票据生效 → 直接进入「选设备」。

> **v1.4.2 回滚（重要）**
>
> v1.4.0/1.4.1 曾把发请求的设备指纹换成浏览器会话的 `cna`（即「把这台设备伪装成浏览器那台」）。
> 实测后果是**服务端持续返回「拒绝服务」**，登录反而彻底走不通。现已回退：
> 设备指纹只认集成自己那套（`A` + 23 位小写十六进制），浏览器会话只作为**票据**参与；
> `cna` 在 `update_cookies()`、读浏览器、表单默认值三处都会被剔除。
> 历史条目里若存过浏览器 `cna` 当 `utdid`，`MtopClient` 会按它的 md5 派生一个稳定的自产指纹，
> 重启后不变，也不需要改条目数据。

支持哪些浏览器：

| 浏览器 | Cookie 库位置 | 说明 |
| --- | --- | --- |
| Firefox | `%APPDATA%\Mozilla\Firefox\Profiles\*\cookies.sqlite` | 值明文，读得最稳（Windows / macOS / Linux 都支持） |
| Chrome / Edge / Brave | `%LOCALAPPDATA%\...\User Data\*\Network\Cookies` | `v10` 加密：DPAPI 解出密钥后 AES-256-GCM 解密；`v20`（App-Bound 新加密）读不出来，会提示改用 Firefox |
| Safari / 其它 | — | 不支持，用下面的手工兜底 |

判定与降级：

- `x5sec` 的值是十六进制编码的 JSON，里面的 `t` 就是签发时间；**8 小时内算新鲜**，才自动重放；
- 读不到、或票已偏旧 → 停在第二屏，并把能拿到的 Cookie 全部预填好，界面顶部会写清来源与新鲜度，
  例如「已从 Firefox（xxx.default-esr）读到 42 项 Cookie，x5sec 签发于 12-27 12:14（8 分钟前）」；
- 第二次进这一屏不会再自动重放（只试一次），避免来回跳。

第二屏只在**兜底**时出现，长这样：

```
本机浏览器：已从 Firefox（xxx.default-esr）读到 41 项票据，x5sec 签发于 12-27 12:14，已偏旧请重新过滑块
已合并 41 项会话票据（x5sec：已带上）

Cookie（已自动填入，可覆盖）:  _m_h5_tk=...; x5sec=...
x5sec（可选，只填值）:  ______
```

- 票过期就回浏览器重新登录淘宝、再过一次滑块，然后回到这一屏点提交（集成会重读浏览器）；
- 也可以手工整段覆盖粘贴（第一栏），或只把 `x5sec` 的值填在第二栏；
- HA 装在 Docker / 另一台机器上时读不到浏览器库，只能手工粘贴这一种方式。

失败时的行为是固定的，不会来回跳：

| 情况 | 结果 |
| --- | --- |
| 没勾「已完成验证」就提交 | 原地提示「还没有勾选已完成验证」 |
| 自动读到的票服务端不认 | 停在第二屏，提示「服务端仍不认这套 Cookie」并说明可能过期 |
| 本机读不到浏览器 Cookie | 停在第二屏，说明「没在本机找到浏览器 Cookie」（Docker / 别的机器） |
| 密码登录被拦 | 复用刚才那次登录的密码重放，**不再弹回账号密码登录屏** |
| 短信登录被拦 | 复用刚才提交过的验证码重放，不再让你重填 |
| 服务端是 `pureDenyWait` 直接拒绝 | 提示只能等冷却 / 换网络 |
| 验证地址为空 | 只提示，不会出现死链 |

为什么现在能全自动：`x5sec` 确实受同源策略保护，**浏览器进程内**的 Cookie 拿不到；
但 Cookie 库只是磁盘上的一个 SQLite 文件，HA 与本机浏览器在同一台机器时，
后端进程读文件并不受同源策略限制——`custom_components/tmall_genie/browser_cookie.py` 干的就是这件事。
读不到的场景（HA 容器、另一台机器）才需要手工粘贴。

命令行取票（思路与集成完全相同，适合先手工验证一次）：

```powershell
python tools\get_x5sec.py            # 打印并复制整套 Cookie 到剪贴板
python tools\get_x5sec.py --json     # 看来源 / 签发时间 / 新鲜度
python tools\get_x5sec.py --x5-only  # 只复制 x5sec=<值>
```

选项流程里重新读取设备列表时若也被风控拦下（`need_verify`），设备那一屏同样会给出这条链接。

这条链接由 `MtopClient` 在收到 `FAIL_SYS_USER_VALIDATE` / `RGV587_ERROR` 等码时从响应的
`data.url` 里取出，随表单一起下发。

## 支持的品类与实体

| 档案 | 匹配条件（`devTypeEn` / `devType` / 名称关键字） | 生成实体 |
| --- | --- | --- |
| 灯 `light` | `light` `lightbulb` `lamp` `lightstrip` `colorbulb` / 灯、灯泡、吸顶灯、台灯、灯带、筒灯、射灯、氛围灯 | `light`（开关 / 亮度 / 色温 / 颜色 / 灯效） |
| 开关插座 `switch` | `switch` `plug` `socket` `relay` `outlet` / 开关、插座、排插、墙壁开关 | `switch` + 功率等传感器 |
| 空调 `climate` | `airconditioner` `air_conditioner` `aircondition` `acpartner` / 空调、空调伴侣 | `climate`（模式 / 目标温度 / 风速 / 摆风） |
| 窗帘 `cover` | `curtain` `windowcovering` `blind` `shutter` `clothesrack` / 窗帘、卷帘、百叶窗、晾衣架 | `cover`（开合 / 百分比 / 停止） |
| 风扇净化器 `fan` | `fan` `airsupply` `purifier` `airpurifier` `freshair` / 风扇、塔扇、净化器、新风机 | `fan`（开关 / 档位 / 预设模式）+ PM2.5、滤芯传感器 |
| 加湿器 `humidifier` | `humidifier` `dehumidifier` / 加湿器、除湿机 | `humidifier`（目标湿度 / 当前湿度） |
| 扫地机 `vacuum` | `vacuum` `robotcleaner` `sweeper` `cleaner` | `vacuum`（启停 / 回充 / 清扫模式 / 状态 / 电量） |
| 门锁 `lock` | `lock` `smartlock` `doorlock` | `lock` + 电量传感器 |
| 音箱电视 `media_player` | `speaker` `tv` `television` `soundbar` `projector` | `media_player`（开关 / 音量 / 静音 / 输入源） |
| 热水器 `water_heater` | `waterheater` `water_heater` `heater` | `water_heater`（开关 / 目标温度 / 当前温度） |
| 温湿度 `sensor_climate` | `temphumiditysensor` `thsensor` … | `sensor` × 温度 / 湿度 / 电量 |
| 人体 `sensor_motion` | `motionsensor` `motion` `pirsensor` | `binary_sensor`（移动）+ 光照 / 电量 |
| 门窗 `sensor_contact` | `contactsensor` `doorwindow` `magnet` | `binary_sensor`（开合）+ 电量 |
| 烟感 `sensor_smoke` | `smokesensor` `smoke` `gassensor` | `binary_sensor`（报警）+ 浓度 |
| 水浸 `sensor_water` | `watersensor` `waterleak` `floodsensor` | `binary_sensor`（漏水）+ 电量 |
| 通用 `generic` | 兜底 | `switch`（开关）+ 全部标量属性传感器 |

实体名不带设备名前缀（`has_entity_name`），所以设备页里看到的是「亮度」「色温」这样的短名，
在自动化里则是 `number.keting_deng_liangdu` 这种带设备前缀的 entity_id。

### 自定义 / 扩展档案

把同名 JSON 放进 `<HA 配置目录>/tmall_genie_profiles/`（例如 `light.json`）即可覆盖内置档案，
`id` 相同即覆盖；也可以新增品类，例如：

```json
{
  "id": "kettle",
  "name": "电热水壶",
  "priority": 60,
  "match": {"dev_type_en": ["kettle"], "dev_type": ["电水壶", "热水壶"]},
  "entities": [
    {"platform": "switch", "key": "main", "on_off": {"property": "powerstate"}},
    {"platform": "sensor", "key": "temp", "name": "水温", "property": "temperature", "unit": "°C", "device_class": "temperature"}
  ]
}
```

改完档案后在集成条目上「重新加载」即可生效。

## 选项（条目 → 配置）

| 菜单 | 作用 |
| --- | --- |
| 常规设置 | 状态轮询间隔（15–600 秒，默认 30）、是否自动补齐属性传感器、设备显示名风格（`别名（型号）` / 只用别名 / 只用型号） |
| 设备增删 | 重新拉取「全部设备」并勾选；取消勾选即从 HA 移除（设备本身不动，只是不再接管） |
| 重新登录 | 换号或登录态失效时重新走短信 / 密码登录，成功后沿用原条目 |
| 更新 authInfo | IoT 凭据（authInfo）过期时，粘贴 App 抓包得到的新 authInfo，当场校验并写回条目 |

## 服务

```yaml
# 下发任意属性（调试、或档案没覆盖的功能）
service: tmall_genie.send_property
data:
  device_id: "tg_xxxxxxxx"       # 设备页「设备信息」里的 devId
  properties:
    powerstate: "on"
    brightness: 60

# 立即刷新所有设备状态
service: tmall_genie.refresh
```

## 已知限制

1. **淘宝风控是主要门槛**：新设备、异地、频繁登录会触发 `RGV587` / x5sec 人机校验。
   风控页分两类：带滑块的可以在浏览器人工通过；`pureDenyWait` 型是**硬拒绝**（只有
   「访问被拒绝」，没有滑块），只能等冷却、换网络，或改用 Cookie 导入登录态。
2. 走的是 **H5 网关**（`h5api.m.taobao.com`）。App 使用的 `acs.m.taobao.com` 需要阿里
   SecurityGuard 的 `x-sgext / x-sign / x-umt` 协议头与 App 登录 SID，纯协议端无法复现：
   实测补协议头能过参数校验（`m-pv` / `m-appkey` / `m-sign` / `m-t` 齐全后不再报缺参数），
   但会停在 `FAIL_SYS_SESSION_EXPIRED`。因此 `auth.getAuthInfo` 采用「抓包粘贴一次」的方案。
3. **设备列表与设备档案已改走 App 现役接口**（见下节「设备列表 / 设备档案实测」
   的 `getAllDevicesV3` + `getDeviceDetail`），只要有一份 authInfo 就能取到「精灵家-
   全部设备」和每台设备的动作能力清单；`device.getProductInfo` 仅作兜底。
3. **控制通道只复刻了云端属性下发**（`iot.deviceControl`）。App 内还存在的 Alink TMP
   本地/长连接控制没有复刻，因此不属于「本地直连」集成。另外 `deviceControl` 在只有
   authInfo、没有有效淘宝网页/App 登录会话时会被业务层拦下（`401 用户信息为空`），
   详见下节。
4. 不同厂商接入天猫精灵时属性名可能不完全一致（例如部分设备用 `power` 而非 `powerstate`）。
   遇到不认识的属性会被自动做成只读传感器；需要可写时请在同名档案里显式声明属性名。
5. 状态依赖轮询（默认 30 秒），不做长连接推送。

## 模拟器路线（实测记录）

网页入口（H5 网关）在本机被淘宝风控硬拒（`pureDenyWait`，没有滑块可解），所以改用
**安卓模拟器里跑官方 App** 完成登录：App 走的是自己的入口（`acs.m.taobao.com` + SecurityGuard），
不受 H5 风控限制。这条路线不依赖任何 Cookie 粘贴，手机号 + 短信验证码即可。

### 环境

- 雷电模拟器 14（Android 14 / x86_64 + arm64 转译），安装目录 `C:\leidian\LDPlayer14`
- 设备序列号 `127.0.0.1:5555`（先 `adb connect 127.0.0.1:5555`）
- 天猫精灵 APK（`com.alibaba.ailabs.tg`，v8.28.0）装在模拟器内，启动 Activity
  为 `.splash.WelcomeActivity`

### 脚本（`tools/emulator/`）

| 脚本 | 作用 |
| --- | --- |
| `android_ui.py` | UI 库 + CLI：`dump` 控件树、按 text / resource-id 点击、输入、滑动、截图（自带重试） |
| `sms_login_step1.py` | 切到短信登录 → 填手机号 → 勾协议 → 点「获取验证码」 |
| `slide_punish.py` | 过滑块：带弧度的拟人轨迹（`--arc/--duration/--steps`），**必须关掉 root** |
| `dump_appdata.py` | 从 App 数据目录挑出可复用信息：WebView Cookie、`userinfo.xml` 关键键、缓存的设备列表 |
| `memscan.sh` / `memchunks.sh` | 在设备上分块扫描 App 进程内存，定位关键字，导出命中块 |
| `scan_mem.py` / `extract_authinfo.py` | 在导出的内存块里定位 `authInfo` 并把它的 JSON（含 `accessToken`）解出来 |
| `app_login.py`、`probe_app_cookie.py`、`probe_authinfo.py`、`probe_device_api.py` | 在 PC 上用集成的 mtop 客户端复测各种接口 |

滑块实测结论：`input swipe` 匀速直线、纯 `motionevent` 抖动都会失败（`VTnwUt` / `b9k04t`），
**开 root 时必然失败**；关 root + 弧线（≈12px）+ 先慢后快再减速 + 末端小回弹 + 步间随机间隔
拖到轨道末端即可通过。

### 从 App 内存取 authInfo

App 不把 authInfo 落盘（`shared_prefs` 里只有 SG 加密的 `sid`），但请求 URL 里的
`data={"authInfo":"{...}"}` 会留在堆内存里：

```powershell
# 1) 拿到含 authInfo 的内存块（需要 root）
adb -s 127.0.0.1:5555 shell su -c "sh /data/local/tmp/memchunks.sh <pid> authInfo 32"
# 2) 抽含 isAuthenticated 的长字符串，拉回本机
adb -s 127.0.0.1:5555 shell su -c "for f in /data/local/tmp/mc_*.bin; do toybox strings -n 120 \$f | toybox grep -a isAuthenticated >> /data/local/tmp/ai_lines.txt; done"
# 3) 解析出 authInfo（accessToken / deviceIds / userId / utdId）
python tools\emulator\extract_authinfo.py hit.bin --offset <偏移> --out authinfo.json
```

取到的 authInfo 形如
`{"accessToken":"8QicFXi/...","deviceIds":["8B35…","B608…"],"isAuthenticated":false,"isNew":true,
"isTempUser":false,"userId":"1401386254183074433","utdId":"ay/xRN0C3EEDAEDSW62BWyHW"}`。

### 实测接口矩阵（2026-12）

| 接口 | appKey 12574478 | 说明 |
| --- | --- | --- |
| `device.getstatus`（`authInfo`+`uuid`） | **SUCCESS** | 能拿到 `productKey` / `deviceName` / `accountState` 等，**只需要 authInfo，不要求登录会话** |
| `iot.deviceControl`（`authInfo`+`devId`+`params`+`skillId`） | 业务层 401 `用户信息为空` | 会话不是「已登录网页会话」时必然这样 |
| `iot.getUserDeviceList` / `device.getListDeviceBaseInfoWithStatus` | `FAIL_SYS_SESSION_EXPIRED` | 需要已登录会话 |
| `family.getdevicelistfromframily` / `device.getProductInfo` | `FAIL_SYS_UNAUTHORIZED_ENTRANCE` | App 入口专用 |
| `user.refreshtoken` | SUCCESS | 返回 `token` + `expireTime`（不能直接顶替 authInfo 做控制） |
| `mloginService.smsSend`（PC 端） | `FAIL_SYS_USER_VALIDATE` + 图形验证码 punish 页 | 换普通浏览器 UA 会从「硬拒绝」变成「可解验证码」 |

结论（仅针对上表这些旧接口）：读状态可以只靠 authInfo，旧接口的列表与控制必须有一个
真正登录着的网页会话（`cookie2`）；App 里的登录态是 SG 加密的 App SID，无法直接给 H5 用。
**列表这条限制已被下节 `getAllDevicesV3` 解除，控制仍受限。**

## 设备列表 / 设备档案实测（v1.2.0 起）

上一节的结论只对**旧**接口成立。换到 App 现役的两支接口后，只凭 authInfo 就能读：

| 用途 | 接口 | 必需参数 | 结果 |
| --- | --- | --- | --- |
| 精灵家-全部设备 | `mtop.alibaba.aicloud.iot.getAllDevicesV3` | `authInfo` + `appInfo` + `params="{}"` | **SUCCESS**，`model.devices` 8 台 + `model.zones` |
| 单台设备档案 | `mtop.alibaba.aicloud.iot.getDeviceDetail` | `authInfo` + `devId` + `skillId` | **SUCCESS**，`properties`（动作清单）/ `status` / `extensionMap` 等 80+ 字段 |

要点：

- `appInfo` 就是 App 里 `AppInfoUtils.getAppInfo()` 的产物：
  `{"appName":"天猫精灵","appVersion":"8.28.0","platform":"Android","deviceModel":"…","osVersion":"14"}`。
  集成里由 `MtopClient.app_info_string()` 生成。
- 缺 `params` 会报 `FAIL_SYS_BIZPARAM_MISSED::缺少业务参数params`；
  `params={"type":"all"}` 会报 `FAIL_INTERNAL_SERVER_ERROR`，必须传空对象字符串。
- `properties` 是「按 App 功能生成品类专属实体」的一手依据，例如空调返回
  `TurnOn/TurnOff/SetTemperature/SetWindSpeed/SetMode/OpenSwing…`，
  集成把它作为 `extra_properties` 交给档案系统补齐实体。
- `iot.deviceControl` 的行为分两段：
  - **没有有效网页会话**时恒返回业务层 `401 用户信息为空`（补 `appInfo`、补 `userId`、
    把 `isAuthenticated` 改 true、用 `refreshToken` 的 token 顶替，全都是同一条 401）；
  - **有有效网页会话**（浏览器重新登录淘宝后立刻导出 cookie）时不再 401，请求进入
    aicloud，改成 `501303 阿里云业务处理失败`。此时参数校验仍在生效：
    `params={"powerstate":"on"}` 会被判 `300003 接口参数错误`，而
    `params={"action":"TurnOn","attribute":"powerstate","value":"on"}`（H5 面板同款）
    能过校验但停在 501303。
  - 结合反编译结论：App 的控制请求类 `IotDeviceControlRequest` 里
    `NEED_ECODE=true`，即 App 会额外带上 SecurityGuard 生成的 `ecode`。H5 通道给不出
    这个签名，所以 501303 是「没有 ecode、云端不受理」，不是参数写法问题。
  - 集成里已把 501303 / 300003 / `FAIL_BIZ_AUTH_ACCESS_ILLEGAL` 翻译成中文提示，
    失败时明确告诉用户「该型号目前只能在天猫精灵 App 内控制」。

### 在模拟器里 hook ecode 的尝试（未成）

- `frida-server 17.32.2 (android-x86_64)` 已能装上并以 root 运行
  （`adb forward tcp:27042 tcp:27042` 后可连），脚本 `tools\emulator\hook_mtop.js`
  会 hook `okhttp3.Request$Builder.build` 打印含 `deviceControl` 的 URL 与
  `x-sign / x-sgext / x-umt / x-ecode` 等协议头。
- **但这个 App 的主进程是 `arm64-v8a`**（`dumpsys package` 的 `primaryCpuAbi`），
  雷电 14 的 x86_64 frida-server 拿不到它：`enumerate_processes` 只能看到
  `:channel` / `:pushservice` 两个子进程，主进程 attach 不上，脚本里 `Java` 桥始终
  不存在。所以要用 frida 抓 ecode，得换成 **arm64 真机（已 root）+ arm64 frida-server**，
  或在模拟器里换 32 位 ARM 版本 App（本例 APK 只有 arm64 库）。

## 排查

| 现象 | 处理 |
| --- | --- |
| 验证页只显示「访问被拒绝」、没有滑块 | 这是 `pureDenyWait` 硬拒绝（`action=wait&pureDenyWait=true`），点了没用；勾选「改用 Cookie 导入登录态」，或换热点 + 等 30~60 分钟 |
| 提示「验证码发送失败」 | 短信通道被风控；先在浏览器完成验证，或改用账号密码 / Cookie 导入 |
| Cookie 导入后仍报登录态无效 | Cookie 已过期或缺 `cookie2`/`unb`；重新登录 taobao.com 后复制整段 Cookie（含 `sgcookie` 更稳） |
| 登录成功却弹出「粘贴 authInfo」 | 正常现象：网页端网关不下发 IoT 凭据，抓一次 `getAuthInfo` 响应粘贴即可（见界面 1.6） |
| 报「authInfo 不可用」 | 粘的不是 `getAuthInfo` 的响应，或已经过期；重新抓一次 |
| 设备能列出但控制报「用户信息为空」 | 同上，authInfo 为空或失效；条目 → 配置 → 更新 authInfo |
| 提示「登录状态已过期」 | 条目 → 配置 → 重新登录 |
| 设备全变「不可用」 | 设备离线，或登录态过期；先在 App 里确认设备在线 |
| 某设备没有实体 | 看日志里选中的档案 id；把该设备 `devTypeEn` 加入某个档案的 `match`，或放进自定义档案 |
| 想清空登录态 | 删除条目重加，或删掉 `.storage/core.config_entries` 里对应条目（不推荐手改） |

日志里筛选 `custom_components.tmall_genie`：

```yaml
logger:
  logs:
    custom_components.tmall_genie: debug
```

## 目录结构

```
custom_components/tmall_genie/
├── __init__.py          # 条目装载、平台转发、服务
├── api.py               # mtop 客户端、签名、RSA、设备/状态/控制/档案解析
├── browser_cookie.py    # 读本机浏览器（Firefox / Chromium）的淘宝 Cookie，自动取 x5sec
├── config_flow.py       # 登录 → 选设备 → 建条目；选项流
├── coordinator.py       # 账号级运行时（会话、设备表、状态轮询）
├── entity.py            # 实体基类（属性读写、可用性、设备信息）
├── profiles.py          # 档案加载与匹配、实体生成
├── profiles/*.json      # 16 份内置品类档案
├── brand/               # 集成图标（HA 本地品牌资源，256/512 两档）
├── light.py / switch.py / climate.py / cover.py / fan.py / humidifier.py
├── vacuum.py / lock.py / media_player.py / water_heater.py
├── sensor.py / binary_sensor.py / number.py / select.py / button.py
├── strings.json + translations/{zh-Hans,zh-CN,en}.json
└── services.yaml
```

### 图标

按 Home Assistant 品牌资源标准提供（透明底、正方形、居中留边）：

| 文件 | 尺寸 | 用途 |
| --- | --- | --- |
| `brand/icon.png` | 256×256 | 集成图标（HA 2025.3+ 直接读本地品牌资源） |
| `brand/icon@2x.png` | 512×512 | 高清图标 |
| `brand/logo.png` / `logo@2x.png` | 256 / 512 | 完整标志（图形 + 文字） |
| `icon.png`（仓库根） | 256×256 | HACS 列表里显示的自定义图标 |

需要换图时把新图丢给脚本即可重新生成全部尺寸（自动去白底、切掉文字、方形居中）：

```powershell
python tools/make_icon.py <新图片.png>
```

## 开发与自测

```bash
# 纯离线自测（不需要 HA、不联网）：签名、RSA、Cookie、设备解析、档案匹配
python tools/test_offline.py

# 冒烟测试：manifest / 翻译键自检；装了 homeassistant 时会真实导入每个模块
python tools/test_ha_smoke.py

# 运行时测试：配置流程状态机 + 选项流程 + 16 个品类实体读写与下发参数
python tools/test_runtime.py

# 浏览器票据读取自测：造一个假 Firefox 库，验证读取/排序/票据时效/降级
python tools/test_browser_cookie.py
```

`tools/test_runtime.py` 用最小的 hass / config_entry / 客户端替身驱动真实流程类与实体类，
不需要启动 Home Assistant（Windows 上 HA 本体只能在 WSL 里跑）。
若本机的 `lru-dict` 装不上（Windows + Python 3.13 需要编译），可把 `tools/_stubs` 加进
`PYTHONPATH` 借用其中的纯 Python 垫片后再跑冒烟/运行时测试：

```powershell
$env:PYTHONPATH="<repo>\tools\_stubs"
```

打包成可直接拷进 HA 的 zip：

```powershell
python tools/build_dist.py
```

## 免责声明

本项目为个人自用集成，通过天猫精灵 App 自身的云端接口通信，与阿里巴巴、天猫精灵官方无任何关联。
请使用你自己的账号，控制频率保持合理；因使用本集成造成的任何问题由使用者自行承担。

## License

MIT
