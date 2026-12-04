import QtTest
import "../../../../../Helpers/WallpaperScan.js" as WallpaperScan
import "../../../../../Helpers/WallpaperSelection.js" as WallpaperSelection

TestCase {
  name: "WallpaperScan"

  function test_findCommand_data() {
    return [
          {
            tag: "recursive",
            recursive: true,
            depth: []
          },
          {
            tag: "flat",
            recursive: false,
            depth: ["-maxdepth", "1", "-mindepth", "1"]
          }
        ];
  }

  function test_findCommand(data) {
    const directory = "/wallpapers/my photos";
    compare(WallpaperScan.findCommand(directory, data.recursive, ["*.png", "*.jpg"]), ["find", "-L", directory].concat(data.depth, ["-type", "f", "(", "-iname", "*.png", "-o", "-iname", "*.jpg", ")", "-printf", "%T@|%p\\0"]));
  }

  function test_scanPaths_data() {
    const a = "/root/a.png";
    const b = "/root/nested/b|with-pipe.JPG";
    const hidden = "/root/.hidden.png";
    const fallback = "/root/without-timestamp.png";
    const output = `20|${a}\0${fallback}\0` + `10|${b}\0` + `30|${hidden}\0`;
    return [
          {
            tag: "empty",
            output: "",
            hidden: false,
            order: "name",
            paths: []
          },
          {
            tag: "name",
            output,
            hidden: false,
            order: "name",
            paths: [a, b, fallback]
          },
          {
            tag: "reverse-name",
            output,
            hidden: false,
            order: "name_desc",
            paths: [fallback, b, a]
          },
          {
            tag: "oldest",
            output,
            hidden: false,
            order: "date_asc",
            paths: [fallback, b, a]
          },
          {
            tag: "newest-with-hidden",
            output,
            hidden: true,
            order: "date_desc",
            paths: [hidden, a, b, fallback]
          },
          {
            tag: "shuffle",
            output,
            hidden: false,
            order: "random",
            paths: [fallback, b, a]
          }
        ];
  }

  function test_scanPaths(data) {
    compare(WallpaperScan.scanPaths(data.output, data.hidden, data.order, () => 0), data.paths);
  }

  function test_finishScanWaitsForEveryResult() {
    const scan = {
      pending: 3,
      results: []
    };
    scan.results[1] = ["pool-first", "shared"];
    compare(WallpaperScan.finishScan(scan, scan), null);
    scan.results[0] = ["shared", "main-second"];
    compare(WallpaperScan.finishScan(scan, scan), null);
    scan.results[2] = ["pool-last", "pool-first"];
    compare(WallpaperScan.finishScan(scan, scan), ["shared", "main-second", "pool-first", "pool-last"]);
    compare(WallpaperScan.finishScan(scan, undefined), null);
    compare(scan.pending, 0);
  }

  function test_finishScanIgnoresReplacedJob() {
    const stale = {
      pending: 1,
      results: [["stale"]]
    };
    const active = {
      pending: 1,
      results: [[]]
    };
    compare(WallpaperScan.finishScan(stale, active), null);
    compare(stale.pending, 1);
    compare(WallpaperScan.finishScan(active, active), []);
  }

  function test_isScreenPublication() {
    verify(WallpaperSelection.isScreenPublication("Virtual-1", {
                                                    name: "Virtual-1"
                                                  }));
    verify(!WallpaperSelection.isScreenPublication("Virtual-2", {
                                                     name: "Virtual-1"
                                                   }));
    verify(!WallpaperSelection.isScreenPublication("Virtual-1", null));
  }
}
