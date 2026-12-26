# DeemXrayMod

Bundel server **SlowDNS (DNSTT)** lengkap dengan panel web hasil rombak total.
Satu bundel ini berisi panel utama, server DNSTT source terbuka dengan gateway
bebas, panel server bebas, dan demux DNS supaya beberapa layanan SlowDNS bisa
berbagi port UDP 53 di satu VPS.

Dibuat supaya install di VPS baru cukup satu perintah, tanpa bergantung URL
installer pihak lain.

---

## Ini apa?

SlowDNS adalah tunnel yang membungkus trafik di dalam query DNS. Client
(misalnya aplikasi d2xray di HP) mengirim query DNS ke domain SlowDNS kamu,
query itu diteruskan resolver operator ke VPS kamu di port UDP 53, lalu server
DNSTT di VPS membuka tunnel-nya dan meneruskan trafik ke internet lewat
VLESS/Trojan.

Bundel ini menyediakan sisi servernya:

| Bagian | Fungsi |
| --- | --- |
| Panel utama (DeemXrayMod) | Dashboard, bikin akun, generator config, tuning, upstream |
| Server DNSTT source terbuka | Gerbang SlowDNS bebas, client bisa pilih VLESS tujuan sendiri |
| Panel server bebas | Generator config + tuning untuk server DNSTT bebas |
| Demux DNS (C) | Membagi port UDP 53 ke beberapa layanan SlowDNS sekaligus |

---

## Fitur panel utama

- **Dashboard langsung masuk tanpa password.** Buka URL panel, langsung
  tampil dashboard. Mode tamu hanya bisa lihat.
- **Login / Logout Admin.** Di sidebar ada tombol **Login Admin**. Hanya
  admin yang sudah login yang bisa bikin, mengubah, dan menghapus akun.
  Non-admin yang mencoba bikin akun ditolak backend (401). Selesai kerja,
  klik **Logout Admin** untuk kembali ke mode tamu.
- **Create SlowDNS.** Bikin akun SlowDNS, config-nya langsung muncul siap
  copy: VLESS+DNSTT dan Trojan+DNSTT, QType SPF, resolver operator.
- **Create Xray.** Bikin akun VLESS / VMess / Trojan biasa (WebSocket, dll).
- **Create SSH.** Bikin akun SSH (OpenSSH / Dropbear / SSH-WS).
- **Create Noobz.** Bikin akun layanan Noobz VPN.
- Setiap akun bisa diatur masa aktif (hari), maksimal device, dan limit
  bandwidth. Akun yang dihapus config-nya ikut mati.
- **Generator config DNSTT.** Tombol Copy Link menghasilkan link config
  SlowDNS siap paste ke aplikasi client, resolver operator (bukan Google),
  QType SPF.
- **Menu Tuning SlowDNS.** Toggle **ON/OFF**. OFF = kembali persis ke
  setting default aman. ON = nilai tuning yang bisa diedit (buffer UDP,
  policy bufferSize, KCP window server). Ada tombol Terapkan, Xray
  direstart otomatis. Setting tuning tersimpan dan tidak hilang saat panel
  direstart.
- **Menu Upstream VLESS multi.** Dua mode:
  - **Dalam** — exit internet lewat Xray lokal di VPS ini (default).
  - **Luar** — paste link `vless://...` bebas (misalnya VLESS di Railway
    atau server lain), gerbang DNS tetap di VPS ini, exit internet pindah
    mengikuti upstream itu.
  - Balik ke Dalam tinggal pilih mode Dalam lalu Terapkan. Config di HP
    tidak berubah sama sekali.
- **Instalasi tanpa password.** Setup layanan dari panel tidak meminta
  password. Password hanya untuk Login Admin saat bikin akun.
- **Pilihan tipe server saat install:** Normal VPS (Public IP) atau
  NAT VPS with Cloudflared.
- Tema UI Aurora, responsif di HP.

