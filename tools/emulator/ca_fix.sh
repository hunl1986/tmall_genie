#!/system/bin/sh
# 把 CA 覆盖动作注入 init / zygote / 目标 App 的挂载命名空间，并验证可见性
for T in 1 $(pidof zygote64) $(pidof zygote); do
  echo "== target $T =="
  nsenter -t$T -m -- sh /data/local/tmp/ca_doit.sh 2>&1
done

echo "== verify in app ns =="
for AP in $(pidof com.alibaba.ailabs.tg); do
  echo "app pid=$AP"
  nsenter -t$AP -m -- sh -c 'ls -l /system/etc/security/cacerts/b69ec367.0; ls /apex/com.android.conscrypt/cacerts/b69ec367.0' 2>&1
done
