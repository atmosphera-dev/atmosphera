import QtQuick
import Quickshell
import "../../../Services/Plugins/PluginShellRequests.js" as Requests
import "../../../Services/Plugins/PluginViewLayout.js" as Layout
import qs.Services.Plugins

ShellRoot {
  id: root
  property int failures: 0
  property var calls: []

  function same(name, actual, expected): void {
    const passed = JSON.stringify(actual) === JSON.stringify(expected);
    if (!passed)
      failures++;
    console.log("SHELL_REQUEST_UNIT|" + JSON.stringify({
                                                         name,
                                                         actual,
                                                         expected,
                                                         passed
                                                       }));
  }

  function accepts(api, item): bool {
    return api === owner && item.visible;
  }

  function recordPanel(item, destination, request): bool {
    calls.push([item.objectName, destination, request.action]);
    return destination === "battery";
  }

  function ownQuery(): string {
    return ">fixture ";
  }

  QtObject {
    id: owner
  }

  Item {
    id: native
    readonly property var _pluginShellRequests: ({
                                                   accepts: root.accepts,
                                                   requestShellPanel: root.recordPanel
                                                 })

    Item {
      id: admitted
      objectName: "mounted"
    }

    Item {
      readonly property var _pluginShellRequests: ({
                                                     accepts: root.accepts
                                                   })
      Item {
        id: unsupported
      }
    }

    Item {
      readonly property var _pluginShellRequests: ({
                                                     accepts: () => false
                                                   })
      Item {
        id: rejected
      }
    }

    Item {
      id: hidden
      visible: false
    }
  }

  Item {
    id: detached
    objectName: "detached"
  }

  PluginInstanceApi {
    id: mountedApi

    function _feedbackCurrent(): bool {
      return !mountedApi._retired;
    }
  }

  PluginViewPresentation {
    id: presentation
    view: native
    api: mountedApi
    screen: Quickshell.screens[0] ?? null
  }

  function checkMountedAdmission(): void {
    same("settings presentation still requires a current settings context", presentation.accepts(mountedApi, admitted), false);
    same("acceptsShellRequest admits a live bar anchor before settings are ready", presentation.acceptsShellRequest(mountedApi, admitted), true);
    same("acceptsShellRequest refuses foreign item", presentation.acceptsShellRequest(mountedApi, detached), false);
    same("acceptsShellRequest refuses hidden item", presentation.acceptsShellRequest(mountedApi, hidden), false);
    mountedApi._retired = true;
    same("acceptsShellRequest refuses retired API", presentation.acceptsShellRequest(mountedApi, admitted), false);
  }

  function checkPanels(): void {
    same("allowlist", ["battery", "sessionMenu", "controlCenter"].map(Requests.panelName), ["batteryPanel", "sessionMenuPanel", "controlCenterPanel"]);
    same("raw name refused", Requests.panelName("batteryPanel"), null);
    same("wrong destination verb", Requests.panelRequest("controlCenter", {
                                                           action: "open"
                                                         }), null);
    same("nearest host routes", Layout.requestShellPanel(owner, admitted, "battery", {
                                                           action: "toggle"
                                                         }), true);
    same("host veto does not fallback", Layout.requestShellPanel(owner, admitted, "sessionMenu", {
                                                                   action: "open"
                                                                 }, native._pluginShellRequests), false);
    same("optional capability absent", Layout.requestShellPanel(owner, unsupported, "battery", {
                                                                  action: "toggle"
                                                                }, native._pluginShellRequests), false);
    same("nearest host rejects item", Layout.requestShellPanel(owner, rejected, "battery", {
                                                                 action: "toggle"
                                                               }, native._pluginShellRequests), false);
    same("foreign API", Layout.requestShellPanel(root, admitted, "battery", {
                                                   action: "toggle"
                                                 }, native._pluginShellRequests), false);
    same("hidden origin", Layout.requestShellPanel(owner, hidden, "battery", {
                                                     action: "toggle"
                                                   }, native._pluginShellRequests), false);
    same("unmounted item uses detached capability", Layout.requestShellPanel(owner, detached, "battery", {
                                                                               action: "toggle"
                                                                             }, native._pluginShellRequests), true);
    same("no write on refusal", calls, [["mounted", "battery", "toggle"], ["mounted", "sessionMenu", "open"], ["detached", "battery", "toggle"]]);
    same("no default read fallback", Layout.isShellPanelOpen(owner, unsupported, "battery", native._pluginShellRequests), false);
    same("missing capture unsupported", Layout.prepareCapture(owner, unsupported, ownQuery, native._pluginShellRequests), false);
  }

  function checkLauncher(): void {
    same("literal query unchanged", Requests.launcherRequest({
                                                               action: "open",
                                                               query: ">a  b "
                                                             }).query, ">a  b ");
    same("own provider alias", Requests.launcherRequest({
                                                          action: "open",
                                                          query: {
                                                            provider: "self"
                                                          }
                                                        }, ownQuery).query, ">fixture ");
    same("unknown own provider", Requests.launcherRequest({
                                                            action: "open",
                                                            query: {
                                                              provider: "self"
                                                            }
                                                          }), null);
    same("close cannot seed", Requests.launcherRequest({
                                                         action: "close",
                                                         query: ""
                                                       }), null);
    same("empty prefix refused", Requests.launcherRequest({
                                                            action: "toggle",
                                                            matchPrefix: ""
                                                          }), null);
    same("non-string query refused", Requests.launcherRequest({
                                                                action: "open",
                                                                query: 10
                                                              }), null);
    const toggle = Requests.launcherRequest({
                                              action: "toggle",
                                              query: ">cmd new",
                                              matchPrefix: ">cmd"
                                            });
    same("prefix toggle cold", Requests.launcherTransition(toggle, false, ""), "open");
    same("prefix toggle compares prefix, not whole seed", Requests.launcherTransition(toggle, true, ">cmd old"), "close");
    same("foreign prefix retargets same presentation", Requests.launcherTransition(toggle, true, ">clip old"), "reuse");
    same("close of absent launcher refuses", Requests.launcherTransition({
                                                                           action: "close"
                                                                         }, false, ""), "refuse");
    same("absent launcher capability refuses", Layout.requestLauncher(owner, unsupported, toggle, undefined, native._pluginShellRequests), false);
  }

  Component.onCompleted: {
    checkPanels();
    checkMountedAdmission();
    checkLauncher();
    console.log("SHELL_REQUEST_UNITS_DONE|" + failures);
    Qt.exit(failures ? 1 : 0);
  }
}
