#!/bin/bash
# SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
# /opt/chamber-browsercheck/run.sh <app-dir> [keep-screenshots-dir]   (T-0173, called by chamber-deploy; safe to run by hand as root)
# Starts a PRIVATE copy of the given app tree on 127.0.0.1 with throwaway data and test hooks, then lets a headless browser
# (user chamber-check, which owns nothing and can read nothing of Chamber's) use it like a person. Exit 0 = every check passed.
# The live service, its data and its secrets are not involved: the copy gets an empty environment and dummy Stripe values.
# T-0369 (24 Nov 2026): the phone-size pass and the desktop-size pass are two runs of the same script against the same private
# copy, one after the other, each with its own time limit (LIMIT below). Before, both shared one 300-second limit and the whole
# check took 291 to 301 seconds. A tree whose tools/browser-check.js cannot run one size at a time (every version before T-0369,
# so every rollback target) is checked exactly as before: one run, 300 seconds.
# The last line printed is always "<n> passed, <m> failed" for the whole check; chamber-deploy reads that line and the exit code.
set -uo pipefail
APP=${1:?usage: run.sh <app-dir> [keep-screenshots-dir]}; KEEP=${2:-}; BC=/opt/chamber-browsercheck
[ -f "$APP/tools/browser-check.js" ] || { echo "no tools/browser-check.js in $APP"; exit 2; }
W=$(mktemp -d /tmp/chamber-bc.XXXXXX); chmod 755 "$W"; mkdir "$W/data" "$W/out"; chown chamber "$W/data"; chown chamber-check "$W/out"
touch "$W/server.log"; chown chamber "$W/server.log"; chmod 644 "$W/server.log"
install -m 644 "$APP/tools/browser-check.js" "$W/check.js"
PORT=$((30000 + RANDOM % 20000)); SP=""
cleanup() { [ -n "$SP" ] && kill "$SP" 2>/dev/null; [ -n "$KEEP" ] && { mkdir -p "$KEEP"; cp "$W"/out/*.png "$KEEP"/ 2>/dev/null; cp "$W/server.log" "$KEEP"/ 2>/dev/null; }; rm -rf "$W"; }
trap cleanup EXIT
cd "$W/data" || exit 2
# T-0520 (5 Dec 2026): the copy allows 120 changes a minute per person, not the 60 of a live workspace. The check is one robot going
# through the whole app in three minutes: on 5 Dec its owner made 58 of the 60 allowed changes in one minute (the live check), and
# a faster draft of the check got "Slow down" (429). With the faster check (T-0520 part 2) and 120 a minute, its owner made at most
# 64 changes in one minute (5 Dec, 6 passes, X-RateLimit-Limit 120 seen on each). The limit itself is tested in test_isolation.js
# (makeLimiter, with a clock of its own), and test_isolation and test_permissions raise it for their copies too. A page that sends
# changes in a loop still shows here: 120 is nearly twice the most the check makes in a minute.
# T-0554 (8 Dec 2026): the copy also allows 60 sign-ins a minute per address, not the 10 of a live server. Sign-up, sign-in, password
# reset and the pairing start all count toward it, and every request of the check comes from one address. In a server log kept on
# 8 Dec there were 11 of them in one 60-second window where the phone pass ends and the desktop pass begins: the 11th (the pairing
# start in the desktop Settings step) got "Too many attempts" (429), and 31 more desktop steps failed after it. That happens when an
# earlier step is slow by about 12 seconds, so one real failure looked 30 times bigger. The limit of 10 itself is tested in
# test_isolation.js, on a copy left at the default.
sudo -u chamber env -i PATH="$PATH" HOME="$W/data" CHAMBER_ACCOUNTS=1 CHAMBER_STRIPE_SECRET=sk_test_dummy CHAMBER_STRIPE_WEBHOOK_SECRET=whsec_dummy CHAMBER_STRIPE_PRICE=price_dummy CHAMBER_STRIPE_PRICE_COMPANY=price_company_dummy CHAMBER_STRIPE_TEAM_MONTH=price_team_month_dummy CHAMBER_STRIPE_TEAM_YEAR=price_team_year_dummy CHAMBER_STRIPE_COMPANY_MONTH=price_company_month_dummy CHAMBER_STRIPE_COMPANY_YEAR=price_company_year_dummy \
  CHAMBER_WRITES_PER_MINUTE=120 CHAMBER_LOGIN_PER_MINUTE=60 CHAMBER_PUBLIC_URL="http://127.0.0.1:$PORT" CHAMBER_PORT="$PORT" CHAMBER_HOST=127.0.0.1 CHAMBER_TEST_HOOKS=1 CHAMBER_TRIAL_DAYS=14 CHAMBER_TRIAL_SIGNUPS_PER_IP_DAY=50 \
  CHAMBER_DATA="$W/data/chamber.json" CHAMBER_REVIEWS="$W/data/reviews.json" CHAMBER_TICKETS_FILE="$W/data/tickets.json" CHAMBER_TICKETS_CLI="$APP/tickets-cli.js" \
  node --disable-warning=ExperimentalWarning "$APP/server.js" >> "$W/server.log" 2>&1 &
SP=$!
for i in $(seq 1 50); do curl -s -m 2 "http://127.0.0.1:$PORT/api/health" | grep -q '"ok":true' && break; sleep 0.2; done
curl -s -m 2 "http://127.0.0.1:$PORT/api/health" | grep -q '"ok":true' || { echo "the private copy did not start:"; tail -5 "$W/server.log"; exit 1; }
cd "$W/out" || exit 2
check() {   # check <limit in seconds> [phone|desktop]: one run of the script as chamber-check; without a size, the whole check
  sudo -u chamber-check env -i PATH="$PATH" HOME="$W/out" NODE_PATH="$BC/node_modules" PLAYWRIGHT_BROWSERS_PATH="$BC/browsers" \
    timeout -k 15 "$1" node "$W/check.js" "http://127.0.0.1:$PORT" "$W/server.log" "$W/out" ${2:+"$2"}   # T-0382: a pass that does not end when told to is killed 15 seconds later (exit code 137)
}
if ! grep -q 'T-0369: one size per run' "$W/check.js"; then check 300; exit $?; fi   # an older tree: one run, the old limit
LIMIT=240; P=0; F=0
for size in phone desktop; do
  t0=$(date +%s); check "$LIMIT" "$size" 2>&1 | tee "$W/pass.log"; rc=${PIPESTATUS[0]}; el=$(( $(date +%s) - t0 ))
  sum=$(grep -E '^[0-9]+ passed, [0-9]+ failed$' "$W/pass.log" | tail -1 || true)   # T-0382: the result line is looked for, so a line printed after it cannot hide it
  if [ -n "$sum" ]; then p=${sum%% *}; f=${sum#*, }; f=${f%% *}; P=$((P + p)); F=$((F + f)); else f=0; fi
  if [ "$rc" = 124 ]; then echo "  FAIL the $size pass did not finish within its limit of $LIMIT seconds"; F=$((F + 1))
  elif [ "$rc" = 137 ]; then echo "  FAIL the $size pass did not finish within its limit of $LIMIT seconds and had to be killed, or was killed some other way such as the server running out of memory (exit code 137)"; F=$((F + 1))
  elif [ -z "$sum" ]; then echo "  FAIL the $size pass ended without a result line (exit code $rc)"; F=$((F + 1))
  elif [ "$rc" != 0 ] && [ "$f" = 0 ]; then echo "  FAIL the $size pass ended with exit code $rc although it counted no failure"; F=$((F + 1))
  elif [ "$rc" = 0 ] && [ "$f" != 0 ]; then echo "  FAIL the $size pass counted $f failed but ended with exit code 0"; fi
  echo "  time $size pass: $el of $LIMIT seconds"
  [ $((el * 5)) -gt $((LIMIT * 4)) ] && echo "  note: the $size pass used more than 80% of its limit. Find the slow steps (the \"time\" lines above) before it fails on time."
done
echo "$P passed, $F failed"
[ "$F" = 0 ]
