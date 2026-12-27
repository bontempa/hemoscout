// Linux only. A second listener for named devices on this machine's own Tailscale network.
// The kernel, not the request, says which interface and address a connection came from.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <net/if.h>
#include <stdint.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

// Tailscale assigns 100.64.0.0/10 only.
static int tailnet(uint32_t ip) { return ip >> 22 == 0x191; }

static int address(const uint8_t *s, size_t n, struct in_addr *out) {
    char text[INET_ADDRSTRLEN] = {0};
    if (!n || n >= sizeof text || memchr(s, 0, n)) return 0;
    memcpy(text, s, n);
    return inet_pton(AF_INET, text, out) == 1 && tailnet(ntohl(out->s_addr));
}

// Comma-separated device addresses: every one must be valid, at most 16. 1 = listed.
// 0 = well formed but not listed, -1 = malformed.
static int listed(const uint8_t *s, size_t n, struct in_addr self, uint32_t want) {
    int count = 0, found = 0;
    for (size_t at = 0; at <= n; count++) {
        const uint8_t *comma = at < n ? memchr(s+at, ',', n-at) : NULL;
        size_t end = comma ? (size_t)(comma-s) : n;
        struct in_addr ip;
        if (count == 16 || !address(s+at, end-at, &ip) || ip.s_addr == self.s_addr) return -1;
        if (ip.s_addr == want) found = 1;
        at = end+1;
    }
    return found;
}

// A listener that needs no assigned address, so it survives Tailscale starting later or
// restarting. Returns the descriptor or -1.
int32_t hemoscout_tailnet_listen(const uint8_t *addr, size_t n, const uint8_t *devices, size_t m, uint32_t port) {
    struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons((uint16_t)port)};
    if (!port || port > 65535 || !address(addr, n, &a.sin_addr) || listed(devices, m, a.sin_addr, 0) < 0) return -1;
    int fd = socket(AF_INET, SOCK_STREAM|SOCK_CLOEXEC, 0), on = 1;
    if (fd < 0) return -1;
    if (setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on) ||
        setsockopt(fd, IPPROTO_IP, IP_FREEBIND, &on, sizeof on) ||
        bind(fd, (struct sockaddr *)&a, sizeof a) || listen(fd, 64)) { close(fd); return -1; }
    return fd;
}

// The peer address of an accepted socket, or 0 to refuse it.
uint32_t hemoscout_tailnet_peer(int32_t fd, const uint8_t *addr, size_t n, const uint8_t *devices, size_t m) {
    struct in_addr self;
    struct sockaddr_in local = {0}, peer = {0};
    socklen_t a = sizeof local, b = sizeof peer;
    if (!address(addr, n, &self) || getsockname(fd, (struct sockaddr *)&local, &a) || a != sizeof local ||
        local.sin_family != AF_INET || local.sin_addr.s_addr != self.s_addr ||
        getpeername(fd, (struct sockaddr *)&peer, &b) || b != sizeof peer || peer.sin_family != AF_INET ||
        listed(devices, m, self, peer.sin_addr.s_addr) != 1) return 0;
    // The interface that received the handshake.
    int on = 1;
    char data[CMSG_SPACE(sizeof(struct in_pktinfo))+64];
    socklen_t size = sizeof data;
    unsigned index = if_nametoindex("tailscale0");
    if (!index || setsockopt(fd, IPPROTO_IP, IP_PKTINFO, &on, sizeof on) ||
        getsockopt(fd, IPPROTO_IP, IP_PKTOPTIONS, data, &size)) return 0;
    struct msghdr msg = {.msg_control = data, .msg_controllen = size};
    for (struct cmsghdr *c = CMSG_FIRSTHDR(&msg); c; c = CMSG_NXTHDR(&msg, c)) {
        if (c->cmsg_level != IPPROTO_IP || c->cmsg_type != IP_PKTINFO) continue;
        struct in_pktinfo info;
        memcpy(&info, CMSG_DATA(c), sizeof info);
        return (unsigned)info.ipi_ifindex == index ? ntohl(peer.sin_addr.s_addr) : 0;
    }
    return 0;
}
