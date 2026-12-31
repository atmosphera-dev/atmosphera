import QtQuick
import QtQuick.Controls
import qs.Commons
import qs.Services.Plugins
import qs.Widgets

// The caller supplies the same request-local owners used by the listing.
ChooserPopup {
  id: root
  required property var request
  property PluginViewFeedback tooltipApi: null
  property Item returnFocus: null
  property bool _restoreFocus: false
  readonly property bool valuesFit: controls.valuesFit
  implicitWidth: Math.max(328 * Style.uiScaleRatio, controls.implicitWidth + leftPadding + rightPadding)
  implicitHeight: controls.implicitHeight + topPadding + bottomPadding
  padding: Style.marginM
  focus: true
  // The nested native sort list owns its own outside press while open.
  closePolicy: controls.sortOpen ? Popup.NoAutoClose : Popup.CloseOnPressOutsideParent
  onOpened: {
    _restoreFocus = false;
    controls.focusLayout();
  }
  onClosed: restoreFocus()

  function geometry(target) {
    return visible ? controls.controls(target) : [];
  }
  function scrollState(target) {
    return visible ? scroll.scrollState(target) : null;
  }
  function toggle() {
    if (visible)
      closeToButton();
    else
      open();
  }
  function closeToButton() {
    _restoreFocus = true;
    close();
  }
  function restoreFocus() {
    if (_restoreFocus && returnFocus && returnFocus.visible && returnFocus.enabled)
      returnFocus.forceActiveFocus();
    _restoreFocus = false;
  }
  function dismiss() {
    // The sort combobox owns the first Escape while its own list is open.
    if (!controls.dismissSort())
      closeToButton();
  }
  function handleEscape(event, dismiss) {
    if (event.key !== Qt.Key_Escape || event.modifiers !== Qt.NoModifier)
      return;
    event.accepted = true;
    if (dismiss)
      root.dismiss();
  }
  PluginViewFeedback {
    id: feedback
    view: controls
    api: root
    screen: root.tooltipApi?.screen ?? null
    bounds: root.tooltipApi?.bounds ?? Qt.rect(0, 0, screen?.width ?? 0, screen?.height ?? 0)
    available: root.visible && (root.tooltipApi?.current ?? false)
  }
  background: Rectangle {
    color: AtmoColor.mSurfaceVariant
    radius: Style.iRadiusS
    border.width: Style.borderS
    border.color: AtmoColor.mOutline
  }
  contentItem: ChooserFocusScope {
    implicitWidth: controls.implicitWidth
    implicitHeight: controls.implicitHeight
    Accessible.role: Accessible.Pane
    Accessible.name: I18n.tr("widgets.file-picker.view")
    Keys.onShortcutOverride: event => root.handleEscape(event, false)
    Keys.onPressed: event => root.handleEscape(event, true)
    ChooserScrollView {
      id: scroll
      accessibleName: I18n.tr("widgets.file-picker.view")
      anchors.fill: parent
      contentHeight: controls.implicitHeight
      FileViewControls {
        id: controls
        width: scroll.availableWidth
        height: implicitHeight
        request: root.request
        popupBounds: root.popupBounds
        tooltipApi: root.tooltipApi ? feedback : null
      }
    }
  }
}
