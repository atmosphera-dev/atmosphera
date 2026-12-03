import QtQuick

Item {
  id: root
  required property var pluginApi
  property var launcher: null
  property var lastHost: null
  property string supportedLayouts: "list"

  function handleCommand(query): bool {
    return query === ">feedback list" || query === ">feedback grid";
  }

  function getResults(query): var {
    supportedLayouts = query.split(" ")[1];
    return [
          {
            name: "Fixture result",
            icon: "calculator",
            isTablerIcon: true,
            provider: root
          }
        ];
  }

  function getItemActions(row): var {
    return [
          {
            icon: "copy",
            tooltip: "Fixture result action",
            action: host => {
              root.lastHost = host;
              console.log("FEEDBACK_RESULT_HOST", root.supportedLayouts, !!host);
              host?.showToast({
                                kind: "notice",
                                title: "Launcher " + root.supportedLayouts,
                                durationMs: 2200
                              });
            }
          }
        ];
  }
}
