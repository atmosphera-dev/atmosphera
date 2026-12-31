#!/usr/bin/env python3
"""The dock under a real pointer, on the guest's niri session. Run only in the assigned VM.

A copy of the shell runs with a private profile. The pointer is a wlr virtual pointer,
geometry comes from the shell itself, and pixels from screenshots: every test app has an
icon of one plain color. Steps wait for an outcome; the waits only end a failure.
"""
import argparse
from collections import Counter
import importlib.util
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import time

from PIL import Image, ImageChops

from fixture_profile import isolated_profile, without_shell_overrides
from presentation_harness import add_execution_arguments, check_execution_paths, run_harness, write_receipt
from qml_probe import inject_probe

_spec = importlib.util.spec_from_file_location('edge_scroll_e2e', Path(__file__).with_name('edge-scroll-e2e.py'))
edge_scroll = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(edge_scroll)
run, wait_for = edge_scroll.run, edge_scroll.wait_for

# App number n is dock-test-n with the n-th color.
COLORS = [(230, 30, 30), (30, 200, 30), (40, 80, 240), (230, 200, 20), (200, 40, 200)]
APPS = [f'dock-test-{number}' for number in range(len(COLORS))]
# pinnedStatic: the order is that of the pins, not what an earlier drag left behind
DOCK = dict(enabled=True, displayMode='always_visible', dockType='floating', position='bottom', pinnedApps=APPS,
            deadOpacity=1, showLauncherIcon=False, pinnedStatic=True, groupApps=False, groupClickAction='cycle',
            inactiveIndicators=False, magnification=True, magnificationScale=1.6, onlySameOutput=True, monitors=[],
            colorizeIcons=False, groupIndicatorStyle='dots', useSeparateOpacity=False,
            launcherIcon='')
ICON, FLOATING_GAP = 36, 13
# What a dock that doesn't hide takes from the windows: its background, a pixel for rounding on both sides, and the gap
ROW = ICON * 1.5 + 2 + FLOATING_GAP
# Its icon is in no theme
NO_ICON = 'dock-test-bare'
# Opens its window when the test says so
SLOW, SLOW_COLOR = 'dock-test-slow', (20, 190, 190)
POSITIONS = ('bottom', 'top', 'left', 'right')
STAYING = ('always_visible', 'exclusive')

PROBE = r'''
  property var testSeen: []
  property var testEvents: []
  onHiddenChanged: testEvents = testEvents.concat([hidden ? "hidden" : "shown"])
  // For each time the dock got a surface: the pictures missing at its first frame.
  property var testReveals: []
  property bool testRevealed: false
  onDockShownChanged: testRevealed = dockShown
  FrameAnimation {
    running: root.testRevealed && (dockWindowLoader.item?.backingWindowVisible ?? false)
    onTriggered: {
      const pictures = root.dockView.entries.filter(entry => !root.dockView.itemFor(entry)?.isLine).map(entry => [entry.id, root.testFind(root.dockView.itemFor(entry), item => item.iconName !== undefined)]);
      root.testReveals = root.testReveals.concat([pictures.filter(([id, picture]) => !picture?.ready).map(([id]) => id)]);
      root.testRevealed = false;
    }
  }
  // Pictures the dock asked for again after it had them.
  property var testRequests: []
  property var testWatched: []
  function testWatch(item) {
    if (item.imageState === "ready" && testWatched.indexOf(item) < 0) {
      testWatched = testWatched.concat([item]);
      item.imageStateChanged.connect(() => {
        if (item.imageState === "loading")
          root.testRequests = root.testRequests.concat([item.source]);
      });
    }
    Array.from(item.children || []).forEach(testWatch);
  }
  property int testPinWrites: 0
  Connections {
    target: Settings.data.dock
    function onPinnedAppsChanged() {
      root.testPinWrites++;
    }
  }
  function testSerial(item) {
    if (testSeen.indexOf(item) < 0)
      testSeen = testSeen.concat([item]);
    return testSeen.indexOf(item);
  }
  function testFind(item, accept) {
    if (!item || accept(item))
      return item || null;
    for (const child of Array.from(item.children || [])) {
      const found = testFind(child, accept);
      if (found)
        return found;
    }
    return null;
  }
  // The bar's window and its button, where they are on the screen
  function testBar() {
    const window = BarService._barOwners.find(owner => owner.screenName === root.modelData.name)?.window;
    const button = root.testFind(window?.contentItem, item => item.leftClickExec !== undefined);
    const at = button?.mapToItem(null, 0, 0, button.width, button.height);
    return window ? {shown: window.visible, rect: [window.screenOrigin.x, window.screenOrigin.y, window.width, window.height],
                     button: button ? [window.screenOrigin.x + at.x, window.screenOrigin.y + at.y, at.width, at.height] : null} : null;
  }
  IpcHandler {
    target: "dockTest"
    function turnBars(way: string) {
      way === "on" ? BarService.show() : BarService.hide();
    }
    function barButton(command: string) {
      Settings.data.bar.widgets.center = command ? [{id: "CustomButton", icon: "star", leftClickExec: command}] : [];
      BarService.widgetsRevision++;
    }
    function owner(): var {
      return root.isAttachedMode ? Array.from(root.getStaticDockPanel().data).find(child => child?.launchApp) : controller;
    }
    function giveUp() {
      owner().startingApps.forEach(owner().forgetStart);
    }
    function state(): string {
      const attached = root.isAttachedMode, panel = root.getStaticDockPanel();
      const view = attached ? root.testFind(panel, item => item.hoverBand !== undefined) : root.dockView;
      const menu = owner().testMenu;
      if (root.dockView)
        root.testWatch(root.dockView);
      const result = {
        ready: Settings.isLoaded, hidden: root.hidden, shown: root.dockShown, loaded: !!root.dockView, settled: root.dockView?.picturesSettled ?? false, bar: root.testBar(), reveals: root.testReveals, requests: root.testRequests, open: attached ? panel.isPanelOpen : root.dockShown,
        held: attached ? panel.held : root.held, events: root.testEvents, owned: DockGeometryService.revealRect(root.modelData.name),
        settings: PanelService.getPanel("settingsPanel", root.modelData, false)?.isPanelOpen ?? false, zone: EdgeScrollService.activeZone?.edge ?? "", pins: Array.from(Settings.data.dock.pinnedApps), writes: root.testPinWrites,
        menu: menu.visible ? Array.from(menu.items).map(item => item.text ?? "") : null, view: null
      };
      const choices = area => area.pressedButtons !== undefined && area.enabled && area.visible ? [area] : [].concat(...Array.from(area.children).map(choices));
      if (!view)
        return JSON.stringify(result);
      const window = attached ? null : dockWindowLoader.item;
      const area = root.testFind(view, item => item.objectName === "dockPointer");
      result.pointer = {
        inside: area.containsMouse, astray: view.astray, along: view.pointer, distance: view.pointerDistance, amount: view.amount,
        region: [window?.inputRect ?? null, view.hoverBand], strip: stripLoader.item?.revealRect ?? null, shown: root.shownRect,
        surface: window ? [window.width, window.height, window.visible] : null, position: view.position, barDepth: root.barDepth
      };
      // Where the surface starts on the screen
      const along = window && !root.autoHide ? (view.vertical ? window.screenRect.y - view.restRect.y : window.screenRect.x - view.restRect.x) : 0;
      const across = window ? root.barDepth - (window.overlap ? 1 : 0) : 0;
      const left = !window ? 0 : !view.vertical ? along : view.position === "left" ? across : root.modelData.width - across - window.width;
      const top = !window ? 0 : view.vertical ? along : view.position === "top" ? across : root.modelData.height - across - window.height;
      const placed = (item, x, y, width, height) => {
        const rect = item.mapToItem(null, x, y, width, height);
        return [rect.x + left, rect.y + top, rect.width, rect.height];
      };
      const whole = item => placed(item, 0, 0, item.width, item.height);
      if (menu.visible) {
        // The popup's place comes from its anchor; what is in it is placed within it
        const popup = placed(menu.anchorItem, menu.anchor.rect.x, menu.anchor.rect.y, menu.width, menu.height);
        result.choices = {at: menu.anchorItem.entry.id, rect: popup, items: choices(menu.contentItem).map(area => {
          const rect = area.mapToItem(null, 0, 0, area.width, area.height);
          return [popup[0] + rect.x + rect.width / 2, popup[1] + rect.y + rect.height / 2];
        })};
      }
      const label = root.testFind(view, item => item.maximumWidth !== undefined);
      const back = view.backgroundRect;
      result.view = {
        surface: window ? [window.width, window.height] : [view.width, view.height],
        icons: view.entries.map(entry => {
          const item = view.itemFor(entry);
          const mark = root.testFind(item, child => child.dotSize !== undefined);
          const drawn = item.isLine ? root.testFind(item, child => child.objectName === "dockLine") : item.children[0];
          return {id: entry.id, kind: entry.kind, app: item.appId, serial: root.testSerial(item), rect: whole(drawn), jump: item.children[0].jump, opacity: drawn.opacity, seen: drawn.visible && drawn.width > 0 && drawn.height > 0,
                  mark: mark.style ? {style: mark.style, rect: whole(mark), windows: mark.windowCount, focused: mark.focusedIndex} : null};
        }).filter(icon => icon.id !== "divider"),
        ratio: view.pixelRatio, kinds: view.kinds, drawnKinds: view.drawnKinds, area: whole(view), starting: view.startingApps, back: placed(view, back.x, back.y, back.width, back.height),
        at: (view.vertical ? placed(view, 0, view.pointer, 0, 0)[1] : placed(view, view.pointer, 0, 0, 0)[0]),
        hovered: view.hovered, icon: view.hoveredItem?.appId ?? "", amount: view.amount, dragging: view.dragging,
        label: label.visible ? {text: label.text, rect: whole(label)} : null,
        tip: attached ? (panel.panelFeedback.tip?.visible ? panel.panelFeedback.tip.text : "") : ""
      };
      return JSON.stringify(result);
    }
    function configure(text: string) {
      const values = JSON.parse(text);
      for (const section in values)
        for (const key in values[section])
          Settings.data[section][key] = values[section][key];
      root.testEvents = [];
      root.testReveals = [];
      root.testRequests = [];
    }
    function closeSettings() { PanelService.getPanel("settingsPanel", root.modelData).close(); }
    function stop() { Qt.quit(); }
  }
'''

# Tells which apps are ever seen with the stand-in for a missing icon, frame by frame.
STAND_IN = r'''
  property bool testTold: false
  FrameAnimation {
    running: true
    onTriggered: {
      const app = root.testFind(root);
      if (!root.testTold && root.visible && app?.missing) {
        root.testTold = true;
        console.log("STAND_IN " + root.iconName);
      }
    }
  }
  function testFind(item) {
    return item.missing !== undefined ? item : Array.from(item.children).map(testFind).find(found => found) ?? null;
  }
'''

# Runs in a terminal of this color: writes down every click the window gets.
WINDOW_COLOR = (10, 60, 90)
CLICKS = r'''
import os, sys, termios, tty
tty.setraw(0)
sys.stdout.write('\033]11;#0a3c5a\033\\\033[?1000h\033[?1006h'); sys.stdout.flush()
with open(sys.argv[1], 'ab', buffering=0) as log:
    while data := os.read(0, 4096):
        log.write(data)
'''


