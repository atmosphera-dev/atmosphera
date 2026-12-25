import ImvQml
import QtQuick
import Quickshell
import Quickshell.Io
import "Helpers/OwnedProcess.js" as Workers
import qs.Commons
import qs.Services.Control
import qs.Services.Theming
import qs.Services.UI

// The real theming services, with a sampler that answers when the case says so.
// The driver's generator can be held between its start and its first output.
ShellRoot {
  id: root

  readonly property string scenario: Quickshell.env("THEME_CASE")
  readonly property string pipes: Quickshell.env("THEME_PIPES")
  readonly property string home: Quickshell.env("HOME")
  readonly property string schemeColor: "#0a84ff" // MacOS, dark
  property var whenSampled: null
  property var whenGenerated: null
  property var whenSaved: null

  function check(passed, message) {
    if (passed)
      return;
    console.error("THEME FAIL: " + message);
    Qt.exit(1);
    throw new Error(message);
  }

  function pass() {
    console.log("THEME PASS");
    Qt.quit();
  }

  function receive(pipe, next) {
    Workers.run(root, ["cat", pipes + "/" + pipe], null, result => {
      root.check(result.success, "could not read " + pipe);
      next();
    });
  }

  function send(pipe, next) {
    Workers.run(root, ["sh", "-c", 'echo go > "$1"', "sh", pipes + "/" + pipe], null, result => {
      root.check(result.success, "could not write " + pipe);
      next();
    });
  }

  function savedPrimary() {
    onDisk.reload();
    return JSON.parse(onDisk.text()).mPrimary;
  }

  function enableTemplates(ids) {
    Settings.data.templates.activeTemplates = ids.map(id => ({
      id: id,
      enabled: true
    }));
  }

  // What the settings page does when wallpaper colors are turned off.
  function chooseScheme(next) {
    whenSaved = () => {
      if (root.savedPrimary() !== root.schemeColor)
        return;
      root.whenSaved = null;
      next();
    };
    Settings.data.colorSchemes.useWallpaperColors = false;
    ColorSchemeService.applyScheme(Settings.data.colorSchemes.predefinedScheme);
  }

  function solidSample() {
    const pixels = new Uint8Array(4 * 4 * 4);
    for (let i = 0; i < pixels.length; i += 4)
      pixels.set([32, 160, 64, 255], i);
    return {
      code: 0,
      width: 4,
      height: 4,
      rgba: pixels.buffer
    };
  }

  function sampleWallpaper(next) {
    whenSampled = ticket => {
      root.whenSampled = null;
      next(ticket);
    };
    AppThemeService.generate();
  }

  function startHeldGeneration(next) {
    sampleWallpaper(ticket => {
      root.receive("held", next);
      ImvSamples.deliver(ticket, root.solidSample());
    });
  }

  function releaseGeneration(next) {
    receive("done", next);
    send("release", () => {});
  }

  function checkWallpaperColors(templates) {
    enableTemplates(templates);
    whenGenerated = () => {
      const primary = root.savedPrimary();
      root.check(/^#[0-9a-f]{6}$/i.test(primary) && primary !== "#000000" && primary !== root.schemeColor, "wallpaper colors were not on disk when announced: " + primary);
      root.check(AppThemeService.colorMonitor() === "TEST", "fixture used another monitor");
      root.pass();
    };
    sampleWallpaper(ticket => ImvSamples.deliver(ticket, root.solidSample()));
  }

  function checkPendingRequest() {
    AppThemeService.generate();
    check(TemplateProcessor.pendingWallpaperRequest !== null, "fixture did not queue wallpaper work");
    Settings.data.colorSchemes.useWallpaperColors = false;
    check(TemplateProcessor.pendingWallpaperRequest === null, "queued wallpaper work survived leaving wallpaper colors");
    pass();
  }

  function checkLateSample() {
    sampleWallpaper(ticket => root.chooseScheme(() => {
      ImvSamples.deliver(ticket, root.solidSample());
      root.check(TemplateProcessor._samplePayload === "", "a sample for the old mode started a generation");
      root.check(root.savedPrimary() === root.schemeColor, "a sample for the old mode replaced the scheme");
      root.pass();
    }));
  }

  function checkLateGeneration() {
    startHeldGeneration(() => root.chooseScheme(() => root.releaseGeneration(() => {
      const primary = root.savedPrimary();
      root.check(primary === root.schemeColor, "a generation for the old mode replaced the scheme with " + primary);
      root.pass();
    })));
  }

  // With app templates on, the scheme runs a generation of its own before the old one ends.
  function checkLateGenerationWithTemplates() {
    enableTemplates(["helix"]);
    startHeldGeneration(() => {
      let steps = 0;
      const settled = () => {
        if (++steps < 2)
          return;
        root.releaseGeneration(() => {
          const primary = root.savedPrimary();
          root.check(primary === root.schemeColor, "a generation for the old mode replaced the scheme with " + primary);
          root.pass();
        });
      };
      root.whenGenerated = settled;
      root.chooseScheme(settled);
    });
  }

  // The hook waits for colors. Leaving wallpaper colors must release it, not lose it.
  function checkHeldHook() {
    check(HooksService.pendingWallpaperHook === null, "fixture started with a held hook");
    receive("hook", pass);
    whenSampled = ticket => ImvSamples.deliver(ticket, root.solidSample());
    WallpaperService.wallpaperChanged("TEST", "/fixture.png");
    check(HooksService.pendingWallpaperHook !== null, "fixture did not hold the wallpaper hook");
    Settings.data.colorSchemes.useWallpaperColors = false;
  }

  function checkOutputLines() {
    check(TemplateProcessor.shellColorsFrom("Appended GTK3 import") === null, "hook output was read as colors");
    check(TemplateProcessor.shellColorsFrom('{"shellColors":{"mPrimary"') === null, "a broken line was read as colors");
    check(TemplateProcessor.shellColorsFrom('{"shellColors":{"mPrimary":"#112233"}}').mPrimary === "#112233", "colors were not read");
    pass();
  }

  function start() {
    AppThemeService.init();
    Settings.data.colorSchemes.predefinedScheme = Quickshell.shellDir + "/Assets/ColorScheme/MacOS/MacOS.json";
    const cases = {
      "colors": () => checkWallpaperColors([]),
      "colors-templates": () => checkWallpaperColors(["helix"]),
      "pending": checkPendingRequest,
      "sample": checkLateSample,
      "generation": checkLateGeneration,
      "generation-templates": checkLateGenerationWithTemplates,
      "hook": checkHeldHook,
      "lines": checkOutputLines
    };
    check(cases[scenario], "unknown case " + scenario);
    cases[scenario]();
  }

  Component.onCompleted: Qt.callLater(start)

  Connections {
    target: ImvSamples
    function onSubmitted(ticket) {
      if (root.whenSampled)
        root.whenSampled(ticket);
    }
  }

  Connections {
    target: TemplateProcessor
    function onColorsGenerated() {
      if (root.whenGenerated)
        root.whenGenerated();
    }
  }

  FileView {
    path: ColorSchemeService.colorsJsonFilePath
    watchChanges: true
    onFileChanged: {
      if (root.whenSaved)
        root.whenSaved();
    }
  }

  FileView {
    id: onDisk
    path: ColorSchemeService.colorsJsonFilePath
    preload: false
    blockAllReads: true
  }
}