## Fitur server DNSTT bebas (gateway)

Server DNSTT kedua dari source terbuka (dnstt), terpisah dari panel utama,
dengan panelnya sendiri:

- **Mode Bebas (SOCKS gateway).** Client bebas memilih server VLESS tujuan
  sendiri di aplikasi (host, port, UUID, ws/tcp, path, TLS, SNI). Gerbang
  DNS tetap di VPS ini, VLESS-nya boleh di mana pun.
- **Mode VLESS tetap.** Upstream dikunci ke satu VLESS yang diatur dari
  panel server bebas.
- Generator config SlowDNS siap copy, resolver operator, QType SPF.
- Tuning KCP window server dengan toggle ON/OFF (OFF = default aman).
- Tombol restart service dan status service di panel.

> Catatan: server bebas ini panelnya terpisah dari panel utama. Akun
> SlowDNS panel utama dan akun server bebas tidak dicampur.

---

## Syarat

### VPS

- Ubuntu 22.04 / 24.04, akses **root** (atau sudo).
- RAM minimal 1 GB, 2 CPU lebih nyaman. Disk kosong beberapa GB.
- **Port UDP 53 bebas** dan bisa diakses publik. Ini wajib, SlowDNS jalan
  di port 53.
- Port panel (default 2053 dan 2054) dan port layanan lain (80/443 untuk
  HAProxy bila dipakai) tidak bentrok dengan layanan lain.
- VPS dekat dengan pengguna = ping kecil = SlowDNS kencang. VPS jauh tetap
  jalan, tapi ping dasarnya besar dan tidak bisa diakali setting.

### Domain dan DNS

Siapkan satu domain yang DNS-nya bisa kamu atur (misalnya di Cloudflare).
Kamu butuh tiga nama:

| Nama | Tipe record | Mengarah ke | Fungsi |
| --- | --- | --- | --- |
| `ns1.example.com` | **A** | IP VPS kamu | Alamat server DNS + panel |
| `slow1.example.com` | **NS** | `ns1.example.com` | Domain SlowDNS VLESS |
| `slow2.example.com` | **NS** | `ns1.example.com` | Domain SlowDNS Trojan |
| `slow3.example.com` | **NS** | `ns1.example.com` | Domain SlowDNS bebas (gateway) |

Penjelasan gampangnya:

- **`ns...` yang mengarah ke IP.** Record A `ns1` menunjuk IP VPS.
- **`slow...` buat dipasang SlowDNS-nya.** Record NS `slow1` mendelegasikan
  semua query `*.slow1.example.com` ke server DNS kamu (`ns1`), dan di
  situlah tunnel SlowDNS diterima.
- Domain panel harus nama yang punya record A (misalnya `ns1...`), **bukan**
  nama SlowDNS, karena nama SlowDNS adalah delegasi NS, bukan alamat IP.
  Salah di sini adalah penyebab setup gagal sertifikat/domain paling umum.
- Di Cloudflare, record A `ns1` set **DNS only** (awan abu-abu), jangan
  diproxy (awan oranye).
- Tunggu propagasi DNS beberapa menit sebelum install, cek dengan
  `dig ns1.example.com` dan `dig NS slow1.example.com`.

---

## Install satu perintah

Masuk SSH ke VPS sebagai root, lalu:

```bash
git clone https://github.com/Ddfathu/deemxraymod.git
cd deemxraymod
sudo bash install.sh ns1.example.com slow1.example.com slow2.example.com slow3.example.com
```

Ganti semua `example.com` dengan domain kamu sendiri.

### Penjelasan argumen install.sh

| Urutan | Argumen | Contoh | Arti |
| --- | --- | --- | --- |
| 1 | Domain panel / NS host | `ns1.example.com` | Nama record A ke IP VPS, alamat panel |
| 2 | Domain SlowDNS VLESS | `slow1.example.com` | Delegasi NS untuk VLESS+DNSTT |
| 3 | Domain SlowDNS Trojan | `slow2.example.com` | Delegasi NS untuk Trojan+DNSTT |
| 4 | Domain SlowDNS bebas | `slow3.example.com` | Delegasi NS untuk gateway bebas |

