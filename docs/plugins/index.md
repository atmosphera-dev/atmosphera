# Plugin Overview

Atmosphera features a powerful plugin system that allows you to extend the shell with custom functionality. Plugins are written in QML and integrate seamlessly with the shell's UI and services.

Only install plugins from sources you trust. Enabled plugin code runs as the
shell user, with that user's access to files and processes. Scoped settings
handles define what a settings editor can change through the shell; they do not
sandbox the plugin.

## What Can Plugins Do?

### Bar Widgets
Custom widgets for the top/bottom bar. Display system info, custom indicators, quick actions.

### Desktop Widgets
Widgets on the desktop background. Positioned and scaled by the user in edit mode.

### Control Center Widgets
Quick action buttons in the Control Center panel.

### Launcher Providers
Custom search sources and command handlers for the launcher.

### Panels
Full-screen overlay panels, opened from bar widgets or triggered programmatically.

### Lock Screen Components
Replace the lock screen UI entirely. Provide a custom visual lock screen that integrates with the built-in PAM authentication.

### Settings UI
Configuration interface for your plugin, integrated with the settings panel.

### Main Component
Background logic and IPC handler (for external commands and scripts).

## Plugin Architecture

### Installed versions and reload

**Bump the manifest version for every change**, including changes to QML, JS,
and other resources. Atmosphera loads each version from its own directory,
`plugins/<install-key>/<manifest-version>/`. It does not replace code already
installed at the same version. Qt may also keep that version's code cached
after uninstall and reinstall. Use relative resource paths or the current
`pluginApi.pluginDir`; do not construct an installed path from the plugin ID.

For local development, edit the catalog's source payload, bump its manifest
and catalog versions together, and reload the installed plugin. Do not edit the
installed copy. A same-version reload can retry a failed runtime, but it still
loads the installed bytes, not edits to the source payload.
The plugin manager keeps one previous version and can roll back to it
explicitly. A failed version is shown as failed, not reverted automatically.
Preferences and placements belong to the stable install key, not a version.

An entry point is a path inside the plugin. Everything before the first `?` or
`#` is the literal file name, with any spaces, quotes or `%` as they are on
disk. The rest, such as `?v=2`, only becomes part of the URL the entry is
loaded from. Don't URL-encode the name, and don't use `?`, `#` or control
characters in it. This is the same for installed versions, working copies and
the static checks.

Shell code resolves plugin file locations through `Registry.pluginFileUrl` for
Qt loads and `Registry.pluginFilePath` for filesystem reads, and values of
manifest entry points through `Registry.pluginEntryUrl` and
`Registry.pluginEntryPath`. The standalone
locker has no plugin Registry and continues to use its installed icon paths.

The shell can temporarily serve an installed plugin from a working copy: a
full copy of that plugin in a separate absolute directory with the same
manifest ID. `Service.setPluginWorkingCopy` and `Service.clearPluginWorkingCopy`
use the normal plugin reload;
each edit needs its own directory to give Qt fresh URLs. The installed
version and manifest still govern installation and rollback, and settings
and state still use the install key. The selection is not persisted.

To serve a copy you own, call
`Service.setPluginWorkingCopy(targetKey, absoluteDir, pluginApi.pluginId, callback)`.
To return to the installed version, call
`Service.clearPluginWorkingCopy(targetKey, callback, {ownerPluginId: pluginApi.pluginId})`.
The return value only means the request was accepted. Use the once-only
callback `({ok, error})` for the result. An invalid request, a busy target,
Keep Editing, or a load failure reports `ok: false` and keeps the previous
selection. Wait for `ok` before deleting an old revision.
Existing calls without an owner or callback still work.

The callback also receives `pluginKey`, `requestId`, `requestedRevisionId`,
`servingRevisionId`, `outcome`, and `entries`. Pass `{requestId}` after the
callback to correlate with your own request; otherwise the shell assigns an
ID. Native revision IDs are absolute serving-directory paths without trailing
slashes (or `null` when unavailable); a clear requests the installed version's
directory. Use distinct immutable directories for distinct revisions.
`loaded`, `unchanged`, and `selected-not-loaded` are successes. `refused`, `cancelled`, and `failed`
keep the existing selection semantics; for example, a load failure can report
the previous revision after rollback. For an installed disabled target, an
available owner can select a validated working copy, or clear a copy it owns.
A clear submitted by a different owner is refused. On `selected-not-loaded`,
`servingRevisionId` is `null` and no entries were attempted: neither enablement
nor placement or settings are changed. The next normal enable loads the
selected directory. A target with an active settings owner, a load in progress,
or a replacement or retirement in progress cannot change its dormant selection.

Each declared entry has `{entryPoint, relativeEntryFile, phase, status, errors}`.
For example, Main can be `instantiated` while a closed panel is only `compiled`.
Unrun entries are `not-attempted`. Failures preserve the attempted revision's
errors even if the shell has since restored the old runtime. Errors contain
`relativeFile` and `message`, plus `line` and `column` when Qt provides them
inside the revision. A missing location is not evidence of a particular line.
This is a load receipt, not a claim about delayed view creation, subsequent
binding warnings, or whether any view is visible.

Disabling or uninstalling the owner first releases all its working copies.
If a target refuses to switch, the owner operation is cancelled and reported;
the owner's data is retained. Targets already released stay on their installed
versions. Reloading or updating the owner does not release its copies. Let the
shell do this teardown instead of clearing copies in `Component.onDestruction`.

### Compatibility: runtime and repository checks

For update discovery, installs, updates, and development reloads from local
sources, the shell checks a declared `minAtmospheraVersion` against its known
version and a declared `minNoctaliaVersion` against its Noctalia compatibility
major (4). If the shell version is unknown, the shell warns and skips the
Atmosphera floor. If a Noctalia minimum is unparseable, it warns and skips that
floor; neither exception bypasses the other check. Startup loads the selected
version without re-admission; rollback selects the retained version without
rechecking its floors.

The repository checker does different work: `registry.json` must list every
manifest directory exactly once, and `version` and any minimums must agree with
the manifest. Use plain `x.y.z` version strings; the Noctalia floor cannot exceed
major 4. The external plugins CI also checks declared Atmosphera minimums against
released shell tags. Static checks do not prove that a plugin loads or works on
its target compositor.

Repository lint also checks QML, JS, MJS and `qmldir` across each selected
plugin, not just its entry points. A `path:line: retired plugin route ...; use ...`
finding names the shell route even if the file uses an alias. In 0.14, retired
routes are warnings and do not fail lint; 0.15 enforces them. The Quickshell
import allowlist and payload containment checks still fail on violations.
Replace direct palette and style reads with `pluginApi.theme`, view geometry
with `pluginApi.layoutFor(item)`, and raw presentation services with the owning
view's API described below. Do not fall back to the retired singleton if the
host cannot supply a value or refuses a request. Local imports must resolve
within the manifest's payload; a native test harness belongs outside it.
Computed component URLs and dynamically generated QML still need manual
review.

