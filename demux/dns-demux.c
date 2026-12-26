// Fast UDP53 demux v3 dual-stack: dengar IPv4 (DEMUX_BIND, default 0.0.0.0)
// DAN IPv6 (DEMUX_BIND6, default ::, IPV6_V6ONLY=1) di port yang sama.
// Matikan IPv6: DEMUX_IPV6=0. Kalau bind IPv6 gagal (VPS tanpa IPv6),
// demux tetap jalan IPv4 saja, tidak mati. Backend tetap 127.0.0.1:
// *.slow3.example.com -> 5356 (slow5), *.slow2.example.com -> 5355 (Trojan),
// selain itu -> 5353 (VLESS). Balasan dikirim lewat socket family client-nya,
// jadi config lama IPv4 dan query IPv6 sama-sama dijawab.
// Single upstream socket per backend (no per-client socket leak).
// Return mapping by (backend, DNS ID, qname) in a capped hash table with expiry.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

#define BATCH 64
#define BUFSZ 4096
#define MAPSIZE 16384
#define EXPIRE_SEC 30
#define MAXPROBE 64

static const char *SUFFIX = "slow2.example.com";
static const char *SUFFIX5 = "slow3.example.com";
static int SUFFIX_LEN, SUFFIX5_LEN;
static int PORT_VLESS = 5353, PORT_TROJAN = 5355, PORT_SLOW5 = 5356, LISTEN_PORT = 53;

typedef struct {
    uint64_t key;            // 0 = empty
    struct sockaddr_storage client; // IPv4 atau IPv6
    socklen_t client_len;
    time_t expire;
} Entry;

static Entry map_[MAPSIZE];
static int epfd, srvfd, srvfd6 = -1, upfd[3]; // 0=vless 5353, 1=trojan 5355, 2=slow5 5356

static int set_nonblock(int fd){ int f=fcntl(fd,F_GETFL,0); return fcntl(fd,F_SETFL,f|O_NONBLOCK); }

// length of qname wire in packet, 0 if malformed
static int qname_len(const unsigned char *d, int len){
    int i=12;
    if(len<13) return 0;
    while(i<len){
        int n=d[i];
        if(n==0) return i+1-12;
        if(n&0xC0) return 0;
        i+=1+n;
        if(i>len) return 0;
    }
    return 0;
}

static int has_suffix(const unsigned char *d, int len, const char *suffix, int suffix_len){
    int ql=qname_len(d,len);
    if(!ql) return 0;
    char name[512]; int ni=0; int i=12; int end=12+ql;
    while(i<end){
        int n=d[i];
        if(n==0) break;
        if(ni) name[ni++]='.';
        for(int j=0;j<n && ni<500;j++){ char c=d[i+1+j]; if(c>='A'&&c<='Z') c+=32; name[ni++]=c; }
        i+=1+n;
    }
    name[ni]=0;
    if(ni==suffix_len) return memcmp(name,suffix,suffix_len)==0;
    if(ni>suffix_len && name[ni-suffix_len-1]=='.')
        return memcmp(name+ni-suffix_len,suffix,suffix_len)==0;
    return 0;
}

static uint64_t pkt_key(const unsigned char *d, int len, int backend_idx){
    int ql=qname_len(d,len);
    if(!ql || len<14) return 0;
    uint64_t h=1469598103934665603ULL;
    h=(h^(uint64_t)backend_idx)*1099511628211ULL;
    h=(h^d[0])*1099511628211ULL;
    h=(h^d[1])*1099511628211ULL;
    for(int i=12;i<12+ql;i++){
        unsigned char c=d[i]; if(c>='A'&&c<='Z') c+=32;
        h=(h^c)*1099511628211ULL;
    }
    return h?h:1;
}

static void map_put(uint64_t key, struct sockaddr_storage *c, socklen_t clen, time_t now){
    if(!key) return;
    uint32_t h=(uint32_t)(key^(key>>32));
    Entry *victim=NULL;
    for(int k=0;k<MAXPROBE;k++){
        Entry *e=&map_[(h+k)&(MAPSIZE-1)];
        if(e->key==0 || e->key==key || e->expire<=now){
            e->key=key; e->client=*c; e->client_len=clen; e->expire=now+EXPIRE_SEC; return;
        }
        if(!victim || e->expire<victim->expire) victim=e;
    }
    // table pressure: evict oldest probed
    victim->key=key; victim->client=*c; victim->client_len=clen; victim->expire=now+EXPIRE_SEC;
}