- Instalasi **tanpa password**. Password admin diatur di panel.
- Tidak ada domain, IP, UUID, atau password pribadi yang tertanam di bundel.
  Semua dari argumen install dan input panel.
- Installer memasang panel, demux DNS, server DNSTT bebas, unit systemd,
  dan menyalakan servicenya.

### Catatan binary Xray fork

Panel utama memakai Xray fork yang punya DNSTT menyatu di dalam (Xray resmi
tidak punya DNSTT). Kalau kamu punya binary fork sendiri, taruh di
`/usr/local/bin/xray` **sebelum** install. Tanpa itu installer memasang Xray
resmi, dan fitur DNSTT fork tidak tersedia di Xray resmi.

---

## Pilihan tipe server: Normal VPS vs NAT Cloudflare

Saat setup pertama di panel, ada pilihan **Tipe Server**:

### Normal VPS (Public IP)

- Pilih ini kalau VPS punya IP publik langsung.
- Domain panel mengarah ke IP VPS, port 80 bisa diakses publik untuk
  validasi sertifikat Let's Encrypt.
- Ini pilihan default dan paling simpel.

### NAT VPS with Cloudflared

- Pilih ini kalau VPS di belakang NAT (tidak punya IP publik langsung,
  misalnya VPS NAT murah) dan panel diakses lewat Cloudflare Tunnel.
- Panel tetap bisa dibuka lewat domain Cloudflare Tunnel, layanan yang
  butuh port publik mengikuti kemampuan NAT-nya.
- SlowDNS tetap butuh jalur UDP 53 yang sampai ke VPS. Kalau NAT-nya tidak
  meneruskan UDP 53, SlowDNS tidak akan jalan dari jalur itu.

---

## Cara pakai panel langkah demi langkah

### 1. Buka dashboard

```text
http://ns1.example.com:2053/panel
```

Dashboard langsung terbuka tanpa password. Kamu masuk sebagai tamu, bisa
lihat status dan daftar akun, tapi belum bisa bikin akun.

### 2. Setup pertama (sekali saja)

1. Pilih **Tipe Server**: Normal VPS (Public IP) atau NAT VPS with
   Cloudflared.
2. Isi **Domain Utama** dengan nama record A kamu, misalnya
   `ns1.example.com`. Jangan isi nama SlowDNS.
3. Isi **NS Domain** SlowDNS, misalnya `slow1.example.com`.
4. Klik **Start Installation**. Instalasi jalan tanpa password.
5. Tunggu sampai selesai, dashboard tampil normal.

### 3. Login Admin

1. Klik tombol **Login Admin** di sidebar.
2. Masukkan password panel.
3. Status berubah jadi Admin. Sekarang kamu bisa bikin dan mengubah akun
   tanpa diminta password berulang-ulang.
4. Selesai, klik **Logout Admin**.

### 4. Bikin akun SlowDNS

1. Login Admin dulu.
2. Menu **Create User**, pilih service **SlowDNS**.
3. Isi username, masa aktif (hari), maksimal device, limit bandwidth.
4. Klik buat akun. Modal **Config SlowDNS** langsung muncul berisi:
   - Config **VLESS+DNSTT** domain SlowDNS VLESS kamu.
   - Config **Trojan+DNSTT** domain SlowDNS Trojan kamu.
   - Keduanya QType **SPF**, resolver **operator**.
5. Klik **Copy** di config yang mau dipakai, paste ke aplikasi client.

### 5. Bikin akun lain

Di menu Create User yang sama ada service **Xray** (VLESS/VMess/Trojan),
**SSH**, dan **Noobz**. Isi formnya, buat akun, config muncul siap copy.

