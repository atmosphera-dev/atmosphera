import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../../../../Helpers/NotificationRules.js" as NotificationRules
import qs.Commons
import qs.Services.System
import qs.Widgets

ColumnLayout {
  id: root
  spacing: Style.marginL
  Layout.fillWidth: true
  enabled: Settings.data.notifications.enabled

  NotificationRuleEditPopup {
    id: editPopup
    parent: Overlay.overlay
  }

  // The target is the row that was opened, or null for a new rule.
  function openEdit(target) {
    editPopup.editIndex = NotificationRules.indexOf(NotificationRulesService.rules, target);
    editPopup.patternValue = target?.rule.pattern || "";
    editPopup.actionValue = target?.rule.action || "block";

    try {
      editPopup.saved.disconnect(editPopup._savedSlot);
    } catch (e) {}

    editPopup._savedSlot = function (pattern, action) {
      const trimmed = (pattern || "").trim();
      if (trimmed === "")
        return;
      NotificationRulesService.setRule(target, {
                                         "pattern": trimmed,
                                         "action": action
                                       });
    };

    editPopup.saved.connect(editPopup._savedSlot);
    editPopup.open();
  }

  NLabel {
    label: I18n.tr("panels.notifications.rules-label")
    description: I18n.tr("panels.notifications.rules-description")
  }

  NDivider {
    Layout.fillWidth: true
    Layout.topMargin: Style.marginS
    Layout.bottomMargin: Style.marginS
  }

  RowLayout {
    visible: NotificationRulesService.saveFailed
    Layout.fillWidth: true
    spacing: Style.marginM

    NText {
      text: I18n.tr("common.editor-save-failed")
      color: AtmoColor.mError
      wrapMode: Text.WordWrap
      Layout.fillWidth: true
    }

    NButton {
      text: I18n.tr("common.retry")
      onClicked: NotificationRulesService.save()
    }
  }

  Repeater {
    model: NotificationRules.rows(NotificationRulesService.rules)

    delegate: RowLayout {
      id: entryDelegate
      required property var modelData

      property string pattern: modelData.rule.pattern || ""
      property string action: modelData.rule.action || "block"
      property bool isRegex: pattern.length >= 3 && pattern.startsWith("/") && pattern.endsWith("/")

      spacing: Style.marginM
      Layout.fillWidth: true

      NLabel {
        Layout.fillWidth: true
        label: (entryDelegate.isRegex ? "regex: " : "") + entryDelegate.pattern
        description: entryDelegate.action === "block" ? I18n.tr("panels.notifications.rules-action-block") : (entryDelegate.action === "mute" ? I18n.tr("panels.notifications.rules-action-mute") : I18n.tr("panels.notifications.rules-action-hide"))
        labelColor: entryDelegate.pattern ? AtmoColor.mPrimary : AtmoColor.mOnSurface
      }

      AtmoIconButton {
        icon: Icon.settings
        tooltipText: I18n.tr("common.edit")
        onClicked: root.openEdit(entryDelegate.modelData)
      }

      AtmoIconButton {
        icon: Icon.trash
        tooltipText: I18n.tr("panels.notifications.rules-delete")
        onClicked: NotificationRulesService.removeRule(entryDelegate.modelData)
      }
    }
  }

  NButton {
    text: I18n.tr("panels.notifications.rules-add")
    icon: Icon.add
    enabled: Settings.data.notifications.enabled
    onClicked: root.openEdit(null)
  }
}