class Session:
    def __init__(self, shell, work):
        self.work, self.children, self.pointer, self.passed_cases = work, [], None, []
        self.started, self.clicks, self.may_open = work / 'started.log', work / 'clicks.log', work / 'may-open'
        self.process = subprocess.Popen(['qs', '-p', shell, '--no-color'], env=without_shell_overrides())
        wait_for(self.ready, 'shell IPC readiness', 60)
        self.pointer = subprocess.Popen([work / 'pointer-build/pointer'], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, bufsize=1)
        self.answer('READY')
        self.output = next(iter(self.niri('outputs')))
        self.measure()

    def measure(self):
        output = self.niri('outputs')[self.output]
        mode, logical = output['modes'][output['current_mode']], output['logical']
        self.pixels = mode['width'], mode['height']
        self.width, self.height, self.scale = logical['width'], logical['height'], logical['scale']
        # The last row and column of pixels
        self.right, self.bottom = ((pixels - 1) / self.scale for pixels in self.pixels)

    def set_scale(self, scale):
        run(['niri', 'msg', 'output', self.output, 'scale', str(scale)])
        self.measure()
        self.until(lambda state: state['view'] and state['view']['ratio'] == scale, f'the dock at scale {scale}')

    def ipc(self, method, *values):
        return subprocess.run(['qs', 'ipc', '--pid', str(self.process.pid), 'call', 'dockTest', method, *values],
                              text=True, capture_output=True, timeout=30, check=True).stdout.strip()

    def ready(self):
        assert self.process.poll() is None, 'the shell exited'
        try:
            return self.state()['ready']
        except (subprocess.CalledProcessError, json.JSONDecodeError):
            return False

    def state(self):
        return json.loads(self.ipc('state'))

    def view(self):
        return self.state()['view']

    def niri(self, *words):
        return json.loads(run(['niri', 'msg', '-j', *words]))

    def action(self, *words):
        run(['niri', 'msg', 'action', *words])

    def answer(self, word):
        assert select.select([self.pointer.stdout], [], [], 20)[0], 'pointer acknowledgement timeout'
        assert self.pointer.stdout.readline().strip() == word

    def send(self, command):
        self.pointer.stdin.write(command + '\n')
        self.pointer.stdin.flush()
        self.answer('OK')

    def move(self, x, y):
        self.send('move {} {} {} {}'.format(*(min(round(place * self.scale), limit - 1) for place, limit in zip((x, y), self.pixels)), *self.pixels))

    def button(self, down, code=272):
        self.send(f'button {code} {down}')

    def click(self, x, y, code=272):
        self.move(x, y)
        self.button(1, code)
        self.button(0, code)

    def until(self, accept, description):
        """The first state that accept() takes."""
        def look():
            self.last = self.state()
            return accept(self.last)
        wait_for(look, description)
        return self.last

    def keep_evidence(self):
        """What a failed step leaves: the dock's state, and what niri has on the screen."""
        run(['grim', self.work / 'failure.png'])
        found = dict(last=getattr(self, 'last', None), now=self.state(), layers=self.niri('layers'), windows=self.niri('windows'))
        (self.work / 'failure-state.json').write_text(json.dumps(found, indent=1))
        # Another one takes the pointer wherever its surfaces are above the dock
        shells = Counter(layer['namespace'] for layer in found['layers'])[f'atmosphera-background-{self.output}']
        if shells > 1:
            print(f'NOTE {shells} shells are on this screen, which spoils the run', flush=True)

    def rest(self):
        """Pointer away from every edge and nothing moving any more."""
        self.move(self.width / 2, self.height / 2)
        return self.still(lambda state: not state['held'])

    def still(self, accept=lambda state: True):
        """accept() holds and two looks in a row show the same dock."""
        before = [None]

        def same(state):
            same_as_before = state == before[0]
            before[0] = state
            return same_as_before and accept(state)
        return self.until(same, 'the dock coming to rest')

    def configure(self, position='bottom', general=None, bar=None, ui=None, **dock):
        bar = dict(dict(barType='simple', position='bottom' if position == 'top' else 'top'), **(bar or {}))
        self.ipc('configure', json.dumps(dict(dock=dict(DOCK, position=position, **dock), general=general or {}, bar=bar, ui=ui or {})))
        return self.rest()

    def hover(self, app, y=None):
        """Travel to an app's resting place, then see it fully magnified."""
        self.point_at(app)
        return self.still(lambda state: state['view']['icon'] == app and state['view']['amount'] == 1)['view']

    def point_at(self, app):
        self.move(*center(icon_of(self.resting, app)))

    def shot(self, name):
        # niri's own: at a fractional scale grim returns a picture of another size
        path = self.work / f'{name}.png'
        path.unlink(missing_ok=True)
        self.action('screenshot-screen', '--show-pointer', 'false', '--path', str(path))
        return Picture(wait_for(lambda: read_picture(path), 'the screenshot'))

    def drawn(self, icons, slack):
        """The screen shows each app's color where its icon is said to be."""
        def matches():
            picture = self.shot('drawn')
            self.last_extents = [[pixels / self.scale for pixels in picture.extent(color)] for color in COLORS]
            return all(near(extent, icon['rect'], slack) for extent, icon in zip(self.last_extents, icons))
        try:
            wait_for(matches, 'the icons being drawn')
        except AssertionError:
            raise AssertionError(('drawn', self.last_extents, 'expected', [icon['rect'] for icon in icons]))

    def held_whole(self, icon, app):
        """The screen shows all of an icon that is held away from the dock."""
        color = COLORS[APPS.index(app)]
        x, y, width, height = icon['rect']

        def whole():
            # The bar shows the active window's icon as well
            self.last_extent = self.shot('held').extent(color, (x - ICON, y - ICON, x + width + ICON, y + height + ICON))
            return near(self.last_extent, icon['rect'], 2)
        try:
            wait_for(whole, 'the held icon being drawn')
        except AssertionError:
            raise AssertionError(('drawn', self.last_extent, 'expected', icon['rect']))

    def dock_surfaces(self):
        return [layer for layer in self.niri('layers') if layer['namespace'] == f'atmosphera-dock-{self.output}']

    def window_rect(self):
        """Where the window that listens for clicks is drawn now."""
        return [pixels / self.scale for pixels in self.shot('window').extent(WINDOW_COLOR)]

    def settled_rect(self):
        """The same once the bar, the compositor and its animation are done with it."""
        looks = []

        def same():
            looks.append(self.window_rect())
            time.sleep(.3)
            return len(looks) > 2 and looks[-3:] == looks[-1:] * 3 and looks[-1][2] > 0
        wait_for(same, 'a settled window')
        return looks[-1]

    def reveal(self, axis):
        """The pointer at the middle of the edge, and all of a dock that hides shown."""
        middle = (self.height if axis.vertical else self.width) / 2
        self.move(*axis.point(middle, 0))
        return self.still(lambda state: not state['hidden'] and state['view'])

    def while_shown(self, axis, act):
        """act() beside a dock that hides, which has to be there until that is done."""
        def done():
            self.reveal(axis)
            act()
            return not self.state()['hidden']
        wait_for(done, 'the dock staying until this is done')

    def spawn(self, app, *command):
        log = (self.work / f'{app}.log').open('a')
        known = {window['id'] for window in self.niri('windows')}
        # By default a terminal rounds its size down to whole characters
        child = subprocess.Popen(['foot', '-o', 'resize-by-cells=no', f'--app-id={app}', f'--title={app}', *(command or ['sleep', '900'])], stdout=log, stderr=log)
        self.children.append(child)
        return wait_for(lambda: next((window for window in self.niri('windows') if window['id'] not in known), None), app)['id']

    def close(self, window):
        self.action('close-window', '--id', str(window))
        wait_for(lambda: all(other['id'] != window for other in self.niri('windows')), 'the window closing')

    def starts(self):
        return self.started.read_text().split() if self.started.exists() else []

    def stored(self, key):
        """What the profile's file says, which holds only what was set."""
        return json.loads((self.work / 'config/atmosphera/settings/dock.json').read_text()).get(key)

    def open_menu(self, x, y, held=0):
        """Right-click there, and wait for the menu to be open and in place."""
        self.move(x, y)
        self.button(1, 273)
        time.sleep(held)
        self.button(0, 273)
        return self.still(lambda state: state['menu'] and state['view']['amount'] == 0)

    def choose(self, text):
        """Click an item of the open menu where it is drawn. The menu closes."""
        state = self.still(lambda now: now['menu'])
        self.click(*state['choices']['items'][[item for item in state['menu'] if item].index(text)])
        self.until(lambda now: now['menu'] is None, f'the menu closing after {text}')

    def expect_start(self, app, act):
        before = self.starts()
        act()
        wait_for(lambda: len(self.starts()) > len(before), f'{app} starting')
        assert self.starts() == before + [app], (before, self.starts())
        # These apps never open a window
        self.ipc('giveUp')

    def passed(self, name):
        self.passed_cases.append(name)
        print('PASS ' + name, flush=True)

    def stop(self):
        if self.pointer:
            self.pointer.stdin.close()
            self.pointer.wait(timeout=10)
        for child in self.children:
            child.terminate()
            child.wait(timeout=10)
        try:
            self.ipc('stop')
            self.process.wait(timeout=15)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            self.process.terminate()
            self.process.wait(timeout=15)


def read_picture(path):
    """The picture, or None while niri is still writing it."""
    try:
        with Image.open(path) as picture:
            return picture.convert('RGB')
    except (FileNotFoundError, OSError, SyntaxError):
        return None


class Picture:
    def __init__(self, picture):
        self.channels = picture.split()

    def extent(self, color, within=None):
        """x, y, width and height of what has exactly this color, on the screen or a part of it."""
        matching = [channel.point([255 * (value == wanted) for value in range(256)]) for channel, wanted in zip(self.channels, color)]
        found = ImageChops.multiply(ImageChops.multiply(matching[0], matching[1]), matching[2])
        if within:
            part = Image.new('L', found.size)
            box = [max(0, round(place)) for place in within]
            part.paste(found.crop(box), box[:2])
            found = part
        box = found.getbbox()
        return [box[0], box[1], box[2] - box[0], box[3] - box[1]] if box else [0, 0, 0, 0]

    def empty(self, rect):
        x, y, width, height = map(round, rect)
        return all(low == high for low, high in (channel.crop((x, y, x + width, y + height)).getextrema() for channel in self.channels))


def center(rect):
    return rect[0] + rect[2] / 2, rect[1] + rect[3] / 2


def icon_of(state, app):
    return next(icon['rect'] for icon in state['view']['icons'] if icon['app'] == app)


def near(actual, expected, slack=0.02):
    return all(abs(a - b) <= slack for a, b in zip(actual, expected, strict=True))


class Along:
    """Rectangles by the dock's own directions, whatever edge it is on."""

    def __init__(self, session, position):
        self.vertical = position in ('left', 'right')
        self.far = position in ('bottom', 'right')
        self.position, self.session = position, session
        self.depth_limit = session.width if self.vertical else session.height
        self.last_pixel = session.right if self.vertical else session.bottom

    def start(self, rect):
        return rect[1 if self.vertical else 0]

    def length(self, rect):
        return rect[3 if self.vertical else 2]

    def depth(self, rect):
        return rect[2 if self.vertical else 3]

    def distance(self, rect):
        """From the screen edge to the rectangle."""
        near_side = rect[0 if self.vertical else 1]
        return self.depth_limit - near_side - self.depth(rect) if self.far else near_side

    def point(self, along, distance):
        """Screen coordinates of the pixel `distance` away from the edge."""
        across = self.last_pixel - distance if self.far else distance
        return (across, along) if self.vertical else (along, across)

    def without_row(self, rect, row):
        """The rectangle without a strip on this edge's side."""
        x, y, width, height = rect
        if self.vertical:
            return [x if self.far else x + row, y, width - row, height]
        return [x, y if self.far else y + row, width, height - row]


def magnifying(session, position):
    """Sizes, growth away from the edge, the label, and all of it on the screen."""
    axis = Along(session, position)
    session.resting = resting = session.configure(position)
    rest = resting['view']
    assert [icon['app'] for icon in rest['icons']] == APPS and rest['amount'] == 0 and rest['label'] is None
    assert axis.distance(rest['back']) == FLOATING_GAP + 1 and axis.depth(rest['back']) == ICON * 1.5, rest['back']
    assert all(icon['rect'][2:] == [ICON, ICON] for icon in rest['icons']), rest['icons']
    # To the pixel: an icon between two pixels would leave a row of another color.
    # At a fractional scale the compositor rounds the place of the surface.
    session.drawn(rest['icons'], 0 if session.scale == 1 else 1 / session.scale)
    assert all(extent[2:] == [ICON, ICON] for extent in session.last_extents), session.last_extents

    middle = session.hover(APPS[2])
    sizes = [axis.length(icon['rect']) for icon in middle['icons']]
    assert abs(sizes[2] - ICON * 1.6) < 0.5 and sizes[0] < sizes[1] < sizes[2] > sizes[3] > sizes[4] >= ICON, sizes
    assert abs(sizes[1] - sizes[3]) < 1 and abs(sizes[0] - sizes[4]) < 1, sizes
    assert middle['surface'] == rest['surface'], 'the surface size changed'
    assert axis.depth(middle['back']) == axis.depth(rest['back']) and axis.length(middle['back']) > axis.length(rest['back'])
    for before, icon in zip(rest['icons'], middle['icons']):
        assert abs(axis.distance(icon['rect']) - axis.distance(before['rect'])) < 0.02, 'an icon left the edge side'
    label = middle['label']
    assert label['text'] == 'Dock Test 2', label
    assert abs(axis.start(label['rect']) + axis.length(label['rect']) / 2 - axis.start(middle['icons'][2]['rect']) - sizes[2] / 2) <= 1
    assert axis.distance(label['rect']) > axis.distance(middle['icons'][2]['rect']) + sizes[2], 'the label covers the icon'
    # Pixels that are only partly covered have another color
    session.drawn(middle['icons'], 2)
    after = session.rest()['view']
    # All but where the pointer was last seen
    assert dict(after, at=0) == dict(rest, at=0), ('the dock did not return to rest', after, rest)


