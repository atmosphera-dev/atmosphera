import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import "../Helpers/MarqueeState.js" as MarqueeState
import qs.Commons

/*
NScrollText {
NText {
pointSize: Style.fontSizeS
// here any NText properties can be used
}
maxWidth: 200
text: "Some long long long text"
scrollMode: NScrollText.ScrollMode.Always
}
*/

Item {
  id: root
  clip: true

  required property string text
  default property Component delegate: NText {
    pointSize: Style.fontSizeS
  }

  property real maxWidth: Infinity

  enum ScrollMode {
    Never = 0,
    Always = 1,
    Hover = 2
  }

  property int scrollMode: NScrollText.ScrollMode.Never
  property bool alwaysMaxWidth: false
  property bool forcedHover: false
  property int cursorShape: Qt.ArrowCursor

  property real waitBeforeScrolling: 1000
  property real scrollCycleDuration: Math.max(4000, root.text.length * 120)
  property real resettingDuration: 300

  // Stepped marquee: avoids NumberAnimation.Infinite (~every vsync). ~17ms ≈ 60 updates/s.
  property int scrollTickIntervalMs: 16

  // Fade controls (fadeExtent: 0.0–0.5, fraction of width that fades)
  property real fadeExtent: 0.1
  property real fadeCornerRadius: 0
  property bool fadeRoundLeftCorners: true

  readonly property real contentWidth: {
    if (!titleText.item)
      return 0;
    const implicit = titleText.item.implicitWidth;
    return implicit > 0 ? implicit : titleText.item.width;
  }
  readonly property real measuredWidth: scrollContainer.width

  implicitWidth: alwaysMaxWidth ? maxWidth : Math.min(maxWidth, contentWidth)
  implicitHeight: titleText.height

  layer.enabled: contentWidth > maxWidth
  layer.effect: MultiEffect {
    maskEnabled: true
    maskThresholdMin: 0.5
    maskSpreadAtMin: 1.0
    maskSource: fadeMask
  }

  enum ScrollState {
    None = 0,
    Scrolling = 1,
    Resetting = 2,
    Waiting = 3
  }

  property int scrollState: NScrollText.ScrollState.None

  onTextChanged: {
    if (titleText.item)
      titleText.item.text = text;
    if (loopingText.item)
      loopingText.item.text = text;

    reconcile("content");
  }
  onMaxWidthChanged: reconcile("content")
  onContentWidthChanged: reconcile("content")
  onScrollModeChanged: reconcile("inputs")
  onForcedHoverChanged: reconcile("inputs")
  onPresentedChanged: reconcile("inputs")

  readonly property bool presented: visible && !!Window.window && Window.window.visible

  // The only place that moves the state. The timers and the reset animation run
  // from scrollState, so leaving a state also stops the work it started.
  function reconcile(event) {
    const next = MarqueeState.nextState(scrollState, event, {
                                          mode: scrollMode,
                                          overflows: contentWidth > maxWidth,
                                          presented: presented,
                                          hovered: hoverArea.containsMouse,
                                          forcedHover: forcedHover
                                        });
    if (event === "content" || next === NScrollText.ScrollState.None) {
      scrollState = NScrollText.ScrollState.None;
      scrollContainer.x = 0;
    }
    scrollState = next;
  }

  Timer {
    id: scrollTimer
    interval: root.waitBeforeScrolling
    running: root.scrollState === NScrollText.ScrollState.Waiting
    onTriggered: root.reconcile("waited")
  }

  Timer {
    id: marqueeTimer
    interval: root.scrollTickIntervalMs
    repeat: true
    running: root.scrollState === NScrollText.ScrollState.Scrolling
    onTriggered: {
      const cw = titleText.width + scrollContainer.spacing;
      if (cw <= 0 || root.scrollCycleDuration <= 0)
        return;
      const step = cw * (marqueeTimer.interval / root.scrollCycleDuration);
      scrollContainer.x -= step;
      if (scrollContainer.x <= -cw)
        scrollContainer.x += cw;
    }
  }

  MouseArea {
    id: hoverArea
    anchors.fill: parent
    hoverEnabled: true
    acceptedButtons: Qt.NoButton
    onContainsMouseChanged: root.reconcile("inputs")
    cursorShape: root.cursorShape
  }

  RowLayout {
    id: scrollContainer
    height: parent.height
    x: 0
    spacing: 50

    Loader {
      id: titleText
      sourceComponent: root.delegate
      Layout.fillHeight: true
      onLoaded: {
        this.item.text = root.text;
        // Bind height to container to enable vertical centering of overly high text
        this.item.height = Qt.binding(() => titleText.height);
      }
    }

    Loader {
      id: loopingText
      sourceComponent: root.delegate
      Layout.fillHeight: true
      visible: root.scrollState === NScrollText.ScrollState.Scrolling || root.scrollState === NScrollText.ScrollState.Resetting
      onLoaded: {
        this.item.text = root.text;
        this.item.height = Qt.binding(() => loopingText.height);
      }
    }

    NumberAnimation on x {
      running: root.scrollState === NScrollText.ScrollState.Resetting
      to: 0
      duration: root.resettingDuration
      easing.type: Easing.OutQuad
      onFinished: root.reconcile("reset")
    }
  }

  // Transparency Fade Rectangle
  Rectangle {
    id: fadeMask
    width: root.width
    height: root.height
    topLeftRadius: fadeRoundLeftCorners ? fadeCornerRadius : 0
    bottomLeftRadius: fadeRoundLeftCorners ? fadeCornerRadius : 0
    topRightRadius: fadeCornerRadius
    bottomRightRadius: fadeCornerRadius
    gradient: Gradient {
      GradientStop {
        position: 0.0
        color: "transparent"
      }
      GradientStop {
        position: fadeExtent
        color: "white"
      }
      GradientStop {
        position: 1 - fadeExtent
        color: "white"
      }
      GradientStop {
        position: 1.0
        color: "transparent"
      }
      orientation: Gradient.Horizontal
    }
    layer.enabled: true
    layer.smooth: true
    opacity: 0
  }
}
