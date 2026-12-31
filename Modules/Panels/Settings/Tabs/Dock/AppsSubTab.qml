pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Quickshell
import "../../../../../Helpers/ActivationKey.js" as ActivationKey
import "../../../../../Helpers/DesktopIdentity.js" as DesktopIdentity
import "../../../../../Helpers/DockItems.js" as DockItems
import qs.Commons
import qs.Modules.Panels.Settings
import qs.Services.UI
import qs.Widgets

// The items the dock keeps. They can be changed while there is no dock as well.
ColumnLayout {
  id: root

  property var feedback: null
  readonly property var items: DockItemsService.items()
  spacing: Style.marginL
  Layout.fillWidth: true

  // The keyboard stays with the item, or goes to the one that took its place.
  function focusRow(index: int, button: string): void {
    const row = rows.itemAt(Math.min(index, rows.count - 1));
    if (row)
      row.focusButton(button);
    else
      separatorButton.forceActiveFocus();
  }

  component RowButton: AtmoIconButton {
    id: button
    tooltipApi: root.feedback
    baseSize: 24
    colorBorder: activeFocus ? AtmoColor.mPrimary : AtmoColor.mOutline
    border.width: activeFocus ? Style.borderM : Style.borderS
    activeFocusOnTab: enabled
    Accessible.role: Accessible.Button
    Accessible.name: tooltipText
    Accessible.onPressAction: {
      if (enabled)
        clicked();
    }
    Keys.onPressed: event => {
      if (ActivationKey.isActivation(event))
        clicked();
    }
  }

  NLabel {
    label: I18n.tr("panels.dock.apps-label")
    description: I18n.tr("panels.dock.apps-description")
  }

  NText {
    visible: root.items.length === 0
    text: I18n.tr("panels.dock.apps-empty")
    color: AtmoColor.mOnSurfaceVariant
    wrapMode: Text.WordWrap
    Layout.fillWidth: true
  }

  ColumnLayout {
    visible: root.items.length > 0
    spacing: Style.marginS
    Layout.fillWidth: true

    Repeater {
      id: rows
      // By name, so a row lives through its item moving
      model: ScriptModel {
        values: root.items
      }

      delegate: RowLayout {
        id: row
        required property string modelData
        required property int index
        readonly property bool isSeparator: DockItems.isSeparator(modelData)
        readonly property string name: isSeparator ? I18n.tr("panels.dock.apps-separator") : DesktopIdentity.displayName(modelData, DesktopEntries)
        spacing: Style.marginS
        Layout.fillWidth: true

        function focusButton(button: string): void {
          const wanted = ({
                            up: upButton,
                            down: downButton,
                            remove: removeButton
                          })[button];
          (wanted.enabled ? wanted : removeButton).forceActiveFocus();
        }

        // At an end the button that did it goes off, and the keyboard would be lost.
        function move(step: int, button: Item): void {
          const focused = button.activeFocus;
          DockItemsService.move(modelData, index + step);
          if (focused)
            Qt.callLater(root.focusRow, index, step < 0 ? "up" : "down");
        }

        function remove(): void {
          const place = index;
          if (removeButton.activeFocus)
            Qt.callLater(root.focusRow, place, "remove");
          DockItemsService.remove(modelData);
        }

        Item {
          Layout.preferredWidth: Math.round(Style.baseWidgetSize * 0.8 * Style.uiScaleRatio)
          Layout.preferredHeight: Layout.preferredWidth

          AtmoAppIcon {
            anchors.fill: parent
            visible: !row.isSeparator
            name: row.isSeparator ? "" : ThemeIcons.iconNameForAppId(row.modelData.toLowerCase())
          }

          AtmoIcon {
            anchors.centerIn: parent
            visible: row.isSeparator
            icon: "separator-vertical"
            pointSize: Style.fontSizeL
            color: AtmoColor.mOnSurfaceVariant
          }
        }

        NText {
          text: row.name
          color: row.isSeparator ? AtmoColor.mOnSurfaceVariant : AtmoColor.mOnSurface
          elide: Text.ElideRight
          Layout.fillWidth: true
        }

        RowButton {
          id: upButton
          icon: Icon.chevronUp
          tooltipText: I18n.tr("common.move-up")
          Accessible.description: row.name
          enabled: row.index > 0
          onClicked: row.move(-1, upButton)
        }

        RowButton {
          id: downButton
          icon: Icon.chevronDown
          tooltipText: I18n.tr("common.move-down")
          Accessible.description: row.name
          enabled: row.index < root.items.length - 1
          onClicked: row.move(1, downButton)
        }

        RowButton {
          id: removeButton
          icon: Icon.trash
          tooltipText: I18n.tr(row.isSeparator ? "actions.remove-separator" : "actions.remove-from-dock")
          Accessible.description: row.name
          onClicked: row.remove()
        }
      }
    }
  }

  NDivider {
    Layout.fillWidth: true
  }

  InstalledAppComboBox {
    label: I18n.tr("panels.dock.apps-add-label")
    description: I18n.tr("panels.dock.apps-add-description")
    placeholder: I18n.tr("panels.dock.apps-add-placeholder")
    tooltipApi: root.feedback
    // Going through the list adds nothing yet
    selectOnNavigation: false
    without: DockItems.apps(root.items).map(DockItemsService.resolver())
    onSelected: key => DockItemsService.keep(key, "")
  }

  NButton {
    id: separatorButton
    text: I18n.tr("actions.add-separator")
    icon: Icon.add
    keyboardAccessible: true
    onClicked: DockItemsService.addSeparator()
  }
}
