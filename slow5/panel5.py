#!/usr/bin/env python3
# Panel DNS slow5 - single file, login GANTI_PASSWORD, port 2054
# Menu: generator config, tuning KCP, mode upstream (bebas SOCKS / VLESS tetap)
import base64, html, json, os, shutil, socket, subprocess, time, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

PASSWORD = "GANTI_PASSWORD"
UUID = "00000000-0000-4000-8000-000000000001"          # UUID client slow5 (config d2xray)
DOMAIN = "slow3.example.com"
STATE = "/etc/dnstt-slow5-tuning.json"
UPSTREAM_STATE = "/etc/dnstt-slow5-upstream.json"
MODE_STATE = "/etc/dnstt-slow5-mode.json"
# Gerbang bebas: dnstt-slow5 -> slow5-gateway 127.0.0.1:10009. Byte pertama
# 0x05 = SOCKS5 (client pilih VLESS tujuan sendiri), selain itu diteruskan
# ke inbound lama 10007 (profil lama / mode VLESS tetap). Gateway SELALU
# menerima dua-duanya; mode di panel ini cuma penanda cara pakai + info,
# tidak mematikan jalur mana pun.
GATEWAY_PORT = 10009
XRAY_CONFIG = "/usr/local/etc/xray/config.json"
DROPIN_DIR = "/etc/systemd/system/dnstt-slow5.service.d"
DROPIN = DROPIN_DIR + "/10-tuning.conf"
DEFAULT_WINDOW = 512
TUNING_WINDOW = 9000
# Upstream default: VLESS lokal Singapore. Inbound 10007 (dari DNSTT) di-routing
# ke outbound "upstream-slow5"; default-nya menunjuk inbound lokal 10008 supaya
# exit tetap Singapore. Ganti host/port/UUID di panel = exit pindah ke host itu
# (mis. Railway), gerbang DNS slow5 tetap di VPS ini.
LOCAL_EXIT_PORT = 10008
LOCAL_EXIT_UUID = "00000000-0000-4000-8000-000000000002"
DEFAULT_UPSTREAM = {"host": "127.0.0.1", "port": LOCAL_EXIT_PORT, "uuid": LOCAL_EXIT_UUID,
                    "network": "tcp", "path": "/", "tls": False, "sni": ""}

def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {"enabled": True, "window": TUNING_WINDOW}

def save_state(st):
    json.dump(st, open(STATE, "w"))

def load_upstream():
    try:
        up = dict(DEFAULT_UPSTREAM)
        up.update(json.load(open(UPSTREAM_STATE)))
        return up
    except Exception:
        return dict(DEFAULT_UPSTREAM)

def load_mode():
    try:
        mode = json.load(open(MODE_STATE)).get("mode", "bebas")
        return mode if mode in ("bebas", "tetap") else "bebas"
    except Exception:
        return "bebas"

def save_mode(mode):
    json.dump({"mode": mode}, open(MODE_STATE, "w"))

def apply_tuning(st):
    os.makedirs(DROPIN_DIR, exist_ok=True)
    window = int(st["window"]) if st.get("enabled") else DEFAULT_WINDOW
    window = max(128, min(32768, window))
    with open(DROPIN, "w") as f:
        f.write("[Service]\nEnvironment=SLOW5_KCP_WINDOW=%d\n" % window)
    subprocess.run(["systemctl", "daemon-reload"], check=False)
    subprocess.run(["systemctl", "restart", "dnstt-slow5"], check=False)
    return window

def build_outbound(up):
    stream = {"network": up["network"]}
    if up["network"] == "ws":
        stream["wsSettings"] = {"path": up["path"] or "/",
                                "headers": {"Host": up["sni"] or up["host"]}}
    if up["tls"]:
        stream["security"] = "tls"
        stream["tlsSettings"] = {"serverName": up["sni"] or up["host"],
                                 "allowInsecure": False}
    return {"tag": "upstream-slow5", "protocol": "vless",
            "settings": {"vnext": [{"address": up["host"], "port": int(up["port"]),
                                    "users": [{"id": up["uuid"], "encryption": "none"}]}]},
            "streamSettings": stream}

