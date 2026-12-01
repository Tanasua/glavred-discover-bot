#!/usr/bin/env bash
# Цикл раз на 2 хв (фідбек має прийти ≤5 хв після виходу): читає робочі чати й sitemap (bot.collect).
# Коли з'являються нові статті, друкує рядок "PENDING <n>" — на нього реагує Claude:
# оцінює (prompts/review.md), пише work/reviews.json і запускає bot.publish,
# який прибирає work/pending.json. Поки черга не оброблена, collect не запускається.
cd "$(dirname "$0")/.." || exit 1
mkdir -p work
INTERVAL="${INTERVAL:-120}"
while true; do
  if [ ! -f work/pending.json ]; then
    out=$(python -m bot.collect 2>>work/watch.log)
    rc=$?
    n=$(printf '%s' "$out" | sed -nE 's/^pending: ([0-9]+).*/\1/p')
    if [ $rc -ne 0 ]; then
      echo "ERROR collect rc=$rc $(date -Is) — див. work/watch.log"
      rm -f work/pending.json
    elif [ "${n:-0}" = "0" ]; then
      rm -f work/pending.json
    else
      echo "PENDING $n $(date -Is)"
    fi
  fi
  sleep "$INTERVAL"
done
