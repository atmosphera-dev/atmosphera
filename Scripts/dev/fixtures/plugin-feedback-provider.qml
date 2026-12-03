import QtQuick

Item {
  id: root
  required property var pluginApi
  property var launcher: null
  property var lastHost: null
  property string supportedLayouts: "list"
  property bool handleSearch: true

  function commands(): var {
    return [
          {
            id: "refresh-fixture",
            name: ">au-refresh",
            icon: "refresh",
            onActivate: startRefresh
          }
        ];
  }

  function startRefresh(host): void {
    root.lastHost = host;
    console.log("FEEDBACK_REFRESH_ACTIVATED", !!host);
    host?.showToast({
                      kind: "notice",
                      title: "Refresh started"
                    });
  }

  function handleCommand(query): bool {
    return query === ">feedback list" || query === ">feedback grid" || query === ">feedback refresh";
  }

  function getResults(query): var {
    if (query === "refresh fixture" || query === ">feedback refresh")
      return commands();
    if (!handleCommand(query))
      return [];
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
