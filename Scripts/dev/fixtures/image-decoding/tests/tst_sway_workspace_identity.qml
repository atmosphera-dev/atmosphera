import QtTest
import "../../../../../Helpers/SwayWorkspace.js" as SwayWorkspace
import "../../../../../Helpers/WallpaperSelection.js" as Selection
import "../../../../../Helpers/WallpaperWorkspace.js" as Workspace

TestCase {
  name: "SwayWorkspaceIdentity"

  function activeKey(id, name, output) {
    const row = SwayWorkspace.row({
                                    id: id,
                                    name: name,
                                    num: -1,
                                    monitor: {
                                      name: output
                                    },
                                    active: true
                                  });
    return Workspace.routes([row], [
                              {
                                name: output
                              }
                            ], false, false, false).active[output];
  }

  function test_persistedPicture_data() {
    return [
          {
            tag: "recreated workspace",
            id: 8108,
            name: "mail",
            output: "A",
            expected: "/mail"
          },
          {
            tag: "restart with new ID",
            id: 25,
            name: "mail",
            output: "A",
            expected: "/mail"
          },
          {
            tag: "restart reuses old ID for another workspace",
            id: 8093,
            name: "notes",
            output: "A",
            expected: "/default"
          },
          {
            tag: "same name on another output",
            id: 8093,
            name: "mail",
            output: "B",
            expected: "/default"
          }
        ];
  }

  function test_persistedPicture(data) {
    const assigned = {};
    assigned[activeKey(8093, "mail", "A")] = {
      dark: "/mail"
    };
    const saved = JSON.parse(JSON.stringify(assigned));
    const entry = saved[activeKey(data.id, data.name, data.output)];
    compare(Selection.workspacePath(entry, {}, [
                                      {
                                        name: data.output
                                      }
                                    ], data.output, true, "/default"), data.expected);
  }

  function test_earlierUnnumberedWorkspaceRemoved() {
    const a = {
      id: 8093,
      num: -1,
      name: "notes",
      monitor: {
        name: "A"
      },
      active: true
    };
    const b = {
      id: 8108,
      num: -1,
      name: "mail",
      monitor: {
        name: "A"
      },
      active: false
    };
    const screens = [
            {
              name: "A"
            }
          ];
    const active = rows => Workspace.routes(rows, screens, false, false, false).active.A;
    const wallpapers = {};
    wallpapers[active([a, b].map(SwayWorkspace.row))] = {
      dark: "/one"
    };
    a.active = false;
    b.active = true;
    const before = [a, b].map(SwayWorkspace.row);
    wallpapers[active(before)] = {
      dark: "/two"
    };
    const after = [b].map(SwayWorkspace.row);
    compare(Selection.workspacePath(wallpapers[active(after)], {}, screens, "A", true, "/default"), "/two");
    compare(before.map(row => row.id), [a.id, b.id]);
    compare(after[0].id, b.id);
    compare(after[0].handle, b);
    compare(SwayWorkspace.row({
                                id: 0
                              }), null);
  }

  // Two unnumbered workspaces, both num -1, and the hidden scratchpad.
  function test_windowsBelongToTheirWorkspaceNode() {
    const window = (app, title) => ({
      type: "con",
      app_id: app,
      name: title
    });
    const counts = SwayWorkspace.countWindows({
                                                type: "root",
                                                nodes: [
                                                  {
                                                    type: "output",
                                                    nodes: [
                                                      {
                                                        type: "workspace",
                                                        id: 11,
                                                        num: -1,
                                                        name: "web",
                                                        nodes: [
                                                          {
                                                            type: "con",
                                                            nodes: [window("app", "same"), window("app", "same")]
                                                          }
                                                        ]
                                                      },
                                                      {
                                                        type: "workspace",
                                                        id: 12,
                                                        num: -1,
                                                        name: "mail",
                                                        nodes: [window("app", "same")],
                                                        floating_nodes: [
                                                          {
                                                            type: "floating_con",
                                                            app_id: null,
                                                            window_properties: {
                                                              class: "Legacy"
                                                            },
                                                            name: null
                                                          }
                                                        ]
                                                      },
                                                      {
                                                        type: "workspace",
                                                        id: 13,
                                                        num: -1,
                                                        name: "__i3_scratch",
                                                        floating_nodes: [window("app", "hidden")]
                                                      }
                                                    ]
                                                  }
                                                ]
                                              });
    const place = SwayWorkspace.windowPlacer(counts, [11, 12]);
    compare([place("app", "same"), place("app", "same"), place("app", "same"), place("app", "same")], [11, 11, 12, -1]);
    compare(place("Legacy", ""), 12);
    compare(place("app", "hidden"), -1);
    compare(SwayWorkspace.windowPlacer(counts, [12, 11])("app", "same"), 12);
    compare(SwayWorkspace.windowPlacer(SwayWorkspace.countWindows(null), [11])("app", "same"), -1);
  }
}
