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
  property var whenLooked: null
  property int generations: 0
  readonly property string extension: home + "/.vscode/extensions/atmosphera.atmospheratheme-1.0.0"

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
    send("release", next);
  }

  // Continue once the held generation's process is gone.
  function awaitFirstGone(next) {
    Workers.run(root, ["sh", "-c", 'pid=$(cat "$1"); while [ -e "/proc/$pid" ]; do sleep 0.05; done', "sh", pipes + "/first"], null, result => {
      root.check(result.success, "could not watch the held generation");
      next();
    });
  }

  function profileText(name, next) {
    Workers.run(root, ["cat", Settings.configDir + name], null, result => next(result.stdout.trim()));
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

  // Nano's hook reads the shell's saved colors. Running it again must change nothing.
  // The shell is busy while the generator runs, so a hook that doesn't wait comes first.
  function checkNanoColors() {
    enableTemplates(["nano"]);
    whenGenerated = () => {
      const helper = Quickshell.shellDir + "/Scripts/python/src/theming/nano-color-mapper.py";
      Workers.run(root, ["sh", "-c", 'cp "$2" "$2.before" && python3 "$1" "$2" && cmp "$2.before" "$2"', "sh", helper, home + "/.config/nano/nanorc"], null, result => {
        root.check(result.success, "nano was themed with other colors than the shell: " + result.stdout + result.stderr);
        root.pass();
      });
    };
    startHeldGeneration(() => {
      root.releaseGeneration(() => {});
      const end = Date.now() + 3000;
      while (Date.now() < end) {}
    });
  }

  // The file Hyprland's config includes must be the one that got the colors.
  function checkHyprlandColors() {
    enableTemplates(["hyprland"]);
    whenGenerated = () => {
      const included = 'file=$(sed -n "s/^source = //p" "$1/hyprland.conf") && grep -q "$2" "$file"';
      Workers.run(root, ["sh", "-c", included, "sh", Quickshell.env("THEME_HYPR"), root.schemeColor.slice(1)], null, result => {
        root.check(result.success, "Hyprland includes a file without the colors: " + result.stderr);
        root.pass();
      });
    };
    chooseScheme(() => {});
  }

  // hyprtoolkit reads the config home's file, whichever config Hyprland itself uses.
  function checkHyprtoolkitColors() {
    enableTemplates(["hyprtoolkit"]);
    whenGenerated = () => Workers.run(root, ["grep", "-q", "accent = rgba(" + root.schemeColor.slice(1), SettingsPaths.configHome + "/hypr/hyprtoolkit.conf"], null, result => {
      root.check(result.success, "hyprtoolkit reads a file without the colors: " + result.stderr);
      root.pass();
    });
    chooseScheme(() => {});
  }

  function checkHyprlandFolder() {
    const folder = (file, config) => TemplateRegistry.hyprConfigDirFor(file, config, "/home/me");
    check(folder("", "/home/me/.config") === "~/.config/hypr", "wrong default folder");
    check(folder("", "/etc/me") === "/etc/me/hypr", "wrong folder for another config home");
    check(folder("/srv/my~files/./hypr/main.lua", "/home/me/.config") === "/srv/my~files/hypr", "wrong folder for a config file");
    check(TemplateProcessor.expandHome("~/.config/a", "/home/me") === "/home/me/.config/a", "home was not expanded");
    check(TemplateProcessor.expandHome("/srv/my~files/a", "/home/me") === "/srv/my~files/a", "a folder name was expanded");
    pass();
  }

  // The app templates still run, and the user hears that the shell kept its colors.
  function checkUnsavedColors() {
    enableTemplates(["helix"]);
    whenGenerated = () => {
      root.check(root.savedPrimary() === "#000000", "fixture let the colors be saved");
      root.check(ToastService.warnings.length === 1, "expected one warning, saw " + JSON.stringify(ToastService.warnings));
      root.check(ToastService.warnings[0][1].includes(ColorSchemeService.colorsJsonFilePath), "the warning does not name the file");
      root.pass();
    };
    Workers.run(root, ["chmod", "444", ColorSchemeService.colorsJsonFilePath], null, result => {
      root.check(result.success, "could not protect the colors");
      root.sampleWallpaper(ticket => ImvSamples.deliver(ticket, root.solidSample()));
    });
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
    startHeldGeneration(() => root.chooseScheme(() => root.awaitFirstGone(() => {
      const primary = root.savedPrimary();
      root.check(primary === root.schemeColor, "a generation for the old mode replaced the scheme with " + primary);
      root.pass();
    })));
  }

  // With app templates on, the scheme runs a generation of its own.
  function checkLateGenerationWithTemplates() {
    enableTemplates(["helix"]);
    startHeldGeneration(() => {
      let steps = 0;
      const settled = () => {
        if (++steps < 2)
          return;
        Workers.run(root, ["test", "!", "-e", root.pipes + "/overlap"], null, result => {
          root.check(result.success, "the next generation started while the old one was there");
          const primary = root.savedPrimary();
          root.check(primary === root.schemeColor, "a generation for the old mode replaced the scheme with " + primary);
          root.pass();
        });
      };
      root.whenGenerated = settled;
      root.chooseScheme(settled);
    });
  }

  function requestScheme(primary) {
    const palette = JSON.parse(JSON.stringify(ColorSchemeService.lastPredefinedSchemeData));
    palette.dark.mPrimary = primary;
    TemplateProcessor.processPredefinedScheme(palette, "dark", "");
  }

  // Two schemes, the second while the first one's hook still waits.
  function checkInterruptedHook(first, second) {
    chooseScheme(() => {
      Settings.data.templates.enableUserTheming = true;
      root.whenGenerated = () => {
        // Opening the pipe fails when nobody reads it any more.
        const probe = "import os, sys; os.open(sys.argv[1], os.O_WRONLY | os.O_NONBLOCK)";
        Workers.run(root, ["python3", "-c", probe, root.pipes + "/release"], null, result => {
          root.check(result.stderr.includes("No such device"), "the old hook still waits to apply its colors");
          root.profileText("applied", applied => {
            root.check(applied === second, "the app has " + applied + ", not " + second);
            root.pass();
          });
        });
      };
      root.receive("held", () => root.requestScheme(second));
      root.requestScheme(first);
    });
  }

  function checkFailedHook() {
    Settings.data.templates.enableUserTheming = true;
    whenGenerated = () => {
      const primary = root.savedPrimary();
      root.check(primary !== "#000000", "the colors were not published");
      root.check(ToastService.warnings.length === 1, "expected one warning, saw " + JSON.stringify(ToastService.warnings));
      root.check(ToastService.warnings[0].description.includes("[first] post_hook ended with exit code 7"), "wrong warning " + ToastService.warnings[0].description);
      root.profileText("second", second => {
        root.check(second === primary, "the other template got " + second);
        root.pass();
      });
    };
    sampleWallpaper(ticket => ImvSamples.deliver(ticket, root.solidSample()));
  }

  function checkFailureTexts() {
    const text = TemplateProcessor.failureText;
    check(text(0, "Applying theme\n") === "", "success was reported");
    check(text(4, "noise\nTemplate error: a\nmore") === "Template error: a", "wrong error line");
    check(text(4, "Template error: 1\nTemplate error: 2\nTemplate error: 3\nTemplate error: 4") === "Template error: 1\nTemplate error: 2\nTemplate error: 3\n... (+1 more)", "wrong summary");
    check(text(1, "Error: Scheme file not found\n\n") === "Error: Scheme file not found", "lost the reason");
    check(text(9, "") === "Theme generator ended with exit code 9", "a silent failure was lost");
    check(TemplateProcessor.madeColors(0) && TemplateProcessor.madeColors(4) && !TemplateProcessor.madeColors(1), "wrong outcome");
    pass();
  }

  function checkRequests() {
    const ended = [];
    TemplateProcessor.generationEnded.connect(generation => ended.push(generation));
    const first = TemplateProcessor.processWallpaperColors("/a.png", "dark");
    check(TemplateProcessor.processWallpaperColors("/a.png", "dark") === first, "the same request became another generation");
    const second = TemplateProcessor.processWallpaperColors("/b.png", "dark");
    check(second !== first && !TemplateProcessor.isUnderway(first) && TemplateProcessor.isUnderway(second), "a new request did not replace the old one");
    check(!TemplateProcessor.isUnderway(0), "no generation is underway");
    Qt.callLater(() => {
      root.check(ended.join() === String(first), "ended: " + ended.join());
      root.pass();
    });
  }

  function listenWallpaper(command) {
    Settings.data.hooks.listeners = {
      wallpaperChange: command
    };
  }

  // The hook copies the shell's colors: they must be those its own change made.
  function checkHookColors(changeWallpaper) {
    listenWallpaper('cp "profile/colors.json" "profile/seen"; echo ran > "$THEME_PIPES/hook"'.replace(/profile\//g, Settings.configDir));
    receive("hook", () => root.profileText("seen", seen => {
      root.check(JSON.parse(seen).mPrimary !== "#000000", "the hook ran before the new colors were saved");
      root.pass();
    }));
    whenSampled = ticket => ImvSamples.deliver(ticket, root.solidSample());
    changeWallpaper();
  }

  function changeWorkspaceWallpaper() {
    WallpaperService.perWorkspace = true;
    WallpaperService.wallpaperChanged("TEST", "/fixture.png");
    WallpaperService.colorWallpaperChanged("TEST");
  }

  // Another workspace has another wallpaper, but the colors stay those of the first one.
  function checkHookWithoutColors() {
    WallpaperService.perWorkspace = true;
    receive("hook", () => {
      root.check(root.generations === 0, "fixture made colors");
      root.pass();
    });
    WallpaperService.wallpaperChanged("TEST", "/fixture.png");
  }

  function checkHookAfterFailedColors() {
    receive("hook", pass);
    whenSampled = ticket => ImvSamples.deliver(ticket, {
                                                 code: "unreadable",
                                                 stage: "decode"
                                               });
    WallpaperService.wallpaperChanged("TEST", "/fixture.png");
  }

  function checkReplacedHook() {
    listenWallpaper('echo $1 >> "profile/seen"; [ $1 != /b.png ] || echo ran > "$THEME_PIPES/hook"'.replace("profile/", Settings.configDir));
    receive("held", () => {
      root.receive("hook", () => root.profileText("seen", seen => {
        root.check(seen === "/a.png\n/b.png", "hooks ran for " + seen);
        root.pass();
      }));
      WallpaperService.wallpaperChanged("TEST", "/b.png");
    });
    whenSampled = ticket => ImvSamples.deliver(ticket, root.solidSample());
    WallpaperService.wallpaperChanged("TEST", "/a.png");
  }

  // The hook waits for colors. Leaving wallpaper colors must release it, not lose it.
  function checkHeldHook() {
    receive("hook", pass);
    // The colors never come: the sample is not delivered.
    whenSampled = () => {
      Settings.data.colorSchemes.useWallpaperColors = false;
    };
    WallpaperService.wallpaperChanged("TEST", "/fixture.png");
  }

  // Call next once a generation has written the editor's theme, missing after each that has not.
  function awaitEditorTheme(next, missing) {
    whenGenerated = () => Workers.run(root, ["test", "-s", extension + "/themes/AtmospheraTheme-color-theme.json"], null, result => {
      console.log("generation " + root.generations + (result.success ? " wrote" : " did not write") + " the editor theme");
      if (!root.whenGenerated)
        return;
      if (!result.success) {
        missing();
        return;
      }
      root.whenGenerated = null;
      next();
    });
  }

  // Looking again must not theme an editor that has its theme.
  function checkEditorsSettled() {
    whenLooked = () => {
      root.whenLooked = null;
      root.check(!TemplateProcessor.pendingPredefinedRequest && !TemplateProcessor.pendingWallpaperRequest, "a themed editor asked for another generation");
      root.pass();
    };
    TemplateRegistry.findEditorThemes();
  }

  function checkInstalledEditor(applyFirstTheme) {
    enableTemplates(["helix", "code"]);
    whenGenerated = () => {
      root.whenGenerated = null;
      Workers.run(root, ["mkdir", "-p", root.extension], null, result => {
        root.check(result.success, "could not install the editor extension");
        root.awaitEditorTheme(root.checkEditorsSettled, () => {});
        AppThemeService.generate();
      });
    };
    applyFirstTheme();
  }

  // The first look ends only after the first generation, which knew of no editor.
  function checkLateLook() {
    enableTemplates(["helix", "code"]);
    awaitEditorTheme(() => {
      root.check(root.generations === 2, "expected one more generation, saw " + root.generations);
      root.checkEditorsSettled();
    }, () => root.send("look", () => {}));
    chooseScheme(() => {});
  }

  // A plugin asks for colors from its own picture. A new editor gets those, not the shell's.
  function checkRepeatedRequest() {
    const requests = [];
    enableTemplates(["helix", "code"]);
    whenSampled = ticket => {
      requests.push(TemplateProcessor._sampling.wallpaper + " " + TemplateProcessor._sampling.mode);
      ImvSamples.deliver(ticket, root.solidSample());
    };
    awaitEditorTheme(() => {
      root.check(requests.join() === "/plugin/screenshot.png light,/plugin/screenshot.png light", "wrong requests: " + requests.join());
      root.checkEditorsSettled();
    }, () => root.send("look", () => {}));
    TemplateProcessor.processWallpaperColors("/plugin/screenshot.png", "light");
  }

  function checkNoRepeatWithoutWallpaperColors() {
    enableTemplates(["helix", "code"]);
    whenSampled = ticket => ImvSamples.deliver(ticket, root.solidSample());
    whenGenerated = () => {
      root.whenGenerated = null;
      Settings.data.colorSchemes.useWallpaperColors = false;
      root.whenLooked = () => {
        root.whenLooked = null;
        root.check(TemplateProcessor.editorThemePaths().length === 1, "fixture did not find the editor");
        root.check(!TemplateProcessor.pendingWallpaperRequest, "wallpaper work was repeated without wallpaper colors");
        root.pass();
      };
      root.send("look", () => {});
    };
    TemplateProcessor.processWallpaperColors("/plugin/screenshot.png", "light");
  }

  function checkEditorPaths() {
    const found = TemplateRegistry.themePathsAfter({
                                                     success: true,
                                                     exitCode: 0,
                                                     stdout: " /b \n\n/a\n"
                                                   }, []);
    check(JSON.stringify(found) === '["/a","/b"]', "wrong paths " + JSON.stringify(found));
    check(TemplateRegistry.themePathsAfter({
                                             success: true,
                                             exitCode: 0,
                                             stdout: ""
                                           }, found).length === 0, "a removed extension stayed");
    check(TemplateRegistry.themePathsAfter({
                                             success: false,
                                             exitCode: 1,
                                             stdout: "",
                                             stderr: "",
                                             error: "stopped"
                                           }, found) === found, "a failed look forgot the known extensions");
    TemplateRegistry.resolvedCodePaths = found;
    check(TemplateProcessor.isCodeClientEnabled("code") && !TemplateProcessor.isCodeClientEnabled("codium"), "clients do not follow their extensions");
    check(TemplateProcessor.editorThemePaths().join() === "/a,/b", "wrong editor themes");
    pass();
  }

  function checkOutputLines() {
    check(TemplateProcessor.shellColorsFrom("Appended GTK3 import") === null, "hook output was read as colors");
    check(TemplateProcessor.shellColorsFrom('{"shellColors":{"mPrimary"') === null, "a broken line was read as colors");
    check(TemplateProcessor.shellColorsFrom('{"shellColors":{"mPrimary":"#112233"}}').mPrimary === "#112233", "colors were not read");
    pass();
  }

  function start() {
    AppThemeService.init();
    HooksService.init();
    Settings.data.colorSchemes.predefinedScheme = Quickshell.shellDir + "/Assets/ColorScheme/MacOS/MacOS.json";
    const cases = {
      "colors": () => checkWallpaperColors([]),
      "colors-templates": () => checkWallpaperColors(["helix"]),
      "nano": checkNanoColors,
      "hyprland": checkHyprlandColors,
      "hyprland-folder": checkHyprlandFolder,
      "hyprtoolkit": checkHyprtoolkitColors,
      "unsaved": checkUnsavedColors,
      "pending": checkPendingRequest,
      "sample": checkLateSample,
      "generation": checkLateGeneration,
      "generation-templates": checkLateGenerationWithTemplates,
      "late-hook": () => checkInterruptedHook("#112233", "#445566"),
      "owed-hook": () => checkInterruptedHook("#112233", "#112233"),
      "failed-hook": checkFailedHook,
      "failure-texts": checkFailureTexts,
      "requests": checkRequests,
      "hook-colors": () => checkHookColors(() => WallpaperService.wallpaperChanged("TEST", "/fixture.png")),
      "hook-workspace-colors": () => checkHookColors(changeWorkspaceWallpaper),
      "hook-no-colors": checkHookWithoutColors,
      "hook-failed-colors": checkHookAfterFailedColors,
      "hook-replaced": checkReplacedHook,
      "hook": checkHeldHook,
      "lines": checkOutputLines,
      "editor-installed": () => checkInstalledEditor(() => chooseScheme(() => {})),
      "editor-installed-wallpaper": () => {
        whenSampled = ticket => ImvSamples.deliver(ticket, root.solidSample());
        checkInstalledEditor(AppThemeService.generate);
      },
      "editor-late-look": checkLateLook,
      "editor-repeat": checkRepeatedRequest,
      "editor-repeat-off": checkNoRepeatWithoutWallpaperColors,
      "editor-paths": checkEditorPaths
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
      ++root.generations;
      if (root.whenGenerated)
        root.whenGenerated();
    }
  }

  Connections {
    target: TemplateRegistry
    ignoreUnknownSignals: true
    function onEditorThemesFound() {
      // After the services have reacted to the same look.
      if (root.whenLooked)
        Qt.callLater(root.whenLooked);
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
