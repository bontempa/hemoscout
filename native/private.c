// Linux primitives missing from std.sys: peer address, CIDR match and
// publication relative to a verified directory, including create-only.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <unistd.h>

static int address(int fd, uint8_t ip[16]) {
    struct sockaddr_storage ss;
    socklen_t len = sizeof ss;
    if (getpeername(fd, (struct sockaddr *)&ss, &len)) return 0;
    if (ss.ss_family == AF_INET) {
        ip[10] = ip[11] = 255;
        memcpy(ip+12, &((struct sockaddr_in *)&ss)->sin_addr, 4);
        return 4;
    }
    if (ss.ss_family != AF_INET6) return 0;
    struct in6_addr *v6 = &((struct sockaddr_in6 *)&ss)->sin6_addr;
    memcpy(ip, v6, 16);
    return IN6_IS_ADDR_V4MAPPED(v6) ? 4 : 16;
}

uint64_t hemoscout_peer(int32_t fd, int32_t half) {
    uint8_t ip[16] = {0};
    uint64_t word;
    if (!address(fd, ip)) return 0;
    memcpy(&word, ip + (half ? 8 : 0), 8);
    return word;
}

int32_t hemoscout_net(int32_t fd, const uint8_t *s, size_t n) {
    char text[64];
    uint8_t ip[16] = {0}, net[16];
    if (!n || n >= sizeof text || memchr(s, 0, n)) return -1;
    memcpy(text, s, n);
    text[n] = 0;
    char *slash = strchr(text, '/');
    if (slash) *slash++ = 0;
    int size = inet_pton(AF_INET, text, net) == 1 ? 4 : 16;
    if (size == 16 && inet_pton(AF_INET6, text, net) != 1) return -1;
    int bits = size * 8;
    if (slash) {
        if (!*slash || strlen(slash) > 3 || strspn(slash,"0123456789") != strlen(slash)) return -1;
        bits = atoi(slash);
        if (bits > size * 8) return -1;
    }
    if (fd < 0 || size != address(fd, ip)) return 0;
    for (int i = 0; i < bits; i++)
        if ((net[i/8] ^ ip[16-size+i/8]) & (128 >> (i%8))) return 0;
    return 1;
}

// Never follow a link, even in the keys directory. Only init makes parents.
static int parent(const uint8_t *s, size_t n, char name[PATH_MAX], int keys, int init) {
    if (!n || n >= PATH_MAX || memchr(s, 0, n)) return -1;
    memcpy(name, s, n);
    name[n] = 0;
    int flags = O_DIRECTORY|O_NOFOLLOW|O_RDONLY|O_CLOEXEC;
    int d = open(name[0]=='/' ? "/" : ".", flags);
    char *at = name, *slash;
    while (d >= 0 && (slash = strchr(at, '/'))) {
        *slash = 0;
        if (*at) {
            int next = openat(d, at, flags);
            if (next < 0 && errno == ENOENT && (init || (keys && !strchr(slash+1,'/')))) {
                if (!mkdirat(d, at, 0700) || errno == EEXIST) next = openat(d, at, flags);
            }
            close(d);
            d = next;
        }
        at = slash + 1;
    }
    if (d < 0) return -1;
    struct stat st;
    if (!*at || !strcmp(at,".") || !strcmp(at,"..") || fstat(d, &st) ||
        (keys && ((st.st_mode & 0777) != 0700 || st.st_uid != geteuid()))) {
        close(d);
        return -1;
    }
    memmove(name, at, strlen(at)+1);
    return d;
}

static int regular(struct stat *st) {
    return S_ISREG(st->st_mode) && st->st_nlink == 1 && !(st->st_mode & 077) && st->st_uid == geteuid();
}

// -2 means absent. Permission, type and link failures never mean setup.
int32_t hemoscout_file(const uint8_t *s, size_t n, int32_t keys) {
    char name[PATH_MAX];
    int d = parent(s,n,name,keys,0);
    if (d < 0) return -1;
    struct stat st;
    int fd = -1;
    if (fstatat(d,name,&st,AT_SYMLINK_NOFOLLOW)) {
        if (errno == ENOENT) fd = -2;
    } else if (regular(&st)) {
        fd = openat(d,name,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
        struct stat got;
        if (fd >= 0 && (fstat(fd,&got) || !regular(&got) || got.st_dev != st.st_dev || got.st_ino != st.st_ino)) {
            close(fd);
            fd = -1;
        }
    }
    close(d);
    return fd;
}

// 0 replace, 1 create only, 2 remove, 3 init (idempotent create).
int32_t hemoscout_save(const uint8_t *s, size_t n, const uint8_t *data, size_t len, int32_t mode, int32_t keys) {
    char name[PATH_MAX], tmp[64];
    int d = parent(s,n,name,keys,mode == 3);
    if (d < 0) return -1;
    struct stat st;
    int rc = -1;
    if (!fstatat(d,name,&st,AT_SYMLINK_NOFOLLOW)) {
        if (mode == 3 && S_ISREG(st.st_mode)) { rc = 0; goto done; }
        if (!regular(&st) || mode == 1) goto done;
    } else if (errno != ENOENT) goto done;
    if (mode == 2) {
        if (!unlinkat(d,name,0) || errno == ENOENT) rc = fsync(d);
        goto done;
    }
    uint64_t random;
    if (getrandom(&random,sizeof random,0) != sizeof random) goto done;
    snprintf(tmp,sizeof tmp,".save-%016llx",(unsigned long long)random);
    int fd = openat(d,tmp,O_CREAT|O_EXCL|O_CLOEXEC|O_WRONLY|O_NOFOLLOW,0600);
    if (fd < 0) goto done;
    int ok = write(fd,data,len) == (ssize_t)len && !fsync(fd);
    if (!close(fd) && ok) {
        if (mode == 0) rc = renameat(d,tmp,d,name);
        else rc = linkat(d,tmp,d,name,0);
    }
    unlinkat(d,tmp,0);
    if (!rc) rc = fsync(d);
done:
    close(d);
    return rc;
}
