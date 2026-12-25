import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import "../../Helpers/CalendarDate.js" as CalendarDate
import qs.Commons
import qs.Services.Location
import qs.Services.System
import qs.Services.UI
import qs.Widgets

// Calendar month grid with navigation
NBox {
  id: root
  property var tooltipApi: null
  HostTooltip {
    id: tooltip
    api: root.tooltipApi
  }
  Layout.fillWidth: true
  implicitHeight: calendarContent.implicitHeight + Style.margin2M

  // Internal state - independent from header
  readonly property var now: Time.now
  // Changes once a day, so the grid follows midnight and resume but not each tick.
  readonly property string todayKey: CalendarDate.dateKey(now)
  property int calendarMonth: now.getMonth()
  property int calendarYear: now.getFullYear()
  readonly property int firstDayOfWeek: Settings.data.location.firstDayOfWeek === -1 ? I18n.locale.firstDayOfWeek : Settings.data.location.firstDayOfWeek

  function requestVisibleEvents() {
    if (visible) {
      const first = CalendarDate.localDate(calendarYear, calendarMonth, 1 - 30);
      const end = CalendarDate.localDate(calendarYear, calendarMonth + 1, 1 + 30);
      CalendarService.setEventRange(root, first, end);
    } else {
      CalendarService.clearEventRange(root);
    }
  }

  onCalendarMonthChanged: Qt.callLater(root.requestVisibleEvents)
  onCalendarYearChanged: Qt.callLater(root.requestVisibleEvents)
  onVisibleChanged: Qt.callLater(root.requestVisibleEvents)
  Component.onCompleted: requestVisibleEvents()
  Component.onDestruction: CalendarService.clearEventRange(root)

  // Navigation functions
  function navigateByMonths(offset) {
    const target = CalendarDate.monthAt(calendarYear, calendarMonth, offset);
    calendarYear = target.year;
    calendarMonth = target.month;
  }

  function navigateToPreviousMonth() {
    navigateByMonths(-1);
  }

  function navigateToNextMonth() {
    navigateByMonths(1);
  }

  function eventColor(event, isToday) {
    if (isToday)
      return AtmoColor.mOnSecondary;
    if (CalendarDate.isMultiDay(event))
      return AtmoColor.mTertiary;
    return CalendarDate.isAllDay(event) ? AtmoColor.mSecondary : AtmoColor.mPrimary;
  }

  function eventSummary(event) {
    if (CalendarDate.isAllDay(event))
      return event.summary;
    const timeFormat = Settings.data.location.use12hourFormat ? "hh:mm AP" : "HH:mm";
    const start = I18n.locale.toString(new Date(event.start * 1000), timeFormat);
    const end = I18n.locale.toString(new Date(event.end * 1000), timeFormat);
    return `${start}-${end} ${event.summary}`;
  }

  // Wheel handler for month navigation
  WheelHandler {
    id: wheelHandler
    target: root
    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
    onWheel: function (event) {
      if (event.angleDelta.y > 0) {
        // Scroll up - go to previous month
        root.navigateToPreviousMonth();
        event.accepted = true;
      } else if (event.angleDelta.y < 0) {
        // Scroll down - go to next month
        root.navigateToNextMonth();
        event.accepted = true;
      }
    }
  }

  ColumnLayout {
    id: calendarContent
    anchors.fill: parent
    anchors.margins: Style.marginM
    spacing: Style.marginS

    // Navigation row
    RowLayout {
      Layout.fillWidth: true
      spacing: Style.marginS

      Item {
        Layout.preferredWidth: Style.marginS
      }

      NText {
        text: I18n.locale.monthName(root.calendarMonth, Locale.LongFormat).toUpperCase() + " " + root.calendarYear
        pointSize: Style.fontSizeM
        font.weight: Style.fontWeightBold
        color: AtmoColor.mOnSurface
      }

      NDivider {
        Layout.fillWidth: true
      }

      AtmoIconButton {
        icon: Icon.chevronLeft
        onClicked: root.navigateToPreviousMonth()
      }

      AtmoIconButton {
        icon: Icon.calendar
        onClicked: {
          root.calendarMonth = root.now.getMonth();
          root.calendarYear = root.now.getFullYear();
        }
      }

      AtmoIconButton {
        icon: Icon.chevronRight
        onClicked: root.navigateToNextMonth()
      }
    }

    // Day names header
    RowLayout {
      Layout.fillWidth: true
      spacing: 0

      Item {
        visible: Settings.data.location.showWeekNumberInCalendar
        Layout.preferredWidth: visible ? Style.baseWidgetSize * 0.7 : 0
      }

      GridLayout {
        Layout.fillWidth: true
        columns: 7
        rows: 1
        columnSpacing: 0
        rowSpacing: 0

        Repeater {
          model: 7
          Item {
            Layout.fillWidth: true
            Layout.preferredHeight: Style.fontSizeS * 2

            NText {
              anchors.centerIn: parent
              text: {
                let dayIndex = (root.firstDayOfWeek + index) % 7;
                const dayName = I18n.locale.dayName(dayIndex, Locale.ShortFormat);
                return dayName.substring(0, 2).toUpperCase();
              }
              color: AtmoColor.mPrimary
              pointSize: Style.fontSizeS
              font.weight: Style.fontWeightBold
              horizontalAlignment: Text.AlignHCenter
            }
          }
        }
      }
    }

    // Calendar grid with week numbers
    RowLayout {
      Layout.fillWidth: true
      spacing: 0

      // Week numbers column
      ColumnLayout {
        visible: Settings.data.location.showWeekNumberInCalendar
        Layout.preferredWidth: visible ? Style.baseWidgetSize * 0.7 : 0
        Layout.alignment: Qt.AlignTop
        spacing: Style.marginXXS

        property var weekNumbers: CalendarDate.weekNumbers(grid.daysModel, root.firstDayOfWeek)

        Repeater {
          model: parent.weekNumbers
          Item {
            Layout.preferredWidth: Style.baseWidgetSize * 0.7
            Layout.preferredHeight: Style.baseWidgetSize * 0.9

            NText {
              anchors.centerIn: parent
              color: Qt.alpha(AtmoColor.mPrimary, 0.7)
              pointSize: Style.fontSizeXXS
              text: modelData
            }
          }
        }
      }

      // Calendar grid
      GridLayout {
        id: grid
        Layout.fillWidth: true
        columns: 7
        columnSpacing: Style.marginXXS
        rowSpacing: Style.marginXXS

        property var daysModel: CalendarDate.gridDays(root.calendarYear, root.calendarMonth, root.firstDayOfWeek, root.todayKey)

        Repeater {
          model: grid.daysModel

          Item {
            id: dayCell
            required property var modelData
            // One query per day; the dots and the tooltip show the same events.
            readonly property var events: CalendarService.available ? CalendarDate.eventsForDay(CalendarService.events, modelData) : []
            Layout.fillWidth: true
            Layout.preferredHeight: Style.baseWidgetSize * 0.9

            Rectangle {
              width: Style.baseWidgetSize * 0.9
              height: Style.baseWidgetSize * 0.9
              anchors.centerIn: parent
              radius: Style.radiusM
              color: dayCell.modelData.today ? AtmoColor.mSecondary : "transparent"

              NText {
                anchors.centerIn: parent
                text: dayCell.modelData.day
                color: {
                  if (dayCell.modelData.today)
                    return AtmoColor.mOnSecondary;
                  if (dayCell.modelData.currentMonth)
                    return AtmoColor.mOnSurface;
                  return AtmoColor.mOnSurfaceVariant;
                }
                opacity: dayCell.modelData.currentMonth ? 1.0 : 0.4
                pointSize: Style.fontSizeM
                font.weight: dayCell.modelData.today ? Style.fontWeightBold : Style.fontWeightMedium
              }

              // Event indicator dots
              Row {
                visible: Settings.data.location.showCalendarEvents && dayCell.events.length > 0
                spacing: 2
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Style.marginXS

                Repeater {
                  model: dayCell.events

                  Rectangle {
                    required property var modelData
                    width: 4
                    height: width
                    radius: Style.radiusXXS
                    color: root.eventColor(modelData, dayCell.modelData.today)
                  }
                }
              }

              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                enabled: Settings.data.location.showCalendarEvents

                onEntered: {
                  if (dayCell.events.length > 0)
                    tooltip.show(parent, dayCell.events.map(root.eventSummary).join('\n'), "auto", Style.tooltipDelay, Settings.data.ui.fontFixed);
                }

                onClicked: {
                  if (ProgramCheckerService.gnomeCalendarAvailable) {
                    Quickshell.execDetached(["gnome-calendar", "--date", CalendarDate.launchDate(dayCell.modelData)]);
                  }
                }

                onExited: {
                  tooltip.hide(parent);
                }
              }

              Behavior on color {
                ColorAnimation {
                  duration: Style.animationFast
                }
              }
            }
          }
        }
      }
    }
  }
}