static int map_get(uint64_t key, struct sockaddr_storage *out, socklen_t *outlen, time_t now){
    if(!key) return 0;
    uint32_t h=(uint32_t)(key^(key>>32));
    for(int k=0;k<MAXPROBE;k++){
        Entry *e=&map_[(h+k)&(MAPSIZE-1)];
        if(e->key==0) return 0;
        if(e->key==key){
            if(e->expire<=now){ e->key=0; return 0; }
            *out=e->client; *outlen=e->client_len;
            return 1;
        }
    }
    return 0;
}

static void worker(const char *bind_ip, const char *bind_ip6){
    srvfd=socket(AF_INET,SOCK_DGRAM,0);
    int one=1, buf=8*1024*1024;
    setsockopt(srvfd,SOL_SOCKET,SO_REUSEADDR,&one,sizeof(one));
    setsockopt(srvfd,SOL_SOCKET,SO_REUSEPORT,&one,sizeof(one));
    setsockopt(srvfd,SOL_SOCKET,SO_RCVBUF,&buf,sizeof(buf));
    setsockopt(srvfd,SOL_SOCKET,SO_SNDBUF,&buf,sizeof(buf));
    struct sockaddr_in a={.sin_family=AF_INET,.sin_port=htons(LISTEN_PORT)};
    inet_pton(AF_INET,bind_ip,&a.sin_addr);
    if(bind(srvfd,(struct sockaddr*)&a,sizeof(a))<0){ perror("bind"); _exit(1); }
    set_nonblock(srvfd);
    epfd=epoll_create1(0);
    struct epoll_event ev={.events=EPOLLIN,.data.u32=0};
    epoll_ctl(epfd,EPOLL_CTL_ADD,srvfd,&ev);
    // Socket IPv6 terpisah (V6ONLY=1) supaya bind IPv4 di atas tidak berubah.
    if(bind_ip6){
        srvfd6=socket(AF_INET6,SOCK_DGRAM,0);
        if(srvfd6>=0){
            int v6only=1;
            setsockopt(srvfd6,IPPROTO_IPV6,IPV6_V6ONLY,&v6only,sizeof(v6only));
            setsockopt(srvfd6,SOL_SOCKET,SO_REUSEADDR,&one,sizeof(one));
            setsockopt(srvfd6,SOL_SOCKET,SO_REUSEPORT,&one,sizeof(one));
            setsockopt(srvfd6,SOL_SOCKET,SO_RCVBUF,&buf,sizeof(buf));
            setsockopt(srvfd6,SOL_SOCKET,SO_SNDBUF,&buf,sizeof(buf));
            struct sockaddr_in6 a6={.sin6_family=AF_INET6,.sin6_port=htons(LISTEN_PORT)};
            if(inet_pton(AF_INET6,bind_ip6,&a6.sin6_addr)!=1 ||
               bind(srvfd6,(struct sockaddr*)&a6,sizeof(a6))<0){
                perror("bind6 (lanjut IPv4 saja)");
                close(srvfd6); srvfd6=-1;
            } else {
                set_nonblock(srvfd6);
                struct epoll_event ev6={.events=EPOLLIN,.data.u32=1};
                epoll_ctl(epfd,EPOLL_CTL_ADD,srvfd6,&ev6);
            }
        } else {
            perror("socket6 (lanjut IPv4 saja)");
        }
    }
    int ports[3]={PORT_VLESS,PORT_TROJAN,PORT_SLOW5};
    for(int b=0;b<3;b++){
        upfd[b]=socket(AF_INET,SOCK_DGRAM,0);
        setsockopt(upfd[b],SOL_SOCKET,SO_RCVBUF,&buf,sizeof(buf));
        setsockopt(upfd[b],SOL_SOCKET,SO_SNDBUF,&buf,sizeof(buf));
        struct sockaddr_in be={.sin_family=AF_INET,.sin_port=htons(ports[b])};
        be.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
        if(connect(upfd[b],(struct sockaddr*)&be,sizeof(be))<0){ perror("connect"); _exit(1); }
        set_nonblock(upfd[b]);
        struct epoll_event uev={.events=EPOLLIN,.data.u32=2+b};
        epoll_ctl(epfd,EPOLL_CTL_ADD,upfd[b],&uev);
    }

    static unsigned char bufs[BATCH][BUFSZ];
    static struct mmsghdr msgs[BATCH];
    static struct iovec iovs[BATCH];
    static struct sockaddr_storage addrs[BATCH];
    struct epoll_event events[64];

    for(;;){
        int n=epoll_wait(epfd,events,64,5000);
        if(n<0){ if(errno==EINTR) continue; perror("epoll"); _exit(1); }
        time_t now=time(NULL);
        for(int i=0;i<n;i++){
            uint32_t tag=events[i].data.u32; // 0=srv IPv4, 1=srv IPv6, 2..4=backend
            int fd = tag==0 ? srvfd : (tag==1 ? srvfd6 : upfd[tag-2]);
            for(;;){
                for(int j=0;j<BATCH;j++){
                    iovs[j].iov_base=bufs[j]; iovs[j].iov_len=BUFSZ;
                    memset(&msgs[j],0,sizeof(msgs[j]));
                    msgs[j].msg_hdr.msg_iov=&iovs[j]; msgs[j].msg_hdr.msg_iovlen=1;
                    if(tag<2){
                        msgs[j].msg_hdr.msg_name=&addrs[j];
                        msgs[j].msg_hdr.msg_namelen=sizeof(addrs[j]);
                    }
                }
                int r=recvmmsg(fd,msgs,BATCH,0,NULL);
                if(r<=0) break;
                if(tag<2){
                    // client -> backend, grouped send per packet (connect socket)
                    for(int j=0;j<r;j++){
                        int b=has_suffix(bufs[j],msgs[j].msg_len,SUFFIX5,SUFFIX5_LEN)?2:(has_suffix(bufs[j],msgs[j].msg_len,SUFFIX,SUFFIX_LEN)?1:0);
                        map_put(pkt_key(bufs[j],msgs[j].msg_len,b),&addrs[j],
                                msgs[j].msg_hdr.msg_namelen,now);
                        send(upfd[b],bufs[j],msgs[j].msg_len,MSG_DONTWAIT);
                    }
                } else {
                    int b=tag-2;
                    for(int j=0;j<r;j++){
                        struct sockaddr_storage client; socklen_t clen=0;
                        if(map_get(pkt_key(bufs[j],msgs[j].msg_len,b),&client,&clen,now)){
                            int outfd = client.ss_family==AF_INET6 && srvfd6>=0 ? srvfd6 : srvfd;
                            sendto(outfd,bufs[j],msgs[j].msg_len,MSG_DONTWAIT,
                                   (struct sockaddr*)&client,clen);
                        }
                    }
                }
                if(r<BATCH) break;
            }
        }
    }
}

