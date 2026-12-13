#!/usr/bin/env bash
# Общий проход внешних проверок. Цели, домены, IP и порты в коде ОТСУТСТВУЮТ:
# всё приходит из GitHub Secrets (WATCH_HTTP, WATCH_TCP) в формате
#   HTTP: имя|url|критерий     критерий: any | code=200 | code<500 | body=текст
#   TCP:  имя|host|порт
# Алерт: P1 в Telegram на ВТОРОМ провале подряд, плюс один раз «восстановлено».
set -u

STATE=${STATE_DIR:-state}
mkdir -p "$STATE"
FAILS_TO_ALERT=${FAILS_TO_ALERT:-2}
FAILED=()

say() { echo "[$(date -u +%H:%M:%SZ)] $*"; }

tg() {
  if [ -z "${TG_TOKEN:-}" ] || [ -z "${TG_CHAT:-}" ]; then say "tg: нет токена/чата"; return 0; fi
  curl -sS -m 12 -X POST "https://api.telegram.org/bot${TG_TOKEN}/sendMessage" \
    -H 'Content-Type: application/json' \
    -d "{\"chat_id\":${TG_CHAT},\"text\":\"P1 dostup-watchdog\\n$1\\n$(date -u +%Y-%m-%dT%H:%MZ) UTC\",\"disable_web_page_preview\":true}" \
    -o /dev/null || say "tg: отправка не удалась"
}

record() {
  local name=$1 ok=$2 note=$3 cnt=0
  name=$(printf '%s' "$name" | tr -c 'a-zA-Z0-9_.-' '_')
  [ -f "$STATE/$name" ] && cnt=$(cat "$STATE/$name" 2>/dev/null || echo 0)
  case "$cnt" in ''|*[!0-9]*) cnt=0 ;; esac
  if [ "$ok" = "1" ]; then
    if [ "$cnt" -ge "$FAILS_TO_ALERT" ]; then
      say "RECOVERED $name ($note)"
      tg "✅ восстановлено: $name ($note)"
    fi
    echo 0 > "$STATE/$name"
    say "ok $name ($note)"
  else
    cnt=$((cnt + 1))
    echo "$cnt" > "$STATE/$name"
    say "FAIL $name x$cnt ($note)"
    [ "$cnt" -ge "$FAILS_TO_ALERT" ] && FAILED+=("$name ($note)")
  fi
}

check_http() {
  local name=$1 url=$2 mode=$3 code body
  code=$(curl -sS -k -m 12 -o /tmp/body.$$ -w '%{http_code}' "$url" 2>/dev/null || echo 000)
  body=$(head -c 4096 /tmp/body.$$ 2>/dev/null || true)
  rm -f /tmp/body.$$
  case "$mode" in
    any)       { [ "$code" != "000" ] && [ "$code" -lt 500 ]; } && record "$name" 1 "HTTP $code" || record "$name" 0 "HTTP $code" ;;
    code=*)    exp=${mode#code=}; [ "$code" = "$exp" ] && record "$name" 1 "HTTP $code" || record "$name" 0 "HTTP $code, ждали $exp" ;;
    code\<*)   lim=${mode#code<}; { [ "$code" != "000" ] && [ "$code" -lt "$lim" ]; } && record "$name" 1 "HTTP $code" || record "$name" 0 "HTTP $code" ;;
    body=*)    needle=${mode#body=}; printf '%s' "$body" | grep -qF "$needle" && record "$name" 1 "маркер есть" || record "$name" 0 "маркера нет, ${#body} байт" ;;
    *)         say "WARN $name: неизвестный критерий '$mode'"; record "$name" 0 "критерий не распознан" ;;
  esac
}

check_tcp() {
  local name=$1 host=$2 port=$3
  if timeout 8 bash -c "cat < /dev/null > /dev/tcp/$host/$port" 2>/dev/null; then
    record "$name" 1 "tcp ok"
  else
    record "$name" 0 "tcp fail"
  fi
}

if [ -z "${WATCH_HTTP:-}" ] && [ -z "${WATCH_TCP:-}" ]; then
  say "ERROR: пусты WATCH_HTTP и WATCH_TCP — проверять нечего (секреты не заданы?)"
  exit 2
fi

while IFS='|' read -r name url mode; do
  case "$name" in ''|'#'*) continue ;; esac
  check_http "${name// /}" "$url" "${mode:-any}"
done <<< "${WATCH_HTTP:-}"

while IFS='|' read -r name host port; do
  case "$name" in ''|'#'*) continue ;; esac
  check_tcp "${name// /}" "${host// /}" "${port// /}"
done <<< "${WATCH_TCP:-}"

if [ ${#FAILED[@]} -gt 0 ]; then
  msg="⚠️ P1: недоступно 2 прогона подряд:"
  for f in "${FAILED[@]}"; do msg="$msg
• $f"; done
  tg "$msg"
fi

exit 0
