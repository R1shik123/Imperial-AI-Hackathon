#!/bin/bash
# Agent B internal game generation, epoch 1. v6 frozen blob 009492e. Seeds reserved for B (base 11xxxxx); not C holdout.
cd "$(dirname "$0")/../../repo"
BOT=../b_work/frozen/bot_009492e.py
i=0
for seats in 7 8; do for field in pressure adaptive mixed tight exploiters soft tough; do
  seed=$((1100000 + seats*10000 + i*100)); i=$((i+1))
  out=../b_work/gen-e1/rec/${field}_s${seats}
  [ -d "$out/candidate" ] && [ "$(ls $out/candidate | wc -l)" -ge 20 ] && continue
  echo "$(date -u +%FT%TZ) start $field seats=$seats seed=$seed" >> ../b_work/gen-e1/progress.log
  python bench.py $BOT --field $field --seats $seats --rounds 20 --hands 1000 --jobs 6 --timeout 25 --seed $seed --record $out > ../b_work/gen-e1/${field}_s${seats}.txt 2>&1
  echo "$(date -u +%FT%TZ) done $field seats=$seats rc=$?" >> ../b_work/gen-e1/progress.log
done; done
echo "$(date -u +%FT%TZ) ALL DONE" >> ../b_work/gen-e1/progress.log
