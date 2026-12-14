import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Location
import qs.Services.Location.Calendar

ShellRoot {
  id: root
  property int phase: 0
  readonly property string probe: Quickshell.env("CALENDAR_EVENT_FIXTURE")

  function setup(): void {
    if (Settings.sectionsReady)
      CalendarService.checkAvailability();
  }

  function mutate(name): void {
    console.info("CALENDAR_EVENTS: " + name);
    action.command = ["python3", "-B", root.probe, "--mutate", name];
    action.running = true;
  }

  function fail(message): void {
    console.error("CALENDAR_EVENTS: " + message);
    Qt.exit(1);
  }

  function observe(): void {
    if (action.running || !CalendarService.available || CalendarService.loading || CalendarService.dataProvider !== EvolutionDataServer || CalendarService.calendars.length === 0)
      return;
    const rows = CalendarService.events;
    if (phase === 0) {
      if (CalendarService.polling === true) {
        fail("EDS activated the periodic calendar query");
        return;
      }
      // Seed the subscription with a successful initial result.
      if (rows.length !== 0) {
        fail("Expected an empty calendar");
        return;
      }
      phase = 1;
      mutate("add");
    } else if (phase === 1 && rows.some(row => row.summary === "EDS original")) {
      phase = 2;
      mutate("modify");
    } else if (phase === 2 && rows.some(row => row.summary === "EDS changed")) {
      if (rows.some(row => row.summary === "EDS original")) {
        fail("Modification retained old event");
        return;
      }
      phase = 3;
      mutate("remove");
    } else if (phase === 3 && !rows.some(row => row.summary === "EDS changed")) {
      phase = 4;
      mutate("add-source");
    } else if (phase === 4 && CalendarService.calendars.some(calendar => calendar.uid === "event-subscription-test")) {
      phase = 5;
      mutate("add-outside");
      const day = 86400000;
      CalendarService.setEventRange(root, Date.now() + 59 * day, Date.now() + 62 * day);
    } else if (phase === 5 && rows.some(row => row.summary === "EDS outside defaults")) {
      phase = 6;
      CalendarService.clearEventRange(root);
    } else if (phase === 6 && !rows.some(row => row.summary === "EDS outside defaults")) {
      phase = 7;
      mutate("remove-source");
    } else if (phase === 7 && !CalendarService.calendars.some(calendar => calendar.uid === "event-subscription-test")) {
      phase = 8;
      CalendarService.dataProvider = Khal;
      if (!CalendarService.polling) {
        fail("Selected Khal provider did not activate polling");
        return;
      }
      console.info("CALENDAR_EVENTS: PASS");
      Qt.quit();
    }
  }

  Connections {
    target: Settings
    function onSectionsReadyChanged() {
      root.setup();
    }
  }
  Connections {
    target: CalendarService
    function onEventsChanged() {
      Qt.callLater(root.observe);
    }
    function onCalendarsChanged() {
      Qt.callLater(root.observe);
    }
    function onLoadingChanged() {
      Qt.callLater(root.observe);
    }
  }
  Process {
    id: action
    stderr: SplitParser {
      onRead: line => console.error(line)
    }
    onExited: code => {
      if (code !== 0)
        Qt.exit(code);
      else
        Qt.callLater(root.observe);
    }
  }
  Component.onCompleted: root.setup()
}