int main(void){
    SUFFIX_LEN=strlen(SUFFIX); SUFFIX5_LEN=strlen(SUFFIX5);
    const char *bind_ip=getenv("DEMUX_BIND");
    if(!bind_ip||!*bind_ip) bind_ip="0.0.0.0";
    const char *bind_ip6=getenv("DEMUX_BIND6");
    if(!bind_ip6||!*bind_ip6) bind_ip6="::";
    const char *v6off=getenv("DEMUX_IPV6");
    if(v6off && v6off[0]=='0') bind_ip6=NULL; // DEMUX_IPV6=0: IPv4 saja
    const char *e;
    if((e=getenv("DEMUX_PORT"))) LISTEN_PORT=atoi(e);
    if((e=getenv("DEMUX_VLESS_PORT"))) PORT_VLESS=atoi(e);
    if((e=getenv("DEMUX_TROJAN_PORT"))) PORT_TROJAN=atoi(e);
    if((e=getenv("DEMUX_SLOW5_PORT"))) PORT_SLOW5=atoi(e);
    int workers=2;
    if((e=getenv("DEMUX_WORKERS"))) workers=atoi(e);
    if(workers<1) workers=1;
    signal(SIGPIPE,SIG_IGN);
    for(int i=1;i<workers;i++) if(fork()==0) worker(bind_ip,bind_ip6);
    worker(bind_ip,bind_ip6);
    return 0;
}
