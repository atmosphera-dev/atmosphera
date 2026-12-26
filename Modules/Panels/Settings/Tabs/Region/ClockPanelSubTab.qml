import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../../../../Helpers/OfferedRows.js" as OfferedRows
import qs.Commons
import qs.Widgets

ColumnLayout {
  id: root
  spacing: Style.marginL
  Layout.fillWidth: true

  readonly property var cardsList: ({
                                      "key": "id",
                                      "blank": {
                                        "enabled": false
                                      },
                                      "options": [
                                        {
                                          "id": "calendar-header-card",
                                          "text": I18n.tr("panels.location.calendar-header-label"),
                                          "required": true
                                        },
                                        {
                                          "id": "calendar-month-card",
                                          "text": I18n.tr("panels.location.calendar-month-label")
                                        },
                                        {
                                          "id": "weather-card",
                                          "text": I18n.tr("common.weather")
                                        }
                                      ]
                                    })
  // The weather card keeps its saved state while weather is off
  readonly property var disabledIds: Settings.data.location.weatherEnabled ? [] : ["weather-card"]
  readonly property var cardsModel: OfferedRows.withheld(OfferedRows.shown(Settings.data.calendar.cards, cardsList), disabledIds)

  function cardsEditor() {
    return Settings.createRecordListEditor(["calendar", "cards"], []);
  }

  function cardRefused(code) {
    Logger.w("ClockPanelSubTab", "Card change refused", code);
  }

  // Clock style section
  ColumnLayout {
    spacing: Style.marginM
    Layout.fillWidth: true

    NToggle {
      label: I18n.tr("panels.location.date-time-use-analog-label")
      description: I18n.tr("panels.location.date-time-use-analog-description")
      checked: Settings.data.location.analogClockInCalendar
      onToggled: checked => Settings.data.location.analogClockInCalendar = checked
    }

    NToggle {
      label: I18n.tr("panels.location.date-time-week-numbers-label")
      description: I18n.tr("panels.location.date-time-week-numbers-description")
      checked: Settings.data.location.showWeekNumberInCalendar
      onToggled: checked => Settings.data.location.showWeekNumberInCalendar = checked
    }

    NToggle {
      label: I18n.tr("panels.location.date-time-show-events-label")
      description: I18n.tr("panels.location.date-time-show-events-description")
      checked: Settings.data.location.showCalendarEvents
      onToggled: checked => Settings.data.location.showCalendarEvents = checked
    }
  }

  NDivider {
    Layout.fillWidth: true
  }

  // Calendar Cards Management Section
  ColumnLayout {
    spacing: Style.marginXXS
    Layout.fillWidth: true

    NReorderCheckboxes {
      Layout.fillWidth: true
      model: root.cardsModel
      disabledIds: root.disabledIds
      onItemToggled: (index, enabled) => OfferedRows.change(root.cardsEditor(), root.cardsList, root.cardsModel[index], {
                                                              "enabled": enabled
                                                            }, root.cardRefused)
      onItemsReordered: (fromIndex, toIndex) => OfferedRows.reorder(root.cardsEditor(), root.cardsList, root.cardsModel, fromIndex, toIndex, root.cardRefused)
    }
  }
}
