#!/system/bin/sh
echo "A"; nsenter -t1 -m -- ls /system/etc/security/cacerts 2>&1 | wc -l
echo "B"; nsenter -t 1 -m -- ls / 2>&1 | head -2
echo "C"; nsenter -a -t 1 -- id 2>&1 | head -2
echo "D"; nsenter -t 1 -m ls / 2>&1 | head -2
echo "E"; cat /proc/1/ns/mnt; readlink /proc/self/ns/mnt
