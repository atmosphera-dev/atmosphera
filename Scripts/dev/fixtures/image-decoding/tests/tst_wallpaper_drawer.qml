import QtQuick
import QtTest
import "../../../../../Helpers/WallpaperDrawer.js" as Drawer

TestCase {
  name: "WallpaperDrawer"

  function test_stagePicture_data() {
    return [
          {
            tag: "immediate-image",
            source: "/image.png",
            selected: ["none"],
            startup: false,
            skip: false,
            sample: 0,
            solid: false,
            fade: false
          },
          {
            tag: "immediate-solid",
            source: "solid:#123456",
            selected: [],
            startup: false,
            skip: false,
            sample: 0,
            solid: true,
            fade: false
          },
          {
            tag: "fade-image",
            source: "/image.png",
            selected: ["none", "fade"],
            startup: false,
            skip: true,
            sample: 0.5,
            solid: false,
            fade: true
          },
          {
            tag: "fade-solid",
            source: "solid:#123456",
            selected: ["fade"],
            startup: true,
            skip: false,
            sample: 0,
            solid: true,
            fade: true
          },
          {
            tag: "startup-skip",
            source: "/image.png",
            selected: ["fade"],
            startup: true,
            skip: true,
            sample: 0,
            solid: false,
            fade: false
          },
          {
            tag: "random-none",
            source: "/image.png",
            selected: ["fade", "none"],
            startup: false,
            skip: false,
            sample: 0.99,
            solid: false,
            fade: false
          }
        ];
  }

  function test_stagePicture(row) {
    const classified = [];
    const staged = [];
    function classify(source) {
      classified.push(source);
      return source.startsWith("solid:");
    }
    function stage(source, solid, fade, picture) {
      staged.push([source, solid, fade, picture]);
    }
    function sample() {
      return row.sample;
    }
    Drawer.stagePicture(row.source, row.selected, row.startup, row.skip, classify, stage, sample);
    compare(classified, [row.source]);
    compare(staged, [[row.source, row.solid, row.fade, true]]);
  }

  function test_applyFillMode_data() {
    return [
          {
            tag: "stage-displayed-image",
            result: "stage"
          },
          {
            tag: "defer-during-fade",
            transitioning: true,
            pending: 1
          },
          {
            tag: "update-pending-image",
            pending: 1,
            picture: "/future.png",
            result: "update"
          },
          {
            tag: "keep-pending-solid",
            pending: 1,
            pendingSolid: true
          },
          {
            tag: "debounced-picture",
            picture: "/future.png"
          },
          {
            tag: "nothing-displayed",
            displayed: ""
          },
          {
            tag: "displayed-solid",
            frontSolid: true
          },
          {
            tag: "same-fill",
            frontFill: "fit"
          }
        ];
  }

  function test_applyFillMode(row) {
    const state = {
      transitioning: row.transitioning ?? false,
      pending: row.pending ?? -1,
      transitioningToOriginalPath: row.picture ?? "",
      displayedPath: row.displayed ?? "/original.png",
      fillMode: "fit"
    };
    const nextLayer = {
      solid: row.pendingSolid ?? false,
      fillMode: "crop"
    };
    const currentLayer = {
      solid: row.frontSolid ?? false,
      fillMode: row.frontFill ?? "crop",
      image: {
        source: "/rendered.png"
      }
    };
    const staged = [];
    function stage(source, solid, fade, picture) {
      staged.push([source, solid, fade, picture]);
    }
    Drawer.applyFillMode(state, nextLayer, currentLayer, stage);
    compare(staged, row.result === "stage" ? [["/rendered.png", false, false, false]] : []);
    compare(nextLayer.fillMode, row.result === "update" ? "fit" : "crop");
    compare(currentLayer.fillMode, row.frontFill ?? "crop");
  }
}
