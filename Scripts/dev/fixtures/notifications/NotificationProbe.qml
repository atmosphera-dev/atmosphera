import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.System

// Ordered steps of [name, condition, action]: each action runs once its
// condition holds. The deadline only bounds a stuck run.
Item {
  id: root
  property var steps: []
  property var events: []
  property int step: 0
  property bool useProducer: true
  readonly property bool serverReady: Settings.isLoaded && NotificationService.historyLoaded && !!NotificationService.notificationServerLoader && (!useProducer || seen("ready"))

  function send(command) {
    producer.write(JSON.stringify(command) + "\n");
  }

  function seen(name, matches = () => true) {
    return events.some(event => event.event === name && matches(event));
  }

    function count(name, matches = () => true) {
      return events.filter(event => event.event === name && matches(event)).length;
    }

      function nativeId(summary) {
        return events.find(event => event.event === "notified" && event.summary === summary)?.id ?? 0;
      }

        function row(model, summary) {
          for (let i = 0; i < model.count; ++i) {
            if (model.get(i).summary === summary)
            return model.get(i);
          }
            return null;
          }

            function popup(summary) {
              return row(NotificationService.popupModel, summary);
            }

              function history(summary) {
                return row(NotificationService.historyModel, summary);
              }

                function find(item, matches) {
                  if (!item)
                  return null;
                  if (matches(item))
                  return item;
                  for (const child of item.children || []) {
                    const match = find(child, matches);
                    if (match)
                    return match;
                  }
                    return null;
                  }

                    function check(condition, name) {
                      if (condition) {
                        console.info("NOTIFICATION_CASE|" + name);
                        return;
                      }
                        console.error("NOTIFICATION_FAIL|" + name);
                        failures++;
                      }
                        property int failures: 0

                        // An action that throws fails the run and ends it.
                        function act(step) {
                          try {
                            step[2]();
                          } catch (error) {
                            check(false, `${step[0]}: ${error}`);
                            root.step = steps.length;
                          }
                        }

                        function finish() {
                          if (!failures)
                            console.info("NOTIFICATION_PASS");
                          Qt.exit(failures ? 1 : 0);
                        }

                        Process {
                          id: producer
                          running: root.useProducer
                          stdinEnabled: true
                          command: ["python3", Quickshell.shellDir + "/producer.py"]
                          stdout: SplitParser {
                            onRead: data => root.events = root.events.concat([JSON.parse(data)])
                          }
                        }

                        Timer {
                          interval: 10
                          running: true
                          repeat: true
                          onTriggered: {
                            const current = root.steps[root.step];
                            if (!current) {
                              stop();
                              root.finish();
                              return;
                            }
                            if (!current[1]())
                              return;
                            root.step++;
                            root.act(current);
                          }
                        }

                        Timer {
                          interval: 40000
                          running: true
                          onTriggered: {
                            console.error("NOTIFICATION_FAIL|never reached: " + (root.steps[root.step]?.[0] ?? "finish"));
                            Qt.exit(2);
                          }
                        }
                      }
