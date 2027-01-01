import QtTest
import "../../../Helpers/SystemInfo.js" as SystemInfo

TestCase {
  name: "SystemInfo"

  // As printed by fastfetch 2.74.0
  readonly property var disk: ({
                                 "bytes": {
                                   "free": 112358096896,
                                   "total": 134556123136
                                 },
                                 "filesystem": "ext4",
                                 "mountpoint": "/",
                                 "mountFrom": "/dev/vda2"
                               })
  readonly property var memory: ({
                                   "total": 12460793856,
                                   "used": 471347200
                                 })

  function withBytes(bytes) {
    return [Object.assign({}, disk, {
                            "bytes": bytes
                          })];
  }

  function test_disk_without_used_bytes() {
    compare(SystemInfo.rootDiskText([disk]), "22.2 GB / 134.6 GB (ext4)");
  }

  // Versions before 2.70 print them, and then they count.
  function test_disk_with_used_bytes() {
    compare(SystemInfo.rootDiskText(withBytes({
                                                "available": 100000000000,
                                                "free": 112358096896,
                                                "total": 134556123136,
                                                "used": 30000000000
                                              })), "30.0 GB / 134.6 GB (ext4)");
  }

  function test_only_the_root_disk_counts() {
    const home = Object.assign({}, disk, {
                                 "mountpoint": "/home"
                               });
    compare(SystemInfo.rootDiskText([home, disk]), "22.2 GB / 134.6 GB (ext4)");
    compare(SystemInfo.rootDiskText([home]), "N/A");
  }

  function test_missing_disk_values() {
    compare(SystemInfo.rootDiskText(undefined), "N/A");
    compare(SystemInfo.rootDiskText([]), "N/A");
    compare(SystemInfo.rootDiskText([
                                      {
                                        "mountpoint": "/"
                                      }
                                    ]), "N/A");
    compare(SystemInfo.rootDiskText(withBytes({
                                                "total": 134556123136
                                              })), "N/A / 134.6 GB (ext4)");
    compare(SystemInfo.rootDiskText(withBytes({
                                                "free": null,
                                                "total": null
                                              })), "N/A");
    compare(SystemInfo.rootDiskText([
                                      {
                                        "mountpoint": "/",
                                        "bytes": disk.bytes
                                      }
                                    ]), "22.2 GB / 134.6 GB");
  }

  function test_memory() {
    compare(SystemInfo.memoryText(memory), "0.4 GiB / 11.6 GiB");
    compare(SystemInfo.memoryText(undefined), "N/A");
    compare(SystemInfo.memoryText({
                                    "total": 12460793856
                                  }), "N/A / 11.6 GiB");
    compare(SystemInfo.memoryText({
                                    "total": null,
                                    "used": null
                                  }), "N/A");
  }

  function test_size() {
    compare(SystemInfo.size(0, SystemInfo.GB, "GB"), "0.0 GB");
    compare(SystemInfo.size(undefined, SystemInfo.GB, "GB"), "N/A");
    compare(SystemInfo.size(NaN, SystemInfo.GB, "GB"), "N/A");
  }
}
