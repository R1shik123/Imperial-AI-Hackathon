#!/bin/bash
# Agent B (lead takeover, epoch 2): B1 candidate vs frozen v6, fresh seeds never used for fitting (13xxxxx).
# Pass 1 fixed clock (both bots' perf_counter frozen, so sampling loops complete; A/A gives identical replays).
# Pass 2 native clock at 25 ms with the 10 s bank. 7 internal fields x 7 and 8 seats x 12 rounds x 1,000 hands per arm.
cd "$(dirname "$0")/../../repo"
W=../b_work
LOG=$W/pair-e2/progress.log
i=0
for mode in fc native; do
  if [ $mode = fc ]; then CAND=$W/fc/bot_b1_fc.py; REF=$W/fc/bot_009492e_fc.py; base=1310000; else CAND=$W/cand/bot_b1.py; REF=$W/frozen/bot_009492e.py; base=1320000; fi
  i=0
  for seats in 7 8; do for field in pressure adaptive mixed tight exploiters soft tough; do
    seed=$((base + seats*100 + i)); i=$((i+1))
    out=$W/pair-e2/rec/$mode/${field}_s${seats}
    txt=$W/pair-e2/${mode}_${field}_s${seats}.txt
    [ -s "$txt" ] && grep -q "diff" "$txt" && continue
    echo "$(date -u +%FT%TZ) start $mode $field seats=$seats seed=$seed" >> $LOG
    python bench.py $CAND --vs $REF --field $field --seats $seats --rounds 12 --hands 1000 --jobs 4 --timeout 25 --seed $seed --record $out > $txt 2>&1
    echo "$(date -u +%FT%TZ) done $mode $field seats=$seats rc=$?" >> $LOG
  done; done
done
echo "$(date -u +%FT%TZ) ALL DONE" >> $LOG