### 6. Ambil config akun yang sudah ada

Menu daftar user, pilih akun, **Copy Link**. Untuk akun SlowDNS yang tampil
config SlowDNS-nya saja.

### 7. Tuning SlowDNS (opsional)

Menu DNSTT, bagian **Tuning SlowDNS**:

- Centang **Tuning ON**, atur angkanya, klik **Terapkan Tuning**.
- Kalau hasil speedtest lebih jelek, uncheck lalu Terapkan lagi. Setting
  balik persis ke default aman, tidak rusak.

### 8. Upstream VLESS multi (opsional)

Menu DNSTT, bagian **Upstream VLESS**:

- Mode **Dalam**: exit lewat Xray lokal VPS ini. Ini default.
- Mode **Luar**: paste link `vless://...` server luar (misalnya Railway),
  kolom host/port/UUID/network/path/TLS/SNI terisi otomatis, klik
  **Simpan + Terapkan + Restart Xray**. Gerbang DNS tetap di VPS ini, exit
  internet pindah ke server luar itu.
- Balik ke Dalam: pilih Dalam, Terapkan. Config di HP tidak berubah.

### 9. Panel server bebas

```text
http://ns1.example.com:2054/
```

Login dengan password panel server bebas. Di sini ada status service,
generator config SlowDNS bebas, tuning KCP window, mode upstream
**Bebas** (client pilih VLESS tujuan di aplikasi) atau **VLESS tetap**,
dan tombol restart.

---

## Config di aplikasi client (d2xray)

1. Copy config dari panel (langkah 4 di atas).
2. Di d2xray, paste/import link config-nya. Profil Xray+SlowDNS terbentuk
   otomatis dengan domain SlowDNS terisi.
3. Pastikan setting profil:
   - **QType: SPF**
   - **Resolver: operator** (resolver bawaan operator seluler, bukan
     8.8.8.8). Token `operator` di link config memang untuk ini.
   - Query rate/window dan TCP window sesuai selera dan hasil tes di
     jaringan kamu. Angka yang cocok di satu operator belum tentu cocok di
     operator lain, tes sendiri di HP.
4. Klik CONNECT, tes ping dan speedtest.

Untuk mode **Bebas** server gateway: edit profil SlowDNS, isi bagian
**VLESS Tujuan Bebas** (host, port, UUID, ws/tcp, path, TLS, SNI) dengan
server VLESS mana pun. Kosong = upstream server seperti biasa.

---

## Update

Di VPS:

```bash
cd deemxraymod
git pull
sudo bash install.sh ns1.example.com slow1.example.com slow2.example.com slow3.example.com
```

Argumennya samakan dengan install pertama. Backup dulu sebelum update
(lihat bagian Backup), dan jangan update saat user sedang ramai memakai.

---

## Backup dan rollback

### Backup

Simpan berkala dari VPS:

- Folder panel dan config-nya (termasuk daftar akun dan state tuning /
  upstream).
- Config Xray yang sedang jalan.
- Unit systemd layanan bundel ini.
- Catatan domain, record DNS, dan argumen install yang kamu pakai.

Panel menyediakan fitur backup/config yang wajib Login Admin.

### Rollback

- **Tuning jelek:** uncheck Tuning, Terapkan. Balik default aman.
- **Upstream luar bermasalah:** pilih mode Dalam, Terapkan.
- **Update bermasalah:** pulihkan folder panel + config Xray dari backup,
  restart service panel dan Xray.
- **Mau cabut satu layanan:** stop dan disable unit systemd-nya, layanan
  lain (termasuk SlowDNS lama yang berbagi demux) tidak ikut mati.

---

## Troubleshooting

### Panel blank (halaman gelap kosong)

Penyebab paling umum: file assets panel (JS/CSS/font) tidak terpasang
lengkap, halaman termuat tapi script-nya 404/500.