def sweeping(session, position):
    """Small steps meet each icon once, in order, and it is the one drawn there."""
    axis = Along(session, position)
    session.resting = resting = session.configure(position)
    back = resting['view']['back']
    distance = axis.distance(back) + axis.depth(back) / 2
    met = []
    for along in range(int(axis.start(back)) + 1, int(axis.start(back) + axis.length(back)), 3):
        session.move(*axis.point(along, distance))
        view = session.until(lambda state: state['view']['hovered'] and abs(state['view']['at'] - along) < 1, f'the pointer at {along}')['view']
        drawn = [icon['app'] for icon in view['icons'] if axis.start(icon['rect']) <= view['at'] < axis.start(icon['rect']) + axis.length(icon['rect'])]
        assert drawn in ([], [view['icon']]), (along, drawn, view['icon'])
        if view['icon'] and met[-1:] != [view['icon']]:
            met.append(view['icon'])
    assert met == APPS, met
    session.rest()


def edge_click(session, position, **settings):
    """The last pixel at the screen edge is the icon's too."""
    axis = Along(session, position)
    session.resting = session.configure(position, **settings)
    for app in (APPS[1], APPS[3]):
        along = axis.start(icon_of(session.resting, app)) + ICON // 2
        session.move(*axis.point(along, 0))
        session.still(lambda state: state['view']['icon'] == app and state['view']['amount'] == 1)
        session.expect_start(app, lambda: session.click(*axis.point(along, 0)))
    session.rest()


def dragging(session, position):
    """A drag makes room, writes nothing before the release, and then moves the icon."""
    axis = Along(session, position)
    session.resting = session.configure(position)
    first = icon_of(session.resting, APPS[0])
    distance = axis.distance(first) + ICON / 2
    session.move(*center(first))
    session.button(1)
    for app in APPS[1:4]:
        session.move(*axis.point(axis.start(icon_of(session.resting, app)) + ICON / 2, distance))
    wanted = APPS[1:4] + APPS[:1] + APPS[4:]

    held = session.still(lambda state: state['view']['dragging'] and order(axis, state) == wanted)
    assert held['pins'] == APPS and held['view']['amount'] == 0, held['pins']
    starts = session.starts()
    session.button(0)
    dropped = session.still(lambda state: state['pins'] == wanted and order(axis, state) == wanted and not state['view']['dragging'])
    assert dropped['view']['icon'] == APPS[0], 'the label names another icon than the one under the pointer'
    assert session.starts() == starts, 'the release also clicked'
    session.rest()


def order(axis, state):
    """The apps from left to right or from top to bottom, as they are drawn."""
    return [icon['app'] for icon in sorted(state['view']['icons'], key=lambda icon: axis.start(icon['rect']))]


def inside_area(state, icon):
    x, y, width, height = icon['rect']
    left, top, whole_width, whole_height = state['view']['area']
    return x >= left - .02 and y >= top - .02 and x + width <= left + whole_width + .02 and y + height <= top + whole_height + .02


class Drag:
    """One icon or separator held by the pointer, `beside` its middle. Places are those of the resting dock."""

    def __init__(self, session, axis, app, resting=None, beside=0):
        self.session, self.axis, self.app = session, axis, app
        self.resting = resting or session.rest()
        self.back = self.resting['view']['back']
        self.writes = self.resting['writes']
        x, y = center(icon_of(self.resting, app))
        session.move(*((x, y + beside) if axis.vertical else (x + beside, y)))
        session.button(1)

    def over(self, app):
        self.session.move(*center(icon_of(self.resting, app)))

    def out(self, sizes=2.0, app=None):
        """Away from the screen edge, past the background, over its own place or another's."""
        axis = self.axis
        along = axis.start(icon_of(self.resting, app or self.app)) + ICON / 2
        self.session.move(*axis.point(along, axis.distance(self.back) + axis.depth(self.back) + sizes * ICON))

    def held(self, accept=lambda state: True):
        state = self.session.still(lambda now: now['view']['dragging'] and accept(now))
        assert state['pins'] == self.resting['pins'] and state['writes'] == self.writes, 'written before the release'
        return state, next(icon for icon in state['view']['icons'] if icon['app'] == self.app)

    def release(self, pins):
        starts = self.session.starts()
        self.session.button(0)
        state = self.session.still(lambda now: now['pins'] == pins and not now['view']['dragging'])
        assert state['writes'] - self.writes == (pins != self.resting['pins']), (state['writes'], self.writes)
        assert self.session.starts() == starts, 'the release also clicked'
        assert all(icon['opacity'] == 1 for icon in state['view']['icons']), state['view']['icons']
        return state


def keeping_and_removing(session, position):
    axis = Along(session, position)
    kept, others = APPS[:3], APPS[3:]
    windows = [session.spawn(app) for app in others]
    state = session.configure(position, pinnedApps=kept, groupApps=True)
    assert order(axis, state) == APPS and state['view']['kinds'] == ['app'] * 3 + ['divider'] + ['app'] * 2, state['view']['kinds']
    serials = {icon['app']: icon['serial'] for icon in state['view']['icons']}

    # A running app dropped among the kept ones is kept there
    drag = Drag(session, axis, APPS[4])
    drag.over(APPS[1])
    wanted = [APPS[0], APPS[4], APPS[1], APPS[2], APPS[3]]
    state, icon = drag.held(lambda now: order(axis, now) == wanted)
    assert state['view']['label'] is None and icon['opacity'] == 1 and state['view']['drawnKinds'] == ['app'] * 4 + ['divider', 'app'], state['view']
    state = drag.release(wanted[:4])
    assert order(axis, state) == wanted and state['view']['kinds'] == ['app'] * 4 + ['divider', 'app'], state['view']['kinds']
    assert state['view']['icon'] == APPS[4], 'the icon under the pointer has no name after the drop'

    # Out and back again changes nothing
    drag = Drag(session, axis, APPS[1])
    drag.out()
    state, icon = drag.held(lambda now: now['view']['label'])
    check_removal(axis, state, icon)
    assert state['view']['drawnKinds'] == ['app', 'app', 'closed', 'app', 'divider', 'app'], state['view']['drawnKinds']
    assert axis.length(state['view']['back']) < axis.length(drag.back) - ICON, 'the gap is still open'
    drag.over(APPS[1])
    state, icon = drag.held(lambda now: now['view']['back'] == drag.back)
    assert state['view']['label'] is None and icon['opacity'] == 1, (state['view']['label'], icon)
    state = drag.release(wanted[:4])
    assert order(axis, state) == wanted
    state = session.still(lambda now: now['view']['amount'] == 1)
    assert state['view']['label']['text'] == 'Dock Test 1', state['view']['label']
    assert session.rest()['view']['back'] == drag.back

    # A running app dropped outside leaves the kept ones and stays after the divider
    drag = Drag(session, axis, APPS[4])
    drag.out()
    check_removal(axis, *drag.held(lambda now: now['view']['label']))
    state = drag.release(kept)
    assert state['view']['kinds'] == ['app'] * 3 + ['divider'] + ['app'] * 2 and order(axis, state)[:3] == kept, state['view']
    assert not state['view']['hovered'] and state['view']['label'] is None and state['view']['amount'] == 0, state['view']
    assert {icon['app']: icon['serial'] for icon in state['view']['icons']} == serials, 'an icon was rebuilt'

    # One that isn't kept has nothing to lose there
    before = order(axis, state)
    drag = Drag(session, axis, APPS[3])
    drag.out()
    state, icon = drag.held()
    assert state['view']['label'] is None and icon['opacity'] == 1 and state['view']['back'] == drag.back, state['view']
    session.held_whole(icon, APPS[3])
    assert order(axis, drag.release(kept)) == before

    # Past the dock's end is outside too, and an app that isn't running is gone
    drag = Drag(session, axis, APPS[0])
    session.move(*axis.point(axis.start(drag.back) - ICON * 1.5, axis.distance(drag.back) + 20))
    check_removal(axis, *drag.held(lambda now: now['view']['label']), outside=False)
    state = drag.release(kept[1:])
    assert order(axis, state) == [app for app in before if app != APPS[0]], order(axis, state)

    # What is left still starts, and reorders after the divider without being kept
    session.resting = session.rest()
    session.expect_start(APPS[2], lambda: session.click(*center(icon_of(session.resting, APPS[2]))))
    last = order(axis, session.rest())[-2:]
    drag = Drag(session, axis, last[1])
    drag.over(last[0])
    drag.held(lambda now: order(axis, now)[-2:] == last[::-1])
    assert order(axis, drag.release(kept[1:]))[-2:] == last[::-1]
    for window in windows:
        session.close(window)
    session.configure()


def contrast(one, other):
    """The contrast ratio of two colors, from 1 to 21."""
    def luminance(color):
        return sum(part * (value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4)
                   for part, value in zip((.2126, .7152, .0722), (channel / 255 for channel in color)))
    darker, lighter = sorted(map(luminance, (one, other)))
    return (lighter + .05) / (darker + .05)


def lines_seen(session, axis, places):
    """How much the lines there stand out from the dock beside them, on the screen."""
    picture = session.shot('lines')

    def color(along, distance):
        x, y = axis.point(along, distance)
        return tuple(channel.getpixel((round(x), round(y))) for channel in picture.channels)
    return [max(contrast(color(along + near, distance), color(along + 4, distance)) for near in (-1, 0, 1)) for along, distance in places]


