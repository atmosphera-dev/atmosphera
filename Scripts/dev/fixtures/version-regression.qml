// Actual Version and plugin compatibility consumers in a private shell copy.
import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Modules.Panels.Changelog
import qs.Modules.Panels.Settings.Tabs.About
import qs.Services
import qs.Services.Plugins as Plugins
import qs.Services.UI
import qs.Widgets

ShellRoot {
  SettingsBootstrap {
    id: directories
  }
  Loader {
    active: directories.ready && Settings.isLoaded && I18n.isLoaded
    sourceComponent: Item {
      id: probe
      property bool observed: false
      property var identity: ({})
      property var panel: null
      readonly property bool aboutFirst: Quickshell.env("ATMOSPHERA_VERSION_PROBE_ABOUT_FIRST") === "1"
      // What each host shows, noted before and after the other one opened.
      property var orders: ({})
      function selection(host) {
        const contents = findAll(host, item => item instanceof ChangelogContent, [])[0];
        return contents ? {
                            notes: contents.notes ?? contents.releaseContent,
                            from: contents.previousVersion
                          } : null;
      }
      property int stage: 0
      // Supply the same screen context as AllScreens, without starting unrelated
      // session services or changing the guest's compositor configuration.
      property ShellScreen modelData: Quickshell.screens[0]

      MainScreen {
        screen: probe.modelData
      }
      PanelWindow {
        visible: about.active
        implicitWidth: 820
        implicitHeight: 620
        Loader {
          id: about
          anchors.fill: parent
          active: false
          // Scrolled by its host, like in Settings.
          sourceComponent: NScrollView {
            id: page
            ChangelogSubTab {
              width: page.availableWidth
              viewport: page
            }
          }
        }
      }

      function find(item, predicate) {
        if (!item)
          return null;
        if (predicate(item))
          return item;
        if (item.children)
          for (let child of item.children) {
            const result = find(child, predicate);
            if (result)
              return result;
          }
        return null;
      }

      function findAll(item, predicate, found) {
        for (const child of item?.children ?? []) {
          if (predicate(child))
            found.push(child);
          findAll(child, predicate, found);
        }
        return found;
      }
      function words(text) {
        return text.replace(/\ufffc/g, "").split(/\s+/).filter(word => word !== "").join(" ");
      }
      // The words of these notes, laid out by Qt alone.
      TextEdit {
        id: plainNotes
        visible: false
        textFormat: TextEdit.MarkdownText
      }
      function expectedWords(notes) {
        plainNotes.text = notes;
        return words(plainNotes.getText(0, plainNotes.length));
      }
      // Notes are laid out in pieces where the view is, so go through all of it.
      property int laidOutBefore: -1
      function scrollThrough(host) {
        const notes = findAll(host, item => item instanceof ReleaseNotes, [])[0];
        const view = notes?.viewport?.contentItem;
        const before = laidOutBefore;
        laidOutBefore = notes?.laidOutCount ?? -1;
        if (!view || laidOutBefore === notes.pieceCount || laidOutBefore !== before)
          return;
        const end = Math.max(0, view.contentHeight - view.height);
        view.contentY = view.contentY >= end ? 0 : Math.min(end, view.contentY + 2 * view.height);
      }
      // The notes a host shows, read from the text laid out on screen.
      function shownNotes(host) {
        scrollThrough(host);
        const contents = findAll(host, item => item instanceof ChangelogContent, []);
        const notes = contents.length === 1 ? findAll(contents[0], item => item instanceof ReleaseNotes && item.visible, []) : [];
        const texts = notes.length === 1 ? findAll(notes[0], item => item instanceof NImageText && item.visible, []) : [];
        return {
          contents: contents.length,
          texts: texts.length,
          pieces: notes[0]?.pieceCount ?? 0,
          source: contents[0]?.notes ?? contents[0]?.releaseContent ?? "",
          from: contents[0]?.previousVersion ?? "",
          width: texts.reduce((least, text) => Math.min(least, text.width), texts[0]?.width ?? 0),
          height: texts.reduce((least, text) => Math.min(least, text.contentHeight), texts[0]?.contentHeight ?? 0),
          words: texts.length === notes[0]?.pieceCount ? words(texts.map(text => text.plainText()).join("\n")) : ""
        };
      }
      function measured(shown) {
        return Object.assign({}, shown, {
                               source: shown.source.length,
                               words: shown.words.length
                             });
      }
      // Shown means laid out, visible and word for word the notes that are due.
      function notesShown(shown) {
        return shown.contents === 1 && shown.texts > 0 && shown.texts === shown.pieces && shown.width > 0 && shown.height > 0 && shown.words !== "" && shown.words === expectedWords(shown.source);
      }

      Component.onCompleted: {
        Version.init();
        // About can be open before the startup dialog has chosen its notes.
        about.active = probe.aboutFirst;
        // Exercise a startup request before asynchronous version/state/content load.
        Version.checkChangelogPrompt();
      }

      Timer {
        interval: 100
        running: true
        repeat: true
        onTriggered: {
          if (Settings.isLoaded && !probe.observed) {
            probe.observed = true;
            settle.start();
          }
        }
      }

      Timer {
        id: settle
        interval: 1500
        onTriggered: {
          const builds = ["0.8.0", "v0.8.0", "0.8.0-gabc123456", "0.8.0.r12.gabc123456", "v0.8.0-12-gabc123456", "0.8.0.r12.gabc123456-2"];
          const comparisons = builds.map(v => ({
            version: v,
            equal: Version.compareVersions(v, "0.8.0"),
            next: Version.compareVersions(v, "0.8.1"),
            hash: Version.versionCommitHash(v),
            git: Version.classifyIsGitVersion(v)
          }));
          // Private runner metadata selects source-release requirements; build-format
          // comparison vectors above deliberately remain fixed compatibility inputs.
          const requirements = JSON.parse(Quickshell.env("ATMOSPHERA_VERSION_PROBE_REQUIREMENTS") || '["0.8.0", "0.8.1"]');
          const compatibility = requirements.map(v => ({
            required: v,
            result: Plugins.Service.checkPluginCompatibility({
                                                               id: "version-probe",
                                                               minAtmospheraVersion: v
                                                             })
          }));
          const identity = {
            current: Version.currentVersion,
            release: Version.currentReleaseVersion,
            known: Version.versionKnown,
            packaged: Version.versionFromPackage,
            git: Version.isGitVersion,
            hash: Version.versionCommitHash(Version.currentVersion),
            parts: Version.parseVersionParts(Version.currentVersion),
            comparisons: comparisons,
            compatibility: compatibility,
            major: Version.parseVersionParts("v4"),
            minor: Version.parseVersionParts("4.6"),
            noctalia4: Plugins.Service.checkPluginCompatibility({
                                                                  minNoctaliaVersion: "v4.99"
                                                                }),
            noctalia5: Plugins.Service.checkPluginCompatibility({
                                                                  minNoctaliaVersion: "v5"
                                                                })
          };
          probe.panel = PanelService.getPanel("changelogPanel", probe.modelData);
          identity.prompt = probe.panel.isPanelOpen || Version.popupScheduled;
          identity.automaticNotes = Version.releaseContent;
          identity.initialSeen = Version.changelogLastSeenVersion;
          if (!probe.panel.isPanelOpen)
            Version.viewChangelog(probe.modelData);
          // MainScreen is ready; also exercise the queued-panel readiness path.
          Version.openWhenReady();
          identity.manualTarget = Version.changelogCurrentVersion;
          probe.identity = identity;
          probe.stage = 1;
        }
      }

      Timer {
        id: finish
        interval: 1200
        onTriggered: {
          probe.identity.seen = Version.changelogLastSeenVersion;
          console.log("VERSION_PROBE|" + JSON.stringify(probe.identity));
          console.log("VERSION_PERSISTED|" + JSON.stringify(ShellState.getChangelogState()));
          Qt.exit(0);
        }
      }

      Timer {
        interval: 50
        running: true
        repeat: true
        onTriggered: {
          if (probe.stage === 1) {
            probe.identity.manualNotes = Version.releaseContent;
            if (probe.panel.isPanelOpen || Version.releaseContent.trim() !== "") {
              if (!probe.panel.isPanelVisible)
                return;
              const button = probe.find(probe.panel, item => item.text === I18n.tr("changelog.panel.buttons-dismiss") && typeof item.clicked === "function");
              if (!button || button.width <= 0 || button.height <= 0)
                return;
              const dialog = probe.shownNotes(probe.panel);
              probe.identity.dialogShown = probe.measured(dialog);
              probe.identity.dialogRendered = probe.notesShown(dialog);
              // The text is laid out a turn after its notes arrive.
              if (!probe.identity.dialogRendered)
                return;
              if (!probe.orders.dialog) {
                probe.orders = {
                  aboutFirst: probe.aboutFirst,
                  dialog: probe.selection(probe.panel)
                };
                about.active = true;
                return;
              }
              if (!probe.selection(about.item))
                return;
              probe.orders.dialogBesideAbout = probe.selection(probe.panel);
              probe.orders.aboutBesideDialog = probe.selection(about.item);
              probe.identity.orders = probe.orders;
              about.active = false;
              button.clicked();
              probe.identity.okClicked = true;
            }
            probe.stage = 2;
          } else if (probe.stage === 2 && !probe.panel.isPanelOpen) {
            about.active = true;
            probe.stage = 3;
          } else if (probe.stage === 3 && about.item) {
            const shown = probe.shownNotes(about.item);
            if (shown.contents !== 1)
              return;
            probe.identity.aboutNotes = shown.source;
            probe.identity.aboutShown = probe.measured(shown);
            probe.identity.aboutRendered = probe.notesShown(shown);
            if (shown.source && !probe.identity.aboutRendered)
              return;
            finish.start();
            probe.stage = 4;
          }
        }
      }

      Timer {
        interval: 40000
        running: true
        onTriggered: {
          console.log("VERSION_TIMEOUT|" + JSON.stringify({
                                                            stage: probe.stage,
                                                            dialog: probe.identity.dialogShown ?? null,
                                                            about: probe.identity.aboutShown ?? null
                                                          }));
          Qt.exit(2);
        }
      }
    }
  }
}
