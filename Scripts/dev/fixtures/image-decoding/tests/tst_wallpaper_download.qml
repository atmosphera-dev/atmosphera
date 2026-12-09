import QtQuick
import QtTest
import "../../../../../Services/Plugins" as Plugins

TestCase {
  id: root
  name: "WallpaperDownload"

  Plugins.PluginWallpaperApi {
    id: facade
  }

  function cleanup() {
    facade.downloadRoute = null;
  }

  function test_requestResult() {
    const url = "https://example.invalid/picture.png";
    let complete;
    const seen = [];
    function route(source, name, done) {
      compare(source, url);
      compare(name, "My Picture.png");
      complete = done;
    }
    function record(result) {
      seen.push(result);
    }
    facade.downloadRoute = route;
    facade.download(url, "../folder\\My Picture.png", record);
    compare(seen, []);
    complete("/wallpapers/My Picture.png", true, {});
    complete("", false, {
               reason: "late reply"
             });
    compare(seen, [
              {
                ok: true,
                path: "/wallpapers/My Picture.png",
                error: ""
              }
            ]);
    facade.download(url, "My Picture.png", record);
    complete("/unused", false, {
               reason: "Could not fetch the image"
             });
    compare(seen[1], {
              ok: false,
              path: "",
              error: "Could not fetch the image"
            });
    facade.download(url, "My Picture.png", record);
    complete("", true, {});
    compare(seen[2], {
              ok: false,
              path: "",
              error: "Could not save the wallpaper"
            });
  }

  function test_refusal() {
    const url = "https://example.invalid/picture.png";
    const seen = [];
    function record(result) {
      seen.push(result);
    }
    function forbiddenRoute() {
      fail("Invalid arguments reached the native route");
    }
    facade.download(url, "picture.png", record);
    facade.downloadRoute = forbiddenRoute;
    facade.download("file:///other.png", "picture.png", record);
    facade.download(url, "directory/..", record);
    facade.download(url, "directory/", record);
    facade.download(url, "bad\x00.png", record);
    facade.downloadRoute = () => false;
    facade.download(url, "picture.png", record);
    compare(seen, []);
    tryCompare(seen, "length", 6);
    for (const result of seen) {
      compare(result.ok, false);
      compare(result.path, "");
      verify(result.error.length > 0);
    }
  }
}
