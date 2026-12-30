#!/system/bin/sh
# 在“当前命名空间”里把 /data/local/tmp/cacerts 覆盖到系统证书目录（含 mitm CA）
SRC=/data/local/tmp/cacerts
CA=b69ec367.0
SYS=/system/etc/security/cacerts
APEX=/apex/com.android.conscrypt/cacerts

mount -t tmpfs tmpfs $SYS 2>/dev/null
cp $SRC/* $SYS/ 2>/dev/null
chmod 644 $SYS/* 2>/dev/null
chown root:root $SYS/* 2>/dev/null
chcon u:object_r:system_security_cacerts_file:s0 $SYS/* 2>/dev/null

if [ -d $APEX ]; then
  mount -t tmpfs tmpfs $APEX 2>/dev/null
  cp $SRC/* $APEX/ 2>/dev/null
  chmod 644 $APEX/* 2>/dev/null
  chown root:root $APEX/* 2>/dev/null
  chcon u:object_r:system_security_cacerts_file:s0 $APEX/* 2>/dev/null
fi
echo "ns done: sys=$(ls $SYS | wc -l) apex=$(ls $APEX 2>/dev/null | wc -l) mine=$(ls $SYS/$CA 2>/dev/null)"
