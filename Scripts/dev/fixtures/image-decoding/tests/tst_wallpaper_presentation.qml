import ImvQml
import QtQuick
import QtTest
import "../../../../../Commons/Migrations/SettingsMigrationSource.js" as Migration
import "../../../../../Helpers/ImageFill.js" as Fill
import "../../../../../Helpers/WallpaperDrawer.js" as Drawer

TestCase {
  name: "WallpaperPresentation"

  function test_failedCandidateReconcilesDeferredFillOnlyForPictures() {
    for (const picture of [true, false]) {
      const state = {
        transitioning: false,
        pending: 1,
        transitioningToOriginalPath: picture ? "/invalid" : "",
        displayedPath: "/surviving",
        fillMode: "fit"
      };
      const current = {
        fillMode: "crop",
        solid: false,
        image: {
          source: "/surviving"
        }
      };
      const next = {
        fillMode: "crop",
        solid: false
      };
      const events = [];
      function stage(source, solid, fade, rememberFill) {
        events.push([source, solid, fade, rememberFill]);
      }
      Drawer.applyFillMode(state, next, current, stage);
      compare(next.fillMode, "fit");
      compare(events.length, 0);
      const outcome = Drawer.candidateOutcome(1, 1, 2, 2, false, false, Image.Error);
      Drawer.settleCandidate(outcome, picture, () => events.push("ready"), () => {
        state.pending = -1;
        state.transitioningToOriginalPath = "";
        events.push("reject");
      }, () => Drawer.applyFillMode(state, next, current, stage));
      compare(events, picture ? ["reject", ["/surviving", false, false, false]] : ["reject"]);
    }
  }

  function test_layerOpacity() {
    compare(Drawer.layerOpacity(0, 0, "", 0.5), 0);
    compare(Drawer.layerOpacity(1, 1, "/current", 0.5), 1);
    compare(Drawer.layerOpacity(1, 0, "/current", 0.5), 0.5);
  }

  function test_settlement() {
    compare(Drawer.candidateOutcome(1, 1, 2, 2, false, false, Image.Ready), "ready");
    compare(Drawer.candidateOutcome(1, 1, 2, 2, false, false, Image.Error), "error");
    compare(Drawer.candidateOutcome(1, 1, 2, 2, false, false, Image.Loading), "");
    compare(Drawer.candidateOutcome(0, 1, 2, 2, false, false, Image.Ready), "");
    compare(Drawer.candidateOutcome(1, 1, 1, 2, false, false, Image.Ready), "");
    compare(Drawer.candidateOutcome(1, 1, 2, 2, true, false, Image.Ready), "");
    compare(Drawer.candidateOutcome(1, 1, 2, 2, false, true, Image.Ready), "");
  }

  function test_animateOrPromote() {
    const calls = [];
    function animate() {
      calls.push("start");
    }
    function promote(acknowledge) {
      calls.push(acknowledge);
    }
    Drawer.presentCandidate(true, animate, promote);
    Drawer.presentCandidate(false, animate, promote);
    compare(calls, ["start", true]);
  }

  function test_presentationFence() {
    const fence = {};
    verify(!Drawer.canAcknowledge(false, fence, fence, 4, 4));
    verify(!Drawer.canAcknowledge(true, {}, fence, 4, 4));
    verify(!Drawer.canAcknowledge(true, fence, fence, 4, 5));
    verify(Drawer.canAcknowledge(true, fence, fence, 4, 4));
  }

  function test_promotion() {
    compare(Drawer.promotedPath(true, "/next", "/current"), "/next");
    compare(Drawer.promotedPath(false, "/next", "/current"), "/current");
    compare(Drawer.pictureAcknowledgment(false, true, 4, "/next", false, "/output"), null);
    compare(Drawer.pictureAcknowledgment(true, false, 4, "/current", false, "/output"), null);
    compare(Drawer.pictureAcknowledgment(true, true, 4, "/next", false, "/output"), {
              generation: 4,
              path: "/next",
              output: "/output"
            });
    compare(Drawer.pictureAcknowledgment(true, true, 4, "solid:blue", true, "/old"), {
              generation: 4,
              path: "solid:blue",
              output: ""
            });
  }

  function test_imageCandidate() {
    const input = {};
    Drawer.loadImageCandidate(input, "/next", 0, 81, 1.25, false);
    compare(input, {
              active: true,
              source: "/next",
              sourceSize: Qt.size(1, 101),
              normalize: false
            });
  }

  function test_rendererFill() {
    compare(Fill.rendererFill(Image.PreserveAspectCrop), ImvImage.Cover);
    compare(Fill.rendererFill(Image.PreserveAspectFit), ImvImage.Contain);
    compare(Fill.rendererFill(Image.Tile), ImvImage.Tile);
    compare(Fill.rendererFill(Image.Pad), ImvImage.Stretch);
    compare(Fill.rendererFill(Image.Stretch), ImvImage.Stretch);
  }

  function test_paintedExtent() {
    compare(Fill.paintedExtent(Image.Pad, 0, 51, 0.25), 0);
    compare(Fill.paintedExtent(Image.Pad, 80, 51, 0.25), 80);
    compare(Fill.paintedExtent(Image.PreserveAspectFit, 80, 51, 0.25), 20);
    compare(Fill.paintedExtent(Image.PreserveAspectCrop, 80, 51, 0.25), 51);
    compare(Fill.presentationScale(Image.Pad, true, 51, 80), -80 / 51);
    compare(Fill.presentationScale(Image.Pad, false, 0, 80), 1);
    compare(Fill.presentationScale(Image.Pad, false, 51, 0), 1);
    compare(Fill.presentationScale(Image.PreserveAspectFit, true, 51, 80), -1);
  }

  function test_layerFill() {
    compare(Drawer.imageFill("fit"), Image.PreserveAspectFit);
    compare(Drawer.imageFill("stretch"), Image.Stretch);
    compare(Drawer.imageFill("center"), Image.Pad);
    compare(Drawer.imageFill("repeat"), Image.Tile);
    compare(Drawer.imageFill("unknown"), Image.PreserveAspectCrop);
    compare(Drawer.bandExtent(true, 100, 0), 0);
    compare(Drawer.bandExtent(false, 100, 120), 0);
    compare(Drawer.bandExtent(false, 100, 61), 19.5);
    const picture = {
      active: true,
      source: "/previous"
    };
    const layer = {
      solid: true
    };
    Drawer.resetLayer(layer, picture);
    compare(picture, {
              active: false,
              source: ""
            });
    compare(layer, {
              solid: false
            });
  }

  function test_toggleTransition() {
    const original = ["fade", "fade", "none"];
    compare(Drawer.toggleTransition(original, "fade", true), original);
    compare(Drawer.toggleTransition(original, "fade", false), ["none"]);
    compare(Drawer.toggleTransition(["none"], "fade", true), ["none", "fade"]);
    compare(Drawer.toggleTransition(["none"], "none", false), []);
    compare(original, ["fade", "fade", "none"]);
  }

  function test_migrateTransitionList() {
    const transform = eval("(" + Migration.transform + ")");
    function migrate(values) {
      return transform({
                         raw: values,
                         values: Object.assign({}, values),
                         compatibilityRaw: {},
                         source: {
                           presence: "present",
                           sourceId: "wallpaper"
                         }
                       }).values;
    }
    compare(migrate({
                      transitionType: []
                    }).transitionType, ["none"]);
    compare(migrate({
                      transitionType: ["legacy"]
                    }).transitionType, ["fade"]);
    compare(migrate({
                      transitionType: ["none", "legacy", "fade"]
                    }).transitionType, ["none", "fade"]);
    compare(migrate({
                      transitionType: "none"
                    }).transitionType, "none");
    compare(migrate({}).transitionType, undefined);
  }
}
