// slow5-gateway: gerbang bebas di belakang DNSTT slow5.
//
// dnstt-server-slow5 meneruskan tiap stream KCP/smux ke sini (127.0.0.1:10009).
// Byte pertama stream menentukan jalur:
//
//   - 0x05  -> SOCKS5 (no-auth, CONNECT, IPv4/domain/IPv6): dial host:port
//     bebas lalu pipe. Client d2xray bisa dial VLESS mana pun lewat sini.
//   - selain itu -> jalur lama: forward ke 127.0.0.1:10007 (inbound Xray
//     vless-slow5-upstream) dengan byte pertama di-replay. VLESS versi 0x00,
//     jadi tidak bentrok dengan SOCKS5. Profil lama tetap jalan apa adanya.
//
// Dial ke alamat private/loopback TIDAK diblokir (tes VLESS lokal butuh
// 127.0.0.1), tapi dicatat di log dengan tanda PRIVATE.
package main

import (
	"encoding/binary"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"strconv"
	"sync/atomic"
	"time"
)

var (
	listenAddr = flag.String("listen", "127.0.0.1:10009", "alamat listen gateway")
	legacyAddr = flag.String("legacy", "127.0.0.1:10007", "tujuan jalur lama (non-SOCKS)")
	dialTO     = flag.Duration("dial-timeout", 15*time.Second, "timeout dial keluar")
	sniffTO    = flag.Duration("sniff-timeout", 60*time.Second, "timeout menunggu byte pertama + handshake SOCKS")
)

var connSeq uint64

func main() {
	flag.Parse()
	ln, err := net.Listen("tcp", *listenAddr)
	if err != nil {
		log.Fatalf("listen %s: %v", *listenAddr, err)
	}
	log.Printf("slow5-gateway listen %s, legacy -> %s", *listenAddr, *legacyAddr)
	for {
		c, err := ln.Accept()
		if err != nil {
			log.Printf("accept: %v", err)
			time.Sleep(100 * time.Millisecond)
			continue
		}
		go handle(c)
	}
}

func handle(client net.Conn) {
	id := atomic.AddUint64(&connSeq, 1)
	start := time.Now()
	defer client.Close()

	_ = client.SetReadDeadline(time.Now().Add(*sniffTO))
	first := make([]byte, 1)
	if _, err := io.ReadFull(client, first); err != nil {
		log.Printf("[%d] tutup sebelum byte pertama: %v", id, err)
		return
	}

	var upstream net.Conn
	var mode, target string
	var err error
	if first[0] == 0x05 {
		mode = "socks5"
		upstream, target, err = socks5(client)
		if err != nil {
			log.Printf("[%d] socks5 gagal: %v", id, err)
			return
		}
	} else {
		mode = "legacy"
		target = *legacyAddr
		upstream, err = net.DialTimeout("tcp", *legacyAddr, *dialTO)
		if err != nil {
			log.Printf("[%d] legacy dial %s gagal: %v", id, *legacyAddr, err)
			return
		}
		// replay byte pertama yang sudah ter-sniff
		if _, err = upstream.Write(first); err != nil {
			log.Printf("[%d] legacy replay gagal: %v", id, err)
			upstream.Close()
			return
		}
	}
	defer upstream.Close()
	_ = client.SetReadDeadline(time.Time{})

	log.Printf("[%d] %s -> %s%s tersambung", id, mode, target, privateTag(target))
	up, down := pipe(client, upstream)
	log.Printf("[%d] %s -> %s selesai up=%d down=%d dur=%s",
		id, mode, target, up, down, time.Since(start).Round(time.Millisecond))
}

