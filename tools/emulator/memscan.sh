#!/system/bin/sh
# 分块扫描进程匿名内存，定位关键字；命中后把命中点前后一块原始内存另存
# 用法: sh memscan.sh <pid> <keyword> [chunkMB] [outfile]
pid=$1
kw=${2:-authInfo}
chunkmb=${3:-32}
out=${4:-/data/local/tmp/hit.bin}
tmp=/data/local/tmp/.chunk.bin
chunkb=$((chunkmb*1024*1024))
pages=$((chunkb/4096))
rm -f "$out"
found=0
while read -r line; do
  set -- $line
  [ $# -eq 5 ] || continue
  [ "$2" = "rw-p" ] || continue
  range=$1
  s=$((16#${range%-*}))
  e=$((16#${range#*-}))
  p=$((s/4096))
  np=$(( (e-s)/4096 ))
  i=0
  while [ $i -lt $np ]; do
    toybox dd if=/proc/$pid/mem of=$tmp bs=4096 skip=$((p+i)) count=$pages 2>/dev/null
    [ -s $tmp ] || break
    hit=$(toybox grep -a -b -o "$kw" $tmp 2>/dev/null | head -1 | cut -d: -f1)
    if [ -n "$hit" ]; then
      echo "HIT region=$range chunk_offset=$hit abs=$(( s + i*4096 + hit ))"
      # 命中块本身留下来做取证
      cp $tmp "$out"
      found=1
      break
    fi
    i=$((i+pages))
  done
  rm -f $tmp
  [ $found -eq 1 ] && break
done < /proc/$pid/maps
[ $found -eq 0 ] && echo "NOT FOUND"
ls -l "$out" 2>/dev/null
