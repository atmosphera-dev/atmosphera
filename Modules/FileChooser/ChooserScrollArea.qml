import QtQuick
import "FileScroll.js" as FileScroll

// One wheel owner across gesture boundaries. No pointer handler belongs to
// the MouseArea: Qt would make it accept presses as well.
Item {
  id: root
  required property Flickable viewport
  required property real notchDistance
  property bool horizontal: false
  property real fingerDistance: 2
  property bool coasting: true
  property var zoomWheel: null
  property var _samples: []
  property bool _swiping: false
  property real _velocity: 0
  property real _lastPosition: 0
  property bool _applying: false
  property real _restElapsed: 0
  property bool _rested: false
  property bool _restClockRunning: false
  property bool _skipRestFrame: false
  property var lastLift: null
  signal liftRecorded(var detail)
  readonly property bool running: frames.running

  function position() {
    return horizontal ? viewport.contentX : viewport.contentY;
  }
  function stop() {
    _velocity = 0;
  }
  function reset() {
    stop();
    _samples = [];
    _swiping = false;
    _restElapsed = 0;
    _rested = false;
    _restClockRunning = false;
    _skipRestFrame = false;
  }
  function recordSample(distance, time) {
    if (_rested)
      _samples = [];
    _samples = FileScroll.velocitySamples(_samples.concat([
                                                            {
                                                              time: time,
                                                              distance: distance
                                                            }
                                                          ]));
    _restElapsed = 0;
    _rested = false;
    _skipRestFrame = true;
    _restClockRunning = true;
  }
  function restFrame(seconds) {
    if (!_restClockRunning)
      return;
    if (_skipRestFrame) {
      _skipRestFrame = false;
      return;
    }
    _restElapsed = Math.min(50, _restElapsed + Math.min(20, Math.max(0, seconds * 1000)));
    if (_restElapsed >= 50) {
      _rested = true;
      _restClockRunning = false;
    }
  }
  function finishSwipe(time) {
    var samples = _samples;
    lastLift = {
      deliveryGap: samples.length ? time - samples[samples.length - 1].time : null,
      restedTime: _restElapsed,
      rested: _rested,
      samples: samples.length
    };
    liftRecorded(lastLift);
    _samples = [];
    _swiping = false;
    _restClockRunning = false;
    _skipRestFrame = false;
    if (samples.length && coasting && viewport.visible)
      _velocity = FileScroll.coastVelocity(samples, _rested);
  }
  function move(distance) {
    if (!viewport.visible)
      return false;
    viewport.cancelFlick();
    var start = horizontal ? viewport.originX : viewport.originY;
    var end = start + Math.max(0, horizontal ? viewport.contentWidth - viewport.width : viewport.contentHeight - viewport.height);
    var wanted = position() - distance;
    var next = Math.max(start, Math.min(end, wanted));
    _applying = true;
    if (horizontal)
      viewport.contentX = next;
    else
      viewport.contentY = next;
    _lastPosition = position();
    _applying = false;
    return next === wanted;
  }
  function externalMovement() {
    if (!_applying && position() !== _lastPosition)
      reset();
  }
  function wheel(event) {
    event.accepted = true;
    if (event.phase !== Qt.ScrollEnd)
      stop();
    if (event.modifiers & Qt.ControlModifier) {
      reset();
      if (zoomWheel)
        zoomWheel(event);
      return;
    }
    if (event.phase === Qt.ScrollBegin && !_swiping) {
      _samples = [];
      _swiping = true;
    }
    if (event.phase === Qt.ScrollEnd) {
      finishSwipe(Date.now());
      return;
    }
    if (!viewport.visible)
      return;
    var delta = FileScroll.distance(event, root);
    if (delta !== 0) {
      move(delta);
      if (event.phase !== Qt.NoScrollPhase) {
        recordSample(delta, Date.now());
      }
    }
  }
  onViewportChanged: reset()
  onHorizontalChanged: reset()
  onCoastingChanged: if (!coasting)
                       stop()
  Connections {
    target: root.viewport
    function onContentXChanged() {
      root.externalMovement();
    }
    function onContentYChanged() {
      root.externalMovement();
    }
    function onDraggingChanged() {
      if (root.viewport.dragging)
        root.reset();
    }
    function onVisibleChanged() {
      if (!root.viewport.visible)
        root.reset();
    }
  }
  PointHandler {
    acceptedButtons: Qt.AllButtons
    onActiveChanged: if (active)
                       root.reset()
  }
  MouseArea {
    anchors.fill: parent
    acceptedButtons: Qt.NoButton
    hoverEnabled: false
    onWheel: event => root.wheel(event)
  }
  FrameAnimation {
    id: restFrames
    running: root._restClockRunning
    onTriggered: root.restFrame(frameTime)
  }
  FrameAnimation {
    id: frames
    running: root._velocity !== 0 && root.coasting && root.viewport.visible
    onTriggered: {
      var step = FileScroll.coastStep(root._velocity, frameTime);
      root._velocity = root.move(step.distance) ? step.velocity : 0;
    }
  }
}
