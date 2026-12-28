/* Preloaded into a fixture's shell and so into the decoder helpers it starts.
 *
 * ImvQml sends each decode as one packet to a helper process (wire.cpp in its
 * source: "IMV1", version, kind, serial, body size; the image is the first
 * descriptor). This notes every request a helper receives and every reply it
 * sends in IMAGE_DECODER_LOG, one JSON line each. A request for an image whose
 * key exists as a file in IMAGE_DECODER_HOLD waits there until that is removed.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

enum { HEADER = 24, REQUEST = 3, REPLY = 4 };

static int kind(const struct msghdr *message, uint64_t *serial) {
    const unsigned char *data = message->msg_iovlen ? message->msg_iov[0].iov_base : NULL;
    if (!data || message->msg_iov[0].iov_len < HEADER || memcmp(data, "IMV1", 4))
        return 0;
    memcpy(serial, data + 8, sizeof *serial);
    return data[6] | data[7] << 8;
}

static void note(const char *event, uint64_t serial, const char *key) {
    const char *path = getenv("IMAGE_DECODER_LOG");
    int file = path ? open(path, O_WRONLY | O_APPEND | O_CREAT | O_CLOEXEC, 0600) : -1;
    if (file < 0)
        return;
    dprintf(file, "{\"event\": \"%s\", \"pid\": %d, \"serial\": %llu, \"image\": \"%s\"}\n", event, getpid(),
            (unsigned long long)serial, key);
    close(file);
}

/* Size and FNV-1a of the first 64 KiB, as image_key() in image_decoding_observer.py. */
static void image_key(const struct msghdr *message, char *key, size_t size) {
    struct cmsghdr *rights = CMSG_FIRSTHDR(message);
    static unsigned char block[65536];
    struct stat info;
    int file;
    snprintf(key, size, "none");
    if (!rights || rights->cmsg_level != SOL_SOCKET || rights->cmsg_type != SCM_RIGHTS)
        return;
    memcpy(&file, CMSG_DATA(rights), sizeof file);
    if (fstat(file, &info))
        return;
    uint64_t hash = 14695981039346656037ull;
    ssize_t length = pread(file, block, sizeof block, 0);
    for (ssize_t i = 0; i < length; ++i)
        hash = (hash ^ block[i]) * 1099511628211ull;
    snprintf(key, size, "%lld-%016llx", (long long)info.st_size, (unsigned long long)hash);
}

static void hold(uint64_t serial, const char *key) {
    const char *folder = getenv("IMAGE_DECODER_HOLD");
    char path[4096];
    if (!folder || snprintf(path, sizeof path, "%s/%s", folder, key) >= (int)sizeof path || access(path, F_OK))
        return;
    note("held", serial, key);
    while (!access(path, F_OK))
        nanosleep(&(struct timespec){0, 10000000}, NULL);
}

ssize_t recvmsg(int fd, struct msghdr *message, int flags) {
    static ssize_t (*real)(int, struct msghdr *, int);
    if (!real)
        *(void **)&real = dlsym(RTLD_NEXT, "recvmsg");
    ssize_t count = real(fd, message, flags);
    int error = errno;
    uint64_t serial;
    if (count >= HEADER && kind(message, &serial) == REQUEST) {
        char key[64];
        image_key(message, key, sizeof key);
        note("request", serial, key);
        hold(serial, key);
    }
    errno = error;
    return count;
}

ssize_t sendmsg(int fd, const struct msghdr *message, int flags) {
    static ssize_t (*real)(int, const struct msghdr *, int);
    if (!real)
        *(void **)&real = dlsym(RTLD_NEXT, "sendmsg");
    uint64_t serial;
    if (kind(message, &serial) == REPLY)
        note("reply", serial, "");
    return real(fd, message, flags);
}
