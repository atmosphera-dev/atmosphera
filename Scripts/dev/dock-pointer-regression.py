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
            colorizeIcons=False, groupIndicatorStyle='dots')
ICON, FLOATING_GAP = 36, 13
# Its icon is in no theme
NO_ICON = 'dock-test-bare'
POSITIONS = ('bottom', 'top', 'left', 'right')

PROBE = r'''
  property var testSeen: []
  property var testEvents: []
  onHiddenChanged: testEvents = testEvents.concat([hidden ? "hidden" : "shown"])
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
  IpcHandler {
    target: "dockTest"
    function state(): string {
      const attached = root.isAttachedMode, panel = root.getStaticDockPanel();
      const view = attached ? root.testFind(panel, item => item.hoverBand !== undefined) : root.dockView;
      const owner = attached ? Array.from(panel.data).find(child => child?.launchApp) : controller;
      const menu = owner.testMenu;
      const result = {
        ready: Settings.isLoaded, hidden: root.hidden, loaded: root.dockLoaded, open: attached ? panel.isPanelOpen : root.dockLoaded,
        held: attached ? panel.held : root.held, events: root.testEvents, owned: DockGeometryService.revealRect(root.modelData.name),
        zone: EdgeScrollService.activeZone?.edge ?? "", pins: Array.from(Settings.data.dock.pinnedApps),
        menu: menu.visible ? Array.from(menu.items).map(item => item.text ?? "") : null, view: null
      };
      if (!view)
        return JSON.stringify(result);
      const window = attached ? null : dockWindowLoader.item;
      // Where the surface starts on the screen
      const along = window && root.exclusive ? (view.vertical ? window.screenRect.y - view.restRect.y : window.screenRect.x - view.restRect.x) : 0;
      const across = window ? root.barDepth - (window.overlap ? 1 : 0) : 0;
      const left = !window ? 0 : !view.vertical ? along : view.position === "left" ? across : root.modelData.width - across - window.width;
      const top = !window ? 0 : view.vertical ? along : view.position === "top" ? across : root.modelData.height - across - window.height;
      const placed = (item, x, y, width, height) => {
        const rect = item.mapToItem(null, x, y, width, height);
        return [rect.x + left, rect.y + top, rect.width, rect.height];
      };
      const whole = item => placed(item, 0, 0, item.width, item.height);
      const label = root.testFind(view, item => item.maximumWidth !== undefined);
      const back = view.backgroundRect;
      result.view = {
        surface: window ? [window.width, window.height] : [view.width, view.height],
        icons: view.entries.map(entry => {
          const item = view.itemFor(entry);
          const mark = root.testFind(item, child => child.dotSize !== undefined);
          return {id: entry.id, kind: entry.kind, app: item.appId, serial: root.testSerial(item), rect: whole(item.children[0]),
                  mark: mark.style ? {style: mark.style, rect: whole(mark), windows: mark.windowCount, focused: mark.focusedIndex} : null};
        }).filter(icon => icon.kind !== "divider"),
        ratio: view.pixelRatio, kinds: view.kinds, back: placed(view, back.x, back.y, back.width, back.height),
        at: (view.vertical ? placed(view, 0, view.pointer, 0, 0)[1] : placed(view, view.pointer, 0, 0, 0)[0]),
        hovered: view.hovered, icon: view.hoveredItem?.appId ?? "", amount: view.amount, dragging: view.dragging,
        label: label.visible ? {text: label.text, rect: whole(label)} : null,
        tip: attached ? (panel.panelFeedback.tip?.visible ? view.hoveredText : "") : ""
      };
      return JSON.stringify(result);
    }
    function configure(text: string) {
      const values = JSON.parse(text);
      for (const section in values)
        for (const key in values[section])
          Settings.data[section][key] = values[section][key];
      root.testEvents = [];
    }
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

# Runs in a terminal: writes down every click the window gets.
CLICKS = r'''
import os, sys, termios, tty
tty.setraw(0)
sys.stdout.write('\033[?1000h\033[?1006h'); sys.stdout.flush()
with open(sys.argv[1], 'ab', buffering=0) as log:
    while data := os.read(0, 4096):
        log.write(data)