1. Hard refresh browser (hapus cache situs panel).
2. Cek dari VPS apakah folder assets panel ada dan service panel jalan:
   `systemctl status` service panel, lihat journal-nya.
3. Install ulang dari repo terbaru, assets sudah termasuk di bundel.
4. Pastikan membuka URL panel yang benar, termasuk port dan `/panel`.

### SlowDNS tidak connect sama sekali

1. Cek DNS: `dig NS slow1.example.com` harus menunjuk `ns1.example.com`,
   dan `dig ns1.example.com` harus IP VPS kamu.
2. Cek record A `ns1` di Cloudflare **DNS only** (abu-abu), bukan proxy.
3. Cek port **UDP 53** di VPS bebas dan tidak diblokir firewall/provider.
   Sebagian provider dan operator memblokir atau membelokkan UDP 53.
4. Di client pastikan QType **SPF** dan resolver **operator**.
5. Cek service DNSTT dan demux jalan di VPS.

### Setup gagal domain / sertifikat

- Domain utama panel harus nama record A (`ns1...`), bukan nama SlowDNS
  (`slow1...` adalah delegasi NS, tidak punya IP).
- Port 80 harus bisa diakses publik untuk validasi Let's Encrypt pada mode
  Normal VPS.
- Tunggu propagasi DNS selesai sebelum setup.

### Speed lemot / ping bengkak

1. Jarak VPS menentukan ping dasar. VPS jauh tidak bisa diakali setting.
2. Pastikan jalur DNS tidak muter: delegasi SlowDNS harus langsung ke VPS
   ini, bukan diteruskan server lain dulu.
3. Coba tuning ON, bandingkan speedtest. Jelek = balik OFF.
4. Atur Query Window, TCP Window, dan KCP window di client berdasarkan tes
   di jaringan kamu sendiri. Jangan menyalin angka orang mentah-mentah.
5. Sesi pertama kadang butuh pemanasan beberapa puluh detik sebelum jalan
   kencang. Tunggu dulu baru nilai speed-nya.
6. Bandingkan mode Dalam vs Luar upstream di SIM dan jam yang sama.

### Bikin akun ditolak / 401

Kamu belum Login Admin, atau sesi admin sudah logout. Klik **Login Admin**
di sidebar, masukkan password panel, coba lagi. Tamu memang hanya bisa
lihat.

### Config hasil copy tidak jadi profil SlowDNS di client

Pastikan link config utuh tercopy (ada `type=dnstt`, `domain=...`,
`qtype=SPF`, `resolver=operator`). Paste ulang dari tombol Copy di panel,
jangan ketik manual.

### Port bentrok saat install berdampingan layanan lama

Kalau VPS sudah punya SlowDNS/panel lama:

- Panel baru pakai port lain (misalnya 2055), jangan rebut port panel lama.
- UDP 53 hanya bisa dipegang satu proses. Layanan SlowDNS baru masuk lewat
  demux sebagai jalur domain baru, layanan lama tetap jalan.
- Jangan jalankan setup layanan panel baru yang bisa menimpa config layanan
  lama sebelum yakin jalurnya terpisah.

---

## Keamanan

- Dashboard terbuka tanpa password untuk lihat. Siapa pun yang tahu URL
  panel bisa melihat daftar user dan statistik. Jaga URL-nya, dan ganti
  password admin dari default.
- Bikin/mengubah akun dan backup/config wajib Login Admin, ditegakkan di
  backend, bukan cuma disembunyikan di tampilan.
- Jangan commit password, UUID akun asli, API key, atau domain pribadi ke
  repo publik. Bundel ini bersih dari semuanya, semua jadi input install.

---

## Lisensi dan kredit

Server DNSTT bebas dibangun dari source dnstt yang terbuka. Panel utama
adalah hasil rombak panel Noobz. Pakai dengan tanggung jawab sendiri dan
sesuai aturan provider VPS serta operator jaringan kamu.
