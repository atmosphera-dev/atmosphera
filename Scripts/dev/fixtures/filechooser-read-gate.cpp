// Test-only, read-only passthrough filesystem. No product/library interception.
#define FUSE_USE_VERSION 312
#include <fuse3/fuse.h>
#include <cerrno>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <dirent.h>
#include <fcntl.h>
#include <iostream>
#include <mutex>
#include <set>
#include <string>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>

namespace {
std::string backing;
std::mutex mutex, output;
std::condition_variable changed;
std::set<std::string> held;

std::string realPath(const char *path) { return backing + path; }

void report(const std::string &text) {
    std::lock_guard lock(output);
    std::cout << text << std::endl;
}

void commands() {
    std::string line;
    while (std::getline(std::cin, line)) {
        {
            std::lock_guard lock(mutex);
            if (line.starts_with("hold /"))
                held.insert(line.substr(5));
            else if (line.starts_with("release /"))
                held.erase(line.substr(8));
            else if (line == "release-all")
                held.clear();
            else {
                report("invalid " + line);
                continue;
            }
            changed.notify_all();
        }
        report("ok " + line);
    }
    std::lock_guard lock(mutex);
    held.clear();
    changed.notify_all();
}

int facts(const char *path, struct stat *result, fuse_file_info *) {
    return lstat(realPath(path).c_str(), result) < 0 ? -errno : 0;
}

int accessPath(const char *path, int mode) {
    return access(realPath(path).c_str(), mode) < 0 ? -errno : 0;
}

int readLink(const char *path, char *buffer, size_t size) {
    const auto length = readlink(realPath(path).c_str(), buffer, size - 1);
    if (length < 0)
        return -errno;
    buffer[length] = 0;
    return 0;
}

int openFolder(const char *path, fuse_file_info *info) {
    {
        std::unique_lock lock(mutex);
        if (held.contains(path)) {
            report("held " + std::to_string(fuse_get_context()->pid) + " " + path);
            changed.wait(lock, [&] { return !held.contains(path); });
        }
    }
    auto folder = opendir(realPath(path).c_str());
    if (!folder)
        return -errno;
    info->fh = reinterpret_cast<uintptr_t>(folder);
    return 0;
}

int readFolder(const char *, void *buffer, fuse_fill_dir_t fill, off_t offset,
               fuse_file_info *info, fuse_readdir_flags) {
    auto folder = reinterpret_cast<DIR *>(info->fh);
    seekdir(folder, offset);
    while (auto entry = readdir(folder)) {
        struct stat facts{};
        facts.st_ino = entry->d_ino;
        facts.st_mode = entry->d_type << 12;
        if (fill(buffer, entry->d_name, &facts, telldir(folder), fuse_fill_dir_flags(0)))
            break;
    }
    return 0;
}

int closeFolder(const char *, fuse_file_info *info) {
    return closedir(reinterpret_cast<DIR *>(info->fh)) < 0 ? -errno : 0;
}

int openFile(const char *path, fuse_file_info *info) {
    if ((info->flags & O_ACCMODE) != O_RDONLY)
        return -EROFS;
    const int fd = open(realPath(path).c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return -errno;
    info->fh = fd;
    return 0;
}

int readFile(const char *, char *buffer, size_t size, off_t offset, fuse_file_info *info) {
    const auto length = pread(int(info->fh), buffer, size, offset);
    return length < 0 ? -errno : int(length);
}

int closeFile(const char *, fuse_file_info *info) {
    return close(int(info->fh)) < 0 ? -errno : 0;
}

void *initialize(fuse_conn_info *connection, fuse_config *config) {
    connection->want |= connection->capable & FUSE_CAP_PARALLEL_DIROPS;
    config->entry_timeout = config->negative_timeout = config->attr_timeout = 0;
    report("ready");
    return nullptr;
}
} // namespace

int main(int argc, char **argv) {
    if (argc != 3)
        return 2;
    backing = argv[1];
    fuse_operations operations{};
    operations.init = initialize;
    operations.getattr = facts;
    operations.access = accessPath;
    operations.readlink = readLink;
    operations.opendir = openFolder;
    operations.readdir = readFolder;
    operations.releasedir = closeFolder;
    operations.open = openFile;
    operations.read = readFile;
    operations.release = closeFile;
    std::thread(commands).detach();
    char foreground[] = "-f", option[] = "-o";
    // No write callbacks are provided. Do not set MS_RDONLY: save validation
    // must still see the backing folder's permissions without creating a file.
    char settings[] = "fsname=filechooser-read-gate,subtype=filechooser-read-gate";
    char *args[] = {argv[0], argv[2], foreground, option, settings};
    return fuse_main(5, args, &operations, nullptr);
}
