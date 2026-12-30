#!/bin/bash
# Every 5 s: used memory (MB), CPU busy %, running jobs. Read with: sort -k2 -n -r /var/log/remote-test-sample.log | head
read -r _ a b c d e f g h _ < /proc/stat
while sleep 5; do
  read -r _ A B C D E F G H _ < /proc/stat
  busy=$(( (A-a)+(B-b)+(C-c)+(F-f)+(G-g)+(H-h) )); idle=$(( (D-d)+(E-e) ))
  a=$A b=$B c=$C d=$D e=$E f=$F g=$G h=$H
  echo "$(date -u +%FT%TZ) $(awk '/^MemTotal/{t=$2} /^MemAvailable/{v=$2} END{printf "%d",(t-v)/1024}' /proc/meminfo) $((100*busy/(busy+idle+1))) $(pgrep -u runner -f 'timeout -k 30' | wc -l)" >> /var/log/remote-test-sample.log
done