def separators(session, position):
    """Lines the user puts among the kept apps: as easy to take as their cell is wide, and drags go past them."""
    axis = Along(session, position)
    one, two = 'separator:1', 'separator:2'
    windows = [session.spawn(app) for app in APPS[3:]]
    kept = [APPS[0], one, APPS[1], APPS[2]]
    session.resting = state = session.configure(position, pinnedApps=kept, groupApps=True)
    assert state['view']['kinds'] == ['app', 'separator', 'app', 'app', 'divider', 'app', 'app'], state['view']['kinds']
    others = order(axis, state)[4:]
    before, line, after = (icon_of(state, name) for name in kept[:3])
    assert axis.length(line) == 1 and axis.depth(line) == ICON and axis.distance(line) == axis.distance(before), (line, before)
    middle = (axis.start(before) + ICON + axis.start(after)) / 2
    assert abs(axis.start(line) + .5 - middle) <= 1, (line, before, after)
    # Both kinds of line can be seen, though they are thin
    divider = (axis.start(icon_of(state, APPS[2])) + ICON + axis.start(icon_of(state, others[0]))) / 2
    places = [(axis.start(line), axis.distance(line) + ICON / 2), (divider, axis.distance(line) + ICON / 2)]
    for dark in (False, True):
        session.ipc('configure', json.dumps(dict(colorSchemes=dict(darkMode=dark))))
        try:
            wait_for(lambda: min(lines_seen(session, axis, places)) >= 1.8, 'lines that stand out')
        except AssertionError:
            raise AssertionError(('lines are hard to see', 'dark' if dark else 'light', lines_seen(session, axis, places)))

    # All of its cell is its own: a menu, no name, no start
    starts, items = session.starts(), ['Remove separator', 'Turn hiding on', 'Turn magnification off', 'Dock settings']
    for beside in (-6, 6):
        place = axis.point(middle + beside, axis.distance(line) + ICON / 2)
        session.rest()
        session.move(*place)
        view = session.still(lambda now: now['view']['amount'] == 1)['view']
        assert view['label'] is None and view['icon'] == one, (view['label'], view['icon'])
        session.click(*place)
        session.rest()
        state = session.open_menu(*place)
        assert state['menu'] == items and state['choices']['at'] == one, (state['menu'], state['choices'])
        session.click(*place)
        session.until(lambda now: now['menu'] is None, 'a left click closing the menu')
    assert session.starts() == starts, 'a click on a separator started something'

    # Taken at the end of its cell, past an app and past the divider, where it stays with the kept items
    drag = Drag(session, axis, one, beside=6)
    drag.over(APPS[1])
    wanted = [APPS[0], APPS[1], one, APPS[2]]
    drag.held(lambda now: order(axis, now) == wanted + others)
    drag.over(APPS[4])
    wanted = [APPS[0], APPS[1], APPS[2], one]
    state, held = drag.held(lambda now: order(axis, now)[:3] == wanted[:3] and 'closed' in now['view']['drawnKinds'])
    assert inside_area(state, held) and state['view']['label'] is None, state['view']
    state = drag.release(wanted)
    assert order(axis, state) == wanted + others and state['view']['kinds'] == ['app'] * 3 + ['separator', 'closed', 'app', 'app'], state['view']

    # Apps go past it both ways; the divider that isn't drawn is the place after it
    # One taken at its end and hardly moved has not passed it
    drag = Drag(session, axis, APPS[2], beside=ICON * .45)
    session.move(*axis.point(axis.start(icon_of(drag.resting, APPS[2])) + ICON * .95, axis.distance(line) + ICON / 2 + 12))
    drag.held(lambda now: order(axis, now) == wanted + others)
    drag.release(wanted)
    drag = Drag(session, axis, APPS[2])
    drag.over(one)
    wanted = [APPS[0], APPS[1], one, APPS[2]]
    drag.held(lambda now: order(axis, now) == wanted + others and now['view']['drawnKinds'] == ['app', 'app', 'separator', 'app', 'divider', 'app', 'app'])
    drag.release(wanted)
    drag = Drag(session, axis, APPS[2])
    drag.over(one)
    drag.release([APPS[0], APPS[1], APPS[2], one])
    drag = Drag(session, axis, others[0])
    end = axis.start(icon_of(drag.resting, others[0])) - ICON * .1
    session.move(*axis.point(end, axis.distance(line) + ICON / 2))
    wanted = [APPS[0], APPS[1], APPS[2], one, others[0]]
    drag.held(lambda now: now['view']['drawnKinds'] == ['app'] * 3 + ['separator', 'app', 'divider', 'app'])
    drag.release(wanted)

    # Out and back changes nothing; released outside it is gone
    drag = Drag(session, axis, one)
    drag.out()
    state, held = drag.held(lambda now: now['view']['label'])
    check_removal(axis, state, held, text='Remove separator')
    assert state['view']['drawnKinds'].count('closed') == 1 and axis.depth(held['rect']) >= ICON, state['view']
    drag.over(one)
    drag.held(lambda now: now['view']['back'] == drag.back and now['view']['label'] is None)
    drag.release(wanted)
    drag = Drag(session, axis, one)
    drag.out()
    drag.held(lambda now: now['view']['label'])
    wanted.remove(one)
    assert order(axis, drag.release(wanted)) == wanted + others[1:]

    # By menu, as many as wanted
    for app, name in ((APPS[0], one), (APPS[1], two)):
        session.rest()
        session.open_menu(*center(icon_of(session.last, app)))
        session.choose('Add separator')
        wanted.insert(wanted.index(app) + 1, name)
        session.until(lambda now: now['pins'] == wanted, 'the separator after its app')
    state = session.rest()
    assert order(axis, state) == wanted + others[1:], order(axis, state)
    wait_for(lambda: session.stored('pinnedApps') == wanted, 'the separators being stored')
    session.open_menu(*center(icon_of(state, one)))
    session.choose('Remove separator')
    wanted.remove(one)
    session.until(lambda now: now['pins'] == wanted and one not in order(axis, now), 'the separator being gone')
    for window in windows:
        session.close(window)
    session.configure()


def check_removal(axis, state, icon, outside=True, text='Remove from Dock'):
    """The icon is whole, faded and beyond the dock, with the label beside it."""
    view = state['view']
    assert view['label']['text'] == text and icon['opacity'] == .5 and icon['seen'], (view['label'], icon)
    assert inside_area(state, icon) and inside_area(state, view['label']), (view['area'], icon, view['label'])
    assert axis.distance(view['label']['rect']) >= axis.distance(icon['rect']) + axis.depth(icon['rect']), (icon, view['label'])
    if outside:
        assert axis.distance(icon['rect']) >= axis.distance(view['back']) + axis.depth(view['back']), (icon, view['back'])


def staying_whole(session, position):
    """However little the dock needs for itself, an icon dragged far out isn't cut off."""
    axis = Along(session, position)
    window = session.spawn(APPS[4])
    session.configure(position, ui=dict(tooltipsEnabled=False), magnification=False, pinnedApps=APPS[:4])
    for app in (APPS[1], APPS[4]):
        drag = Drag(session, axis, app)
        drag.out(6)
        state, icon = drag.held()
        assert state['view']['label'] is None and inside_area(state, icon), (state['view']['area'], icon)
        assert axis.distance(icon['rect']) >= axis.distance(drag.back) + axis.depth(drag.back), (icon, drag.back)
        if app == APPS[4]:
            session.held_whole(icon, app)
        # Towards the screen edge it stops as well, and that is still the dock
        session.move(*axis.point(axis.start(icon_of(drag.resting, app)) + ICON / 2, 0))
        state, icon = drag.held(lambda now: near(now['view']['back'], drag.back))
        assert inside_area(state, icon) and icon['opacity'] == 1, (state['view']['area'], icon)
        drag.over(app)
        drag.release(APPS[:4])
    session.close(window)
    session.configure(ui=dict(tooltipsEnabled=True))


def starting(session, position):
    """An app bounces, without its name, from the click until its own window is there, and is started once."""
    axis = Along(session, position)
    session.may_open.unlink(missing_ok=True)
    session.resting = resting = session.configure(position, pinnedApps=[SLOW] + APPS[1:3], groupApps=True)
    session.hover(SLOW)
    starts = session.starts()

    def icon(state):
        return next(found for found in state['view']['icons'] if found['app'] == SLOW)

    def bouncing():
        """Down and up again."""
        low = session.until(lambda state: icon(state)['jump'] < .3, 'the fall')
        return low, session.until(lambda state: icon(state)['jump'] > .8, 'the next jump')
    session.click(*center(icon_of(resting, SLOW)))
    session.click(*center(icon_of(resting, SLOW)))
    low, high = bouncing()
    assert high['view']['starting'] == [SLOW] and low['view']['label'] is None and high['view']['label'] is None, (low['view'], high['view'])
    assert high['view']['icon'] == SLOW and inside_area(high, icon(high)), icon(high)
    session.point_at(APPS[1])
    session.until(lambda state: state['view']['label'] and state['view']['label']['text'] == 'Dock Test 1', "the neighbour's name")
    # Another window doesn't stop it, nor does the pointer leaving
    other = session.spawn('dock-test-other')
    bouncing()
    session.close(other)
    session.move(session.width / 2, session.height / 2)
    session.until(lambda state: state['view']['amount'] == 0, 'the pointer leaving')
    low, high = bouncing()
    risen = axis.distance(icon(high)['rect']) - axis.distance(icon_of(resting, SLOW))
    assert ICON * .3 < risen <= ICON * .5 + .02, risen
    assert session.starts() == starts + [SLOW], (starts, session.starts())
    session.point_at(SLOW)
    session.until(lambda state: state['view']['icon'] == SLOW and state['view']['amount'] == 1, 'the pointer on the bouncing icon')
    assert bouncing()[1]['view']['label'] is None
    known = {window['id'] for window in session.niri('windows')}
    session.may_open.touch()
    state = session.still(lambda now: now['view']['starting'] == [] and now['view']['label'])
    assert state['view']['label']['text'] == 'Slow App' and icon(state)['jump'] == 0, (state['view']['label'], icon(state))
    state = session.rest()
    assert icon(state)['jump'] == 0 and icon(state)['rect'] == icon_of(resting, SLOW) and icon(state)['mark']['windows'] == 1, icon(state)
    opened = [window for window in session.niri('windows') if window['id'] not in known]
    assert [window['app_id'] for window in opened] == [SLOW], opened
    session.close(opened[0]['id'])
    session.configure()


def click_through(session):
    """What isn't the dock belongs to the window underneath. A dock lies over windows only while it is revealed."""
    axis = Along(session, 'bottom')
    # The same places, before the dock is slid out
    session.resting = state = session.configure()
    back, icon = state['view']['back'], icon_of(state, APPS[2])
    x, y = center(icon)
    session.configure(displayMode='auto_hide')
    wait_for(lambda: (lambda rect: rect[1] + rect[3] > y)(session.window_rect()), 'the window reaching under the dock')
    made = []

    def reaches_window(px, py):
        def click():
            # Off the dock first, as the background is longer while the icons are magnified
            session.move(session.width / 2, session.height / 2)
            session.until(lambda now: now['view']['amount'] == 0, 'the resting icons')
            before = session.clicks.stat().st_size
            session.click(px, py)
            made.append((px, py))
            wait_for(lambda: session.clicks.stat().st_size > before, f'the click at {px},{py} reaching the window')
        session.while_shown(axis, click)
    reaches_window(back[0] - 12, y)
    reaches_window(back[0] + back[2] + 12, y)
    reaches_window(x, back[1] - 4)
    # Once magnified, the same spot is the icon's. The window hears nothing.
    before = session.clicks.stat().st_size
    made.clear()
    session.reveal(axis)
    session.hover(APPS[2])
    session.move(x, back[1] - 4)
    session.still(lambda now: now['view']['icon'] == APPS[2] and now['view']['amount'] == 1)
    session.expect_start(APPS[2], lambda: session.click(x, back[1] - 4))
    session.rest()
    reaches_window(x, back[1] - 4)
    text = session.clicks.read_bytes()[before:]
    assert text.count(b'M') == text.count(b'm') == len(made), (text, made)
    session.configure()


def surviving(session):
    """Windows come and go; the icons and the magnification stay."""
    session.resting = session.configure()
    before = session.hover(APPS[2])
    serials = {icon['id']: icon['serial'] for icon in before['icons']}

    def same(state):
        return {icon['id']: icon['serial'] for icon in state['view']['icons'] if icon['id'] in serials} == serials
    other = session.spawn('dock-test-other')
    state = session.still(lambda now: len(now['view']['icons']) == len(APPS) + 1)
    assert same(state) and state['view']['amount'] == 1, 'another window rebuilt the icons'
    session.close(other)
    state = session.still(lambda now: len(now['view']['icons']) == len(APPS))
    assert same(state) and state['view']['hovered']
    session.rest()


def auto_hide(session):
    session.configure(displayMode='auto_hide')
    session.until(lambda state: state['hidden'] and not state['shown'], 'the hidden dock')
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, displayMode='auto_hide'))))
    session.move(session.width / 2, session.bottom)
    session.resting = session.still(lambda state: not state['hidden'] and state['view'] and state['view']['amount'] == 1)
    # Held by the pointer, along the edge and on the icons, for longer than the hide delay
    y = center(session.view()['back'])[1]
    for along in range(-60, 61, 4):
        session.move(session.width / 2 + along, session.bottom if along < 0 else y)
        time.sleep(.05)
    assert session.state()['events'] == ['shown'], session.state()['events']
    app = session.view()['icon']
    session.expect_start(app, lambda: (session.button(1), session.button(0)))
    # Held by its menu
    session.button(1, 273)
    session.button(0, 273)
    session.until(lambda state: state['menu'], 'the menu')
    session.move(session.width / 2, 200)
    session.until(lambda state: not state['view']['hovered'], 'the pointer leaving')
    state = session.until(lambda now: now['menu'] is None or now['hidden'], 'the menu closing by itself')
    assert state['menu'] is None and not state['hidden'], 'the dock hid under its open menu'
    session.until(lambda state: state['hidden'] and not state['shown'], 'the dock hiding again')
    assert session.state()['events'] == ['shown', 'hidden'], session.state()['events']
    # A strip wider than the dock keeps it open without a second reveal
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, displayMode='auto_hide', pinnedApps=APPS[:1]))))
    strip = session.until(lambda state: state['owned'] and state['hidden'], 'the strip')['owned']
    session.move(strip['x'] + 3, session.bottom)
    session.until(lambda state: not state['hidden'], 'the reveal from the end of the strip')
    time.sleep(1.5)
    assert session.state()['events'] == ['shown'], session.state()['events']
    session.move(session.width / 2, 200)
    session.until(lambda state: state['hidden'] and not state['shown'], 'the dock hiding')
    edge_click_hidden(session)


