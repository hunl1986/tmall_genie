#!/system/bin/sh
echo "== self =="
ls /system/etc/security/cacerts | wc -l
echo "== namespace of pid 1 =="
nsenter -t 1 -m -- sh -c 'ls /system/etc/security/cacerts | wc -l; ls /system/etc/security/cacerts/b69ec367.0'
echo "== namespace of app(s) =="
for T in $(pidof com.alibaba.ailabs.tg); do
  echo "pid=$T"
  nsenter -t $T -m -- sh -c 'ls /system/etc/security/cacerts | wc -l; ls /apex/com.android.conscrypt/cacerts | wc -l'
done
