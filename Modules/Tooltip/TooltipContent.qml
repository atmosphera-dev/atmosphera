pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

// Shared content renderer; no window or global coordinates.
Item {
  id: root
  property string text: ""
  property var rows: null
  property int padding: Style.marginM
  property int gridPaddingVertical: Style.marginXS
  property int maxWidth: 340
  property string family: Settings.data.ui.fontFixed
  readonly property bool isGridMode: hasRows()
  readonly property int columnCount: isGridMode ? rows[0].length : 0
  property real _gridTextWidth: 0
  readonly property real gridWidth: _gridTextWidth + Math.max(0, columnCount - 1) * Style.marginM
  readonly property int extraPadding: padding + (isGridMode ? gridPaddingVertical : 0)
  implicitWidth: contentWidth()
  implicitHeight: contentHeight()
  onRowsChanged: measureGridWidth()
  Component.onCompleted: measureGridWidth()

  function hasRows(): bool {
    return Array.isArray(rows) && rows.length > 0;
  }

  function contentWidth(): real {
    return Math.ceil(Math.min((isGridMode ? gridWidth : tooltipText.implicitWidth) + 2 * extraPadding, maxWidth));
  }

  function contentHeight(): real {
    return Math.ceil((isGridMode ? rowHeightMeasure.implicitHeight * rows.length : tooltipText.implicitHeight) + 2 * extraPadding);
  }

  // TextMetrics measures one cell at a time; updating its text inside a
  // binding to width would invalidate the binding while it is evaluating.
  function measureGridWidth(): void {
    if (!cellMetrics)
      return;
    let width = 0;
    const columns = Array.isArray(rows) && rows.length ? rows[0].length : 0;
    for (let col = 0; col < columns; col++) {
      let widest = 0;
      for (const row of rows) {
        cellMetrics.text = String(row[col] ?? "");
        widest = Math.max(widest, cellMetrics.width);
      }
      width += widest;
    }
    _gridTextWidth = width;
  }

  TextMetrics {
    id: cellMetrics
    font.family: root.family
    font.pointSize: Math.max(1, Style.fontSizeS * Style.uiScaleRatio * (root.family === Settings.data.ui.fontDefault ? Settings.data.ui.fontDefaultScale : Settings.data.ui.fontFixedScale))
    onFontChanged: root.measureGridWidth()
  }
  NText {
    id: rowHeightMeasure
    visible: false
    text: "Ag"
    pointSize: Style.fontSizeS
    family: root.family
  }

  Rectangle {
    anchors.fill: parent
    anchors.margins: border.width
    color: AtmoColor.mSurface
    border.color: AtmoColor.mOutline
    border.width: Style.borderS
    radius: Math.min(Style.radiusS, Math.min(width, height) / 3)
    visible: root.text !== "" || root.isGridMode

    NImageText {
      id: tooltipText
      visible: !root.isGridMode
      anchors.centerIn: parent
      anchors.margins: root.padding
      text: root.text
      format: "rich"
      pointSize: Style.fontSizeS
      family: root.family
      color: AtmoColor.mOnSurfaceVariant
      horizontalAlignment: Text.AlignHCenter
      wrapMode: Text.WordWrap
      width: Math.min(implicitWidth, root.maxWidth - (root.padding * 2))
    }

    GridLayout {
      visible: root.isGridMode
      anchors.centerIn: parent
      columns: root.columnCount
      rowSpacing: 0
      columnSpacing: Style.marginM
      Repeater {
        model: root.isGridMode ? [].concat.apply([], root.rows) : []
        NText {
          required property var modelData
          text: modelData
          pointSize: Style.fontSizeS
          family: root.family
          color: AtmoColor.mOnSurfaceVariant
          Layout.preferredHeight: rowHeightMeasure.implicitHeight
        }
      }
    }
  }
}