Before any native entry loads, Atmosphera checks the selected plugin revision
for the same retired routes, regardless of its source. In 0.14, each finding
logs a warning with the plugin key, file, line, retired route and replacement,
then loading continues. In 0.15, the same finding refuses the load and shows
the diagnostic in Installed and the shell log. Update or reload a repaired
revision, or select a compatible retained version.
A source check that cannot run or read the payload is a distinct retryable
failure. In the selected directory, use regular QML, JS, MJS and `qmldir`
files and avoid symlinked subdirectories. The check does not follow these
links. The selected working-copy directory itself may be a symlink.
This static check is not a sandbox: admitted plugins still run as
trusted shared-engine code. Preview admission is separate; applying to disk
uses the ordinary native load rules.

The Quickshell import allowlist below is repository lint only, separate from
native source checks and manifest version compatibility.
`Quickshell`, `Quickshell.Io`, `Quickshell.Widgets` and `Quickshell.Wayland`
are allowed in all plugins. The following exact URIs are allowed only for the
listed manifest IDs. Other `Quickshell.*` URIs are denied, even when the module
is not installed on the lint machine. Qt modules and independent modules such
as `ImvQml` are not part of this allowlist.

| Exact URI | Manifest IDs |
|---|---|
| `Quickshell.Hyprland` | `clipper`, `hermes-ssh-chat`, `screen-shot-and-record`, `special-workspaces`, `workspace-overview` |
| `Quickshell.Services.Pipewire` | `niri-windows-map`, `privacy-indicator` |
| `Quickshell.Services.UPower` | `battery-actions`, `battery-monitor-plus`, `custom-battery` |
| `Quickshell.Services.Mpris` | `mpris-lyric`, `niri-windows-map` |
| `Quickshell.Services.Notifications` | `niri-urgent-on-notification`, `noctalia-supergfxctl` |
| `Quickshell.Services.Polkit` | `polkit-agent` |

### Intercepting updates of working copies

From a running plugin, call `Service.registerUpdateInterceptor(pluginApi.pluginId,
{claim, updated, replayComplete})` (`import qs.Services.Plugins`). The most recent registration
replaces the previous one with a warning. Call
`Service.unregisterUpdateInterceptor(pluginApi.pluginId)` to release it;
unloading the owner also releases it.

For an installed version change of a plugin with a working copy, the shell
calls `claim({pluginId, oldVersion, newVersion})` before closing presentations
or retiring the runtime. Return `true` synchronously only for a working copy
you serve. A false return or throw leaves normal replacement behavior in place.
This applies to updates, install-over, local-catalog reloads and rollbacks, not
the built-in catalog refresh at startup.

If claimed, the shell activates the new installed version without closing
presentations or replacing the working-copy runtime. After activation it calls
`updated(event)` with `pluginId`, `activationId`, `oldVersion`, `newVersion`,
`installedDir`, and `acknowledge()`. `activationId` is a monotonically increasing
integer for that install key. It is unchanged on replay and differs on a fresh
activation, even if a rollback or update selects the same version again.
`installedDir` is the exact installed payload for that
event, not the working copy. Call `event.acknowledge()` only after capturing
the payload durably. The store keeps that version even across later updates
until acknowledgement, owner unregistration (including unload or replacement),
or target removal. The usual active/previous retention applies after release.

If the owner registers again in the same shell session, unacknowledged events
are redelivered only if their original payloads still exist. Events are emitted
in activation order per target, without waiting for acknowledgement or for
other targets. The optional `replayComplete()` callback fires once per current
registration, asynchronously, after available pending events have been emitted
or expired. Wait for it before reconciling against the current installed
manifest. It does not mean the owner has finished capturing those events.
Acknowledgements from an earlier registration do nothing. The callback can schedule a
replacement working copy and does not change the outcome of activation. If
the store did not commit the activation, no `updated` event is delivered.

### Preview islands and rendered surfaces

`PluginSurfaceHost` (`import qs.Services.Plugins`) is an Item for one preview
of one installed plugin entry: `barWidget`, `panel`, `desktopWidget`, or
`controlCenterWidget`. It does not require a native placement or an enabled
plugin. Set `pluginKey`, `entryPoint`, and `hostId`; give it local `placement`,
the entry's `context`, and, for a bar or panel, optional `hostLayout` facts.
Set `surfaceOwner` to the workspace QObject if several islands should be
observed together; otherwise the host is its own owner. Place and size the
host normally; `preferredWidth` and `preferredHeight` describe the serving
item's implicit size. Bar items fill the cross axis. Panel layout and work
area are local to the island, not inherited from the native opener.

`pluginApi.theme` is already available when a preview entry is constructed.
Its identity stays stable across this host's revisions. The host accepts
optional `themePalette` and `themeStyleValues` providers with the corresponding
theme tokens; omit either to use neutral local defaults instead of desktop
preferences. The bar compatibility reads, including those taking a screen
name, use this host's layout, never the desktop output's layout.

Call `requestRevision({root, revisionId, requestId}, onReleased)`, using an
absolute immutable revision directory and a fresh URL for different bytes.
`revisionId` is a string or number; `requestId` defaults to it. The installed
manifest supplies the entry path. The host checks that it resolves to a
regular file under the revision root. The candidate replaces the old item
only once it is ready; read `status` and `receipt`, including the requested
and serving revision IDs and this host's `viewId`. Old content can still be
visible on a failed request. Main, settings, desktop settings, lock screen,
and provider entries are never created here (`not-attempted`). Preview errors
do not enter the native error map.

Call `release()` before removing the host. It revokes preview requests and
pending callbacks, emits `releaseAcknowledged` while the host and serving item
are still mounted, then tears down the leases. Destroying the host directly
also retires its leases but does not acknowledge an explicit host release.
Only the separate `onReleased` callback from a revision request is safe for
directory pruning: it receives the released request after the lease's item,
facade and declaration-cache reference are gone. Wait for every lease using
the directory. Neither a load receipt nor `releaseAcknowledged` permits pruning.

The facade uses copies of `settingsSnapshot`, `stateSnapshot`, and
`translationsSnapshot` rather than a native owner. Settings default to the
manifest defaults, and state and translations default to empty objects.
There is no writable shell data directory or native Main instance. Host
requests are refused unless the owner provides the corresponding local
`requestHooks` function (with the same item-first shape, and normalized shell
panel and launcher options). Only a current item and an in-island anchor
can request a presentation. Hooks return `true` to accept; the renderer
must keep its presentations in the island and close that revision's UI on
`closePresentations(revision)`. Captured actions do not dispatch after their
lease retires. Detached and explicit-screen routes and native persistence
are refused. Do not supply hooks that call native presentation services.

#### Previewing a plain QML file

Set `entryPoint` to `desktopWidget` and call
`requestFileRevision({root, relativeFile, revisionId, requestId}, onReleased)`.
`root` and the IDs follow the same rules as `requestRevision`. `relativeFile`
must be a relative `.qml` path to a regular file within the staged revision.
The host uses the same sizing, last-good replacement, receipts and folder-safe
release callback as an installed plugin preview. Use a `file:<id>` value for
`pluginKey` to correlate receipts; it does not install a plugin or publish a
row in `Service.pluginSurfaces`.