def apply_upstream(up):
    """Terapkan upstream ke config Xray. Return (ok, pesan). Gagal = rollback."""
    cfg = json.load(open(XRAY_CONFIG))
    # inbound exit lokal (tujuan upstream default), dibuat kalau belum ada
    if not any(i.get("tag") == "vless-slow5-local-exit" for i in cfg["inbounds"]):
        cfg["inbounds"].append({
            "tag": "vless-slow5-local-exit", "listen": "127.0.0.1",
            "port": LOCAL_EXIT_PORT, "protocol": "vless",
            "settings": {"clients": [{"id": LOCAL_EXIT_UUID, "level": 0,
                                      "email": "slow5-exit@example.com"}],
                         "decryption": "none"},
            "streamSettings": {"network": "tcp"}})
    # outbound upstream: ganti yang lama, taruh di belakang direct.
    # PENTING: outbound pertama = default semua inbound tak ber-rule;
    # upstream di depan bikin exit lokal (10008) dan slow3/slow4 ikut loop.
    cfg["outbounds"] = [o for o in cfg["outbounds"] if o.get("tag") != "upstream-slow5"]
    cfg["outbounds"].append(build_outbound(up))
    # routing: inbound slow5 (10007) -> upstream, exit lokal (10008) -> direct;
    # rule lain dipertahankan, rule api tetap di depan
    routing = cfg.setdefault("routing", {})
    rules = [r for r in routing.get("rules", [])
             if not ({"vless-slow5-upstream", "vless-slow5-local-exit"}
                     & set(r.get("inboundTag") or []))]
    rules.append({"type": "field", "inboundTag": ["vless-slow5-upstream"],
                  "outboundTag": "upstream-slow5"})
    rules.append({"type": "field", "inboundTag": ["vless-slow5-local-exit"],
                  "outboundTag": "direct"})
    routing["rules"] = rules
    backup = "/root/xray-config-pre-upstream-%s.json" % time.strftime("%Y%m%d%H%M%S")
    shutil.copy(XRAY_CONFIG, backup)
    tmp = XRAY_CONFIG + ".tmp.json"  # ekstensi .json wajib, Xray menolak format lain
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=1)
    test = subprocess.run(["/usr/local/bin/xray", "run", "-test", "-config", tmp],
                          capture_output=True, text=True)
    if test.returncode != 0:
        os.unlink(tmp)
        return False, "Config ditolak Xray, tidak diterapkan. " + (test.stderr or test.stdout)[-300:]
    os.replace(tmp, XRAY_CONFIG)
    subprocess.run(["systemctl", "restart", "xray"], check=False)
    time.sleep(2)
    if svc("xray") != "active":
        shutil.copy(backup, XRAY_CONFIG)
        subprocess.run(["systemctl", "restart", "xray"], check=False)
        return False, "Xray gagal start, config dikembalikan dari backup " + backup
    json.dump(up, open(UPSTREAM_STATE, "w"))
    return True, ("Upstream diterapkan: %s:%s (%s%s), Xray direstart. Backup: %s"
                  % (up["host"], up["port"], up["network"],
                     "+TLS" if up["tls"] else "", backup))

def svc(name):
    r = subprocess.run(["systemctl", "is-active", name], capture_output=True, text=True)
    return r.stdout.strip()

def esc(v):
    return html.escape(str(v), quote=True)

