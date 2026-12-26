import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import "../../../../../Helpers/OfferedRows.js" as OfferedRows
import "../../../../../Helpers/SessionActionNumbers.js" as SessionActionNumbers
import qs.Commons
import qs.Services.UI
import qs.Widgets

ColumnLayout {
  id: root

  property var feedback: null
  spacing: 0

  property var _activeDialog: null
  readonly property var entriesList: ({
                                        "key": "action",
                                        "blank": {
                                          "enabled": false,
                                          "countdownEnabled": true,
                                          "command": "",
                                          "keybind": ""
                                        },
                                        "complete": SessionActionNumbers.renumbered,
                                        "options": [
                                          {
                                            "id": "lock",
                                            "text": I18n.tr("common.lock")
                                          },
                                          {
                                            "id": "suspend",
                                            "text": I18n.tr("common.suspend")
                                          },
                                          {
                                            "id": "hibernate",
                                            "text": I18n.tr("common.hibernate")
                                          },
                                          {
                                            "id": "reboot",
                                            "text": I18n.tr("common.reboot")
                                          },
                                          {
                                            "id": "userspaceReboot",
                                            "text": I18n.tr("common.userspace-reboot")
                                          },
                                          {
                                            "id": "rebootToUefi",
                                            "text": I18n.tr("common.reboot-to-uefi")
                                          },
                                          {
                                            "id": "logout",
                                            "text": I18n.tr("common.logout")
                                          },
                                          {
                                            "id": "shutdown",
                                            "text": I18n.tr("common.shutdown")
                                          }
                                        ]
                                      })
  readonly property var entriesModel: OfferedRows.shown(Settings.data.sessionMenu.powerOptions, entriesList)

  function entriesEditor() {
    return Settings.createRecordListEditor(["sessionMenu", "powerOptions"], []);
  }

  function entryRefused(code) {
    Logger.w("SessionMenuTab", "Entry change refused", code);
  }

  function changeEntry(entry, properties) {
    return OfferedRows.change(entriesEditor(), entriesList, entry, properties, entryRefused);
  }

  function toggleEntry(idx, field) {
    return OfferedRows.toggle(entriesEditor(), entriesList, entriesModel[idx], field, entryRefused);
  }

  function reorderEntries(fromIndex, toIndex) {
    return OfferedRows.reorder(entriesEditor(), entriesList, entriesModel, fromIndex, toIndex, entryRefused);
  }

  Component.onDestruction: {
    if (_activeDialog && _activeDialog.close) {
      var dialog = _activeDialog;
      _activeDialog = null;
      dialog.close();
      dialog.destroy();
    }
  }

  function openEntrySettingsDialog(index) {
    if (index < 0 || index >= entriesModel.length) {
      return;
    }

    var entry = entriesModel[index];
    var component = Qt.createComponent(Quickshell.shellDir + "/Modules/Panels/Settings/Tabs/SessionMenu/SessionMenuEntrySettingsDialog.qml");

    function instantiateAndOpen() {
      if (root._activeDialog) {
        root._activeDialog.close();
        root._activeDialog.destroy();
        root._activeDialog = null;
      }

      var dialog = component.createObject(Overlay.overlay, {
                                            // Where the entry is saved, also after another change moved it
                                            "entryIndex": Qt.binding(() => OfferedRows.position(Settings.data.sessionMenu.powerOptions, root.entriesList, entry)),
                                            "feedback": root.feedback,
                                            "entryData": entry,
                                            "entryId": entry.id,
                                            "entryText": entry.text
                                          });

      if (dialog) {
        root._activeDialog = dialog;
        dialog.updateEntryProperties.connect((idx, properties) => {
          root.changeEntry(entry, properties);
        });
        dialog.closed.connect(() => {
          if (root._activeDialog === dialog) {
            root._activeDialog = null;
            dialog.destroy();
          }
        });
        dialog.open();
      } else {
        Logger.e("SessionMenuTab", "Failed to create entry settings dialog");
      }
    }

    if (component.status === Component.Ready) {
      instantiateAndOpen();
    } else if (component.status === Component.Error) {
      Logger.e("SessionMenuTab", "Error loading entry settings dialog:", component.errorString());
    } else {
      component.statusChanged.connect(function () {
        if (component.status === Component.Ready) {
          instantiateAndOpen();
        } else if (component.status === Component.Error) {
          Logger.e("SessionMenuTab", "Error loading entry settings dialog:", component.errorString());
        }
      });
    }
  }

  property int activeIndex: 0

  NTabBar {
    id: subTabBar
    Layout.fillWidth: true
    Layout.bottomMargin: Style.marginM
    distributeEvenly: true
    currentIndex: root.activeIndex
    requestIndexChange: (index, options) => {
      tabView.prepareIndex(index, options);
      root.activeIndex = index;
    }

    NTabButton {
      text: I18n.tr("common.general")
      tabIndex: 0
      checked: subTabBar.currentIndex === 0
    }
    NTabButton {
      text: I18n.tr("common.actions")
      tabIndex: 1
      checked: subTabBar.currentIndex === 1
    }
  }

  Item {
    Layout.fillWidth: true
    Layout.preferredHeight: Style.marginL
  }

  NTabView {
    id: tabView
    currentIndex: root.activeIndex

    GeneralSubTab {}
    ActionsSubTab {
      feedback: root.feedback
      entriesModel: root.entriesModel
      toggleEntry: root.toggleEntry
      reorderEntries: root.reorderEntries
      openEntrySettingsDialog: root.openEntrySettingsDialog
    }
  }
}
