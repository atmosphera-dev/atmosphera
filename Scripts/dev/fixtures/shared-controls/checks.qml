import QtQuick
import QtQuick.Window
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.ControlCenter.Widgets

ShellRoot {
  id: root
  readonly property string files: Quickshell.env("SHARED_CONTROLS_DIR")
  property var shown: []

  // Each check writes its name to the journal; a held one waits for its file.
  FileView {
    id: journal
    path: root.files + "/journal"
    blockAllReads: true
  }

  Window {
    width: 300
    height: 300
    visible: true
    Loader {
      id: host
      x: 100
      y: 100
      sourceComponent: CustomButton {}
    }
    SharedControlSteps {
      id: steps
      readonly property Item button: host.item ? one(host.item, item => item.hot !== undefined) : null
      readonly property string look: button ? button.icon + (button.hot ? "/hot" : "") : ""
      onLookChanged: root.shown = root.shown.concat(look)

      function started() {
        journal.reload();
        return journal.text().split("\n").filter(Boolean);
      }
      function check(name, icon, exit) {
        return {
          command: "echo " + name + " >> '" + root.files + "/journal'; exit " + exit,
          icon: icon
        };
      }
      function held(name, icon, exit) {
        return {
          command: "echo " + name + " >> '" + root.files + "/journal'; until [ -e '" + root.files + "/" + name + "' ]; do sleep 0.05; done; exit " + exit,
          icon: icon
        };
      }
      function release(name) {
        Quickshell.execDetached(["touch", root.files + "/" + name]);
      }
      function configure(checks, changes) {
        root.shown = [];
        host.item.widgetSettings = Object.assign({
                                                   icon: "heart",
                                                   onClicked: "true",
                                                   enableOnStateLogic: true,
                                                   stateChecksJson: JSON.stringify(checks)
                                                 }, changes);
      }
      function ran(names) {
        return started().join() === names;
      }

      Component.onCompleted: run([
                                   {
                                     name: "a later check is running",
                                     act: () => configure([check("a1", "alert-circle", 1), held("a2", "star", 0)]),
                                     until: () => ran("a1,a2")
                                   },
                                   {
                                     name: "a click asks again and starts nothing beside it",
                                     act: () => click(button),
                                     settle: 10,
                                     until: () => ran("a1,a2")
                                   },
                                   {
                                     name: "the running check's icon is used, never the first one's",
                                     act: () => release("a2"),
                                     until: () => look === "star/hot" && !root.shown.includes("alert-circle/hot")
                                   },
                                   same("the click's own round ran after it", started, ["a1", "a2", "a1", "a2"]),
                                   {
                                     name: "old checks are running when the settings change",
                                     act: () => configure([held("b1", "alert-circle", 0), check("b2", "alert-circle", 0)]),
                                     until: () => ran("a1,a2,a1,a2,b1")
                                   },
                                   {
                                     name: "only the new checks decide the icon",
                                     act: () => {
                                       configure([check("c1", "alert-circle", 1), check("c2", "keyboard", 0), check("c3", "alert-circle", 0)]);
                                       release("b1");
                                     },
                                     until: () => look === "keyboard/hot" && !root.shown.includes("alert-circle/hot") && ran("a1,a2,a1,a2,b1,c1,c2")
                                   },
                                   {
                                     name: "a check is running when the checks are turned off",
                                     act: () => configure([held("d1", "alert-circle", 0)]),
                                     until: () => started().pop() === "d1"
                                   },
                                   {
                                     name: "the plain icon returns at once and stays",
                                     act: () => {
                                       configure([held("d1", "alert-circle", 0)], {
                                                   enableOnStateLogic: false
                                                 });
                                       if (look !== "heart")
                                         throw new Error(look);
                                       release("d1");
                                     },
                                     settle: 10,
                                     until: () => look === "heart" && started().pop() === "d1"
                                   },
                                   {
                                     name: "failing checks end on the button's icon",
                                     act: () => configure([check("e1", "alert-circle", 1), check("e2", "alert-circle", 127)], {
                                                            icon: "star"
                                                          }),
                                     until: () => started().pop() === "e2" && look === "star"
                                   },
                                   {
                                     name: "a check is running when the settings go away",
                                     act: () => configure([held("f1", "alert-circle", 0)]),
                                     until: () => started().pop() === "f1"
                                   },
                                   {
                                     name: "without settings the default icon shows",
                                     act: () => {
                                       host.item.widgetSettings = null;
                                       release("f1");
                                     },
                                     settle: 10,
                                     until: () => look === "heart"
                                   },
                                   {
                                     name: "a check that prints a lot still decides the icon",
                                     act: () => configure([
                                                            {
                                                              command: "seq 200000 && seq 200000 >&2",
                                                              icon: "keyboard"
                                                            }
                                                          ]),
                                     until: () => look === "keyboard/hot"
                                   },
                                   {
                                     name: "a check is running when the button is destroyed",
                                     act: () => configure([held("g1", "alert-circle", 0), check("g2", "alert-circle", 0)]),
                                     until: () => started().pop() === "g1"
                                   },
                                   {
                                     name: "nothing further starts",
                                     act: () => {
                                       host.active = false;
                                       release("g1");
                                     },
                                     settle: 10,
                                     until: () => started().pop() === "g1"
                                   }
                                 ])
    }
  }
}
