#!/system/bin/sh
# 扫描进程匿名内存，把所有包含关键字的块单独存下来
# 用法: sh memchunks.sh <pid> <keyword> [chunkMB]
pid=$1
kw=${2:-authInfo}
chunkmb=${3:-32}
pages=$(( chunkmb*1024*1024/4096 ))
tmp=/data/local/tmp/.c.bin
n=0
rm -f /data/local/tmp/mc_*.bin
while read -r line; do
  set -- $line
  [ $# -eq 5 ] || continue
  [ "$2" = "rw-p" ] || continue
  range=$1
  s=$((16#${range%-*}))
  e=$((16#${range#*-}))
  p=$((s/4096)); np=$(( (e-s)/4096 )); i=0
  while [ $i -lt $np ]; do
    toybox dd if=/proc/$pid/mem of=$tmp bs=4096 skip=$((p+i)) count=$pages 2>/dev/null
    [ -s $tmp ] || break
    if toybox grep -a -q "$kw" $tmp 2>/dev/null; then
      n=$((n+1))
      cp $tmp /data/local/tmp/mc_$n.bin
      echo "chunk $n  region=$range  abs=$(( s + i*4096 ))"
    fi
    i=$((i+pages))
  done
  rm -f $tmp
done < /proc/$pid/maps
echo "total $n chunks"
ls -l /data/local/tmp/mc_*.bin 2>/dev/null | head -20
