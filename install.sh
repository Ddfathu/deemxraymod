#!/bin/bash
# d2slowdns-bundle installer - Ubuntu 22.04/24.04, jalankan sebagai root
set -e
DOMAIN_PANEL="${1:-ns1.example.com}"   # A record ke IP VPS ini
DOMAIN_SLOW1="${2:-slow1.example.com}" # NS record ke DOMAIN_PANEL
DOMAIN_SLOW2="${3:-slow2.example.com}" # NS record ke DOMAIN_PANEL (Trojan)
DOMAIN_SLOW3="${4:-slow3.example.com}" # NS record ke DOMAIN_PANEL (server bebas)
PANEL_PASS="${5:-}" # opsional: instalasi tanpa password, password akun diatur di panel
DIR="$(cd "$(dirname "$0")" && pwd)"
apt-get update -y
apt-get install -y curl gcc golang-go python3 unzip
# Node 22
if ! command -v node >/dev/null; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
  apt-get install -y nodejs
fi
# Xray resmi (fork DNSTT bila punya binary sendiri taruh di /usr/local/bin/xray)
if [ ! -x /usr/local/bin/xray ]; then
  bash -c "$(curl -L https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
fi
mkdir -p /etc/noobzvpns/app /usr/local/etc/xray /etc/d2slowdns
cp "$DIR/panel-noobz/bundle.cjs" /etc/noobzvpns/app/
# public/assets wajib: tanpa ini panel blank (app.js/css/font 404)
mkdir -p /etc/noobzvpns/app/public
cp -r "$DIR/panel-noobz/public/." /etc/noobzvpns/app/public/
for f in /etc/noobzvpns/app/public/assets/fonts/*.woff2.b64; do
  [ -e "$f" ] && base64 -d "$f" > "${f%.b64}" && rm -f "$f"
done
# demux UDP 53
gcc -O2 -o /usr/local/bin/dns-demux "$DIR/demux/dns-demux.c" -lpthread
# server slow bebas + gateway + panel5
(cd "$DIR/slow5/src" && go build -o /usr/local/bin/dnstt-server ./dnstt-server)
(cd "$DIR/slow5/gateway" && go build -o /usr/local/bin/slow5-gateway .)
cp "$DIR/slow5/panel5.py" /etc/d2slowdns/panel5.py
cat > /etc/d2slowdns/env <<EOF
DOMAIN_PANEL=$DOMAIN_PANEL
DOMAIN_SLOW1=$DOMAIN_SLOW1
DOMAIN_SLOW2=$DOMAIN_SLOW2
DOMAIN_SLOW3=$DOMAIN_SLOW3
PANEL_PASS=$PANEL_PASS
EOF
for svc in noobzvpns-api dns-demux dnstt-slow5 slow5-gateway panel5; do
  cp "$DIR/systemd/$svc.service" /etc/systemd/system/ 2>/dev/null || true
done
systemctl daemon-reload
systemctl enable --now xray dns-demux dnstt-slow5 slow5-gateway panel5 noobzvpns-api || true
echo "Selesai. Panel utama: http://$DOMAIN_PANEL:2053/panel  Panel slow bebas: http://$DOMAIN_PANEL:2054/"
echo "DNS: A $DOMAIN_PANEL -> IPv4 VPS; bila VPS punya IPv6 publik tambahkan juga AAAA $DOMAIN_PANEL -> IPv6 VPS (demux UDP 53 sudah dual-stack IPv4+IPv6); NS $DOMAIN_SLOW1/$DOMAIN_SLOW2/$DOMAIN_SLOW3 -> $DOMAIN_PANEL"