def page(msg=""):
    st = load_state()
    up = load_upstream()
    link = ("vless://%s@%s:53?encryption=none&security=none&type=dnstt&domain=%s"
            "&transport=udp&qtype=SPF&resolver=operator#SlowDNS-baru-slow5" % (UUID, DOMAIN, DOMAIN))
    checked = "checked" if st.get("enabled") else ""
    tls_checked = "checked" if up["tls"] else ""
    tcp_sel = "selected" if up["network"] == "tcp" else ""
    ws_sel = "selected" if up["network"] == "ws" else ""
    is_local = up["host"] in ("127.0.0.1", "localhost")
    up_label = "lokal Singapore (default)" if is_local else "%s:%s" % (up["host"], up["port"])
    mode = load_mode()
    mode_label = ("Bebas (SOCKS, client pilih VLESS)" if mode == "bebas"
                  else "VLESS tetap (upstream di bawah)")
    bebas_checked = "checked" if mode == "bebas" else ""
    tetap_checked = "checked" if mode == "tetap" else ""
    gw = svc('slow5-gateway')
    return f"""<!doctype html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Panel DNS slow5</title>
<style>body{{font-family:sans-serif;background:#0f172a;color:#e2e8f0;margin:0;padding:20px}}
.card{{background:#1e293b;border-radius:12px;padding:18px;margin:0 auto 16px;max-width:640px}}
h1{{font-size:20px}}h2{{font-size:16px;color:#60a5fa}}
input[type=text],input[type=number],select{{width:100%;padding:10px;border-radius:8px;border:1px solid #334155;background:#0f172a;color:#e2e8f0;box-sizing:border-box;margin:6px 0}}
button{{background:#2563eb;color:#fff;border:0;padding:10px 18px;border-radius:8px;cursor:pointer}}
.ok{{color:#4ade80}}.bad{{color:#f87171}}label{{font-size:13px;color:#94a3b8}}</style></head><body>
<div class="card"><h1>Panel DNS slow5</h1>
<p>Server DNSTT sendiri (source terbuka) di Singapore<br>
Domain NS: <b>{DOMAIN}</b> &middot; KCP window server: <b>{st["window"] if st.get("enabled") else DEFAULT_WINDOW}</b><br>
Mode upstream: <b>{esc(mode_label)}</b> &middot; Upstream VLESS tetap: <b>{esc(up_label)}</b></p>
<p>UDP 53 dual-stack IPv4+IPv6: hostname ns tujuan NS domain ini boleh punya record A (IPv4) dan/atau AAAA (IPv6 publik statis). Config yang digenerate tidak berubah.</p>
<p>Status: dnstt-slow5 <b class="{'ok' if svc('dnstt-slow5') == 'active' else 'bad'}">{svc('dnstt-slow5')}</b> &middot; gateway <b class="{'ok' if gw == 'active' else 'bad'}">{gw}</b> &middot; demux <b>{svc('dns-demux')}</b> &middot; xray <b>{svc('xray')}</b></p>
<p>{esc(msg)}</p></div>
<div class="card"><h2>Generator Config VLESS+DNSTT (resolver operator)</h2>
<label>Nama config</label>
<input type="text" id="cfgName" value="SlowDNS-baru-slow5" oninput="upd()">
<label>Link config (paste di impor d2xray)</label>
<input type="text" id="cfgLink" readonly value="{link}">
<button onclick="navigator.clipboard.writeText(document.getElementById('cfgLink').value);this.innerText='Tersalin'">Copy</button>
</div>
<div class="card"><h2>Mode Upstream</h2>
<p><label>Gateway slow5 (127.0.0.1:{GATEWAY_PORT}, status: <b>{gw}</b>) selalu
menerima dua jalur sekaligus, pilihan di sini cuma penanda cara pakai:</label></p>
<form method="post" action="/mode">
<p><label><input type="radio" name="mode" value="bebas" {bebas_checked}>
<b>Bebas (SOCKS, client pilih VLESS)</b> — client d2xray dial SOCKS5 di dalam
DNSTT slow5, lalu VLESS tujuan bebas dipilih client (host mana pun).
Tidak ada yang perlu diset di server; mode ini info saja.</label></p>
<p><label><input type="radio" name="mode" value="tetap" {tetap_checked}>
<b>VLESS tetap</b> — profil lama: client kirim VLESS langsung, exit ikut
upstream yang diset di kartu bawah. Profil lama tetap jalan di mode mana pun.</label></p>
<button type="submit">Simpan Mode</button>
</form></div>
<div class="card"><h2>Upstream VLESS Tetap (bebas diganti)</h2>
<p><label>Gerbang DNS slow5 tetap di VPS ini, exit internet ikut upstream ini.
Default lokal Singapore. Isi host luar (mis. VLESS di Railway) buat pindah exit.
Balik default: host 127.0.0.1, port {LOCAL_EXIT_PORT}, UUID {LOCAL_EXIT_UUID}, tcp, TLS off.</label></p>
<label>Paste link vless:// (opsional, kolom di bawah terisi otomatis)</label>
<input type="text" id="upLink" placeholder="vless://uuid@host:443?security=tls&type=ws&path=/...&sni=..." oninput="parseLink()">
<form method="post" action="/upstream">
<label>Host</label>
<input type="text" name="host" id="upHost" value="{esc(up['host'])}" required>
<label>Port</label>
<input type="number" name="port" id="upPort" value="{esc(up['port'])}" min="1" max="65535" required>
<label>UUID</label>
<input type="text" name="uuid" id="upUuid" value="{esc(up['uuid'])}" required>
<label>Network</label>
<select name="network" id="upNet">
<option value="tcp" {tcp_sel}>tcp</option>
<option value="ws" {ws_sel}>ws</option>
</select>
<label>Path (khusus ws)</label>
<input type="text" name="path" id="upPath" value="{esc(up['path'])}">
<label><input type="checkbox" name="tls" id="upTls" {tls_checked}> TLS ON</label>
<label>SNI (kosong = pakai host)</label>
<input type="text" name="sni" id="upSni" value="{esc(up['sni'])}">
<button type="submit">Simpan + Terapkan + Restart Xray</button>
</form></div>
<div class="card"><h2>Tuning KCP Window Server</h2>
<form method="post" action="/tuning">
<label><input type="checkbox" name="enabled" {checked}> Tuning ON (OFF = default {DEFAULT_WINDOW}, aman)</label>
<label>KCP Window (128-32768, tuning bawaan {TUNING_WINDOW})</label>
<input type="number" name="window" value="{st['window']}" min="128" max="32768">
<button type="submit">Terapkan + Restart slow5</button>
</form></div>
<div class="card"><h2>Service</h2>
<form method="post" action="/restart"><button type="submit">Restart slow5</button></form>
</div>
<script>
function upd(){{var n=document.getElementById('cfgName').value.trim()||'SlowDNS-baru-slow5';
document.getElementById('cfgLink').value='vless://{UUID}@{DOMAIN}:53?encryption=none&security=none&type=dnstt&domain={DOMAIN}&transport=udp&qtype=SPF&resolver=operator#'+encodeURIComponent(n);}}
function parseLink(){{try{{var u=new URL(document.getElementById('upLink').value.trim());
if(u.protocol!=='vless:')return;
document.getElementById('upUuid').value=decodeURIComponent(u.username);
document.getElementById('upHost').value=u.hostname;
document.getElementById('upPort').value=u.port||443;
var q=u.searchParams;
document.getElementById('upNet').value=(q.get('type')==='ws')?'ws':'tcp';
document.getElementById('upPath').value=q.get('path')||'/';
document.getElementById('upTls').checked=(q.get('security')==='tls');
document.getElementById('upSni').value=q.get('sni')||q.get('host')||'';
}}catch(e){{}}}}
</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def auth(self):
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                u, p = base64.b64decode(h[6:]).decode().split(":", 1)
                return p == PASSWORD
            except Exception:
                return False
        return False
    def send_html(self, body):
        b = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def deny(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Panel slow5"')
        self.end_headers()
    def do_GET(self):
        if not self.auth():
            return self.deny()
        self.send_html(page())
    def do_POST(self):
        if not self.auth():
            return self.deny()
        n = int(self.headers.get("Content-Length", 0))
        data = urllib.parse.parse_qs(self.rfile.read(n).decode())
        def one(k, d=""):
            return data.get(k, [d])[0].strip()
        if self.path == "/tuning":
            st = {"enabled": "enabled" in data,
                  "window": int(data.get("window", [TUNING_WINDOW])[0])}
            save_state(st)
            w = apply_tuning(st)
            self.send_html(page("Tuning diterapkan: KCP window server = %d, slow5 direstart." % w))
        elif self.path == "/upstream":
            try:
                up = {"host": one("host"), "port": int(one("port", "443")),
                      "uuid": one("uuid"),
                      "network": one("network", "tcp") if one("network", "tcp") in ("tcp", "ws") else "tcp",
                      "path": one("path", "/") or "/", "tls": "tls" in data,
                      "sni": one("sni")}
                if not up["host"] or not up["uuid"] or not (1 <= up["port"] <= 65535):
                    raise ValueError("host/UUID kosong atau port di luar 1-65535")
            except Exception as e:
                return self.send_html(page("Upstream tidak diterapkan: %s" % e))
            ok, msg = apply_upstream(up)
            self.send_html(page(msg))
        elif self.path == "/mode":
            mode = one("mode", "bebas")
            if mode not in ("bebas", "tetap"):
                mode = "bebas"
            save_mode(mode)
            self.send_html(page(
                "Mode upstream disimpan: %s. Gateway tetap menerima SOCKS bebas "
                "dan profil lama sekaligus, tidak ada service yang direstart."
                % ("Bebas (SOCKS)" if mode == "bebas" else "VLESS tetap")))
        elif self.path == "/restart":
            subprocess.run(["systemctl", "restart", "dnstt-slow5"], check=False)
            self.send_html(page("slow5 direstart."))
        else:
            self.send_html(page())

class DualStackHTTPServer(HTTPServer):
    # [::]:2054 dengan V6ONLY=0 = IPv6 + IPv4 (v4-mapped) satu socket.
    address_family = socket.AF_INET6
    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

if __name__ == "__main__":
    try:
        DualStackHTTPServer(("::", 2054), H).serve_forever()
    except OSError:
        # VPS tanpa IPv6: panel tetap jalan IPv4 saja.
        HTTPServer(("0.0.0.0", 2054), H).serve_forever()
