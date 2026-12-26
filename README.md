# d2slowdns-bundle

Bundel server SlowDNS (DNSTT) lengkap: panel utama hasil rombak (generator config
VLESS+DNSTT dan Trojan+DNSTT resolver operator, menu Tuning SlowDNS toggle,
menu Upstream VLESS multi Dalam/Luar), server DNSTT source terbuka dengan
gateway SOCKS (client bebas pilih VLESS tujuan) plus panelnya sendiri, dan
demux DNS C untuk berbagi port UDP 53.

## Syarat

- VPS Ubuntu 22.04/24.04, akses root, port UDP 53 bebas.
- Domain: satu A record untuk panel (mis. `ns1.example.com` ke IP VPS) dan
  NS record untuk tiap domain SlowDNS (mis. `slow1.example.com` NS ke
  `ns1.example.com`).

## Install satu perintah

```bash
git clone https://github.com/Ddfathu/deemxraymod.git
cd deemxraymod
sudo bash install.sh ns1.example.com slow1.example.com slow2.example.com slow3.example.com
```

Argumen: domain panel, domain SlowDNS VLESS, domain SlowDNS Trojan, domain
SlowDNS bebas. Instalasi tanpa password. Semua domain/IP/UUID adalah input
install, tidak ada yang tertanam di bundel.

## Cara pakai

- Panel utama: `http://ns1.example.com:2053/panel` — dashboard langsung
  masuk tanpa password. Setup pertama pilih Normal VPS (IP publik) atau
  NAT VPS with Cloudflared, isi domain panel dan NS domain SlowDNS, install
  layanan dari panel tanpa password. Hanya admin yang bisa bikin / mengubah akun: klik tombol
  **Login Admin** di sidebar, masukkan password panel, sesudah itu bikin
  akun Xray, SSH, dan lain-lain tanpa password berulang. Selesai klik
  **Logout Admin**. Ambil config dari tombol Copy Link
  (resolver operator, QType SPF).
- Menu Tuning SlowDNS: toggle ON/OFF, OFF kembali persis default aman.
- Menu Upstream VLESS: mode Dalam (Xray lokal) atau Luar (paste link
  `vless://...` bebas, mis. dari Railway).
- Menu Jalur SlowDNS: toggle **Demux IPv6** ON/OFF (ON = UDP 53 dual-stack
  IPv4+IPv6, OFF = IPv4 saja) dan **Upstream Hop** ON/OFF (ON = slow VLESS
  lewat hop upstream Dalam/Luar, OFF = direct tanpa hop, jalur lama).
  Default mengikuti kondisi server sekarang; OFF dua-duanya = persis jalur
  lama. Buat A/B speed: matikan, tes, kalau speed tetap sama nyalakan lagi.
  Hanya admin yang bisa mengubahnya.
- Panel server bebas: `http://ns1.example.com:2054/` — generator config,
  tuning KCP window, mode upstream Bebas (client pilih VLESS tujuan di
  aplikasi) atau VLESS tetap.
- Client: d2xray profil Xray+SlowDNS, QType SPF, resolver operator.

## Catatan

- Binary Xray fork DNSTT untuk panel utama: bila punya binary sendiri taruh
  di `/usr/local/bin/xray` sebelum install; tanpa itu installer memasang Xray
  resmi (fitur DNSTT fork tidak ada di Xray resmi).
- Dashboard terbuka tanpa password untuk lihat; jaga URL panel. Membuat /
  mengubah akun wajib login admin, non-admin ditolak backend (401).

## IPv6 / dual-stack

Server SlowDNS dengar UDP 53 di IPv4 **dan** IPv6 sekaligus (dual-stack):

- Demux C (`demux/dns-demux.c`) bind `0.0.0.0:53` + `[::]:53`
  (`IPV6_V6ONLY=1`). Atur lewat env: `DEMUX_BIND` (IPv4), `DEMUX_BIND6`
  (IPv6, default `::`), `DEMUX_IPV6=0` untuk mematikan IPv6. Alternatif
  Python-nya `demux/dns-demux.py` perilaku sama.
- Server bebas (slow5) bind `-udp "[::]:5356"` dan panel5 dengar
  `[::]:2054` (IPv4 tetap diterima sebagai v4-mapped).
- Backend DNSTT di belakang demux tetap `127.0.0.1`, tidak perlu diubah.
  Balasan demux dikirim lewat family client-nya: query IPv4 dibalas IPv4,
  query IPv6 dibalas IPv6. **Config lama tidak berubah** — generator tetap
  menghasilkan link yang sama (domain SlowDNS, resolver operator, QType SPF).
- Kalau VPS tidak punya IPv6, bind IPv6 gagal dengan peringatan dan semua
  service tetap jalan IPv4 saja. Tidak ada yang perlu dimatikan manual.

Supaya resolver benar-benar memakai jalur IPv6, hostname ns tujuan NS harus
punya record **AAAA** di samping A, contoh:

```
ns1.example.com    A     203.0.113.10
ns1.example.com    AAAA  2001:db8::10
slow1.example.com  NS    ns1.example.com
slow2.example.com  NS    ns1.example.com
slow3.example.com  NS    ns1.example.com
```

Catatan: AAAA hanya berguna bila IPv6 VPS itu publik, statis, dan UDP 53
IPv6 dibuka di firewall/security group provider. IPv6 dinamis/berubah-ubah
jangan dipasang sebagai AAAA. Tanpa AAAA pun tidak apa-apa: jalur IPv4 lama
tetap jalan seperti biasa.
