/*
 * 抓天猫精灵 App 真正发出的 mtop 报文（尤其 iot.deviceControl）。
 *
 * 思路：App 的网络栈最终都落到 OkHttp，所以 hook Request.Builder.build()，
 * 只打印 URL 里含 deviceControl / getAllDevicesV3 / getDeviceDetail /
 * getLatestControlPanel 的请求，连同类名为 x-sign / x-sgext / x-umt / x-ecode
 * 的协议头一起输出，用来判断「App 能控制、H5 通道不能控制」到底差在哪些字段。
 *
 * 用法（PC 端）：
 *   python tools\emulator\run_hook.py --spawn
 * 或：
 *   frida -U -f com.alibaba.ailabs.tg -l tools/emulator/hook_mtop.js --no-pause
 */
var WANT = ["deviceControl", "getAllDevicesV3", "getDeviceDetail", "getLatestControlPanel"];
var HEADERS = ["x-sign", "x-sgext", "x-umt", "x-ecode", "ecode", "x-mini-wua", "x-pv", "x-appkey", "x-t", "cookie"];

function emit(text) {
  send(text);
}

function interesting(url) {
  for (var i = 0; i < WANT.length; i++) {
    if (url.indexOf(WANT[i]) >= 0) return true;
  }
  return false;
}

function dump(builder, tag) {
  try {
    var req = builder.build();
    var url = req.url().toString();
    if (!interesting(url)) return;
    var out = "\n==== [" + tag + "] " + req.method() + " " + url;
    var h = req.headers();
    for (var i = 0; i < h.size(); i++) {
      var name = h.name(i);
      var low = name.toLowerCase();
      for (var k = 0; k < HEADERS.length; k++) {
        if (low.indexOf(HEADERS[k]) >= 0) {
          out += "\n  " + name + ": " + h.value(i);
          break;
        }
      }
    }
    var body = req.body();
    if (body) {
      try { out += "\n  body: " + body.toString().substring(0, 900); } catch (e) {}
    }
    emit(out);
  } catch (e) {
    emit("[!] dump 失败: " + e);
  }
}

function install() {
  Java.perform(function () {
    emit("[+] Java 桥就绪，开始 hook");
    ["okhttp3.Request$Builder", "com.android.okhttp.Request$Builder"].forEach(function (name) {
      try {
        var Builder = Java.use(name);
        Builder.build.overload().implementation = function () {
          dump(this, name);
          return this.build();
        };
        emit("[+] 已 hook " + name);
      } catch (e) {
        emit("[-] 跳过 " + name + "：" + e);
      }
    });
    try {
      var URL = Java.use("java.net.URL");
      URL.openConnection.overload().implementation = function () {
        var s = this.toString();
        if (interesting(s)) emit("\n==== [URL.openConnection] " + s);
        return this.openConnection();
      };
      emit("[+] 已 hook java.net.URL.openConnection");
    } catch (e) {
      emit("[-] URL.openConnection 跳过：" + e);
    }
  });
}

function boot(attempt) {
  attempt = attempt || 0;
  try {
    install();
    emit("[*] hook 安装调用已发出（第 " + (attempt + 1) + " 次尝试）");
  } catch (e) {
    if (attempt < 40) {
      setTimeout(function () { boot(attempt + 1); }, 300);
    } else {
      emit("[!] Java 桥一直没就绪，hook 放弃：" + e);
    }
  }
}

boot(0);