def first_reveal(session):
    """A dock that is loaded while it hides has its pictures the first time as well, a stand-in for a missing icon too."""
    # In a size that nothing else has loaded it for
    alone = dict(displayMode='auto_hide', pinnedApps=[NO_ICON], size=.9)
    session.configure(monitors=['none'], **alone)
    session.until(lambda state: not state['shown'] and not state['loaded'], 'no dock')
    session.configure(**alone)
    session.until(lambda state: state['settled'], 'the pictures of the hidden dock')
    wait_for(lambda: not session.dock_surfaces(), 'the surface they were loaded on being gone')
    session.reveal(Along(session, 'bottom'))
    state = session.until(lambda now: now['reveals'], 'its first frame')
    assert state['reveals'] == [[]], ('pictures missing at the first frame', state['reveals'])
    session.configure(size=1)


def coming_back(session, window, launcher):
    """Hidden, the dock has no surface and leaves its place to the window. Shown again, it has every picture at once."""
    # One app is without an icon, and shows a stand-in
    shown = dict(showLauncherIcon=True, launcherIcon=launcher, pinnedApps=APPS + [NO_ICON])
    back = session.configure(**shown)['view']['back']
    x, y = center(back)
    session.configure(displayMode='auto_hide', **shown)

    def hidden():
        session.move(session.width / 2, 200)
        session.until(lambda state: state['hidden'] and not state['shown'], 'the hidden dock')
        wait_for(lambda: not session.dock_surfaces(), 'its surface being gone')
    hidden()
    size = settled_size(session, window)
    for _ in range(2):
        before = session.clicks.stat().st_size
        for place in (y, back[1] + 2):
            session.click(x, place)
            wait_for(lambda: session.clicks.stat().st_size > before, f'the click at {x},{place} reaching the window')
            before = session.clicks.stat().st_size
        state = session.state()
        assert state['hidden'] and state['loaded'] and not state['view']['hovered'], state
        session.move(x, session.bottom)
        session.still(lambda now: not now['hidden'] and now['view']['hovered'])
        assert len(session.dock_surfaces()) == 1 and window_size(session, window) == size, (session.dock_surfaces(), size)
        hidden()
    state = session.state()
    assert state['reveals'] == [[], []], ('pictures missing at the first frame', state['reveals'])
    assert state['requests'] == [], ('pictures loaded again', state['requests'])
    session.configure()


def as_the_bar(session):
    """On the screen the dock's background is the bar's, whichever way the bar gets its opacity."""
    def color(picture, x, y):
        return tuple(channel.getpixel((round(x), round(y))) for channel in picture.channels)

    def compare(expected_equal, attached, **settings):
        dock = dict(DOCK, magnification=False, dockType='attached' if attached else 'floating', **settings.pop('dock', {}))
        bar = dict(barType='framed', position='top', edgeScrollingWorkspaces=False, **settings.pop('bar'))
        # Blur adds noise, so no two pixels would have to be the same
        session.ipc('configure', json.dumps(dict(settings, dock=dock, bar=bar, general=dict(enableBlurBehind=False))))
        if attached:
            reveal_panel(session, Along(session, 'bottom'))
        else:
            session.rest()
        back = session.still()['view']['back']
        seen = [None]

        def settled():
            picture = session.shot('opacity')
            # The dock's end, clear of its icons, the frame's side, and what is behind both
            colors = color(picture, back[0] + 4, back[1] + back[3] / 2), color(picture, 1, session.height / 2), color(picture, session.width / 2, session.height / 3)
            known, seen[0] = seen[0] == colors, colors
            return known and colors
        dock_color, bar_color, behind = wait_for(settled, 'settled colors')
        assert near(dock_color, bar_color, 1) == expected_equal, (settings, bar, dock, dock_color, bar_color)
        assert not near(bar_color, behind, 2), ('nothing to compare', bar_color, behind)
        if attached:
            session.move(session.width / 2, 200)
            session.until(lambda state: not state['open'], 'the panel closing')
        return bar_color
    for attached in (False, True):
        seen = {(dark, separate): compare(True, attached, colorSchemes=dict(darkMode=dark), ui=dict(panelBackgroundOpacity=.6), bar=dict(useSeparateOpacity=separate, backgroundOpacity=.9))
                for dark in (True, False) for separate in (False, True)}
        # A light theme makes the panels' opacity lower, and not the bar's own
        assert len({seen[True, False], seen[False, False], seen[True, True]}) == 3, seen
        compare(False, attached, colorSchemes=dict(darkMode=True), ui=dict(panelBackgroundOpacity=.6), bar=dict(useSeparateOpacity=False),
                dock=dict(useSeparateOpacity=True, backgroundOpacity=.3))
    session.configure(general=dict(enableBlurBehind=True), ui=dict(panelBackgroundOpacity=.55))


def edge_click_hidden(session):
    """Reveal at the edge and click without leaving the last pixel row."""
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, displayMode='auto_hide'))))
    session.until(lambda state: state['hidden'], 'the hidden dock')
    x = session.width / 2 + ICON * 1.2
    session.move(x, session.bottom)
    session.still(lambda state: not state['hidden'] and state['view'] and state['view']['icon'] == APPS[3])
    session.expect_start(APPS[3], lambda: session.click(x, session.bottom))
    session.move(session.width / 2, 200)
    session.until(lambda state: state['hidden'] and not state['shown'], 'the dock hiding')


def reserving(session, position, bar_types=('simple', 'framed', 'floating')):
    """A dock that doesn't hide takes its row from a window and nothing else. One that hides takes nothing."""
    axis = Along(session, position)
    slack = 0 if session.scale == 1 else 1
    along = 'top' if axis.vertical else 'left'
    # The bar's shadow would fall on the window
    general = dict(enableShadows=False)
    for bar in [dict(barType=kind, position=place) for kind in bar_types for place in dict.fromkeys(('bottom' if position == 'top' else 'top', along, position))]:
        # As when the shell starts: first the bar, then the dock
        session.configure(position, monitors=['none'], bar=bar, general=general)
        wait_for(lambda: not session.dock_surfaces(), 'a screen without a dock')
        free = session.settled_rect()
        beside = axis.without_row(free, ROW)

        def takes(expected, what):
            try:
                wait_for(lambda: near(session.window_rect(), expected, slack), what)
            except AssertionError:
                raise AssertionError((what, position, bar, 'free', free, 'expected', expected, 'got', session.window_rect()))
        for mode in STAYING:
            session.resting = state = session.configure(position, bar=bar, general=general, displayMode=mode)
            takes(beside, f'the row of a dock with {mode}')
            session.hover(APPS[2])
            session.drawn(session.view()['icons'], 2 + slack)
            assert near(session.window_rect(), beside, slack), ('magnifying moved a window', position, bar, mode)
            if bar['position'] != position:
                place = axis.point(center(icon_of(session.resting, APPS[2]))[1 if axis.vertical else 0], 0)
                session.expect_start(APPS[2], lambda: session.click(*place))
        session.configure(position, bar=bar, general=general, displayMode='auto_hide')
        takes(free, 'the row being given back')
        shown = session.reveal(axis)
        session.drawn(session.view()['icons'], 2 + slack)
        assert near(session.window_rect(), free, slack), ('a revealed dock moved a window', position, bar)
        if bar['barType'] == 'simple':
            # Where the dock is along the edge doesn't depend on whether it hides
            assert abs(axis.start(shown['view']['back']) + axis.length(shown['view']['back']) / 2 - axis.start(state['view']['back']) - axis.length(state['view']['back']) / 2) <= 1, (shown['view'], state['view'])
    session.configure(general=dict(enableShadows=True))


def empty(session):
    """A dock without anything in it has no surface, so it reserves nothing. Its first app brings it."""
    session.configure(pinnedApps=[])
    wait_for(lambda: not session.dock_surfaces(), 'no surface for an empty dock')
    window = session.spawn(APPS[0])
    session.until(lambda state: state['view'] and len(state['view']['icons']) == 1, 'the dock of one app')
    assert len(session.dock_surfaces()) == 1, session.dock_surfaces()
    session.close(window)
    wait_for(lambda: not session.dock_surfaces(), 'no surface for a dock that is empty again')
    session.configure()


def holding(session):
    """Press and hold opens the menu; what the pointer does until the release does nothing."""
    session.resting = session.configure()
    starts = session.starts()
    session.hover(APPS[1])
    session.button(1)
    session.until(lambda state: state['menu'], 'the menu of a held icon')
    for app in APPS[2:4]:
        session.point_at(app)
    session.still(lambda state: state['menu'] and not state['view']['dragging'])
    session.button(0)
    state = session.still(lambda now: now['menu'])
    assert state['pins'] == APPS and session.starts() == starts, (state['pins'], session.starts())
    session.move(session.width / 2, session.height / 2)
    session.until(lambda now: now['menu'] is None, 'the menu closing by itself')
    # Neither the next click nor the next drag is spoilt
    session.expect_start(APPS[1], lambda: session.click(*center(icon_of(session.resting, APPS[1]))))
    dragging(session, 'bottom')


def running_marks(session):
    """Each style marks an app with several windows between its icon and the edge."""
    windows = [session.spawn(APPS[1]) for _ in range(3)]
    for position in ('bottom', 'left'):
        axis = Along(session, position)
        for style in ('single', 'dots', 'number'):
            state = session.configure(position, groupApps=True, groupIndicatorStyle=style, inactiveIndicators=True)
            icon = next(icon for icon in state['view']['icons'] if icon['app'] == APPS[1])
            mark, back = icon['mark'], state['view']['back']
            assert (mark['style'], mark['windows'], mark['focused']) == (style, 3, 2), mark
            assert abs(axis.start(mark['rect']) + axis.length(mark['rect']) / 2 - axis.start(icon['rect']) - ICON / 2) <= 1, (mark, icon)
            assert axis.distance(mark['rect']) >= axis.distance(back), (mark, back)
            middle = axis.distance(mark['rect']) + axis.depth(mark['rect']) / 2
            assert middle < axis.distance(icon['rect']) + ICON / 4, (mark, icon)
            assert all(other['mark'] is None for other in state['view']['icons'] if other['app'] != APPS[1])
    # Only the app in front keeps its color
    session.configure(groupApps=True, colorizeIcons=True)

    def colored():
        picture = session.shot('colorized')
        return [app for app, color in zip(APPS, COLORS) if picture.extent(color)[2] >= ICON - 2]
    wait_for(lambda: colored() == APPS[1:2], 'the colorized icons')
    for window in windows:
        session.close(window)
    wait_for(lambda: colored() == [], 'every icon colorized')
    session.configure()


def scaled(session):
    """The same on a scaled screen: places, pixels, the edge."""
    for scale in (1.5, 2):
        session.set_scale(scale)
        for position in ('bottom', 'left'):
            magnifying(session, position)
            edge_click(session, position)
        sweeping(session, 'bottom')
        edge_click_hidden(session)
        session.configure()
    session.set_scale(1)
    session.configure()