No manifest, plugin facade, settings, state, translations, theme or request
hooks are supplied. The host passes `null` to a root-declared `pluginApi` and
provides `null` for unqualified reads in the creation context. It does not add
a `pluginApi` property to a plain Item or set desktop context such as `screen`
or `widgetData`. Use normal QML imports for style and colors. To support older
shells, check `typeof host.requestFileRevision === "function"` before calling.

**This is not a sandbox.** A hidden candidate can execute QML during
construction. The facade constrains host-mediated requests, not arbitrary
code, direct shell service access, processes, or plugin-owned windows. Only
preview trusted code admitted for in-process preview.

`Service.pluginSurfaces(key[, surfaceOwner])` returns value-only snapshots
with `{viewId, hostKind, hostId, entryPoint, revisionId, placement, status,
visible}`. Bind to it or listen to `Service.pluginSurfacesChanged`. Without
an owner it reports native shell rows only. Supplying the same QObject
adds only that workspace's `playground` rows. `hostId` identifies the host;
`placement` supplies local slot facts such as an output, edge, list and index.
Rows describe actual load attempts and instantiated views, not manifest
declarations, configuration placeholders, or closed panel slots. Visibility
does not promise an unobscured pixel. On a failed preview candidate an older
visible row continues to identify the serving revision; diagnostics are on the
host receipt. The inventory contains no items or placement mutators.

`Service.requestSettingsSnapshot(key, placementOrNull, callback)` reads
applied render settings without a Settings draft. Pass `null` for the base
settings (including for an installed, unloaded plugin), or pass an
instantiated native bar row from `Service.pluginSurfaces(key)` for the
effective settings of that placement. The callback receives
`{status, settings}`: `ok` contains a detached object, possibly empty;
`stale` means the selection or its owner changed; `unavailable` means the
request could not be read. Both failure statuses carry `settings: null`.
The snapshot has no writable handles and is not a save receipt. Sensitive
fields use shipped defaults if present, never saved values. An undeclared
saved record member is not part of the snapshot.

```
your-plugin/
├── manifest.json              # Plugin metadata (required)
├── Main.qml                   # Background logic with IPC (optional)
├── BarWidget.qml              # Bar widget (optional)
├── DesktopWidget.qml          # Desktop widget (optional)
├── ControlCenterWidget.qml    # Control center button (optional)
├── LauncherProvider.qml       # Launcher search provider (optional)
├── LockScreenView.qml         # Lock screen UI (optional)
├── Panel.qml                  # Panel overlay (optional)
├── Settings.qml               # Settings UI (optional)
├── i18n/                      # Translations (optional)
│   ├── en.json
│   └── es.json
└── README.md
```

The manifest must describe the plugin's settings in `metadata.settingsSchema`,
also when there are none. The shell doesn't load a plugin without it, and the
repository check reports it. Only for exact versions of some existing plugins
the shell brings the description itself; a new plugin or version needs its own:

```json
"metadata": {
  "settingsSchema": {"version": 1, "fields": {}}
}
```

Every setting and every key of `metadata.defaultSettings` needs a field there. A
`config.default.json` needs `metadata.configSchema` in the same way. See
[plugin settings descriptors](../development/plugin-settings-schema.md) for the
field types.

## Plugin Lifecycle

1. **Installation** — Plugin is downloaded to `~/.config/atmosphera/plugins/`
2. **Registration** — PluginRegistry scans and validates the manifest
3. **Enabling** — User enables the plugin in settings
4. **Loading** — PluginService loads components and injects the Plugin API
5. **Running** — Components receive `pluginApi` property
6. **Settings** — User can configure through the settings UI
7. **Unloading** — Cleanly unloaded when disabled
8. **Uninstallation** — Plugin folder removed from disk

For plugin IPC, copy the exact selector from `plugin list`: `<source>:<id>` for
a catalog install or `local:<id>` for a direct install without a source. A bare
ID is shorthand only when it matches a single target for that command.
`plugin disable` replies `disabling (async): <key>` for owners with working
copies and reports a cancelled disable via a notification. Other disables
still reply `disabled: <key>`.

## Plugin API

