#!/usr/bin/env bash
# Wrapper para LaunchAgent — corre daily_engine.py de Art's Golf Cars.
set -euo pipefail
cd "$(dirname "$0")"
LOG="$(pwd)/daily.log"
{
  echo "── $(date '+%Y-%m-%d %H:%M:%S %Z') ──"
  # Blog articles to the Facebook Page (link post). Never blocks the daily engine.
  /usr/bin/python3 fb_blog.py 2>&1 || echo "fb_blog: failed (exit $?)"
  /usr/bin/env python3 daily_engine.py 2>&1
  echo ""
} >> "$LOG"
