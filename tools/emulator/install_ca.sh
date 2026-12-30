#!/system/bin/sh
# 把 mitmproxy 的 CA 装成系统证书（需 root）。仅用于本地抓包分析，用完可重启模拟器恢复。
CA_HASH=b69ec367
SRC=/data/local/tmp
DST=/system/etc/security/cacerts
APEX=/apex/com.android.conscrypt/cacerts

mkdir -p $SRC/cacerts
cp $DST/* $SRC/cacerts/ 2>/dev/null
if [ -d $APEX ]; then cp $APEX/* $SRC/cacerts/ 2>/dev/null; fi
cp $SRC/mitm-ca.pem $SRC/cacerts/$CA_HASH.0 || exit 11
chmod 644 $SRC/cacerts/$CA_HASH.0
echo "prepared: $(ls $SRC/cacerts | wc -l) certs"

if mount -t tmpfs tmpfs $DST 2>/dev/null; then
  echo "mounted tmpfs on $DST"
  cp $SRC/cacerts/* $DST/
  chmod 644 $DST/*
  chown root:root $DST/*
  chcon u:object_r:system_security_cacerts_file:s0 $DST/* 2>/dev/null
  echo "system cacerts now: $(ls $DST | wc -l)"
else
  echo "FAILED to mount tmpfs on $DST"
fi

if [ -d $APEX ]; then
  if mount -t tmpfs tmpfs $APEX 2>/dev/null; then
    cp $SRC/cacerts/* $APEX/
    chmod 644 $APEX/*
    chown root:root $APEX/*
    chcon u:object_r:system_security_cacerts_file:s0 $APEX/* 2>/dev/null
    echo "apex cacerts now: $(ls $APEX | wc -l)"
  else
    echo "FAILED to mount tmpfs on $APEX"
  fi
fi

echo "contains mitm CA: $(ls $DST/$CA_HASH.0 2>/dev/null)"