def window_list(session):
    windows = [session.spawn(APPS[1]), session.spawn(APPS[1])]
    session.resting = session.configure(groupApps=True, groupClickAction='list')
    session.hover(APPS[1])
    session.click(*center(icon_of(session.resting, APPS[1])))
    state = session.until(lambda now: now['menu'], 'the window list')
    assert state['menu'] == [APPS[1]] * 2, state['menu']
    session.click(*center(icon_of(session.resting, APPS[1])))
    session.until(lambda now: now['menu'] is None, 'a second click closing the list')
    # The other choice shows one window after the other
    session.resting = session.configure(groupApps=True)
    shown = []
    for _ in range(3):
        session.hover(APPS[1])
        before = (session.niri('focused-window') or {}).get('id')
        session.click(*center(icon_of(session.resting, APPS[1])))
        shown.append(wait_for(lambda: (lambda now: now if now != before else None)((session.niri('focused-window') or {}).get('id')), 'the next window'))
    assert set(shown) == set(windows) and shown[0] == shown[2] != shown[1], shown
    # Middle-click closes the one in front
    session.click(*center(icon_of(session.resting, APPS[1])), 274)
    wait_for(lambda: all(other['id'] != shown[2] for other in session.niri('windows')), 'middle-click closing a window')
    session.close(shown[1])
    session.rest()


def groups(session):
    """Launcher and divider are entries: they take part in the layout and stay in place."""
    other = session.spawn('dock-test-other')
    session.resting = state = session.configure(showLauncherIcon=True, launcherPosition='start')
    assert state['view']['kinds'] == ['launcher'] + ['app'] * 5 + ['divider', 'app'], state['view']['kinds']
    session.move(*center(icon_of(state, APPS[4])))
    session.button(1)
    session.move(*center(icon_of(state, 'dock-test-other')))
    session.move(center(icon_of(state, 'dock-test-other'))[0] + 60, center(icon_of(state, APPS[4]))[1])
    held = session.still(lambda now: now['view']['dragging'])
    session.button(0)
    session.still(lambda now: not now['view']['dragging'])
    assert held['pins'] == APPS and session.state()['pins'] == APPS, 'a drag left its group'
    session.resting = session.rest()
    assert session.open_menu(*center(icon_of(session.resting, '')))['menu'] == ['Dock settings', 'Launcher settings'], session.last['menu']
    session.choose('Launcher settings')
    session.until(lambda now: now['settings'], "the launcher's settings page")
    session.ipc('closeSettings')
    session.until(lambda now: not now['settings'], 'the settings page closing')
    session.close(other)
    session.rest()


def fitting(session, position):
    """Forty apps shrink until they fit, magnified too, and each can be reached. Fewer are large again.

    The theme has no icon for most of them, and may have no stand-in either.
    """
    axis = Along(session, position)
    edge = session.height if axis.vertical else session.width
    many = APPS + [NO_ICON] + [f'dock-many-{number}' for number in range(34)]
    session.resting = state = session.configure(position, pinnedApps=many)
    sizes = {icon['rect'][2] for icon in state['view']['icons']}
    assert len(state['view']['icons']) == 40 and len(sizes) == 1 and max(sizes) < ICON, sizes
    wait_for(lambda: (lambda picture: not any(picture.empty(icon['rect']) for icon in state['view']['icons'][len(APPS):]))(session.shot('many')),
             'something in every slot')
    for app in (many[0], many[20], many[39]):
        back = session.hover(app)['back']
        assert axis.start(back) >= 0 and axis.start(back) + axis.length(back) <= edge and axis.length(back) <= edge * 0.8, back
    session.rest()
    assert {icon['rect'][2] for icon in session.configure(position)['view']['icons']} == {ICON}, session.last['view']['icons']


def without_animations(session):
    session.resting = session.configure(general=dict(animationDisabled=True))
    session.hover(APPS[2])
    session.rest()
    assert session.view()['amount'] == 0
    session.configure(general=dict(animationDisabled=False), magnification=False)
    session.resting = session.state()
    session.point_at(APPS[2])
    view = session.still(lambda state: state['view']['icon'] == APPS[2])['view']
    assert view['amount'] == 0 and view['back'] == session.resting['view']['back'] and view['label'], view
    session.configure()


def edge_ownership(session):
    """Edge scrolling keeps what the dock doesn't cover."""
    framed = dict(barType='framed', edgeScrollingWorkspaces=True, edgeScrollingColumns=False)
    state = session.resting = session.configure(bar=framed)
    back = state['view']['back']
    assert [state['owned'][key] for key in ('x', 'width')] == [back[0], back[2]], (state['owned'], back)
    session.move(back[0] - 40, session.bottom)
    session.until(lambda now: now['zone'] == 'bottom', 'edge scrolling beside the dock')
    session.move(session.width / 2, session.bottom)
    session.until(lambda now: now['zone'] == '' and now['view']['icon'] == APPS[2], 'the dock taking its part of the edge')
    session.configure(bar=dict(framed, edgeScrollingWorkspaces=False))


def beside_bar(session):
    """On the bar's own edge the dock starts where the bar ends, and so does its input, whether it hides or not."""
    axis = Along(session, 'top')
    free = axis.distance(session.configure('top')['view']['back'])
    session.resting = session.configure('top', bar=dict(position='top'))
    icon = icon_of(session.resting, APPS[3])
    bar = axis.distance(session.resting['view']['back']) - free
    assert bar > 0, session.resting['view']['back']
    along = axis.start(icon) + ICON // 2

    def on_the_bar(place):
        session.move(*axis.point(along, bar))
        session.until(lambda state: state['view']['hovered'], 'the pointer on the dock')
        session.move(*axis.point(along, place))
        session.until(lambda state: not state['view']['hovered'], 'the pointer on the bar')
    # A row begins a pixel under the bar, for the borders of windows
    for mode, last in (('always_visible', bar - 2), ('auto_hide', bar - 1)):
        # The bar's own row is new here, and has to be the one at the edge
        session.configure('top', displayMode=mode)
        session.configure('top', bar=dict(position='top'), displayMode=mode)
        session.while_shown(axis, lambda: on_the_bar(last))
        session.reveal(axis)
        session.move(*axis.point(along, bar))
        session.still(lambda state: state['view']['icon'] == APPS[3] and state['view']['amount'] == 1)
        session.drawn(session.view()['icons'], 2)
    session.configure()


def beside_unreserving_bar(session, position, stays='always_visible', bar_types=('simple', 'framed', 'floating'),
                           modes=('non_exclusive', 'auto_hide', 'always_visible')):
    """A dock that doesn't hide stays clear of a bar on its own edge, and windows of both, whether the bar reserves space or not."""
    axis = Along(session, position)
    middle = (session.height if axis.vertical else session.width) / 2
    session.ipc('barButton', f'"{session.work}/start" bar-button')

    def far(rect):
        return axis.distance(rect) + axis.depth(rect)
    for kind in bar_types:
        def configure(mode, **dock):
            # Shadows would color the window
            bar = dict(barType=kind, position=position, displayMode=mode, hideOnOverview=True)
            return session.configure(position, bar=bar, general=dict(enableShadows=False), **dock)

        def placed(what, distance, reserved, slack=0):
            """The dock is drawn this far from the edge, says so, and a window ends beside its row."""
            state = session.still(lambda now: now['view'] and not now['held'])
            back, owned = state['view']['back'], [state['owned'][key] for key in ('x', 'y', 'width', 'height')]
            assert abs(axis.distance(back) - distance - FLOATING_GAP - 1) <= slack, (what, position, kind, 'dock', back, 'from', distance)
            session.drawn(state['view']['icons'], slack)
            assert far(owned) == far(back) and axis.distance(owned) == distance, (what, position, kind, 'published', owned, 'dock', back)
            # On this side alone: a frame that reserves takes some of the others
            seen = []

            def ends_there():
                seen[:] = [session.window_rect()]
                return axis.distance(seen[0]) == free + reserved
            try:
                wait_for(ends_there, 'the window making room')
            except AssertionError:
                raise AssertionError((what, position, kind, 'window', seen[0], 'expected at', free, '+', reserved))
            return state
        # Where a window ends with neither
        configure('non_exclusive', monitors=['none'])
        session.ipc('turnBars', 'off')
        wait_for(lambda: not session.dock_surfaces(), 'a screen without a dock')
        session.until(lambda state: not state['bar']['shown'], 'a screen without a bar')
        free = axis.distance(session.settled_rect())
        session.ipc('turnBars', 'on')
        # As the user switches them, with the same dock
        for mode in modes:
            configure(mode, displayMode=stays)
            bar = far(session.state()['bar']['rect'])
            # A row begins a pixel under a bar that has one too
            inset = mode == 'always_visible'
            state = placed(mode, bar, bar + ROW - inset, inset)
            icon = icon_of(state, APPS[2])
            if mode == 'auto_hide':
                assert not state['bar']['shown'], state['bar']
                # The last pixel is the bar's, below the dock as well
                session.move(*axis.point(middle, 0))
            # A bar that comes back has a new surface, which takes its size later
            state = session.still(lambda now: now['bar']['shown'] and now['bar']['button'] and far(now['bar']['rect']) == bar)
            assert far(state['bar']['rect']) <= axis.distance(state['view']['back']), ('the bar is over the dock', mode, state['bar'], state['view']['back'])
            session.expect_start('bar-button', lambda: session.click(*center(state['bar']['button'])))
            session.expect_start(APPS[2], lambda: session.click(*center(icon)))
            session.rest()
            placed(mode + ' again', bar, bar + ROW - inset, inset)
            # The overview hides the bar, and nothing moves for that
            session.action('open-overview')
            session.until(lambda now: not now['bar']['shown'], 'the bar hidden by the overview')
            session.drawn(session.still()['view']['icons'], inset)
            session.action('close-overview')
            session.until(lambda now: now['bar']['shown'] or mode == 'auto_hide', 'the bar back from the overview')
            placed('after the overview', bar, bar + ROW - inset, inset)
            session.ipc('turnBars', 'off')
            session.until(lambda now: not now['bar']['shown'], 'the bar turned off')
            if mode == 'auto_hide':
                placed('hidden by command', bar, bar + ROW)
            else:
                placed('without the bar', 0, ROW)
            session.ipc('turnBars', 'on')
            placed('with the bar again', bar, bar + ROW - inset, inset)
    session.ipc('barButton', '')
    session.configure(general=dict(enableShadows=True), bar=dict(displayMode='always_visible', hideOnOverview=False))