// socks5 menjalankan handshake SOCKS5 no-auth CONNECT. Byte versi (0x05)
// sudah dibaca pemanggil. Mengembalikan koneksi ke target.
func socks5(client net.Conn) (net.Conn, string, error) {
	// greeting: NMETHODS + daftar method
	hdr := make([]byte, 1)
	if _, err := io.ReadFull(client, hdr); err != nil {
		return nil, "", fmt.Errorf("greeting: %w", err)
	}
	methods := make([]byte, int(hdr[0]))
	if _, err := io.ReadFull(client, methods); err != nil {
		return nil, "", fmt.Errorf("methods: %w", err)
	}
	noAuth := false
	for _, m := range methods {
		if m == 0x00 {
			noAuth = true
		}
	}
	if !noAuth {
		_, _ = client.Write([]byte{0x05, 0xFF})
		return nil, "", fmt.Errorf("client tidak menawarkan no-auth")
	}
	if _, err := client.Write([]byte{0x05, 0x00}); err != nil {
		return nil, "", err
	}

	// request: VER CMD RSV ATYP
	req := make([]byte, 4)
	if _, err := io.ReadFull(client, req); err != nil {
		return nil, "", fmt.Errorf("request: %w", err)
	}
	if req[0] != 0x05 {
		return nil, "", fmt.Errorf("versi request %d", req[0])
	}
	if req[1] != 0x01 { // hanya CONNECT
		socksReply(client, 0x07) // command not supported
		return nil, "", fmt.Errorf("cmd %d bukan CONNECT", req[1])
	}
	var host string
	switch req[3] {
	case 0x01: // IPv4
		b := make([]byte, 4)
		if _, err := io.ReadFull(client, b); err != nil {
			return nil, "", err
		}
		host = net.IP(b).String()
	case 0x03: // domain
		lb := make([]byte, 1)
		if _, err := io.ReadFull(client, lb); err != nil {
			return nil, "", err
		}
		b := make([]byte, int(lb[0]))
		if _, err := io.ReadFull(client, b); err != nil {
			return nil, "", err
		}
		host = string(b)
	case 0x04: // IPv6
		b := make([]byte, 16)
		if _, err := io.ReadFull(client, b); err != nil {
			return nil, "", err
		}
		host = net.IP(b).String()
	default:
		socksReply(client, 0x08) // address type not supported
		return nil, "", fmt.Errorf("atyp %d tidak dikenal", req[3])
	}
	pb := make([]byte, 2)
	if _, err := io.ReadFull(client, pb); err != nil {
		return nil, "", err
	}
	port := binary.BigEndian.Uint16(pb)
	target := net.JoinHostPort(host, strconv.Itoa(int(port)))

	upstream, err := net.DialTimeout("tcp", target, *dialTO)
	if err != nil {
		socksReply(client, 0x05) // connection refused / unreachable
		return nil, target, fmt.Errorf("dial %s: %w", target, err)
	}
	if err := socksReply(client, 0x00); err != nil {
		upstream.Close()
		return nil, target, err
	}
	return upstream, target, nil
}

func socksReply(client net.Conn, rep byte) error {
	// VER REP RSV ATYP(IPv4) BND.ADDR BND.PORT
	_, err := client.Write([]byte{0x05, rep, 0x00, 0x01, 0, 0, 0, 0, 0, 0})
	return err
}

// privateTag menandai target loopback/private/link-local di log saja,
// tidak memblokir (dial 127.0.0.1 memang dibutuhkan tes VLESS lokal).
func privateTag(target string) string {
	host, _, err := net.SplitHostPort(target)
	if err != nil {
		return ""
	}
	ips := []net.IP{}
	if ip := net.ParseIP(host); ip != nil {
		ips = append(ips, ip)
	} else if resolved, err := net.LookupIP(host); err == nil {
		ips = resolved
	}
	for _, ip := range ips {
		if ip.IsLoopback() || ip.IsPrivate() || ip.IsLinkLocalUnicast() || ip.IsUnspecified() {
			return " [PRIVATE " + ip.String() + ", diizinkan]"
		}
	}
	return ""
}

// pipe menyalin dua arah sampai salah satu tutup; half-close diteruskan.
func pipe(a, b net.Conn) (up, down int64) {
	done := make(chan struct{}, 2)
	go func() {
		n, _ := io.CopyBuffer(b, a, make([]byte, 64*1024))
		up = n
		closeWrite(b)
		done <- struct{}{}
	}()
	go func() {
		n, _ := io.CopyBuffer(a, b, make([]byte, 64*1024))
		down = n
		closeWrite(a)
		done <- struct{}{}
	}()
	<-done
	// beri kesempatan arah satunya menguras sisa, tapi jangan gantung selamanya
	_ = a.SetReadDeadline(time.Now().Add(10 * time.Second))
	_ = b.SetReadDeadline(time.Now().Add(10 * time.Second))
	<-done
	return up, down
}

func closeWrite(c net.Conn) {
	if tc, ok := c.(*net.TCPConn); ok {
		_ = tc.CloseWrite()
	}
}
