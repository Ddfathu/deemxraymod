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