def own_menu(session, position):
    """The dock's menu opens beside the divider and the icons, and its switches work at once."""
    axis = Along(session, position)
    window = session.spawn('dock-test-other')
    session.action('maximize-column')
    session.resting = state = session.configure(position)
    beside = settled_size(session, window)
    without_dock = [size + ROW * (index == (0 if axis.vertical else 1)) for index, size in enumerate(beside)]
    assert state['view']['kinds'] == ['app'] * 5 + ['divider', 'app'], state['view']['kinds']
    back, first, last = (state['view']['back'], icon_of(state, APPS[0]), icon_of(state, 'dock-test-other'))
    distance = axis.distance(back) + axis.depth(back) / 2
    divider = axis.point((axis.start(icon_of(state, APPS[4])) + ICON + axis.start(last)) / 2, distance)
    before, after = axis.point(axis.start(back) + 3, distance), axis.point(axis.start(back) + axis.length(back) - 3, distance)

    def items(hiding, magnification):
        return [f'Turn hiding {hiding}', f'Turn magnification {magnification}', 'Dock settings']

    state = session.open_menu(*divider)
    assert state['menu'] == items('on', 'off') and state['choices']['at'] == 'divider', (state['menu'], state['choices'])
    menu = state['choices']['rect']
    assert axis.distance(menu) >= axis.distance(back) + axis.depth(back), ('the menu covers the dock', menu, back)
    assert abs(axis.start(menu) + axis.length(menu) / 2 - divider[1 if axis.vertical else 0]) <= 2, (menu, divider)
    # A left click there closes it, and the dock magnifies again
    session.click(*divider)
    session.until(lambda now: now['menu'] is None and now['view']['amount'] == 1, 'the menu closing and the icons growing again')
    # At rest the padding is where it was measured
    for place, app in ((before, APPS[0]), (after, 'dock-test-other')):
        session.rest()
        state = session.open_menu(*place)
        assert state['menu'] == items('on', 'off') and icon_named(state, state['choices']['at'])['app'] == app, (state['menu'], state['choices'])
    # The icon has a menu of its own; the one takes the place of the other
    state = session.open_menu(*center(last))
    assert state['menu'][:3] == ['Focus', 'Keep in Dock', 'Close'], state['menu']
    state = session.open_menu(*after)
    assert state['menu'] == items('on', 'off'), state['menu']

    session.choose('Turn magnification off')
    session.point_at(APPS[2])
    view = session.still(lambda now: now['view']['icon'] == APPS[2] and now['view']['label'])['view']
    assert view['amount'] == 0 and view['back'] == back, view
    wait_for(lambda: session.stored('magnification') is False, 'magnification being stored')
    session.rest()
    # However slowly
    assert session.open_menu(*divider, held=1.2)['menu'] == items('on', 'on')
    session.choose('Turn magnification on')
    session.hover(APPS[2])
    wait_for(lambda: session.stored('magnification') is not False, 'magnification being stored')
    session.rest()

    session.open_menu(*divider)
    session.choose('Turn hiding on')
    session.until(lambda now: now['hidden'] and not now['shown'], 'the dock hiding by itself')
    wait_for(lambda: session.stored('displayMode') in (None, 'auto_hide'), 'the mode being stored')
    wait_for(lambda: window_size(session, window) == without_dock, 'the window getting the row')
    session.move(*axis.point(axis.start(first) + ICON / 2, 0))
    session.still(lambda now: not now['hidden'] and now['view'] and now['view']['icon'] == APPS[0] and now['view']['amount'] == 1)
    # A menu holds it; after any choice it hides again, as the pointer isn't on it
    session.open_menu(*center(last))
    session.choose('Keep in Dock')
    session.until(lambda now: now['hidden'] and not now['shown'], 'the dock hiding after a choice')
    assert session.state()['pins'] == APPS + ['dock-test-other']
    session.move(*axis.point(axis.start(first) + ICON / 2, 0))
    session.still(lambda now: not now['hidden'] and now['view'] and now['view']['icon'] and now['view']['amount'] == 1)
    # No divider any more, so beside the icons
    state = session.still()
    back = state['view']['back']
    state = session.open_menu(*axis.point(axis.start(back) + 3, distance))
    assert state['menu'] == items('off', 'off'), state['menu']
    assert window_size(session, window) == without_dock, 'a revealed dock resized a window'
    session.choose('Turn hiding off')
    wait_for(lambda: window_size(session, window) == beside, 'the window making room')
    wait_for(lambda: session.stored('displayMode') == 'always_visible', 'the mode being stored')
    time.sleep(1.5)
    state = session.state()
    assert not state['hidden'] and state['view'] and state['events'][-1] == 'shown', state['events']
    session.close(window)
    session.configure()


def window_size(session, window):
    return next(other for other in session.niri('windows') if other['id'] == window)['layout']['window_size']


def settled_size(session, window):
    seen = [None]

    def same():
        now = window_size(session, window)
        known, seen[0] = seen[0] == now, now
        return known and now
    return wait_for(same, 'a settled window')


def icon_named(state, name):
    return next(icon for icon in state['view']['icons'] if icon['id'] == name)


def app_menu(session):
    """What an app's menu does, and the dock being its normal self after each choice."""
    windows = [session.spawn(APPS[3]) for _ in range(2)]
    other = session.spawn('dock-test-other')
    session.resting = session.configure(pinnedApps=APPS[:3], groupApps=True)

    def normal():
        session.hover(APPS[0])
        session.resting = session.rest()

    def focused():
        return (session.niri('focused-window') or {}).get('id')
    session.action('focus-window', '--id', str(windows[0]))
    wait_for(lambda: focused() == windows[0], 'the first window in front')
    session.action('focus-window', '--id', str(other))
    wait_for(lambda: focused() == other, 'another app in front')
    state = session.open_menu(*center(icon_of(session.resting, APPS[3])))
    assert state['menu'] == [APPS[3]] * 2 + ['', 'Focus', 'Keep in Dock', 'Close all'], state['menu']
    session.choose('Focus')
    wait_for(lambda: focused() == windows[0], 'the window used last in front')
    normal()
    session.open_menu(*center(icon_of(session.resting, APPS[3])))
    session.choose('Keep in Dock')
    session.until(lambda now: now['pins'] == APPS[:4], 'the app being kept')
    normal()
    session.open_menu(*center(icon_of(session.resting, APPS[3])))
    session.choose('Remove from Dock')
    session.until(lambda now: now['pins'] == APPS[:3], 'the app no longer being kept')
    normal()
    session.open_menu(*center(icon_of(session.resting, APPS[3])))
    session.choose('Close all')
    wait_for(lambda: [found['id'] for found in session.niri('windows')] == [other], 'its windows closing')
    normal()
    # One that isn't running leaves with its icon, and the menu with it
    assert session.open_menu(*center(icon_of(session.resting, APPS[1])))['menu'] == ['Remove from Dock', 'Add separator']
    session.choose('Remove from Dock')
    session.until(lambda now: now['pins'] == [APPS[0], APPS[2]] and len(now['view']['icons']) == 3, 'the icon leaving')
    normal()
    session.close(other)
    session.configure()


def reveal_panel(session, axis):
    """The pointer at the screen edge opens the panel, and stays on it."""
    session.move(session.width / 2, session.height / 2)
    session.until(lambda state: not state['open'], 'the closed panel')
    middle = (session.height if axis.vertical else session.width) / 2
    session.move(*axis.point(middle, 0))
    session.until(lambda state: state['open'] and state['view'], 'the panel')
    session.move(*axis.point(middle, 29))
    session.resting = session.still(lambda state: state['view']['hovered'])


def attached(session):
    """The attached dock: no magnification, a tooltip, the same clicks and drags."""
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, dockType='attached'), bar=dict(barType='framed'))))
    reveal_panel(session, Along(session, 'bottom'))
    # The icon met while the panel was still opening gets its tooltip too
    session.until(lambda now: now['view']['tip'] == 'Dock Test 2', 'the tooltip of the first icon')
    session.point_at(APPS[1])
    state = session.still(lambda now: now['view']['tip'] == 'Dock Test 1')
    assert state['view']['amount'] == 0 and state['view']['label'] is None and state['view']['back'] == session.resting['view']['back']
    session.expect_start(APPS[1], lambda: session.click(*center(icon_of(session.resting, APPS[1]))))
    session.button(1)
    for app in (APPS[2], APPS[3]):
        session.move(*center(icon_of(session.resting, app)))
    session.until(lambda now: now['view']['dragging'], 'the drag')
    session.button(0)
    wanted = [APPS[0], APPS[2], APPS[3], APPS[1], APPS[4]]
    session.until(lambda now: now['pins'] == wanted, 'the new order')
    session.click(*center(icon_of(session.resting, APPS[0])), 273)
    session.until(lambda now: now['menu'], 'the menu')
    session.move(session.width / 2, 200)
    session.until(lambda now: not now['open'] and now['menu'] is None, 'the panel closing by itself')


def attached_menu(session):
    """Its own menu has only the settings. It holds the panel open, and opens the settings page."""
    window = session.spawn(APPS[4])
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, dockType='attached', pinnedApps=APPS[:3]), bar=dict(barType='framed'))))
    axis = Along(session, 'bottom')
    reveal_panel(session, axis)
    rest = session.resting
    along = (axis.start(icon_of(rest, APPS[2])) + ICON + axis.start(icon_of(rest, APPS[4]))) / 2
    divider = along, center(icon_of(rest, APPS[2]))[1]
    session.open_menu(*divider)
    session.move(*center(icon_of(rest, APPS[0])))
    state = session.still(lambda now: now['view']['hovered'])
    assert state['menu'] == ['Dock settings'] and state['open'] and state['view']['tip'] == '', state
    session.click(*divider)
    session.until(lambda now: now['menu'] is None, 'a left click closing the menu')
    session.point_at(APPS[1])
    session.until(lambda now: now['view']['tip'] == 'Dock Test 1', 'the tooltip after the menu')
    session.open_menu(*divider)
    session.move(session.width / 2, 200)
    session.until(lambda now: not now['open'] and now['menu'] is None, 'the panel closing after its menu')
    reveal_panel(session, axis)
    session.open_menu(*divider)
    session.choose('Dock settings')
    session.until(lambda now: now['settings'], 'the settings page')
    session.ipc('closeSettings')
    session.until(lambda now: not now['settings'], 'the settings page closing')
    session.close(window)
    session.configure()


def attached_drags(session, position):
    """Keeping, removing and starting, inside the panel."""
    axis = Along(session, position)
    session.may_open.unlink(missing_ok=True)
    window = session.spawn(APPS[4])
    kept = [SLOW] + APPS[1:3]
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, dockType='attached', position=position, pinnedApps=kept), bar=dict(barType='framed'))))
    reveal_panel(session, axis)
    drag = Drag(session, axis, APPS[4], session.still())
    drag.over(APPS[1])
    wanted = [SLOW, APPS[4], APPS[1], APPS[2]]
    state, icon = drag.held(lambda now: order(axis, now) == wanted)
    assert state['view']['drawnKinds'] == ['app'] * 4 + ['closed'] and inside_area(state, icon), state['view']
    drag.release(wanted)
    size = session.view()['area']
    drag = Drag(session, axis, APPS[4], session.still())
    drag.out()
    state, icon = drag.held(lambda now: now['view']['tip'] == 'Remove from Dock')
    assert icon['opacity'] == .5 and inside_area(state, icon) and state['view']['area'] == size and state['open'], (icon, state['view'])

    # There is no room for it outside, so its gap stays open and follows the pointer
    def clear_of_others(state, icon):
        start, end = axis.start(icon['rect']), axis.start(icon['rect']) + axis.length(icon['rect'])
        return all(axis.start(other['rect']) >= end or axis.start(other['rect']) + axis.length(other['rect']) <= start
                   for other in state['view']['icons'] if other['app'] != icon['app'])
    assert order(axis, state) == wanted and clear_of_others(state, icon), state['view']
    drag.out(app=APPS[1])
    state, icon = drag.held(lambda now: order(axis, now) == [SLOW, APPS[1], APPS[4], APPS[2]])
    assert state['view']['tip'] == 'Remove from Dock' and icon['opacity'] == .5 and clear_of_others(state, icon), state['view']
    drag.over(APPS[4])
    state, icon = drag.held(lambda now: now['view']['tip'] == '' and next(other for other in now['view']['icons'] if other['app'] == APPS[4])['opacity'] == 1)
    drag.out()
    drag.held(lambda now: now['view']['tip'] == 'Remove from Dock')
    state = drag.release(kept)
    assert order(axis, state) == kept + [APPS[4]] and state['view']['kinds'][3] == 'divider' and state['view']['tip'] == '', state['view']
    session.click(*center(icon_of(state, SLOW)))
    state = session.until(lambda now: now['view']['icons'][0]['jump'] > .8, 'the bounce in the panel')
    assert inside_area(state, state['view']['icons'][0]), (state['view']['area'], state['view']['icons'][0])
    session.point_at(APPS[1])
    session.until(lambda now: now['view']['tip'] == 'Dock Test 1', "the neighbour's tooltip")
    session.point_at(SLOW)
    state = session.until(lambda now: now['view']['icon'] == SLOW and now['view']['icons'][0]['jump'] > .8 and now['view']['tip'] == '', 'the bounce without a tooltip')
    assert state['view']['starting'] == [SLOW], state['view']['starting']
    known = {other['id'] for other in session.niri('windows')}
    session.may_open.touch()
    session.until(lambda now: now['view']['starting'] == [] and now['view']['icons'][0]['jump'] == 0 and now['view']['tip'], 'the icon coming to rest under its tooltip')
    for other in session.niri('windows'):
        if other['id'] not in known:
            session.close(other['id'])
    session.close(window)
    session.configure()