Every plugin component receives a `pluginApi` object. A bar, control-center or
desktop widget receives the runtime API of its **instance** (see
[Instances](#instances)); Main and launcher providers use the plugin runtime API.
A generic settings page receives a distinct selected editor API: plugin scope
from Settings -> Plugins, instance scope from a placed widget's Settings route.

### Context menus and Settings

In a bar, control-center, panel, or desktop view, pass the requesting `Item`
to the runtime API. The host finds that view through its visual parent chain;
it doesn't infer the view from the plugin, placement, or current screen.

```qml
onRightClicked: pluginApi.showContextMenu(root, () => [
  { id: "pin", label: pluginApi.tr("pin"), checked: root.pinned },
  { id: "clear", label: pluginApi.tr("clear"), enabled: root.hasEntries }
], action => root.applyAction(action))

// For a gear button or other explicit shortcut:
onClicked: pluginApi.openSettings(root)
```

Pass an array or a builder called once per open. Rows are flat and snapshotted:
`id` (string or number), `label`, optional `icon`, `enabled`, `visible`,
`checked`, `isSeparator`, and `reserveIconSpace`. Supplying a Boolean `checked`
makes a row checkable; the callback owns changes to plugin state. A separator
does not need an ID or label. The callback receives only the selected ID, once
and after the host closes the menu. Dismissal and stale views don't dispatch.

`icon` accepts an icon registry key or a resolved icon descriptor, including a
glyph or `{ type: "svg", source: url }`. When `icon` is omitted, optional
`action` selects the standard action icon (for example, `"open-calendar"`).
An explicit icon overrides the fallback; `null` suppresses it. `action` does
not change the ID delivered to the callback.

The menu defaults to the requesting item. `options.anchor` can be a visible
item in the same view or a point/rect in the requesting item's coordinates,
for example `{ anchor: tile, kind: "content" }`. `kind: "content"` omits the
host's standard entries. Don't pass a screen or window. The host uses the bar
edge or the panel work area and also supports panels on barless outputs.

In a desktop widget using `DraggableDesktopWidget`, the host composes the
widget actions with the wrapper's existing menu, including one placed Settings
row where supported. Elsewhere the standard Settings row opens the plugin-wide
editor. Explicit `openSettings(item, options)` always requests the plugin-wide
editor. From a plugin panel, use `pluginApi.openSettings(item, { closeSource: true })`
to have the host close that panel only after the editor is presented. A refused
request or cancelling a dirty dialog's discard prompt leaves the panel open.
With the option omitted (or on other surfaces), `openSettings` does not close
the source view. Main, settings pages, retired views and items outside a
compatible host cannot use the item-based requests.

From Main (for example, in an IPC handler), use
`pluginApi.openSettings({ closeSource: true })` without an Item. The host opens
the plugin-wide editor on the plugin's own open panel's screen and closes only
that panel after the editor is presented. If the plugin has no open panel, the
host opens the editor on the current screen without closing any plugin panel.

### Toasts and tooltips (since 0.14)

Pass the requesting `Item` from a bar, control-center, desktop, plugin panel,
or Settings view. Its host owns the presentation; a request outside a
compatible current host returns `false`. No screen argument is needed.

```qml
onClicked: pluginApi.showToast(root, {
  kind: "notice", title: "Saved", description: "Preferences are current"
})
onEntered: pluginApi.showTooltip(root, "Edit preferences", { anchor: button })
onExited: pluginApi.hideTooltip(root, button)
```

Toasts support `notice` (3000 ms), `warning` (4000 ms) and `error` (6000 ms),
with optional `description`, `icon`, `durationMs`, and `action: {label,
onTriggered}`. The native shell uses the notification output preference; the
action fires at most once across copies, and not after its owner retires.
In Main only, omit the item: `pluginApi.showToast({ kind: "notice", title: "Done" })`.
That request belongs to the loaded plugin revision, not to an open widget.

Tooltips support rich text or a grid (array of rows). `anchor` defaults to the
requesting item and must be in the same view. Optional `side`, `delayMs`, and
`fontFamily` override the host defaults (normally 300 ms; bar pills use the long
delay). Pair show with `hideTooltip(item, anchor, { immediate: true })` on
leave (omit the options for animation). Use `updateTooltip(item, content,
anchor)` to change the current tooltip without opening a new one. Update and
hide must use the same requesting item and anchor as show. Shared controls like
`BarPill`, `AtmoIconButton`, and `NSlider` accept `tooltipApi: pluginApi`.

For a plugin-owned native Quickshell window (such as `PanelWindow` or
`FloatingWindow`), pass a visible item in that window, not the window itself:
`pluginApi?.showToast?.(item, options)`. The toast uses that output even if
the window closes after submission. Queued delivery and actions still require
the output and plugin revision (and placement, for an instance API) to be current.

The same window can use `pluginApi?.showTooltip?.(item, text, options)`;
the shell tooltip is anchored to that window, with `auto` as the default side.
An explicit anchor must be in the same window. Update and hide take the same
item and anchor. Hide on leave; pending and visible tooltips also retire if
the item or anchor leaves the window, the window hides or changes output, or
the API retires. Plain QtQuick windows and detached Settings facades are not
supported. If a mounted host refuses a request, or if a capability is absent
or returns `false`, do not fall back to shell singletons.

### Shell panels, launcher, and capture (since 0.14)

Pass the visible requesting `Item` to use its host and output. This also
works with an item inside a visible plugin-owned Quickshell window. A
playground host can handle a request locally or refuse it; an absent or
refused capability never falls through to the real shell.

| `requestShellPanel(item, destination, {action, anchor?})` destination | Actions |
|---|---|
| `battery` | `toggle` |
| `sessionMenu` | `open`, `toggle` |
| `controlCenter` | `close` |

The bar anchors opens to `item` by default. An explicit `anchor` must be a
visible item in the same view. Other native views use default panel placement.
`isShellPanelOpen(item, destination)` checks only that output. If the output
does not allow panels, neither method falls back to another output. Use
`openPanel`/`togglePanel`/`closePanel` for your own plugin panel.

```qml
pluginApi?.requestShellPanel?.(root, "battery", { action: "toggle" })
pluginApi?.requestLauncher?.(root, {
  action: "toggle", query: ">run ", matchPrefix: ">run"
}, restoreFocus)
```

`requestLauncher(item, {action, query?, matchPrefix?}, onClosed?)` supports
`open`, `toggle` and `close`. The shell picks panel or overview mode. An
explicit query is used verbatim, including `""` to clear it. Omit the query
to keep existing text on a reused launcher; a new launcher starts empty. Use
`query: { provider: "self" }` to seed the plugin's own provider prefix.
`matchPrefix` is optional and only for `toggle`: open if closed, close if
the current text starts with that prefix, otherwise retarget in place. Without
`matchPrefix`, toggle closes an open launcher on that output. `onClosed` is
only registered by an admitted open or retarget and runs once on dismissal
of that presentation, while the owning plugin revision is still current.
Provider result actions can call `resultHost?.requestLauncher?.(options,
onClosed)` using the launcher that dispatched the result.

`prepareCapture(item, callback)` requests dismissal of shell UI on the
requesting output and does not initiate capture itself. If it returns `false`
immediately, do not start capture. When it returns `true`, wait for
`callback(true)` before asking the portal; `callback(false)` means the handoff
did not finish. Dirty Settings can refuse dismissal. These methods do not
affect the UI of a preview host unless it implements the capability.

In Main, `requestLauncher(options, onClosed?)` and `prepareCapture(callback)`
may omit the item. The native host picks the current eligible output at
admission. That lookup can be asynchronous: `true` may mean the intent was
queued, not that the launcher has opened. A newer queued intent can supersede
it. Existing explicit-screen launcher and own-panel methods remain available.

### What each entry point receives

**Desktop placement (since 0.14.1)**

Use `PluginDesktopWidget` from `qs.Widgets` as the `desktopWidget` root for
native placement, dragging, resizing, and the desktop context menu. Declare
`pluginApi` on the root. The host fills the inherited `screen`, `widgetData`,
and `widgetIndex` properties after creation. Bind your content to the root's
`widgetScale`; the shell owns the saved placement. Don't override the root's
position or write its placement back to settings.

```qml
import QtQuick
import qs.Widgets

PluginDesktopWidget {
  id: root
  required property var pluginApi
  width: 180 * widgetScale
  height: 100 * widgetScale
  Text {
    anchors.centerIn: parent
    text: "My widget"
    color: root.pluginApi.theme.mOnSurface
  }
}
```

In a preview island the host positions this widget at the island origin;
native drag, resize, and menu operations are disabled. Existing bare `Item`
entries are still supported and keep their existing placement behavior.

Every entry point receives `pluginApi`. The table lists the other values the
shell hands over. The names are the `entryPoints` keys of the manifest; the
same table is the source of truth in `Services/Plugins/PluginContract.js`.

| Entry point | Context names (besides `pluginApi`) |
|---|---|
| `main` | none |
| `barWidget` | `screen`, `widgetId`, `section`, `sectionWidgetIndex`, `sectionWidgetsCount` |
| `controlCenterWidget` | `screen`, `widgetId`, `section`, `sectionWidgetIndex`, `sectionWidgetsCount`, `widgetSettings` |
| `desktopWidget` | `screen`, `widgetData`, `widgetIndex` |
| `panel` | `screen`, `panelWorkArea` |
| `settings` | none |
| `desktopWidgetSettings` | `widgetSettings` |
| `launcherProvider` | none |
| `lockScreen` | `lockContext`, `screen`, `lockScreenApi` |
| `wallpapers` | `screenName`, `filterText`, `active` |

For `barWidget`, `sectionWidgetIndex` is the zero-based visual position among
the `sectionWidgetsCount` rendered slots. Skipped settings rows do not count.

The shell owns placement for a plugin panel anchored to a screen corner. A
panel can declare `corner` (`topLeft`, `topRight`, `bottomLeft`, `bottomRight`)
or request one vertical and one horizontal edge via its `panelAnchor*`
properties. If panel attachment is enabled and the output has a visible frame,
the panel joins the frame at that corner; otherwise it floats there. For corner
panels, `allowAttach`, `respectPanelWorkArea`, and `flattenScreenCorners` are
deprecated and ignored. Non-corner panels keep their existing placement rules.

`panelWorkArea` is a live rectangle in output-local coordinates. For a corner
panel, its width and height are the available size in the shell's placement:
the embedded rectangle includes the intentional join on the chosen corner's
edges; the floating rectangle leaves clearance from the frame and bar. Use its
size to fit the content, without adding offsets for the bar or frame. For other
panels, the value continues to describe the inset rectangle.

`wallpapers` names a relative QML file such as `Wallpapers.qml`, not a
directory. The view fills the Wallpaper panel's content area. The panel owns
the header and updates `screenName`, `filterText`, and `active` on the current
view. An optional `filterPlaceholder` string supplies the header's search
placeholder. Use `pluginApi.wallpaper.request` to apply a selected image and
`pluginApi.wallpaper.setFavorite` to edit the shell-owned favorites.
If the active wallpaper source declares a `settings` entry point, the shell
shows a gear beside the source menu that opens its standard plugin settings.

The content view receives keyboard focus when selected. Make the view a
focus scope and give its primary control focus within that scope. The view
handles navigation (arrows, Page Up/Down, Home/End), activation (Enter/Space),
and other keys it uses. To use the shell's configured bindings, pass the event
to `pluginApi.wallpaper.navigationCommand(event)` when the source control
has focus. This returns `up`, `down`, `left`, `right`, `activate`, `home`,
`end`, `page-up`, `page-down`, `space`, or an empty string for no command.
Shell shortcuts still work: Escape closes the panel and Ctrl+F focuses the
header filter. The Down binding returns focus to the source when it is not
ordinary text input.

**Delivery rule.** A context name reaches the component in one of three ways:

- If the entry file declares the name on its root object (`property <type> <name>`,
  `required property ...`, `readonly property ...` or `property alias <name>`), the
  shell sets it at creation, before the first binding is evaluated. Declare a name
  on the root to use it from the start.
- If the name is inherited from a base type of the root (for example a root that
  extends a type with a `screen` property), it is set right after creation and kept
  in sync with the shell's value.
- A name the root neither declares nor inherits is never set, and nothing is
  logged. Do not reference such a name without declaring it.

Lock screen entries declare all three context names. The standalone locker
only supports the bundled demo; it supplies a local theme, not the shell's
plugin services. On all plugin hosts, `pluginApi` and `pluginApi.theme` are
available at construction. A host changing the API replaces the entry rather
than reassigning the property on an existing entry.

### Members of the runtime `pluginApi`

**Calendar appointments (since 0.14.1)**

Call `pluginApi.requestCalendarMonth(item, {year, month}, callback)` when a
mounted calendar view opens or changes month. Pass integer `year` (1-9999)
and `month` (1-12), and a visible Item in that API's current view. `true`
means admitted, not that appointments are available. A newer admitted request
from the same Item supersedes the older one. Keep using the same Item as you
navigate. Detached items aren't supported, and a stale view or plugin revision
doesn't receive a callback.

The shell owns the provider query and calls back asynchronously with an
immutable `{year, month, status, appointments}`. `ready` means the query
succeeded (the list may be empty); `unavailable` means calendar events aren't
currently available; `error` means the provider failed. Error and unavailable
results have empty lists. Appointments overlap the requested local month and
contain the copied `start` and `end` timestamps (Unix seconds), `allDay`,
`uid`, `calendar`, `summary`, `location`, and `description`. `allDay` is true
when the calendar gave the event dates instead of times; its `end` is then the
midnight after its last day. Shell 0.15.8 and older don't send `allDay`. This
is a one-shot request, not a subscription.

Preview islands don't query the native calendar. By default they return a
`ready` receipt with no appointments. A preview host can supply sample rows
through `requestHooks.calendarMonthAppointments(item, {year, month})`, which
returns an array of the same appointment fields. The island applies the same
month filter and never gives a retired preview's callback native data.

**Host layout (since 0.14)**

Use `pluginApi.layoutFor(item)` with your root Item, or another Item inside
the same view. It returns the nearest bar widget or plugin panel host's
read-only layout. Bind to the returned properties: they update while that
view lives. Do not store the layout in Main or use it as an instance key.
Two views can share the exact same settings and panel API while receiving
different layouts. A panel gets its own output's layout, not its opener's.
Items outside these hosts (including control center and desktop widgets)
get `null`. Pass explicit layout inputs or use neutral defaults for an
unmounted item; do not read raw bar settings or native geometry services.

```qml
Item {
  id: root
  required property var pluginApi
  readonly property var layout: pluginApi.layoutFor(root)
  implicitWidth: layout?.capsuleHeight ?? 0
  implicitHeight: implicitWidth
}
```

| Host | Layout properties |
|---|---|
| Bar | `barPosition` (`top`, `bottom`, `left`, `right`, or `none`), `barIsVertical`, `barDensity` (`mini`, `compact`, `default`, `comfortable`, `spacious`), `barHeight` and `capsuleHeight` (cross-axis thickness), `barFontSize` (points), `tooltipDirection`, `pillOppositeDirection`, `availableWidth` (output width less floating horizontal margins), `showCapsule`, `showOutline`, `capsuleBorderWidth` |
| Panel | `workArea` (the same live rect as `panelWorkArea`), `barPosition`, `capsuleHeight`, `tooltipDirection` |

`tooltipDirection` is the side opposite the bar. With `barPosition: "none"`
it is `bottom`, bar sizes, font size, available width and border width are
zero, and bar booleans are false. A panel without a bar still has its own
work area.

Detached plugin windows have no Item mounted in a bar or panel. In an
installed plugin's Main or placed runtime API, bind to
`pluginApi.barPlacementFor(screenName)` for the selected output instead:

```qml
// Replace DP-1 with the selected output's name.
readonly property var barPlacement: pluginApi.barPlacementFor("DP-1")
```

The result contains `edge` (`top`, `bottom`, `left`, `right`, or `none`),
`thickness` (the bar's cross-axis size in logical pixels, without margins), and
the bar's `showCapsule` and `showOutline` booleans. A hidden or absent bar,
including an unknown output, gives `none`, `0`, and two `false` values. The
booleans may be absent on older shells. The binding updates when the native bar
moves, resizes, appears, hides, or its capsule settings change.
When `pluginApi.theme.supportsBarMetricsForEdge` is true, the native theme's
`getBarHeightForScreen`, `getCapsuleHeightForScreen` and
`getBarFontSizeForScreen` accept an optional `edge` after `screenName`. This
measures a top, bottom, left or right bar with that output's configured
density and font scale even when the visible bar is elsewhere. Omitting
`edge` uses the configured edge as before.
Each result is immutable; retain the binding, not a one-time result. Use
`layoutFor(item)` for a mounted view's own layout.

`pluginApi.globalBarEdge` is a live, read-only view of the configured global
edge (`top`, `bottom`, `left`, `right`, or `none`). It ignores output overrides and
whether any bar is visible. Bind to it on installed runtime APIs or native
plugin settings pages when a control deliberately follows the global setting,
not the output that hosts the control.

**Identity and manifest**
- **`pluginId`** — Unique plugin identifier
- **`pluginDir`** — Plugin directory path
- **`dataDir`** - Private writable directory for plugin-owned files. Created
  before the first runtime API is built, shared by all instances, and kept
  across updates and rollbacks. Uninstall first stops the plugin, then deletes
  its data directory. If cleanup fails, uninstall reports the error and the
  plugin stays inactive. Fix the reported filesystem error and retry
  `qs ipc call plugin uninstall <id>` or reinstall; reinstall must finish
  cleanup before starting the plugin with a fresh data directory.
- **`manifest`** — Plugin manifest data

**Settings**
- **`pluginSettings`** — Plugin settings object (read/write, then call `saveSettings()`).
  In an instance api this is the plugin settings with the instance's overrides on top.
- **`saveSettings()`** — Persist `pluginSettings` to disk

### Generic settings page API

The generic page has `apiRole: "settings-editor"` and immutable `scopeKind`
(`plugin` or `instance`). Its `pluginSettings`/`initialSettings` are read-only
presentation copies, never live writers. Obtain `pluginApi.field("message")`
for a declared configuration leaf; read its `value`, and call `set(value)` only
from the control's explicit user event or committed input. Wrap the control in
`NPluginSettingsField` with that handle for inherited/override/pending state and
Reset. Compound preferences remain atomic top-level leaves.

Page `saveSettings()` commits buffered field intents only. The injected
`pluginApi.saveSettings(callback)` registers completion; it never publishes or
collects an effective snapshot. The shell session owns Apply and persistence.
Only `saved`/`nothing_to_save` plus `refreshState: current` acknowledge success;
failed/stale results retain local work. `settingsCompleted` precedes callbacks.

Field Reset stages removal to reveal the inherited/native lower level. Whole
instance configuration Reset removes declared configuration overrides, retaining
legacy content/operational/opaque siblings. Shared content commands may use
`contentField(key)` only in plugin scope; ordinary configuration Apply never
collects content. Explicit state/config/application actions retain their own
owners and are not undone by Cancel. Runtime API injection is rejected before
generic page construction. External pages must adopt the field contract.

See [editor ownership](../development/plugin-settings-editors.md) and
[field capabilities](../development/plugin-settings-field-capabilities.md).

`desktopWidgetSettings` is a separate, dedicated live-field editor. Use its
shell-provided live fields, not the runtime settings object or the generic
page's buffered Apply and dismissal contract.

### Theme (since 0.14)

Runtime, placed, and generic Settings entries receive a read-only, live
`pluginApi.theme`. Bind to it rather than sampling it once at startup. Pass
the same object explicitly to reusable children:

```qml
Item {
  id: root
  required property var pluginApi

  Rectangle {
    color: root.pluginApi.theme.mPrimary
  }

  PreviewCard {
    theme: root.pluginApi.theme
  }
}
```

`PreviewCard` declares `required property QtObject theme` and can bind to
`theme.mOnPrimary`, for example. The `m*` palette roles are typed colors
and track the rendered palette, including transition frames;
`isTransitioning` reports whether a transition is in progress.
`resolveColorKey`, `resolveOnColorKey`, and `resolveColorKeyOptional` accept
`primary`, `secondary`, `tertiary`, `standout`, and `error`. Unknown keys
return `mOnSurface`, `mSurface`, and `"transparent"`, respectively.
`colorKeyModel` is a read-only property with translated `{ key, name }` rows.
Each read returns a fresh array of frozen rows. Editing a local array does not
change the theme or another consumer's model; bindings update when the language
changes.

Font sizes (`fontSizeXXS` through `fontSizeXXXL` as defined by `Style`),
font weights, opacity tokens, `shadowBlurMax`, `tooltipDelay`,
`tooltipDelayLong`, `pillDelay`, `baseWidgetSize`, and `sliderWidth` are
constants. Multiply a font size by `uiScaleRatio` explicitly when needed.
Scale, margins (including double margins), borders, regular and input radii,
animation durations, capsule styling, and `boxBorderColor` are live.
`pixelAlignCenter` and `toOdd` are geometry helpers.

For a placed widget, use `pluginApi.layoutFor(item)` for its actual layout;
a zero measurement can be valid on a barless output. `barHeight`,
`capsuleHeight`, `barFontSize`, and their `get...ForScreen` variants are
compatibility reads for cases such as detached views. The host owns the
values: the theme cannot change settings, apply a scheme, or reload files.
A preview host can supply independent values; defaults from shared shell
widgets remain native unless the plugin overrides their bindings.

### Other runtime API members

**Shared state** (see [Shared state](#shared-state))
- **`state`** — Plugin-wide object, the same for every instance
- **`stateLoaded`** — `true` once the state file has been read
- **`saveState()`** — Persist `state` to disk

**Entry point references** (set by the shell after load; treat as read-only)
- **`mainInstance`**, **`barWidget`**, **`desktopWidget`**, **`controlCenterWidget`**, **`launcherProvider`**

**Panels**
- **`panelOpenScreen`** — The screen this api's panel is open on, `null` when closed.
  Set before the panel content loads.
- **`openPanel(screen, buttonItem)`**, **`togglePanel(screen, buttonItem)`**,
  **`closePanel(screen)`** — Control this plugin's panel. In an instance api, open and
  toggle use that instance's api for the panel.

**Launcher**
- **`openLauncher(screen)`**, **`closeLauncher(screen)`**, **`toggleLauncher(screen)`**

**Wallpaper (since 0.14)**

Use `pluginApi.wallpaper` instead of importing the shell's wallpaper service
or invoking its CLI from a plugin. The shell still owns admission and display.

- `current(screenName)` reads the wallpaper shown on that output.
- `snapshot()` returns a detached `{screenName: {light, dark}}` map of the
  saved per-output appearances, not workspace overrides. A shared path is returned in both
  slots, and unset slots are empty strings.
- `request(path, {screen, slot}, onSettled)` asks the shell to apply a path.
  Omit `screen` for all outputs and `slot` for the active appearance. Explicit
  slots are `"light"` and `"dark"`; the shell still honors linked appearances.
  With per-workspace wallpapers, ordinary requests target the active workspace.
  To restore a slot from `snapshot()`, use `{screen, slot, scope: "output"}`.
  Both fields are required. The shell writes that output's saved slot (both
  slots if linked) and leaves workspace overrides and solid color mode unchanged.
  Pass an empty string to restore an unset slot.
  The optional callback receives `{ok, reason}` once for this request only.
  A committed request has an empty `reason`; replacement by newer intent can
  settle with `"superseded"`. A host without a writer reports `"refused"` and
  leaves the wallpaper unchanged.
  In a mounted wallpaper source, the panel chooses the output and appearance.
  Omit the target to use that selection, or supply fields matching it. An
  output-scope request is allowed only when the panel targets that one output.
  A conflicting target settles with `{ok: false, reason: "target-conflict"}`
  without applying the image anywhere.
- `download(url, fileName, onDone, sha256?)` saves a validated HTTP(S) image in the
  user's wallpaper folder without applying it. Only the basename of `fileName`
  is used. A file with the same name and bytes can be reused; other existing
  files are not replaced. The callback receives `{ok, path, error}` once.
  Optionally pass a 64-digit hexadecimal SHA-256. The shell checks the exact
  retained bytes before publishing the file. A mismatch returns
  `code: "checksum-mismatch"` without writing a file; an invalid digest returns
  `code: "invalid-checksum"`. Retry can use the same name after a mismatch.
  On success `path` is an absolute local path and `error` is empty. On failure
  `path` is empty and `error` describes the failure. Use `request` to apply the
  saved image; plugins do not write into the wallpaper folder themselves.
- `changed(screenName, path)` reports the output's effective wallpaper after
  a wallpaper update. Connect to the facade, e.g.
  `Connections { target: root.pluginApi?.wallpaper ?? null }`.
- `directory` is the configured wallpaper folder for the selected output in
  a mounted wallpaper source view. Other plugin views receive an empty string.
- `isFavorite(path)` tests for a favorite, and `favorite(path)` returns a
  detached `{appearance, paletteColors}` or `null`. `favoritePaths` lists
  the favorite paths for ordering. Listen to `favoritesChanged(path)` for
  shell edits, including changes to a favorite's palette.
- `setFavorite(path, on)` accepts an absolute local path and a boolean. `true`
  requests that the image be applied and starred using the current panel
  target; the shell records its palette only after successful application.
  When light and dark are linked, starring can move an existing favorite
  to the other appearance. `false` removes the favorite without applying it.
  The return value means the intent was accepted, not that wallpaper
  admission has completed. Outside the panel, the target is all outputs in
  the current appearance. `favoriteAppearance` and `favoriteLinkedAppearances`
  report the applicable appearance and link mode for controls.

**Folder browser**

Use `pluginApi.folderBrowser` as a `Loader.sourceComponent`. It shows the
shell's path bar and file listing, without portal prompts or file mutation.
`rootPath` is the starting and Home folder, not a navigation boundary;
`currentPath` reports the current folder. Bind `filterText` to your search
field for case-insensitive name matching across navigation. Optionally set
`mimeType` (for example `"image/*"`); folders are still browsable. `viewMode`
is `"grid"`, `"compact"` or `"list"`. Handle `fileActivated(path)` to use a
file selected by double-click or Enter; folder activation navigates instead.
`priorityPaths` moves matching entries ahead of the normal sort. A
`fileAccessory` component may expose a `path` string to receive each file's
path and `handleTap(position)` to receive a tap in its local coordinates.
`fileAccessoryWidth` reserves its lane in compact and list modes.

**Translations**
- **`tr(key, interpolations)`**, **`trp(key, count, interpolations)`**, **`hasTranslation(key)`**
- **`currentLanguage`** — Active language code
- **`translationVersion`** — Increments when translations change; bindings that use `tr` should depend on it

**Other**
- **`getConfig(callback)`** — Read the plugin's layered config (shipped defaults plus the user override)
- **`withCurrentScreen(callback)`** — Calls `callback` with the screen under the cursor
- **`pluginTranslations`**, **`pluginFallbackTranslations`**, **`ipcHandlers`** — Shell-internal storage; do not write to them

### Lock Screen API
Lock screen components receive additional properties from the shell:
- **`lockContext`** — Authentication context (PAM). Provides `passwordText`, `tryUnlock()`.
  The preview passes a stand-in with the same fields that never authenticates:
  `tryUnlock()` does nothing, and emitting `lockContext.unlocked()` closes the preview.
  There `lockContext.preview` is `true`: don't suspend, log out or power off then.
- **`screen`** — The screen the lock surface is on (for wallpaper)
- **`lockScreenApi`** — Object with the lock screen settings the shell passes:
  `compactMode`, `animationsEnabled`, `clockStyle`, `clockFormat`, `passwordChars`,
  `showSessionButtons`, `showHibernate`, `showMediaControls`, `showCountdown`,
  `countdownDuration`, `lockBlur`, `lockTint`. Read them as `lockScreenApi.compactMode`, etc.
- **`pluginApi`** — The plugin API (only for non-default plugins)

### Services
Some existing plugins still depend on shell data, update interception or
shared controls (`qs.Widgets`). Those dependencies are not replacements for
the host APIs. Prefer the documented plugin APIs for new integrations.

A native Main applying the active profile can request a palette refresh with
`pluginApi.requestProfileThemeReload(callback)`. A `true` return means only
that the request was admitted. Wait for `status: "reloaded"` before advancing
the profile operation; handle a failure receipt or synchronous refusal. A
retired revision does not receive completion. This API does not accept a path
or provide a fallback in a preview island.

### Images

Show images that can come from outside your plugin (user files, downloads,
covers, avatars, thumbnails) with the shell's image widgets instead of
`Image`/`AnimatedImage`/`IconImage`: `NImage`, `NImageRounded`, `NImageIcon`,
and `NImageText` for rich text or Markdown that may contain images. They
render natively when Qt can (WebP needs `qt6-imageformats`) and otherwise
show a validated PNG or animated GIF decoded by ImageMagick/FFmpeg; a failure
is labelled, not silent. Do not run your own `magick`/`ffmpeg` conversions:
ask `ImageCacheService` for thumbnails. `Text` that shows data sets
`textFormat: Text.PlainText`. Fixed images shipped with the plugin may use
`Image` directly. The shell's image boundary check lists every other use.
Details: [image sources](../development/image-sources.md).

### Declaring actions

An optional manifest `actions` list describes user-facing operations. Loaded
plugins can contribute actions from their Main `IpcHandler` or from their panel
entry point. Unavailable actions are absent, never disabled.

```json
"actions": [{
  "id": "toggle",
  "label": "Clipboard panel",
  "description": "Toggle the clipboard plugin panel.",
  "icon": "clipboard",
  "command": "atmosphera ipc plugin:clipboard toggle"
}]
```

| Field | Contract |
|---|---|
| `id` | Lowercase letter followed by lowercase letters, digits or hyphens; unique within the source |
| `label`, `description` | Non-empty single-line strings |
| `icon` | Key from the shell's built-in icon set |
| `command` | For a Main action: exactly `atmosphera ipc <target> <function>`, safe words separated by single spaces |
| `arguments` | For a Main action: optional ordered list of typed arguments, each with `name`, `label`, `type` and a valid `default` |
| `panel` | For a panel action: `open`, `toggle` or `close`; requires `entryPoints.panel` and replaces both `command` and `arguments` |

Argument names start with a lowercase letter and contain only letters/digits.
Types are `choice` (non-empty unique `{value, label}` choices), `number` (integer,
optional integer `min`/`max` and string `unit`) and `text` (non-empty single line).
Unknown keys are rejected, including on arguments and choices. Every argument
needs a valid default; placeholders are not commands. Plugin actions do not set
`group`, `requiresPlugin` or `compositor`: those are core-catalog fields only.

The compatibility gate checks icons, duplicate IDs and commands. It checks
Main actions against the plugin's real Main entry point for target/function,
arity and supported parameter types. Parameters require an explicit `string` type; `int` is also
accepted for number arguments. Untyped and `var` parameters are not registered
by Quickshell IPC. A handler may have at most ten parameters, and its return type
must also be IPC-compatible (no annotation, `void`, `var`, `string`, `int`, `bool`,
`real` or `color`). Do not declare helpers merely because they are callable.

A panel-only plugin does not need to add a Main entry point:

```json
"entryPoints": {"panel": "Panel.qml"},
"actions": [{
  "id": "toggle",
  "label": "My panel",
  "description": "Toggle my panel.",
  "icon": "terminal",
  "panel": "toggle"
}]
```

The picker saves `atmosphera ipc plugin togglePanel <plugin-key>` (or
`openPanel`/`closePanel`) using the installed plugin's key. A literal hot-corner
command uses the corner's output; a CLI invocation uses the current output.
Set `minAtmospheraVersion` to the first released shell that supports panel
actions, or to a later release if the plugin needs other features.

Existing `atmosphera ipc niriWindowsMap open|toggle|close` spellings remain
accepted by the CLI and the hot-corner command reader via
`Assets/Actions/legacy-panel-commands.tsv`. The same table preserves picker
actions for matching installed plugin versions that have a panel but omit
`actions`; a manifest that declares actions always wins. Retire the compatibility
rows only in an announced breaking shell release after their replacement has
shipped. An updated plugin manifest alone is not a removal trigger: external
bindings may still use the old command.

### Using the action registry

Import `qs.Services.Actions` and require `minAtmospheraVersion: "0.10.0"`.
`ActionRegistry.ready` reports core-catalog loading; `actions` contains plain
objects with `key`, `section`, `group`, `label`, `description`, `icon`, `command`
and `arguments`. Plugin groups use their manifest names; keys are qualified by
the installed plugin key. Core groups retain catalog order. The registry's
`revision` increments when plugins load, unload or reload.

`compose(action, values)` takes values keyed by argument name, using defaults for
missing values, and returns a safely quoted command (or `""` for an invalid
value). `match(command)` returns `{action, values}` only when that command is
exactly reproduced by composition; otherwise it returns null. Use
`displayLabel(action, values)` for the action and chosen argument labels. Keep
the literal stored command visible: recognition never rewrites custom input.

### Data-driven launcher providers

An asynchronous `launcherProvider` can publish `signal resultsChanged` when
its data or readiness changes. The launcher observes this signal through the
same registration path as built-in providers and reprojects the current query,
preserving the selected result by identity. Publish completion even when the
query is unchanged. `getResults(query)` reads current data; it does not start
loads or freeze a completed query. Show a loading placeholder only while no
usable records exist; cached results remain usable during a background refresh.

A refresh keeps the result row of every item whose identity is unchanged and
only adds, moves and removes the others. The identity is the provider plus the
first of `windowId`, `clipboardId`, `appId`, `usageKey`, `id` or `name` (the
same rule that preserves the selection), so give rows a stable `id`. Rank or
score never takes part. `prepareItem(item)` runs once while an item is shown.
To reload one item's image from `getImageUrl(item)`, emit
`signal itemImageChanged(var identity)` with that item's identity value; only
its rows react. A provider-wide `imageRevision` property still re-reads every
row. `getResults(query)` runs on every keystroke: derive anything costly from
your data when the data changes, not per query.

Provider instances persist across launcher opens, while the live launcher and
its signal subscriptions do not. A provider can finish loading with no launcher
attached; its cached data is used on the next open. Existing providers that
call `launcher.updateResults()` remain supported.

A plugin result's `onActivate`, `onAutoPaste`, and row action callbacks may
accept a `host` argument. This also applies to `onActivate` for entries returned
by `commands()`: the launcher remembers the source provider even if the entry
omits `provider`. Use `host.showToast({ kind: "notice", title: "Copied" })`
to show feedback on the invoking launcher's output. The capability is revoked
when that launcher closes or the provider is replaced. A revoked call returns
`false` and warns once for that capability. Callbacks that don't need feedback
can ignore the argument.

For an asynchronous result, take a receipt while the action host is current:
`const receipt = host?.deferToast?.()`. Call `receipt?.show(options)` when the
operation finishes, even if the launcher has closed. It is single-use (even
if the request is invalid), expires after 30 seconds, and only submits to the
original output while that output, provider instance, and plugin revision are
still current. A stale call returns `false` and warns at most once per receipt.

## Instances

- A **plugin** is the code plus its plugin-level settings and shared state. It is
  the class.
- An **instance** is a plugin plus a configuration. Placing a plugin's bar widget,
  control-center shortcut or desktop widget creates an instance. The same plugin
  can have any number of instances, and an instance need not be unique.
- An instance keeps only the values it overrides, under `instanceSettings` in its
  entry in the widget list (`Settings.data`). Nothing else is stored per instance.
- **Monitors.** One entry in the shared bar list is one instance, drawn on every
  monitor that uses that list. A monitor with its own widget list has its own
  instances.
- **Settings.** A placed widget's `pluginSettings` is the plugin settings with the
  instance's overrides on top. A change to the plugin settings reaches every instance
  that does not override that value.
- **Saving.** `saveSettings()` from a placed widget stores only the values that differ
  from the plugin settings, in that widget's instance. It never changes the plugin
  settings. `resetSettings()` on the instance api removes all of its overrides.
- **Settings page.** Settings -> Plugins edits the plugin level. The gear on a plugin
  entry in the bar, control-center or desktop widget settings opens the same settings
  page for that captured instance. Runtime desktop Settings selects the same owner.
  Only explicit field intents become sparse overrides. "Reset instance
  configuration" removes declared configuration overrides, not legacy content.
- **Panels.** `openPanel()` and `togglePanel()` on a widget's `pluginApi` open the panel
  with that instance's api, so the panel sees that instance's settings.

## Shared state

Use `pluginSettings` for values the user configures. Use `state` for values the
plugin records for itself: caches, last-known values, counters.

- `state` is a plain object, shared by the plugin and all its instances.
- It is stored as `state.json` in `plugins/<plugin id>/` under the state directory:
  `$ATMOSPHERA_STATE_DIR`, else `$XDG_STATE_HOME/atmosphera/`, else
  `~/.local/state/atmosphera/`. Plugin settings are stored separately, in
  `~/.config/atmosphera/settings/plugins/<plugin id>.json`.
- The state is loaded before any entry point is created. A missing file starts
  empty. A corrupt file is kept as `state.json.corrupt-<time>` and the state starts
  empty.
- Change `state` and call `saveState()`. The save is atomic (temporary file, then
  rename) and it reassigns `state` so that bindings in instances re-evaluate. Store
  only JSON-serializable values.

## Retired plugins

- `hot-corners` is built into the shell from 0.10.0 (Settings -> General -> Hot
  corners). On the first start of 0.10.0, plugins registry migration v6 imports
  commands from enabled installs into empty shell corners only, backs the plugin
  up under `~/.config/atmosphera/backups/plugins-v6-<time>/` and uninstalls it.
  Commands from disabled installs or for already configured shell corners remain
  available in that backup. Failed reads, backup or settings saves leave the
  migration pending and the plugin installed for a later start.
- `plugin-manager` is retired in 0.14. The shell disables installed copies at
  startup without removing their files or settings. Install plugins via
  Settings -> Plugins -> Available.

## Example Plugin

A complete example lock screen plugin is available at
[`builtin/plugins/demo-custom-lockscreen/`](https://github.com/atmosphera-dev/atmosphera/tree/main/builtin/plugins/demo-custom-lockscreen).
