import QtQuick
import QtTest
import "../wallpaper-gallery-readiness.js" as Readiness

TestCase {
  name: "WallpaperGalleryReadiness"

  function test_publishedRowsMustMatchInOrder() {
    const expected = ["motion", "corrupt", "still"];
    compare(Readiness.matchesRows([
                                    {
                                      path: "motion"
                                    },
                                    {
                                      path: "corrupt"
                                    },
                                    {
                                      path: "still"
                                    }
                                  ], expected), true);
    compare(Readiness.matchesRows([
                                    {
                                      path: "motion"
                                    }
                                  ], expected), false);
    compare(Readiness.matchesRows([
                                    {
                                      path: "motion"
                                    },
                                    {
                                      path: "still"
                                    },
                                    {
                                      path: "corrupt"
                                    }
                                  ], expected), false);
  }

  function test_captureReady_data() {
    return [
          {
            tag: "missing delegate",
            image: null,
            path: "motion",
            motion: true,
            frame: 1,
            last: 0,
            captured: 1,
            ready: false
          },
          {
            tag: "stale delegate",
            image: {
              imagePath: "old",
              status: Image.Ready
            },
            path: "motion",
            motion: true,
            frame: 1,
            last: 0,
            captured: 1,
            ready: false
          },
          {
            tag: "new motion frame",
            image: {
              imagePath: "motion",
              status: Image.Ready
            },
            path: "motion",
            motion: true,
            frame: 1,
            last: 0,
            captured: 1,
            ready: true
          },
          {
            tag: "same motion frame",
            image: {
              imagePath: "motion",
              status: Image.Ready
            },
            path: "motion",
            motion: true,
            frame: 1,
            last: 1,
            captured: 1,
            ready: false
          },
          {
            tag: "reference not presented",
            image: {
              imagePath: "motion",
              status: Image.Ready
            },
            path: "motion",
            motion: true,
            frame: -1,
            last: -1,
            captured: 0,
            ready: false
          },
          {
            tag: "motion complete",
            image: {
              imagePath: "motion",
              status: Image.Ready
            },
            path: "motion",
            motion: true,
            frame: 1,
            last: 0,
            captured: 11,
            ready: false
          },
          {
            tag: "loading corrupt",
            image: {
              imagePath: "corrupt",
              status: Image.Loading
            },
            path: "corrupt",
            motion: false,
            frame: -1,
            last: -1,
            captured: 0,
            ready: false
          },
          {
            tag: "corrupt with warning still loading",
            image: {
              imagePath: "corrupt",
              status: Image.Error
            },
            path: "corrupt",
            motion: false,
            frame: -1,
            last: -1,
            captured: 0,
            warningReady: false,
            ready: false
          },
          {
            tag: "corrupt with warning ready",
            image: {
              imagePath: "corrupt",
              status: Image.Error
            },
            path: "corrupt",
            motion: false,
            frame: -1,
            last: -1,
            captured: 0,
            warningReady: true,
            ready: true
          },
          {
            tag: "terminal still",
            image: {
              imagePath: "still",
              status: Image.Ready
            },
            path: "still",
            motion: false,
            frame: -1,
            last: -1,
            captured: 0,
            ready: true
          },
          {
            tag: "still already captured",
            image: {
              imagePath: "still",
              status: Image.Ready
            },
            path: "still",
            motion: false,
            frame: -1,
            last: -1,
            captured: 1,
            ready: false
          }
        ];
  }

  function test_captureReady(data) {
    compare(Readiness.captureReady(data.image, data.path, data.motion, data.frame, data.last, data.captured, data.warningReady), data.ready);
  }
}
