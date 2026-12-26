import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import "../../../../../Helpers/OfferedRows.js" as OfferedRows
import qs.Commons
import qs.Services.System
import qs.Services.UI
import qs.Widgets

ColumnLayout {
  id: root
  spacing: Style.marginL
  Layout.fillWidth: true
  Layout.fillHeight: true

  readonly property var cardsList: ({
                                      "key": "id",
                                      "blank": {
                                        "enabled": false
                                      },
                                      "options": [
                                        {
                                          "id": "profile-card",
                                          "text": "Profile",
                                          "required": true
                                        },
                                        {
                                          "id": "shortcuts-card",
                                          "text": "Shortcuts"
                                        },
                                        {
                                          "id": "audio-card",
                                          "text": "Audio Sliders"
                                        },
                                        {
                                          "id": "brightness-card",
                                          "text": "Brightness"
                                        },
                                        {
                                          "id": "weather-card",
                                          "text": "Weather"
                                        },
                                        {
                                          "id": "media-sysmon-card",
                                          "text": "Media and System Monitor"
                                        }
                                      ]
                                    })
  // The weather card keeps its saved state while weather is off
  readonly property var disabledIds: Settings.data.location.weatherEnabled ? [] : ["weather-card"]
  readonly property var cardsModel: OfferedRows.withheld(OfferedRows.shown(Settings.data.controlCenter.cards, cardsList), disabledIds)

  function cardsEditor() {
    return Settings.createRecordListEditor(["controlCenter", "cards"], []);
  }

  function cardRefused(code) {
    Logger.w("CardsSubTab", "Card change refused", code);
  }

  NText {
    text: I18n.tr("panels.control-center.cards-desc")
    wrapMode: Text.WordWrap
    Layout.fillWidth: true
  }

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