'''


class Session:
    def __init__(self, shell, work):
        self.work, self.children, self.pointer, self.passed_cases = work, [], None, []
        self.started, self.clicks = work / 'started.log', work / 'clicks.log'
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
        """The first state that accept() takes; its last look is kept when none does."""
        def look():
            self.last = self.state()
            return accept(self.last)
        try:
            wait_for(look, description)
        except AssertionError:
            (self.work / 'last-state.json').write_text(json.dumps(self.last, indent=1))
            raise
        return self.last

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

    def configure(self, position='bottom', general=None, bar=None, **dock):
        bar = dict(dict(barType='simple', position='bottom' if position == 'top' else 'top'), **(bar or {}))
        self.ipc('configure', json.dumps(dict(dock=dict(DOCK, position=position, **dock), general=general or {}, bar=bar)))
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

    def expect_start(self, app, act):
        before = self.starts()
        act()
        wait_for(lambda: len(self.starts()) > len(before), f'{app} starting')
        assert self.starts() == before + [app], (before, self.starts())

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

    def extent(self, color):
        """x, y, width and height of what has exactly this color."""
        matching = [channel.point([255 * (value == wanted) for value in range(256)]) for channel, wanted in zip(self.channels, color)]
        box = ImageChops.multiply(ImageChops.multiply(matching[0], matching[1]), matching[2]).getbbox()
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

    def drawn(state):
        return [icon['app'] for icon in sorted(state['view']['icons'], key=lambda icon: axis.start(icon['rect']))]
    held = session.still(lambda state: state['view']['dragging'] and drawn(state) == wanted)
    assert held['pins'] == APPS and held['view']['amount'] == 0, held['pins']
    starts = session.starts()
    session.button(0)
    dropped = session.still(lambda state: state['pins'] == wanted and drawn(state) == wanted and not state['view']['dragging'])
    assert dropped['view']['icon'] == APPS[0], 'the label names another icon than the one under the pointer'
    assert session.starts() == starts, 'the release also clicked'
    session.rest()


def click_through(session, window):
    """What isn't the dock belongs to the window underneath."""
    session.resting = state = session.configure()
    back, icon = state['view']['back'], icon_of(state, APPS[2])
    x, y = center(icon)

    def reaches_window(px, py):
        before = session.clicks.stat().st_size
        session.click(px, py)
        wait_for(lambda: session.clicks.stat().st_size > before, f'the click at {px},{py} reaching the window')
        session.rest()
    reaches_window(back[0] - 12, y)
    reaches_window(back[0] + back[2] + 12, y)
    reaches_window(x, back[1] - 4)
    # Once magnified, the same spot is the icon's. The window hears nothing.
    before = session.clicks.stat().st_size
    session.hover(APPS[2])
    session.move(x, back[1] - 4)
    session.still(lambda now: now['view']['icon'] == APPS[2] and now['view']['amount'] == 1)
    session.expect_start(APPS[2], lambda: session.click(x, back[1] - 4))
    session.rest()
    reaches_window(x, back[1] - 4)
    text = session.clicks.read_bytes()[before:]
    assert text.count(b'M') == 1 and text.count(b'm') == 1, text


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
    session.until(lambda state: state['hidden'] and not state['loaded'], 'the hidden dock')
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
    session.until(lambda state: state['hidden'] and not state['loaded'], 'the dock hiding again')
    assert session.state()['events'] == ['shown', 'hidden'], session.state()['events']
    # A strip wider than the dock keeps it open without a second reveal
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, displayMode='auto_hide', pinnedApps=APPS[:1]))))
    strip = session.until(lambda state: state['owned'] and state['hidden'], 'the strip')['owned']
    session.move(strip['x'] + 3, session.bottom)
    session.until(lambda state: not state['hidden'], 'the reveal from the end of the strip')
    time.sleep(1.5)
    assert session.state()['events'] == ['shown'], session.state()['events']
    session.move(session.width / 2, 200)
    session.until(lambda state: state['hidden'] and not state['loaded'], 'the dock hiding')
    edge_click_hidden(session)


def edge_click_hidden(session):
    """Reveal at the edge and click without leaving the last pixel row."""
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, displayMode='auto_hide'))))
    session.until(lambda state: state['hidden'], 'the hidden dock')
    x = session.width / 2 + ICON * 1.2
    session.move(x, session.bottom)
    session.still(lambda state: not state['hidden'] and state['view'] and state['view']['icon'] == APPS[3])
    session.expect_start(APPS[3], lambda: session.click(x, session.bottom))
    session.move(session.width / 2, 200)
    session.until(lambda state: state['hidden'] and not state['loaded'], 'the dock hiding')


def exclusive(session, window):
    def size():
        return next(other for other in session.niri('windows') if other['id'] == window)['layout']['window_size']

    def settled_size():
        seen = [None]

        def same():
            now = size()
            known, seen[0] = seen[0] == now, now
            return known and now
        return wait_for(same, 'a settled window')
    # A framed bar takes a strip of the dock's edge as well
    for bar in (dict(barType='simple'), dict(barType='framed')):
        session.configure(bar=bar)
        free = settled_size()
        # As when the shell starts: first the bar, then the dock
        session.configure(monitors=['none'], bar=bar)
        session.resting = session.configure(displayMode='exclusive', bar=bar)
        wait_for(lambda: size() != free, 'the window making room')
        beside = settled_size()
        # The background, a pixel for rounding on both of its sides, and the gap
        room = ICON * 1.5 + 2 + FLOATING_GAP
        assert free[0] == beside[0] and abs(free[1] - beside[1] - room) <= (0 if session.scale == 1 else 1), (bar, free, beside)
        session.hover(APPS[2])
        assert settled_size() == beside, 'magnifying resized a window'
        session.drawn(session.view()['icons'], 2)
        session.expect_start(APPS[2], lambda: session.click(center(icon_of(session.resting, APPS[2]))[0], session.bottom))
        session.rest()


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
    session.close(other)
    session.rest()


def fitting(session):
    """Forty apps shrink until they fit, magnified too, and each can be reached.

    The theme has no icon for most of them, and may have no stand-in either.
    """
    many = APPS + [NO_ICON] + [f'dock-many-{number}' for number in range(34)]
    session.resting = state = session.configure(pinnedApps=many)
    sizes = {icon['rect'][2] for icon in state['view']['icons']}
    assert len(state['view']['icons']) == 40 and len(sizes) == 1 and max(sizes) < ICON, sizes
    wait_for(lambda: (lambda picture: not any(picture.empty(icon['rect']) for icon in state['view']['icons'][len(APPS):]))(session.shot('many')),
             'something in every slot')
    for app in (many[0], many[20], many[39]):
        back = session.hover(app)['back']
        assert back[0] >= 0 and back[0] + back[2] <= session.width and back[2] <= session.width * 0.8, back
    session.rest()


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
    """On the bar's own edge the dock starts where the bar ends, and so does its input."""
    axis = Along(session, 'top')
    free = axis.distance(session.configure('top')['view']['back'])
    session.resting = session.configure('top', bar=dict(position='top'))
    icon = icon_of(session.resting, APPS[3])
    bar = axis.distance(session.resting['view']['back']) - free
    assert bar > 0, session.resting['view']['back']
    along = axis.start(icon) + ICON // 2
    session.move(*axis.point(along, bar - 1))
    assert not session.still()['view']['hovered'], 'the dock covers the bar'
    session.move(*axis.point(along, bar))
    session.still(lambda state: state['view']['icon'] == APPS[3] and state['view']['amount'] == 1)
    session.configure()


def attached(session):
    """The attached dock: no magnification, a tooltip, the same clicks and drags."""
    session.ipc('configure', json.dumps(dict(dock=dict(DOCK, dockType='attached'), bar=dict(barType='framed'))))
    session.move(session.width / 2, 200)
    session.until(lambda state: not state['open'], 'the closed panel')

    def reveal():
        session.move(session.width / 2, session.bottom)
        session.until(lambda state: state['open'] and state['view'], 'the panel')
        session.move(session.width / 2, session.height - 30)
        session.resting = session.still(lambda state: state['view']['hovered'])
    reveal()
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
        window = session.spawn('dock-test-window', sys.executable, '-c', CLICKS, session.clicks)
        session.action('maximize-column')
        wait_for(session.clicks.exists, 'the window listening')
        click_through(session, window)
        session.passed('clicks beside the dock and above resting icons reach the window underneath')
        exclusive(session, window)
        session.passed('an exclusive dock takes the same room at rest and magnified')
        session.configure()
        session.set_scale(1.5)
        click_through(session, window)
        exclusive(session, window)
        session.configure()
        session.set_scale(1)
        session.passed('and all of that on a screen at scale 1.5')
        session.close(window)
        for name, case in (('press and hold opens the menu and nothing else', holding),
                           ('running marks sit between icon and edge, and colorizing spares the app in front', running_marks),
                           ('at scale 1.5 and 2 icons are drawn to the pixel, and the edge is the dock\'s', scaled),
                           ('icons survive windows opening and closing', surviving),
                           ('auto-hide reveals, stays while held, and hides', auto_hide),
                           ('a grouped app lists, cycles and closes its windows', window_list),
                           ('launcher and divider stay in place, and a drag in its group', groups),
                           ('forty apps shrink to fit', fitting),
                           ('animations off and magnification off end in the right state', without_animations),
                           ('edge scrolling keeps the rest of the edge', edge_ownership),
                           ('a bar on the same edge keeps its own room', beside_bar),
                           ('the attached dock names, clicks, drags and closes', attached)):
            case(session)
            session.passed(name)
        print('DOCK_POINTER: PASS', flush=True)
    except AssertionError:
        run(['grim', work / 'failure.png'])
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
    for number, (app, color) in enumerate(zip(APPS, COLORS)):
        (icons / f'{app}.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
                                          f'<rect width="64" height="64" fill="rgb{color}"/></svg>')
        (applications / f'{app}.desktop').write_text(f'[Desktop Entry]\nType=Application\nName=Dock Test {number}\n'
                                                     f'Exec="{program}" {app}\nIcon={app}\n')
    (applications / f'{NO_ICON}.desktop').write_text('[Desktop Entry]\nType=Application\nName=No Icon\n'
                                                     f'Exec="{program}" {NO_ICON}\nIcon={NO_ICON}-icon\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--workspace', type=Path)
    parser.add_argument('--inside', nargs=2, type=Path, help=argparse.SUPPRESS)
    add_execution_arguments(parser)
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
    work.mkdir()
    shell = work / 'shell'
    shutil.copytree(source, shell, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
    dock = shell / 'Modules/Dock/Dock.qml'
    dock.write_text('import Quickshell.Io\n' + inject_probe(dock.read_text(), PROBE, root_id='root'))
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
        execution = run_harness(['dbus-run-session', '--', sys.executable, '-B', Path(__file__).resolve(), '--inside', shell, work],
                                work, env, args.budget)
    finally:
        for name, scale in scales.items():
            run(['niri', 'msg', 'output', name, 'scale', str(scale)])
        # The shell gives niri a configuration from its own profile.
        own = Path.home() / '.config/niri/config.kdl'
        if own.is_file():
            run(['niri', 'msg', 'action', 'load-config-file', '--path', own])
    text = (work / 'shell.log').read_text(errors='replace')
    errors = Counter(line for line in text.splitlines()
                     if any(kind in line for kind in ('TypeError:', 'ReferenceError:', 'SyntaxError:', 'Failed to load configuration',
                                                  'could not be displayed')))
    stand_ins = {line.split('STAND_IN ')[1] for line in text.splitlines() if 'STAND_IN ' in line}
    if stand_ins & set(APPS):
        errors['the stand-in flashed for ' + ', '.join(sorted(stand_ins & set(APPS)))] += 1
    receipt = dict(passed='DOCK_POINTER: PASS' in text and not errors, qml_errors=errors, stand_ins=sorted(stand_ins))
    write_receipt(work, receipt, execution)
    print('\n'.join(line for line in text.splitlines() if line.startswith(('PASS ', 'DOCK_POINTER', 'AssertionError'))))
    for line, count in errors.items():
        print(f'ERROR {count}x {line}')
    if not receipt['passed']:
        print(f'FAIL, see {work}/shell.log')
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
