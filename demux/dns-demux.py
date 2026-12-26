#!/usr/bin/env python3
"""UDP 53 demux dual-stack (alternatif Python dari dns-demux.c).

Dengar IPv4 0.0.0.0:53 DAN IPv6 [::]:53 (IPV6_V6ONLY=1) sekaligus.
Kalau IPv6 tidak tersedia di VPS, tetap jalan IPv4 saja.
Routing berdasarkan suffix qname, backend tetap IPv4 loopback:
  *.slow2.example.com -> 127.0.0.1:5355 (Trojan)
  *.slow3.example.com -> 127.0.0.1:5356 (server bebas/slow5)
  selain itu          -> 127.0.0.1:5353 (VLESS)
Balasan dikirim lewat socket family client-nya (IPv4 dibalas IPv4,
IPv6 dibalas IPv6), jadi config lama tidak berubah.
Sesuaikan ROUTES dengan domain SlowDNS kamu sebelum dipakai.
"""
import os, selectors, socket, time

LISTEN4 = ("0.0.0.0", 53)
LISTEN6 = ("::", 53)
ROUTES = [(b"slow2.example.com", ("127.0.0.1", 5355)),
          (b"slow3.example.com", ("127.0.0.1", 5356))]
DEFAULT = ("127.0.0.1", 5353)
IDLE = 120

def qname(data):
    if len(data) < 13:
        return b""
    labels, i = [], 12
    while i < len(data):
        n = data[i]
        if n == 0:
            break
        if n > 63 or i + 1 + n > len(data):
            return b""
        labels.append(data[i+1:i+1+n].lower())
        i += 1 + n
    return b".".join(labels)

def backend_for(data):
    name = qname(data)
    for suffix, addr in ROUTES:
        if name == suffix or name.endswith(b"." + suffix):
            return addr
    return DEFAULT

def make_srv(family, addr):
    s = socket.socket(family, socket.SOCK_DGRAM)
    if family == socket.AF_INET6:
        s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16 * 1024 * 1024)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16 * 1024 * 1024)
    s.bind(addr)
    s.setblocking(False)
    return s

sel = selectors.DefaultSelector()
srv4 = make_srv(socket.AF_INET, LISTEN4)
sel.register(srv4, selectors.EVENT_READ, ("srv", None))
try:
    if os.environ.get("DEMUX_IPV6") == "0":
        raise OSError("DEMUX_IPV6=0 (toggle Jalur SlowDNS di panel)")
    srv6 = make_srv(socket.AF_INET6, LISTEN6)
    sel.register(srv6, selectors.EVENT_READ, ("srv", None))
    print("dns-demux dengar UDP 53 IPv4 0.0.0.0 + IPv6 [::]", flush=True)
except OSError as e:
    print("dns-demux IPv6 tidak tersedia (%s), jalan IPv4 saja" % e, flush=True)

clients = {}  # (client_addr, backend) -> [sock, last_seen]

def cleanup(now):
    dead = [k for k, v in clients.items() if now - v[1] > IDLE]
    for k in dead:
        s = clients.pop(k)[0]
        try: sel.unregister(s)
        except Exception: pass
        s.close()

last_cleanup = time.time()
while True:
    events = sel.select(timeout=5)
    now = time.time()
    for key, _ in events:
        kind, caddr = key.data[:2]
        if kind == "srv":
            srv = key.fileobj
            for _ in range(512):
                try:
                    data, addr = srv.recvfrom(65535)
                except (BlockingIOError, OSError):
                    break
                backend = backend_for(data)
                ck = (addr, backend)
                ent = clients.get(ck)
                if ent is None:
                    us = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    us.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
                    us.connect(backend)
                    us.setblocking(False)
                    # ingat socket server asal client: balasan harus lewat
                    # family yang sama (IPv4 -> srv4, IPv6 -> srv6)
                    sel.register(us, selectors.EVENT_READ, ("up", addr, srv))
                    ent = clients[ck] = [us, now]
                ent[1] = now
                try:
                    ent[0].send(data)
                except OSError:
                    pass
        else:
            us = key.fileobj
            reply_srv = key.data[2]
            for _ in range(512):
                try:
                    data = us.recv(65535)
                except (BlockingIOError, OSError):
                    break
                try:
                    reply_srv.sendto(data, caddr)
                except OSError:
                    pass
    if now - last_cleanup > 10:
        cleanup(now)
        last_cleanup = now
