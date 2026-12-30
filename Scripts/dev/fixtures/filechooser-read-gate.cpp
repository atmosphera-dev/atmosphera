// Test-only passthrough filesystem. Writes are opt-in and limited to native
// unlink/rename/rmdir. Only nested unlink is held: it doesn't lock the shown folder.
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
#include <sys/syscall.h>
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
            if (line.starts_with("hold /") || line.starts_with("hold unlink /"))
                held.insert(line.substr(5));
            else if (line.starts_with("release /") || line.starts_with("release unlink /"))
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

void waitMutation(const std::string &key) {
    std::unique_lock lock(mutex);
    if (held.contains(key)) {
        report("held-mutation " + std::to_string(fuse_get_context()->pid) + " " + key);
        changed.wait(lock, [&] { return !held.contains(key); });
    }
}

int mutationResult(const std::string &key, int result) {
    const int code = result < 0 ? -errno : 0;
    report("finished-mutation " + key + " " + std::to_string(code));
    return code;
}

int unlinkFile(const char *path) {
    const std::string key = "unlink " + std::string(path);
    waitMutation(key);
    return mutationResult(key, unlink(realPath(path).c_str()));
}

int renameFile(const char *from, const char *to, unsigned flags) {
    return syscall(SYS_renameat2, AT_FDCWD, realPath(from).c_str(),
                   AT_FDCWD, realPath(to).c_str(), flags) < 0 ? -errno : 0;
}

int removeFolder(const char *path) {
    return rmdir(realPath(path).c_str()) < 0 ? -errno : 0;
}

void *initialize(fuse_conn_info *connection, fuse_config *config) {
    connection->want |= connection->capable & FUSE_CAP_PARALLEL_DIROPS;
    config->entry_timeout = config->negative_timeout = config->attr_timeout = 0;
    report("ready");
    return nullptr;
}
} // namespace

int main(int argc, char **argv) {
    if (argc != 3 && (argc != 4 || std::string(argv[3]) != "mutations"))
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
    if (argc == 4) {
        operations.unlink = unlinkFile;
        operations.rename = renameFile;
        operations.rmdir = removeFolder;
    }
    std::thread(commands).detach();
    char foreground[] = "-f", option[] = "-o";
    // Default remains read-only. Do not set MS_RDONLY: save validation must
    // still see backing permissions without creating a file.
    char settings[] = "fsname=filechooser-read-gate,subtype=filechooser-read-gate";
    char *args[] = {argv[0], argv[2], foreground, option, settings};
    return fuse_main(5, args, &operations, nullptr);
}
