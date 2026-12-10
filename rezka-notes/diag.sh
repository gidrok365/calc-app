#!/usr/bin/env bash
# Compact diagnostics for REZKA Notes (prints no secrets)
echo "== caddy mounts / networks"
docker inspect caddy-caddy-1 -f '{{range .Mounts}}{{.Source}}->{{.Destination}} {{end}}' 2>/dev/null | tr ' ' '\n' | grep -v '^$' | grep -iv data
docker inspect caddy-caddy-1 -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'
echo "== sites (host lines)"
SITES=$(docker inspect caddy-caddy-1 -f '{{range .Mounts}}{{if eq .Destination "/etc/caddy/sites"}}{{.Source}}{{end}}{{end}}')
[ -z "$SITES" ] && SITES=/opt/apps/caddy/sites
for f in "$SITES"/*.caddy; do printf '%s: ' "$(basename "$f")"; grep -m1 -E '\{' "$f" | sed 's/{//'; grep -m1 -oE 'reverse_proxy [^ ]+' "$f"; done 2>/dev/null
echo "== bots by token location"
for f in $(grep -rlsE '^(export )?BOT_TOKEN=' /opt/apps /opt/backups /home/ubuntu --include='*.env' --include='.env*' 2>/dev/null | grep -v example | head -12); do
  t=$(grep -hE '^(export )?BOT_TOKEN=' "$f" | tail -1 | sed -E 's/^(export )?BOT_TOKEN=//; s/["'\'']//g')
  u=$(curl -fsS -m 5 "https://api.telegram.org/bot$t/getMe" | sed -n 's/.*"username":"\([^"]*\)".*/\1/p')
  echo "$f -> @${u:-?}"
done
echo "== notes bot log"
docker logs --tail 5 rezka-notes 2>&1 | cut -c1-120