def attached_separators(session, position):
    """The same lines inside the panel."""
    axis, line = Along(session, position), 'separator:1'
    window = session.spawn(APPS[4])
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, dockType='attached', position=position, pinnedApps=[APPS[0], line, APPS[1]]), bar=dict(barType='framed'))))
    reveal_panel(session, axis)
    drag = Drag(session, axis, line, session.still(), beside=-6)
    drag.over(APPS[4])
    wanted = [APPS[0], APPS[1], line]
    state, held = drag.held(lambda now: now['view']['drawnKinds'] == ['app', 'app', 'separator', 'closed', 'app'])
    assert inside_area(state, held), (state['view']['area'], held)
    drag.release(wanted)
    drag = Drag(session, axis, APPS[0], session.still())
    drag.over(line)
    wanted = [APPS[1], line, APPS[0]]
    drag.held(lambda now: order(axis, now) == wanted + APPS[4:])
    drag.release(wanted)
    drag = Drag(session, axis, line, session.still())
    drag.out()
    state, held = drag.held(lambda now: now['view']['tip'] == 'Remove separator')
    assert held['opacity'] == .5 and held['seen'] and inside_area(state, held) and state['open'], (held, state['view'])
    drag.release([APPS[1], APPS[0]])
    state = session.still()
    session.open_menu(*center(icon_of(state, APPS[1])))
    session.choose('Add separator')
    state = session.still(lambda now: now['pins'] == [APPS[1], line, APPS[0]] and line in order(axis, now))
    assert session.open_menu(*center(icon_of(state, line)))['menu'] == ['Remove separator', 'Dock settings']
    session.choose('Remove separator')
    session.until(lambda now: now['pins'] == [APPS[1], APPS[0]], 'the separator being gone')
    session.close(window)
    session.configure()


def inside(shell, work):
    session = Session(shell, work)
    try:
        session.configure()
        for position in POSITIONS:
            magnifying(session, position)
            session.passed(f'{position}: icons grow around the pointer, away from the edge, and the surface keeps its size')
            sweeping(session, position)
            session.passed(f'{position}: small steps meet each icon once, in order')
            edge_click(session, position)
            session.passed(f'{position}: the last pixel at the edge magnifies and clicks')
            dragging(session, position)
            session.passed(f'{position}: a drag reorders')
            staying_whole(session, position)
            session.passed(f'{position}: an icon dragged away stays whole, without labels and magnification too')
            keeping_and_removing(session, position)
            session.passed(f'{position}: a drag keeps a running app, removes a kept one, and out and back cancels')
        for position in ('bottom', 'left'):
            starting(session, position)
            session.passed(f'{position}: a started app bounces until its own window opens, and is started once')
            separators(session, position)
            session.passed(f'{position}: separators are added, dragged past apps and the divider, passed by apps, and removed')
            own_menu(session, position)
            session.passed(f'{position}: a right-click beside the icons opens the dock\'s menu, whose switches work at once')
        empty(session)
        session.passed('an empty dock takes nothing')
        first_reveal(session)
        session.passed('the first reveal has every picture, a stand-in too')
        window = session.spawn('dock-test-window', sys.executable, '-c', CLICKS, session.clicks)
        session.action('maximize-column')
        wait_for(session.clicks.exists, 'the window listening')
        click_through(session)
        session.passed('clicks beside a revealed dock and above its resting icons reach the window underneath')
        for position in POSITIONS:
            reserving(session, position)
            session.passed(f'{position}: a dock that doesn\'t hide takes its row at rest and magnified, beside every bar, and one that hides takes nothing')
        for position in ('bottom', 'left'):
            beside_unreserving_bar(session, position)
            session.passed(f'{position}: it stays clear of a bar that reserves nothing, and each gets its clicks')
        beside_unreserving_bar(session, 'bottom', 'exclusive', ('simple',))
        session.passed('a stored exclusive does as well')
        for scale in (1, 1.5, 2):
            session.set_scale(scale)
            for launcher in ('', 'star'):
                coming_back(session, window, launcher)
        session.set_scale(1)
        session.passed('a hidden dock is out of the way, and comes back with every picture, at scale 1.5 and 2 too')
        session.configure()
        session.set_scale(1.5)
        click_through(session)
        reserving(session, 'bottom', ('simple', 'framed'))
        session.set_scale(1)
        session.passed('and all of that on a screen at scale 1.5')
        session.close(window)
        for name, case in (('press and hold opens the menu and nothing else', holding),
                           ('running marks sit between icon and edge, and colorizing spares the app in front', running_marks),
                           ('at scale 1.5 and 2 icons are drawn to the pixel, and the edge is the dock\'s', scaled),
                           ('icons survive windows opening and closing', surviving),
                           ('auto-hide reveals, stays while held, and hides', auto_hide),
                           ('a grouped app lists, cycles and closes its windows', window_list),
                           ('an app\'s menu does what it says, and the dock is itself again after it', app_menu),
                           ('launcher and divider stay in place, and a drag in its group', groups),
                           ('forty apps shrink to fit', lambda session: fitting(session, 'bottom')),
                           ('and along a short edge', lambda session: fitting(session, 'left')),
                           ('animations off and magnification off end in the right state', without_animations),
                           ('edge scrolling keeps the rest of the edge', edge_ownership),
                           ('a bar on the same edge keeps its own room, beside a dock that hides as well', beside_bar),
                           ('both docks are as translucent as the bar, in both of its modes and themes', as_the_bar),
                           ('the attached dock names, clicks, drags and closes', attached),
                           ('its own menu has the settings alone', attached_menu),
                           ('attached at the bottom, a drag keeps and removes', lambda session: attached_drags(session, 'bottom')),
                           ('attached on the left too', lambda session: attached_drags(session, 'left')),
                           ('attached at the bottom, separators move and leave', lambda session: attached_separators(session, 'bottom')),
                           ('and on the left', lambda session: attached_separators(session, 'left'))):
            case(session)
            session.passed(name)
        print('DOCK_POINTER: PASS', flush=True)
    except AssertionError:
        session.keep_evidence()
        raise
    finally:
        session.stop()


def write_apps(work, data):
    """Each app writes down its name when it starts."""
    icons = data / 'icons/hicolor/scalable/apps'
    applications = data / 'applications'
    icons.mkdir(parents=True)
    applications.mkdir()
    program = work / 'start'
    program.write_text(f'#!/bin/sh\necho "$1" >> "{work}/started.log"\n')
    program.chmod(0o755)
    for app, color in [*zip(APPS, COLORS), (SLOW, SLOW_COLOR)]:
        (icons / f'{app}.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
                                          f'<rect width="64" height="64" fill="rgb{color}"/></svg>')
    slow = work / 'start-slowly'
    slow.write_text(f'#!/bin/sh\n"{program}" {SLOW}\nwhile [ ! -e "{work}/may-open" ] && [ -e "{work}/shell" ]; do sleep .05; done\n'
                    f'exec foot --app-id={SLOW} sleep 900\n')
    slow.chmod(0o755)
    (applications / f'{SLOW}.desktop').write_text('[Desktop Entry]\nType=Application\nName=Slow App\n'
                                                  f'Exec="{slow}"\nIcon={SLOW}\n')
    for number, app in enumerate(APPS):
        (applications / f'{app}.desktop').write_text(f'[Desktop Entry]\nType=Application\nName=Dock Test {number}\n'
                                                     f'Exec="{program}" {app}\nIcon={app}\n')
    (applications / f'{NO_ICON}.desktop').write_text('[Desktop Entry]\nType=Application\nName=No Icon\n'
                                                     f'Exec="{program}" {NO_ICON}\nIcon={NO_ICON}-icon\n')


def own_niri_config(named, env):
    """The configuration niri has to get back: the one named, else the user's.

    Raises FileNotFoundError when it isn't there. One that is named is never replaced by another.
    """
    named = named or env.get('NIRI_CONFIG')
    config = Path(named) if named else Path(env.get('XDG_CONFIG_HOME') or Path(env['HOME'], '.config'), 'niri/config.kdl')
    if not config.is_file():
        raise FileNotFoundError(f'no niri configuration to restore afterwards at {config}; name it with --niri-config')
    return config.absolute()


def restore(scales, config, run=run):
    """Gives niri each output's scale and its own configuration back.

    Each is attempted, whatever happened to the others. Returns what failed.
    """
    commands = [['niri', 'msg', 'output', name, 'scale', str(scale)] for name, scale in scales.items()]
    commands.append(['niri', 'msg', 'action', 'load-config-file', '--path', str(config)])
    failures = []
    for command in commands:
        try:
            run(command)
        except (subprocess.SubprocessError, OSError) as error:
            failures.append(f"{' '.join(command)}: {(getattr(error, 'stderr', None) or str(error)).strip()}")
    return failures


def main(description=__doc__, script=Path(__file__), inside=inside, name='DOCK_POINTER', probe=''):
    """Runs inside(shell, work) of that script in a session of its own. It ends by printing "<name>: PASS"."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--workspace', type=Path)
    parser.add_argument('--niri-config', type=Path, help='what niri runs with and gets back; default: $NIRI_CONFIG, then $XDG_CONFIG_HOME/niri/config.kdl')
    parser.add_argument('--inside', nargs=2, type=Path, help=argparse.SUPPRESS)
    add_execution_arguments(parser)
    # Only ends a run that hangs: on a busy machine the cases take longer than others' do
    parser.set_defaults(budget=1500)
    args = parser.parse_args()
    if args.inside:
        return inside(*args.inside)
    if not args.workspace:
        parser.error('--workspace is required')
    source, work = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, work, source=source)
    if not os.environ.get('NIRI_SOCKET'):
        parser.error('run it inside the guest\'s niri session (NIRI_SOCKET)')
    others = [layer['namespace'] for layer in json.loads(run(['niri', 'msg', '-j', 'layers'])) if layer['namespace'].startswith('atmosphera-')]
    if others:
        parser.error('another shell is running: ' + ', '.join(others))
    # The shell gives niri a configuration from its own profile.
    try:
        own_config = own_niri_config(args.niri_config, os.environ)
    except FileNotFoundError as error:
        parser.error(str(error))
    work.mkdir()
    shell = work / 'shell'
    shutil.copytree(source, shell, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
    dock = shell / 'Modules/Dock/Dock.qml'
    dock.write_text('import Quickshell.Io\n' + inject_probe(dock.read_text(), PROBE + probe, root_id='root'))
    icon = shell / 'Modules/Dock/DockIcon.qml'
    icon.write_text(inject_probe(icon.read_text(), STAND_IN, root_id='root'))
    controller = shell / 'Modules/Dock/DockController.qml'
    controller.write_text(inject_probe(controller.read_text(), '  readonly property var testMenu: menu', root_id='root'))
    env = dict(isolated_profile(work, home=True), QT_QPA_PLATFORM='wayland', DISPLAY='',
               ATMOSPHERA_UPGRADELOG_URL='http://127.0.0.1:9')
    write_apps(work, work / 'data')
    settings = work / 'config/atmosphera/settings'
    settings.mkdir(parents=True)
    (settings.parent / 'settings.json').write_text('{"settingsVersion":67}\n')
    for section, values in dict(general=dict(showChangelogOnStartup=False), bar=dict(position='top'), dock=DOCK).items():
        (settings / f'{section}.json').write_text(json.dumps(values))
    edge_scroll.build_pointer(source, work)
    scales = {name: output['logical']['scale'] for name, output in json.loads(run(['niri', 'msg', '-j', 'outputs'])).items()}
    try:
        execution = run_harness(['dbus-run-session', '--', sys.executable, '-B', script.resolve(), '--inside', shell, work],
                                work, env, args.budget)
    finally:
        # Said here as well, for a run that ends with an exception
        not_restored = restore(scales, own_config)
        for failure in not_restored:
            print('NOT RESTORED ' + failure, flush=True)
    text = (work / 'shell.log').read_text(errors='replace')
    errors = Counter(line for line in text.splitlines()
                     if any(kind in line for kind in ('TypeError:', 'ReferenceError:', 'SyntaxError:', 'Failed to load configuration',
                                                  'could not be displayed')))
    stand_ins = {line.split('STAND_IN ')[1] for line in text.splitlines() if 'STAND_IN ' in line}
    if stand_ins & set(APPS):
        errors['the stand-in flashed for ' + ', '.join(sorted(stand_ins & set(APPS)))] += 1
    receipt = dict(passed=f'{name}: PASS' in text and not errors and not not_restored, qml_errors=errors, stand_ins=sorted(stand_ins),
                   not_restored=not_restored)
    write_receipt(work, receipt, execution)
    print('\n'.join(line for line in text.splitlines() if line.startswith(('PASS ', 'NOTE ', name, 'AssertionError'))))
    for line, count in errors.items():
        print(f'ERROR {count}x {line}')
    if not receipt['passed']:
        print(f'FAIL, see {work}/shell.log')
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
