# Changelog

## [0.15.10] - 2027-01-01

The file chooser has a new look and a new engine. The setup can always be left,
even when a step fails, and shows the Atmosphera logo, as About does; the dock
shows the "A" alone. Shortcuts and Developer Mode keep working after an update
without logging out.

There is one new required package, `qt6-fioqml`. It and the other changes that
can affect an existing setup are listed under "Upgrade notes".

### 2027-01-01

**Fixes**

When the keyboard shortcuts can't be applied, the setup no longer locks every
button. Skip closes it at once and keeps the other choices, Back gives the
steps free, and "Try again" repeats what failed. Skip also works when a step
takes unusually long. Shortcuts that aren't applied are tried again at the next
login, and a notification says so. If applying them fails at the start of the
shell, another style can still be chosen. The setup and Settings > General >
Shortcuts say in plain words what is wrong, in every language.

On small or scaled screens the setup stays within its panel: where the names of
the steps don't fit, only the current one shows its name.

- Report a kept style once it is saved (`7c872fd62`)
- Track every skipped setup by itself (`575c447ab`)
- Check the wallpaper of a setup that waited (`e130d133e`)
- Notice when a later style was stored (`b2f943a85`)
- Let the user leave the setup after a failure (`a28040bd2`)
- Let a caller withdraw its shortcuts request (`dea6aa849`)
- Keep the setup within its panel (`d3025e650`)
- Say that Ctrl+arrows need niri (`2cc948a64`)

### 2026-12-31

**Fixes**

After an update of niri, a restarted shell refused the running niri, so the
shortcuts couldn't be changed and the setup couldn't be finished until the next
login. With Developer Mode on, a restart after an update of Atmosphera ended in
Safe Mode; now the edits are used over the new version. If a program still uses
the folder of the edits, the system shell starts and names that folder.

The shell no longer waits for the disk when a panel or notification closes.
Controls could stop working until they were created again; that is fixed for
everything but the lock screens.

About says "Quickshell" instead of "Noctalia QS" and shows the used disk space
instead of "NaN GB". The setup names the right keys of the macOS style, and
says that it needs xremap and the `input` group. The documentation button opens
Atmosphera's own README.

In the file chooser, a refused delete is explained for each item, names that
look like an address are taken as names, and the keyboard stays where it was
while the sidebar refreshes, a question appears or the preview closes.

- Open Atmosphera's own documentation (`54474d87b`)
- Describe the dock step and the macOS shortcuts as they are (`7f199b2a8`)
- Show Quickshell and the used disk size in About (`27ad08d3e`)
- Recognize a running program after its update (`d0bf84e7a`)
- Mount Developer Mode again after an update (`9d5526cfd`)
- Keep Qt's window cache in memory instead of turning it off (`4b19a73c3`)
- Announce what a delete left behind when its folder is gone (`615206b7a`)
- Leave the lock screens as they are for now (`6c9274e98`)
- Give the keys back to the list when the preview ends (`172af9380`)
- Close open menus when a question appears (`d2317031c`)
- Say what a delete left behind when its folder is gone (`7c03bba84`)
- Take a name like `file:notes.txt` as a name (`1dc1706d7`)
- Give the player only real video outputs (`c6f5a113e`)
- Keep objects whole while they are created (`75374687e`)
- Wait for the retry of a refused folder (`01e64a10e`)
- Move a favorite with its duplicates (`0d3a5a50e`)
- Keep the keyboard and questions where the user is (`1d2563e8b`)
- Complete file addresses in the right folder (`2dd4b44bc`)
- Explain refused deletes per item (`74b0fb37a`)
- Keep windows independent of the disk when they close (`c1f8cff61`)

**Features**

The dock's launcher is the "A" without the circle. The round logo is on the
first screen of the setup, where it grows with the free space, and on the About
page. A launcher icon that you chose yourself stays.

- Show the logo in About (`1de488d8f`)
- Welcome with the logo in the setup (`933a1df07`)
- Show the A alone as the dock's launcher (`1fd4d636c`)

**Performance**

- Create the marks on file tiles only when shown (`5e761c162`)

**Cleanup**

The shell no longer asks GitHub for a list of contributors that nothing showed.

- Remove unused texts (`1ae54f141`)
- Stop fetching contributors (`58c4dc554`)

**Tests**

Nothing here changes the installed shell.

- Give long file chooser runs their time and wait for the lists (`c5d68a53c`)
- Report a crashed fixture check (`5908e4bcb`)
- Don't take a silent child for a clean one (`10df1d0e4`)
- Run the file chooser with the shell's Qt settings (`910709485`)
- Give the complete walk time on slow machines (`c02d56187`)
- Send a double-click as one gesture (`70f5cf666`)
- Accept relative paths in the window disk check (`804eb58ea`)
- Report a run that stops early (`b258f8776`)
- Keep test windows at one size (`ea26b7d19`)
- Follow the file name field in the portal run (`52ebc9579`)

### 2026-12-30

**Upgrade notes**

The shell needs `qt6-fioqml` 0.1.0 or later and doesn't start without it. The
AUR packages and the Nix flake bring it along. After a manual install, install
it before you update.

A delete in the file chooser that is still running when the shell quits stops
there, with the remaining files left in place.

- Require `qt6-fioqml` 0.1.0 (`77bb097f5`)

**Features**

The file chooser no longer dims or blocks the screen: the bar and other windows
can be used while it is open, and it can be dragged by its top row. The path
has the top row, and a click turns it into a text field. The file name, the
type and the buttons share one bar at the bottom. Layout, size, sorting,
thumbnails and hidden files are in one View button. In the sidebar, favorites
are reordered by dragging, and drives that aren't mounted get a mount button.

Replacing and deleting ask on one card that shows the files. Choosing a folder
shows folders only. In a narrow window the sidebar becomes a popup.

- Leave the bar and other windows usable (`c2f7606e3`)
- Quieter questions, preview and empty states (`183b0dcf9`)
- Put name, type and buttons in one bar (`df051d921`)
- Regroup the sidebar (`4828c9d64`)
- Give the path the top row (`9e9b0a550`)
- Gather view options in one button (`c881a8db1`)

**Fixes**

Files whose names aren't valid text can be used. A folder that is replaced
while an operation runs no longer holds the file chooser up.

- Watch suggestion inputs only while in use (`1a886d803`)
- Keep names that are not valid text (`030929c6b`)
- Release an operation when its folder is replaced (`fc37eb137`)
- Finish navigation to the folder already shown (`2458402fc`)
- Drop queued work with its dialog (`5b05d9eaa`)

**Refactoring**

The file chooser lists folders and changes files with fioqml instead of its own
helper programs, and no longer asks for changes at intervals.

- Change files with fioqml (`1854bf7fc`)
- List folders with fioqml (`3d03345f8`)

**Tests**

Nothing here changes the installed shell.

- Check the preview by what it shows (`fa9387bd2`)
- Wait until the listing is settled (`ace4affba`)
- Hold only the check a case means (`97f0ae2f5`)

## [0.15.9] - 2026-12-31

The dock is new: icons grow under the pointer, starting apps bounce, and apps
are kept, moved and removed by dragging. It also has new defaults, so it looks
different after updating, except for dock settings stored in your profile. A
dock that doesn't hide now keeps its row free of windows.

The rest is mostly fixes, in nearly every part of the shell. Changes that can
affect an existing setup or a script are listed under "Upgrade notes" at
2026-12-30, 2026-12-29 and 2026-12-25. No required dependency has changed.

### 2026-12-31

**Fixes**

Settings > About no longer freezes the shell, and release notes open at once
however long they are. "All Done!" in the setup no longer stops on some first
starts, where it saved nothing until "Retry" was used.
Stopping the shell while niri checks the config leaves the config as it was. A
tooltip no longer takes clicks: they reach what is below it, such as the next
row of a list.

- Keep a wheel scroll within changing content (`624a32992`)
- Give back scroll bar room after a size change (`05812beb7`)
- Keep the update dialog and About apart (`93561abb1`)
- Never publish after a cancellation or a late change (`98a676d17`)
- Open release notes of any length without freezing (`2276c4a52`)
- Start over when a niri include changes during validation (`699a0ebc1`)
- Let clicks through a tooltip to what is below (`78ab5e30f`)

**Tests**

The release notes test shows that the shell keeps answering while the whole
changelog is laid out. Nothing here changes the installed shell.

- Prove that calls are answered during the layout (`0e389b54b`)

### 2026-12-30

**Upgrade notes**

`atmosphera ipc` ends with exit code 1 when the reply is one line that starts
with `error: `. The new `dock` commands refuse a call that way. The
`inputmethod` commands already replied like that but ended with 0, so check
scripts that use them. Other commands, such as those of `plugin`, still end
with 0 when they refuse.

- Let `atmosphera ipc` fail on a refusal, and manage dock items with it (`6abe9277c`)

**Fixes**

An always visible dock also stays clear of a bar on the same edge that hides or
reserves no space. Items that are added, moved or removed end up where the dock
shows them, also when kept apps are mixed with other running ones.

- Refuse IPC calls in one line (`f74e46655`)
- Add, move and remove dock items as they are shown (`36537862e`)
- Stay clear of a bar that reserves no space (`2835d3db5`)

**Features**

Apps no longer have to run to get into the dock: keep them from the launcher,
or in the new Apps page of the dock settings, which also moves and removes
them. Separators can be added from an app's menu in the dock and dragged like
an app. Scripts can do the same with `atmosphera ipc dock`: `list`, `add`,
`addAt`, `addSeparator`, `addSeparatorAt`, `move` and `remove`.

- Keep apps from the launcher and the settings (`b3cdeca0f`)
- Add separators among the kept apps (`fff28a976`)

**Packaging**

The Nix flake moves to a newer nixpkgs revision.

- Update flake inputs (`02ea6cf79`)

**Tests**

The dock tests tell the dock's windows apart by name. Nothing here changes the
installed shell.

- Expect a hidden dock to stay loaded (`0c0a598c1`)

### 2026-12-29

**Upgrade notes**

The dock looks and works differently after updating. Dock settings stored in
your profile stay as they are; everything else follows the new defaults. Hiding
the dock until the pointer reaches the edge is still the default.

- A dock that doesn't hide keeps its row free of windows. "Exclusive" is gone from the list and counts as always visible, and a dock can no longer lie over windows all the time (`f2088b4cf`)
- The launcher button shows the Atmosphera logo unless you chose an icon for it. It no longer follows the bar's launcher icon (`75189c469`)
- The dock's background is as translucent as the bar's. An opacity you have saved for the dock stays; "Use separate dock opacity" in the dock settings switches between the two (`14fb179be`)
- New defaults: a launcher button at the start, kept apps first with a divider before other running apps, one icon per app, a single dot under every running app, and no fading of apps that don't run (`608c1d794`)

**Fixes**

Deleting a folder in the file chooser no longer erases a drive or network share
that is mounted inside it. Such a folder is left alone, and the chooser says
why. A dock with many apps shrinks to fit a short screen, and the icons of a
hidden dock are ready when it comes out.

- Wait for the stand-in icon as well (`d2383e6fd`)
- Keep mounted drives when deleting a folder (`eb3cee80c`)
- Settle on missing launcher icons and scale them once (`0ae2167a6`)
- Keep icons ready while the dock is hidden (`6aadeb196`)
- Keep every dock icon within reach on short screens (`0b10d5294`)

**Features**

The dock works like the classic macOS dock. In the floating dock, icons grow
under the pointer; the size can be set or turned off in the dock settings. An
app that is starting bounces until its window opens. Drag a running app among
the kept ones to keep it, and drag a kept app out of the dock to remove it. The
menu of an app says "Keep in Dock" and "Remove from Dock", and a right-click
beside the icons opens a menu for the dock itself. A click on an app shows the
window you used last.

- Bounce starting apps and drag to keep or remove (`2d4cb09ad`)
- Magnify icons under the pointer (`4dc475e8b`)
- Give dock apps stable identities and a fixed order (`952c7886d`)

**Packaging**

The Nix flake moves to a newer nixpkgs revision.

- Update flake inputs (`b3aace0e6`)

**Tests**

The dock tests put the test machine's own settings back, also after a failure.
Nothing here changes the installed shell.

- Attempt every restoration (`ed9e8aa11`)
- Restore the guest's own Niri config (`a95213b45`)

### 2026-12-28

**Fixes**

App actions in the taskbar and workspace menus, such as "New window", start
with the same launch prefix, terminal and folder as the app itself. File checks
that hang on a slow folder end when a newer one replaces them. hyprtoolkit
colors go to the config folder that hyprtoolkit reads. On Mango, the commands
for switching workspaces and for turning screens off without losing the layout
are corrected, but they only work with a `qt6-mangowcqml` newer than 0.1.0, the
current release, which sends no commands. The migration of plugin data from
very old profiles survives a crash and a failed save.

- Pick the screen for the plugin instance a toggle acts on (`19a58652f`)
- Offer a kept screen only the launcher's own requests (`74975a95b`)
- Write the plugin key map one at a time (`23df6c35c`)
- Stop the plugin migration when the new keys can't be saved (`716f738ef`)
- Go on with the lock after a requested suspend (`1bc8ca5c1`)
- Let no other process stop the end of a command (`8b3cc9132`)
- Save the new plugin keys right after the files move (`4095dcf55`)
- Drop a pending data restore when its plugin is uninstalled (`1a33f88ee`)
- End jobs whose parent left the session (`8e6964ce3`)
- End a replaced file check with everything it started (`4593086ad`)
- Start app actions like the app itself (`d398e91d7`)
- Turn Mango screens off by power and keep the layout (`f18f30e59`)
- Switch Mango workspaces with a command it has (`991d356c4`)
- Give a command without input the end of its input (`74dde1ca1`)
- Tie app hook results to the content of their output (`4a0c3240e`)
- Write hyprtoolkit colors to the config folder (`21c1c53ba`)
- Let a plugin close what it opened on a kept screen (`5da8550e5`)
- Find GPUs in thermal zones again after a rescan (`8bf60ff28`)
- Send unasked dialog replies only to a pipe (`e10a4620e`)

**Features**

The Idle page says when hooks are turned off. The saved commands for screen
off, lock and suspend don't run then, and the note leads to the switch.

- Say on the Idle page that hooks are off (`e05581858`)

**Refactor**

Color generation and custom commands now end their processes with the same
program. Hooks of app themes can no longer be left running.

- Let one program end command groups (`cabbc7ef5`)

**Development**

The project's checks reuse a cached tooling image, so they no longer spend most
of their time building it. Nothing here changes the installed shell.

- Cache the tooling image's layers for a week (`6bbc7cf90`)
- Compile ConfigQml and NiriQml faster in the image (`b22d3ff6b`)

**Tests**

More outdated tests follow today's shell, and tests that failed at random now
wait for the event they need. Nothing here changes the installed shell.

- Count today's thumbnails in the leak runs (`33cf0ada4`)
- Follow the file chooser's requests instead of guessing at them (`500dd7653`)
- Empty the recent folders before their heading goes (`54dd4513e`)
- Give a starting file chooser time and say what it answered (`b59af2a8c`)
- Move the thumbnail run to today's decoder (`db01dc99c`)
- Judge the locker's unit adapter by what systemd recorded (`cc6d2e245`)
- Count what the image decoder is asked for (`7fcd1883a`)
- Wait for a shell that is still loading (`164b372bc`)
- Check the locker unit wrapper's look at its session (`e800bbc18`)
- Watch the lock state in the owner proofs (`995c92a7a`)
- Run the shortcut deployment cases as a real session does (`e79b25d2f`)
- Follow today's plugin layout and save in popup-close (`9799711f1`)
- Keep the machine's `nvidia-smi` out of the GPU scans (`935269c39`)
- Let a test step act only once (`1e124a14a`)
- Wait for a settings save that still runs (`1b9041054`)
- Let a foreign preview refuse the held read (`00e89fc1c`)
- Run the settings session on installed plugins (`c28f329d1`)
- Follow the settings page contracts of today (`54c320760`)
- Stop a follower only while it waits for it (`443c3fde7`)
- Open the settings of a widget that is in the bar (`6d311abc5`)

### 2026-12-26

**Fixes**

Apply, Close and leaving a page no longer stop working in Settings until the
shell is restarted, which happened now and then. An open panel with unsaved
edits stays open when its screen may no longer show panels. The Zed keymap is
edited only where a save at the same moment can't get lost. A save of the
plugin list that failed is tried again, and the migration of plugins from very
old profiles keeps their data, also when an older shell runs in between.

- Hold the helper objects of open windows and pages (`be0e95f4b`)
- Retry a failed restore of plugin data (`5dae46c8e`)
- Write the plugin list again after a failed save (`15ea01e42`)
- Bring back plugin data an older shell left behind (`a0b626a2a`)
- Keep the plugin key map until the plugin list has the new keys (`aa2f5ed24`)
- Keep a dialog reply nobody gave away from files (`ffb0e3e31`)
- Move a built-in plugin's own data with its key (`408264aa2`)
- Follow a plugin key that another shell moved again (`ec44da4de`)
- Keep the plugin key map where an older shell can't drop it (`12ff1823c`)
- Let every panel finish before its screen goes (`e798a4f08`)
- Forget an app hook's success before it runs again (`e50ee54ff`)
- Keep a dragged row's place apart from its own (`2aa4b4121`)
- Edit a Zed keymap only where no save can get lost (`9dffe2346`)
- Keep an open panel when its screen may no longer show one (`bb2d73089`)
- Never overwrite a save of the Zed keymap (`bff95dce1`)
- Let a sortable list keep its own changes for plugins (`45e7d7c5d`)

**Packaging**

The Nix flake moves to a newer nixpkgs revision.

- Update flake inputs (`a741c911e`)

**Tests**

The test runners check left-over processes more strictly. Nothing here changes
the installed shell.

- End Quickshell itself in the import crash cases (`69c9dda3f`)
- Close gaps a second review found in the runners (`d0ea36973`)

### 2026-12-25

**Upgrade notes**

These changes can affect a setup or a script that worked before. Settings you
have saved stay as they are.

- Screen-off, lock and suspend commands saved on the Idle page of an older version run again while hooks are on, unless the action has a new handler (`cae67af80`)
- On Labwc and similar compositors, install the optional `wlopm` to let the shell turn screens off (`15c32ce3b`)
- `atmosphera ipc dialog cancel` needs the reply path of the dialog to close, and closes no other one (`b1b9de98f`)
- In the macOS shortcut style on Niri, Ctrl with the arrow keys moves between columns and workspaces, and Option with the arrow keys is left to the application. An update doesn't replace your shortcut files: choose the style again or run `atmosphera bindings apply` (`b6aca01dd`)
- A display whose brightness can't be controlled has its slider disabled. It used to change the laptop panel (`1a53714ef`)
- Icons in the active window, taskbar and tray widgets keep their own colors unless "Colorize icons" is on. They were gray if that was never saved. In the same way, the media panel shows its visualizer only if the bar's media widget has it on (`7cc373d89`)
- The lock screen's Preview button opens a preview. It no longer locks the session or asks for a password (`f2b447e78`)
- `atmosphera ipc bar hideBar`, `showBar` and `toggle` act on every bar, also when only some of them hide by themselves (`1202d256e`)
- In `atmosphera ipc state all`, `lockScreenActive` now means a real lock. A preview has the new field `lockScreenPreviewActive` (`20b41b7cc`)
- An exclusive hook handler really replaces the built-in action. The action still ran after a handler that succeeded or took too long, so check exclusive handlers for shutdown, reboot and suspend (`978ed4935`)
- `atmosphera lock` ends with an error code when the shell refuses to lock (`6371c8913`)

**Fixes: themes, colors and wallpapers**

GTK apps get the shell's colors again: the templates wrote one file and
`gtk.css` imported another. Choosing a color scheme is no longer undone by a
wallpaper color run that finishes late. Editors installed while the shell runs
are themed without a restart. A template or app hook that fails is reported,
the other apps are still themed, and the failed one is tried again next time.
Hyprland and nano colors go to the folder that is really in use. Mango loads
the theme also when its config has other includes from the home folder. Rain,
graphs and waves are no longer drawn too dark. Wallpaper lists follow a
monitor's folder when it is changed outside the shell, a refresh no longer
leaves the list stuck, and changing the wallpaper on a second monitor no longer
overwrites a favorite's saved theme.

- Report when KDE applications could not be notified (`f07f9e333`)
- Remember by template which app hooks succeeded (`1ae7add50`)
- Report a failed shell palette as no colors (`2f6ae5064`)
- Tie the wallpaper hook to the colors of its own change (`0c4ad5418`)
- End a replaced color generation and report failed app themes (`44f9776ff`)
- Write Hyprland and nano colors where they are read (`c7b939554`)
- Keep an icon set's file names inside its folder (`8197f3eb4`)
- Don't show a wallpaper in the overview that the desktop no longer has (`a83513e8f`)
- Keep the selected carousel tile whole on small screens (`9191ad141`)
- Ask the color scheme server again after a broken reply (`d8c955f7c`)
- Keep surfaces with 0% opacity transparent (`b943cd354`)
- Add the Mango theme include next to other includes (`5adb17285`)
- Follow outside changes of wallpaper folders and keep favorite themes (`d482eecad`)
- Keep color alpha, palette pixel counts and valid JSON in templates (`25d77cfb6`)
- Fade translucent shader colors once and follow item opacity (`c17a7ac2b`)
- Show the current wallpaper in a newly opened overview (`2dfe4f8af`)
- Let a wallpaper refresh replace a running folder scan (`6f72f3162`)
- Keep known editors when looking for them fails (`e40b636c9`)
- Keep `gtk.css` when it can't be replaced (`424377443`)
- Save the shell colors before app hooks run (`f17a40366`)
- Theme editors that were installed after startup (`366fffe5a`)
- Import the GTK colors that the templates write (`6eb91722c`)
- End wallpaper color work when another scheme is chosen (`9dde71cdb`)

**Fixes: bar, dock and panels**

A bar can be turned off on one monitor, or on all of them, and Settings still
opens without any bar. An auto-hidden bar no longer leaves its background on
the screen, and it stays out while one of its menus is open. Tooltips and pills
open again when the pointer returns while they are fading. Escape and Tab no
longer stop working in the Settings window until a restart. Taskbar, workspace
and battery widget options apply at once. The tray drawer respects hidden
items, and tray items react to the wheel and to a click when they only have a
menu. In the dock, an app that is pinned but runs on another monitor keeps its
launcher, and pinned apps are recognized when their window has another name.
The Control Center changes the brightness of the screen it is on, and its
weather card is no longer cut off. Custom buttons can be reached with
`atmosphera custom` and also after a rename, and their commands end together
with everything they started.

- Keep Escape and Tab working in windows such as Settings (`9ab2e77cf`)
- Forget a panel when it is torn down (`2dd582d15`)
- Don't read what Qt has cleared from an input guard (`773120ea4`)
- Drop a queued workspace refresh when its widget is gone (`0a2db07d5`)
- Keep Settings reachable without any bar (`490079832`)
- End commands together with what they started (`a50f21484`)
- Turn the bar off on one monitor or on all (`cd37be4c3`)
- Make `atmosphera custom` reach custom buttons (`6058c58ca`)
- Watch folders that a path leaves with ".." (`54c6ae98d`)
- Start a file watcher again when it could not be started (`f31bb27e2`)
- Allow an output called "global" (`c395d42a5`)
- Bring back a bar whose display mode changed after a toggle (`2d79c5038`)
- Keep the focus turn of input guards working (`05cdc1d6f`)
- Reveal a bar on workspace switch by its own display mode (`fc65d9c8f`)
- Reach custom buttons over IPC after a rename (`0a65bbb30`)
- Size the weather card and the Control Center by their content (`144cfdfcf`)
- Control the brightness of the Control Center's own output (`0f943d56a`)
- Apply taskbar, workspace and battery options at once (`c6bf3d121`)
- Show the same tray items in the bar and in the drawer (`cf78541fc`)
- Keep pinned launchers and match dock apps by one identity (`25f1b20f9`)
- Keep the dock when its monitor's bar window is replaced (`b1c23634a`)
- Find the first and last grid rows under a fixed highlight (`32fd9e27b`)
- Drop the output of custom button checks (`c30ee50da`)
- Accept an answer to the discard question only once it is open (`cf4af0c85`)
- Let pills and tooltips open again while they are hiding (`c0a72507f`)
- Keep auto-hidden bars out while a menu is open (`793c4b98b`)
- Stop painting hidden bars and let clicks pass beside overlay panels (`1c13ab8db`)
- Give every bar its own auto-hide state from the start (`d3c118976`)
- Match button check icons and media visibility to the current choice (`269e6d3db`)
- Keep scrolling titles, grid fades and the color picker exact (`24756c16c`)
- Apply font and icon scale once (`c115e2feb`)
- Operate checkboxes and the discard question by keyboard (`18fe4a0eb`)

**Fixes: launcher, clipboard and dialogs**

The launcher shows the preview of the selected result, keeps the selection on
its row when results refresh, and fits on small screens. The calculator follows
the usual order of operations, so `2^3^2` and `(2+3)^2` are right. Emoji text
is never run as shell code. A clipboard entry that was deleted doesn't come
back, and an automatic paste is not typed into a window that took the focus in
the meantime. Apps start with their exact arguments, launch prefix and terminal
from the launcher, dock, taskbar and desktop alike. Dialogs opened by scripts
always answer: the caller gets an empty reply when no dialog can open or when
another one replaces it. Tab reaches the buttons of a dialog, and a survey
keeps two fields with the same label apart.

- Answer the caller when its dialog panel goes away (`134fcfa89`)
- Start every app with its exact words, prefix and terminal (`a9753cc85`)
- Fit the launcher and its preview on small screens (`86d007c9b`)
- Reach the dialog buttons with Tab (`3f0a2790f`)
- Watch the clipboard database set in cliphist's config (`c78f4edd4`)
- Never end a dialog reply that has a reader (`1d78306f4`)
- Keep one plugin's launcher error away from the other providers (`fb23bf7f7`)
- Close a plugin's launcher provider before unloading it (`20650b429`)
- Limit only the wait for a dialog reader (`a169cdb96`)
- Keep the launcher selection on its own setting (`9d4018f39`)
- Stop waiting for a dialog caller that no longer reads (`a800ec82d`)
- Give plugin providers to the launcher that opened last (`852a1491a`)
- Tell launcher rows of different providers apart (`e60a6af44`)
- Accept survey fields without a default (`9ef6ad6f0`)
- Parse calculator expressions instead of rewriting them (`3ea5128b4`)
- Keep survey fields with the same label apart (`843c38d85`)
- Pass survey fields through unchanged (`c84cef98f`)
- Send the empty reply when no dialog can open (`6f18a6b58`)
- Preview the selected launcher result, not its position (`cd3197f49`)
- Check the paste target again before typing (`a710bb35a`)
- Drop results of deleted or disabled clipboard history (`12921b01a`)
- Preview the selected clipboard entry (`b440fb8f3`)
- Treat emoji text and history paths as data (`b3913746d`)
- Ignore malformed custom emoji rows (`aeb2f0d93`)

**Fixes: notifications**

A notification button either reaches the app that sent it or says that it
failed. A monitor that is connected later shows the notifications that are
already open. Swiping an entry out of the history removes it for good, and
"today" and "yesterday" follow the calendar. Popups, toasts and the on-screen
display fit on small outputs, and toasts break long words.

- Keep closed popups closed and run replaced ones (`594da2055`)
- Break words that are wider than a toast (`511b718d4`)
- Show what replaces an expired popup (`6bf8a05a4`)
- Focus no window for an action that is gone (`b3ce05d38`)
- Notice a change in Markdown alone (`b8e10df44`)
- Fit cards and the on-screen display to small outputs (`4c323be0f`)
- Pass durations of warnings to the toast (`594fb8b2e`)
- Show current notifications on a new output (`24c75d4ae`)
- Keep swipes, day ranges and unread state exact (`d6ff252b3`)
- Deliver notification actions through the live sender (`3badd3e88`)

**Fixes: sound and media**

The last volume or mute change always arrives, also while an earlier one is
still being written. Two streams of the same app keep their own volume. A
picked player stays picked while it is paused, and dragging the position never
seeks another player or the next track. Closing one media view no longer stops
the visualizer of another. A short sound can no longer take over a running
timer alarm.

- Retry an unanswered mute once and only on its own device (`e8be2e5eb`)
- Write mute and volume independently (`c4be27d3b`)
- Send a mute first and repeat only unconfirmed steps (`e6f938c55`)
- Keep a stream's volume when its app name changes (`1fa8559da`)
- Deliver an accepted volume change to its own device (`729d83ebb`)
- Tell equal streams of one app apart (`56581015a`)
- Deliver the newest volume change and settle every `wpctl` call (`322914ed3`)
- Keep the picked player and tie a seek to its track (`dd8830c4d`)
- Give each view its own spectrum demand (`75f8153d0`)
- Keep each sound's player separate (`d33ee8550`)

**Fixes: network and Bluetooth**

Bluetooth can be turned on again when rfkill had blocked the adapter; until now
the switch did nothing. Airplane mode is read from the radios, so it is right
after Wi-Fi changes too, and Bluetooth stays off while it is on, also when
asked over IPC. The wired details show the interface that was clicked.

- Count airplane mode from when it is asked for (`300de5c1d`)
- Let the newest Bluetooth power request win (`1290843e2`)
- Refuse to turn on Bluetooth in airplane mode (`07c776037`)
- Run rfkill commands in the order asked (`96e8e4d5a`)
- Keep airplane mode while NetworkManager is away (`1147b08da`)
- Show the details of the clicked wired interface (`e20d818a9`)
- Derive airplane mode from the radios (`6c2d976d1`)
- Turn on a Bluetooth adapter that rfkill blocks (`9425b1124`)

**Fixes: displays, power and sensors**

Brightness follows the last slider position, the slider starts at the real
value, and a display that doesn't answer no longer blocks it. Night Light
leaves a `wlsunset` started by the user alone, and its action is offered only
when `wlsunset` is installed. Machines without a performance profile have
working power profile controls. Keep Awake works on compositors without the
Wayland idle protocol. Heat warnings also count a temperature that stays at the
same high value, tell two equal drives apart, and wait for the unlock instead
of showing behind the lock. CPU use no longer counts virtual machines twice,
and disks with spaces in their path show their usage. A low battery warning
appears once battery notices are turned on again.

- Drop answers of a replaced GPU scan (`0edfe217d`)
- Use `systemd-inhibit` when no Wayland inhibitor can work (`838fb9aa6`)
- Name the check that answers for a program (`d7ce70024`)
- Offer the Night Light action only with `wlsunset` (`415e89487`)
- Give a backlight only to the screen that uses it (`f4ef9b52e`)
- Repeat a heat warning given while the lock state was unknown (`a2c521319`)
- Find the panel's backlight on the other GPU (`f804db003`)
- Show a heat warning after the unlock, not behind the lock (`3ae9bd207`)
- Pause statistics and the visualizer behind a lock (`d88b538e6`)
- Stop the temperature logger without losing a line (`faa64b056`)
- Let heat warnings and history read sensors for themselves (`ee9cd5c1f`)
- Offer the power profiles that the system reports (`45d2445f7`)
- Keep a held-back low battery warning due (`4753b0ad0`)
- Keep program checks of different runs apart (`92239c53c`)
- Show disks whose path contains spaces (`4b8fe468a`)
- Correct CPU use with virtual machines and compact speeds (`3ee331faa`)
- Tell sensors of equal devices apart (`658ef0762`)
- Resume after a sensor or log worker ends (`f7b80b042`)
- Count steady hot readings toward the warning (`2d9b803ff`)
- End the manual Night Light schedule when leaving it (`ef4cd0c3f`)
- Manage only the shell's own `wlsunset` (`090c72943`)
- Show the first brightness reading and zero in the slider (`82a575deb`)
- Drop brightness replies meant for another display (`2378fe202`)
- Send the newest brightness request to the display (`4c6842908`)

**Fixes: lock screen, session and hooks**

Icon packs from plugins work on the lock screen, music bars move while they are
shown, and a missing forecast no longer shows "NaN". Buttons in the lock screen
preview do nothing, so it can't suspend or shut down the computer. Closing the
session menu cancels its countdown at once. Hooks no longer get in each other's
way: a power action waits for its own hook, only the last power choice is
carried out, and a repeated one doesn't run the hook twice. As before, a
session hook may take as long as it needs. The bundled lock screen demo follows
its own settings. Switching to another shell with `atmosphera-session` checks
it first, so a mistyped name no longer leaves the desktop without a shell.

- Give the lock screen demo a defined password character (`e687f725e`)
- Don't report a secure lock after the lock ended (`911eee742`)
- Don't take a restarted logind for an unlock (`38b74a9ba`)
- Close the lock screen preview at once and start the shell that was checked (`6689a81db`)
- Keep the preview's session buttons from acting (`28a8e8418`)
- Find the next shell before stopping the running one (`dccd1a9bd`)
- Follow the demo's own settings in the real locker (`b7c8ea844`)
- Read sound exactly while the lock screen's bars are shown (`880d89e2c`)
- Carry out only the newest power request, in its own way (`e3c37498a`)
- Make custom commands and exclusive handlers take their turn (`6e3ba9209`)
- Keep our own lock when its hint is still from before (`a18e02dce`)
- Keep power requests in the order they were asked for (`5cc93a4ec`)
- Run a hook once when its power action is repeated (`4d83358e4`)
- Trust the lock hint of the discovered session (`58f45c070`)
- Run one session hook at a time (`7dc441ac7`)
- Hold what a lock closes until an unlock is seen (`96fcf3532`)
- Copy the lock request map once per notification (`9ab7f58ed`)
- Let a session hook take as long as it needs (`ef2d6ab02`)
- Treat every lock request ID as data (`646a54fd1`)
- Limit session hooks to 60 seconds (taken back later that day) (`8ff1e0a82`)
- Give every hook run its own process, timer and callback (`a1a1f1b44`)
- Keep damaged and removed icon packs to themselves (`3f8013243`)
- Read an icon pack's file list as data on the lock screen (`baa7397b9`)
- Find icon packs in their version folder on the lock screen (`e59050cd3`)
- Stop a dismissed session menu from acting (`cfd44d4c1`)
- Show only the forecast days there are (`6d2132692`)

**Fixes: weather, calendar and dark mode**

A new place no longer gets the weather of the previous one. A dark mode
schedule by sunrise and sunset works with weather turned off and makes no
weather request then. The calendar notices a provider that is installed or
turned on later. It shows events on days of the neighboring months, opens the
day that was clicked, and moves "today" at midnight. All-day events have their
right length. The weather widget on the desktop shows temperatures at zero and
below.

- Forget a cleared place for good (`6dabbf54f`)
- Treat calendar data saved without all-day marks as absent (`48e47e44e`)
- Take all-day events from the calendar data (`ee452ccf8`)
- Show highs and lows at zero and below (`3aa6dae87`)
- Compute calendar days in local dates (`383f55b84`)
- Delete the saved place when it is cleared (`edab9d1c1`)
- Keep the only sunrise or sunset of a day (`155222a17`)
- Calculate sunrise and sunset without a forecast (`86371ee60`)
- End the query of a calendar provider that is turned off (`9f545d9ab`)
- Check again for a calendar provider (`09bb26332`)
- Follow only the current dark mode schedule (`2267bd922`)
- Get sunrise and sunset for dark mode while weather is hidden (`f2bc9d52c`)
- Use only the answer to the current location request (`c58c9b8c8`)

**Fixes: settings and setup**

Changes made while another one is being saved are kept instead of dropped.
Leaving a page asks about unsaved hook, idle and widget edits. Opening a
session menu entry no longer replaces its shortcut, and the Control Center,
calendar and session menu pages change only the row that was edited. Search
finds every setting that shares its name with another and opens the right page.
The setup wizard applies the wallpaper it offers, but never replaces one that
is already chosen. `atmosphera setup` for Hyprland and Mango no longer deletes
config lines after a damaged Atmosphera block; it stops and names the line.
Romanian can be selected, and texts that showed raw placeholders or keys are
repaired.

- Let a second quick click undo the first (`ae050452d`)
- Let one owner hold the open tab (`951810d32`)
- Keep numbers following their setting after an edit (`6bb719343`)
- Keep a chosen color following its setting (`ed1237cb0`)
- Keep unsaved hook, idle and widget edits when leaving (`e8d72e5fe`)
- Change only the edited card or session action (`1991ee445`)
- Offer the Compositor tab in the "Open settings tab" action (`1ea556df8`)
- End a hung migration helper and keep its new folder (`502d489b0`)
- Don't report migrated settings as unknown (`995c01d2b`)
- Check only the lists an edit uses (`bee527600`)
- Keep failed state writes and leave unread files alone (`dce2c52e8`)
- Queue changes that arrive during a save (`32cb9a396`)
- Find every setting that shares its name with another (`6b9656372`)
- Show the page and subtab that were asked for (`4cd1d146b`)
- Suggest a wallpaper only where none is chosen (`c9986e54d`)
- Keep the system region and insert values literally in translations (`58cf00034`)
- Repair translation placeholders, missing keys and Romanian (`6b824a5e7`)
- Survive unknown names and missing screens in IPC calls (`040f0405e`)
- Apply the offered wallpaper and forget the old folder on reset (`3e7ba5772`)
- Tolerate bad terminal records and follow installed terminals (`795d035ee`)
- Try again when the fonts can't be listed (`6e872a030`)
- Keep the distribution logo that was found (`306114e77`)
- Never delete user config after a damaged block (`20413adcf`)
- Don't edit a session entry by opening it (`f7d252ecf`)
- Keep settings pages on the output of their window (`6ca2da2d5`)
- Open search results by tab, not position (`cfbcdcb9a`)

**Fixes: file chooser and portals**

The file chooser recovers from a damaged memory file, follows a folder that
goes away or comes back, and keeps the selection when other files change. If
its monitor is disconnected, the request continues on another one, so the app
is not left waiting. File filters know types from every data folder. When an
app that kept the screen awake crashes, the screen can turn off again, and no
app can close another one's request.

- Repeat a failed read of places and Niri snippets (`eeff234be`)
- Keep monitor requests from blocking keep-awake requests (`7eca88690`)
- Answer portal settings only for the requested groups (`28d5b8710`)
- End keep-awake requests together with their app (`9045a631b`)
- Read file type data from every data folder (`0abe4c927`)
- Show file information when a PDF page can't be drawn (`b91ed48fb`)
- Move a request off a disconnected output (`ad432c9d7`)
- Let newer input end an older drop (`ea483db26`)
- Keep the folder, its rows and its errors in step (`adcd84c5e`)
- Keep remembered folders through a damaged cache (`59dc96a18`)

**Fixes: compositors**

On Niri, output changes are followed while the shell runs, and the config setup
is safer: a failed or interrupted setup keeps one way to start the shell, keeps
newer edits of the config, and respects a custom profile folder. New and linked
snippets are noticed without a refresh. On Sway, windows stay with their named
workspace. On Mango, windows are shown on the monitor and tag they are on now.
On Labwc and similar compositors, clicking a grouped taskbar icon works.

- Judge a failed setup by the config that Niri boots from (`3019dde31`)
- Report a config that still includes the retired input file (`73098d49c`)
- Keep one way to start the shell when setup fails (`c4e31f2f5`)
- Follow Niri output changes while running (`5f7b6a06a`)
- Show Mango windows on their present monitor and tag (`6bc4a88dd`)
- Keep Sway windows with their unnumbered workspace (`5c65dd7f0`)
- Act on the live window behind a grouped icon (`010daafd7`)
- Don't claim that a stopped setup changed nothing (`d14d7e3f7`)
- Keep an edited Niri config together with its counterpart (`0c64d2ea4`)
- Write only the config file that was inspected (`0c044db04`)
- Settle an interrupted removal of the old input file (`a044ef597`)
- Keep newer config edits when a setup is undone (`fec31864c`)
- Don't withdraw a startup link another setup relies on (`0581a12d0`)
- Keep watching when a snippet link can't be followed (`6a7129cad`)
- Watch dangling and newly created snippets (`8875f7839`)
- Report a snippet choice by what was really saved (`492bb1bd9`)
- Keep the systemd startup link when a setup check fails (`d7fa36e7e`)
- Read setup and keyd settings from the shell's paths (`7c71478f8`)

**Fixes: keyboard shortcuts and input methods**

Shortcut changes work on machines where the keyd file can't be written, unless
the macOS style is chosen. The macOS style has Cmd+R and the browser shortcuts
for tabs and windows, and its recording shortcut starts Atmosphera. Your own
Zed keymap is kept: only the blocks that Atmosphera ships are added, replaced
or removed. A key name the compositor doesn't know is no longer written,
because one such name makes Niri refuse its whole config. Holding the shipped
Alt+Space or Ctrl+Space shortcuts no longer switches back and forth. Global
shortcuts come back when a shortcut recorder is closed.

- Keep a switch that was renamed during its import (`e616e4ea2`)
- Keep a Zed keymap that is saved during the edit (`0f01e148e`)
- Save imported shortcuts before their old file goes (`aeee16b1c`)
- Only write shortcuts the compositor can read (`cde7a476a`)
- Keep the user's own Zed keymap (`a4272ec35`)
- Don't repeat the shipped input method keys (`dd2c06fea`)
- Add reload and browser shortcuts to the macOS style (`3e371e161`)
- Need the keyd file only for the macOS style (`47b8a9123`)
- Finish a due reload before comparing live shortcuts again (`11ab88ab9`)
- Retry input method shortcuts until written and loaded (`f3a12430b`)
- Start recording in Atmosphera from the macOS shortcut (`a9272cd2c`)
- Close windows even when the log can't be written (`757eb8fec`)
- Release shortcuts when a recorder goes away (`5b8118445`)
- Follow Niri includes from the link's directory (`e2257baa9`)

**Fixes: plugins**

An uninstalled plugin no longer comes back at the next start, and startup no
longer hangs when one of its programs can't run. Plugin settings open while
another value is being saved. For plugin authors: the path of an entry point is
read the same way by the shell, the store and the lint, appointments carry
`allDay`, and a lock screen can tell a preview by `lockContext.preview`.

- Finish the profile migration only once its references are saved (`9eefb29cf`)
- Stage a previewed settings patch as one edit (`024796011`)
- Open plugin settings while a value is being saved (`3c6272f36`)
- Read entry points the same way everywhere (`abc605fb0`)
- Finish startup when one of its programs can't start (`9e27f4821`)
- Keep an uninstalled plugin uninstalled (`fa5851c8a`)
- Reload the copy whose debug button was pressed (`709fa274b`)

**Refactor**

`NImage` is now called `AtmoImage`. The old name still works, so plugins don't
have to change. Two internal cleanups change nothing that users see.

- Rename `NImage` to `AtmoImage` (`b409c1edb`)
- Share the D-Bus record outside the network code (`bac8e6f26`)
- Show the tray's drawer button only by the drawer's items (`98d3a2bf4`)

**Docs**

The README explains the layers of the macOS shortcut style and what joining the
`input` group allows. `wtype` is listed as an optional package for automatic
paste. The developer docs describe how images are decoded today.

- Cancel the previous thumbnail request first (`6a4994335`)
- Describe today's image decoding and install (`8f21b9ef5`)
- Describe ImvQml decoding (`a4ff01fd0`)
- Explain the macOS shortcut layers and the input group (`88a22a8a2`)
- Name `wtype` as an optional dependency (`d6f9f48b6`)
- Credit GNU coreutils for the disk usage rules (`68b45eedd`)
- Say what the spectrum's visibility check covers (`423eca0ce`)

**Packaging**

On Nix, the Home Manager and NixOS services now run the same startup step as
the packaged one. The package includes the license files. The flake moves to a
newer nixpkgs revision.

- Update flake inputs (`e28727ff4`)
- Package `sed` for the list of installed plugins (`dc813db8b`)
- Install the license, credits and notices (`f02b63763`)
- Publish the session profile from the generated units (`66021b7f7`)

**Development**

The developer scripts for formatting, linting, shaders and patches report
failures they used to hide and leave local work alone. None of this changes the
installed shell.

- Keep the upstream branch safe up to the update (`82544cec6`)
- Compile hidden shaders by default again (`2ac499bc0`)
- Refuse linked and unreadable files before formatting (`7833b7451`)
- Accept import aliases in any script (`b6f1d5f2b`)
- Count what a linked Dockerfile says (`289383df8`)
- Check each settings path once per state (`b412f08f4`)
- Refuse a plugin lint root without plugins (`940105ad2`)
- Export patches completely and only fast-forward (`a597a157b`)
- Keep local work when a patch fails (`3381cf9be`)
- Report a file when its settings check starts (`1d16bfcd5`)
- Replace shader outputs only when every shader compiled (`6ea904e1a`)
- Format and lint every given path (`4084230bf`)
- Read imports the same way in every check (`9a931a966`)
- Rebuild the development image when any input changes (`341e40c2f`)

**Tests**

The test runners fail when a shell crashed, a check never ran or the cleanup
failed, and they never use the settings of the person who starts them. Outdated
fixtures check today's shell again. Nothing here changes the installed shell.

- Check the row helpers of the selected source (`73f8ae7d9`)
- Keep called-off theme hooks waiting and quote profile paths (`c0b7a1a89`)
- Choose the compositor and programs independently of the caller (`1931c4beb`)
- Stop the shell for input method case 9b alone (`085cb28bc`)
- Tell a lock request that just joined before its unlock (`e2ea37ea9`)
- Wait until removed panels are freed (`f954a054e`)
- Follow the Nix package's `sed` and the registry module (`20a8a3323`)
- Run what the process helpers promise (`7a2e2e01d`)
- Require the image cases that are reported today (`3e0571540`)
- Keep the reviewed image inventory whole (`53b3c3caf`)
- Lock with a real fcitx5, before and after it starts (`a88ee68a6`)
- Click the VPN menu where the shared popup is (`6d1a2df1b`)
- Judge what a run did, not how long it took (`207a5d605`)
- Judge plugin controls where their scope can differ (`f5e067e08`)
- End the private Sway with its session (`1701c6302`)
- Name the run of every Niri lifetime endpoint (`777708016`)
- Tell an ended battery helper from one that ran out of time (`80c73cdae`)
- Cover every user of the process helper (`0a76639df`)
- Run the Nix recipe and the idle helper as installed (`26f398519`)
- End secure facts with the reference locker's child (`a37df45e8`)
- Let only the tested shortcuts answer (`0f6c9f465`)
- End all of a probe and notice a follower that fails last (`a9536ad20`)
- Check every start of a shell for the caller's settings (`01ed347c9`)
- Click a history row once it has its place (`5ac20ac1f`)
- Give the stand-in plugin a version (`147fffc95`)
- Compare the settings files by name (`492ad5440`)
- Start no shell with the caller's settings files (`d6f7c4c01`)
- Check why a bad schema is refused (`5ffd15d3b`)
- Fail a locker proof when its observer did (`7a23011b1`)
- Judge how a probe ended, not only its log (`a6fcc4320`)
- Give a verdict only after child processes and cleanup (`cd79d1abb`)
- Keep runners out of the caller's profile (`1bcdcb139`)
- Give the second input canary its work root (`32b1d0c9b`)
- Run the stand-ins with the interpreter of the test (`b9ea98b0f`)
- Give openvpn3 the notifier it takes today (`9a9f6b071`)
- Check the image acknowledgment decision directly (`cc9c6304f`)
- Look at the widgets the shell shows today (`bcbc3a067`)
- Read versions, edits and IDs as the shell reports them (`921c4e697`)
- Find the changed settings code by structure (`27ad52ea9`)
- Wait for the settings event under test (`67a6cc482`)
- Take the plugin work root from the run (`a02a3ce28`)
- Give plugin fixtures what the plugin API asks for (`ae25cbf9d`)
- Accept a process group leader that has already ended (`e826ff17f`)
- Compare the demo's settings files after every step (`2758cab84`)
- Check Bluetooth enum names against the real module (`486c9f89d`)
- Give the sourced plugin copy the file URL the shell stores (`3baec8f64`)
- End the temperature logger before switching the history off (`0b35e902f`)
- Rename a taskbar helper that hid a TestCase property (`8e82b159f`)
- Check that the dock shows when the bar position is none (`b28310ff1`)
- Show why a staged shell or a check failed (`f49c4861d`)
- Count clipboard decodes after the last answer (`615205124`)
- Keep the caller's profile out of the shell test trees (`a02f3efff`)
- Check outputs of different sizes and a half-finished fade (`82020dbfd`)
- Say that the time budget is for each case (`d5da2da46`)
- Follow the launcher the shell starts with (`95162cce0`)
- Review the wallpaper sampler's new position (`25f0f43f5`)

## [0.15.8] - 2026-12-22

### 2026-12-22

**Packaging**

The Arch packages now install `fuse-overlayfs` as a required dependency.
Developer Mode's copy-on-write overlay is available on fresh installs and
upgrades without installing the dependency separately.

- Make fuse-overlayfs a required dependency (`481419b4a`)

## [0.15.7] - 2026-12-21

### 2026-12-21

**Fixes**

Thermal history logging now uses a persistent Python writer that calls per-file
`fdatasync` on `thermal-history.log` instead of invoking `sync -f` (`syncfs`),
eliminating periodic whole-filesystem writeback stalls and per-interval shell
forks while keeping atomic self-trimming. The devcontainer launcher also
recognizes Podman Remote clients alongside local Podman.

- Use per-file `fdatasync` for thermal history logging (`922025f79`)
- Recognize Podman Remote in the devcontainer launcher (`e78ae1e69`)

## [0.15.6] - 2026-12-18

### 2026-12-17

**Fixes**

Niri keeps its shell startup entry until Atmosphera confirms that the systemd
user service is enrolled. Developer Mode preserves detached launch arguments
and checks mount ownership during cleanup. The Nix build uses ConfigQml 0.5.7
with Qt 6.12.1.

- Confirm systemd enrollment before removing the Niri startup entry (`e91386c61`)
- Update the Nix ConfigQml pin for Qt 6.12.1 (`5d2bb2ae7`)
- Preserve detached launch arguments and overlay mount ownership (`d5d5d5493`)

**Packaging**

The Nix flake updates its locked nixpkgs revision. Nix installs pick up that
revision without any changes to their configuration.

- Update the locked nixpkgs revision (`86f2b7717`)

### 2026-12-16

**Fixes**

Developer Mode preserves its overlay and startup state during recovery.
Input-method binding discovery skips absent Niri includes marked `optional=true`.

- Preserve overlay and startup state during Developer Mode recovery (`6b177084d`)
- Honor optional Niri includes when reading input-method bindings (`20db8919c`)

**Features**

The new Developer tab and `atmosphera-dev` CLI let developers work on a
copy-on-write overlay while keeping the installed shell separate. For Niri
users, Atmosphera refreshes the managed baseline and discovers KDL drop-ins in
`~/.config/atmosphera/niri.d/`. The new Compositor tab lists them disabled by
default and validates the combined configuration before saving a change.

- Add the Developer tab and its VM integration suite (`bb188a954`)
- Isolate installed-shell identity and route live reload through Developer Mode (`f495e368d`)
- Add the overlay mount service, launcher and developer CLI (`86e3b06a4`)
- Add the Compositor tab for Niri snippets (`d86d164bb`)
- Store enabled Niri snippets and validate configuration changes (`22c8b961c`)
- Refresh the managed Niri baseline and compose snippet drop-ins (`531c11207`)

**Packaging**

The Nix flake refreshes its locked inputs. This changes the revisions used
by Nix builds.

- Update flake inputs (`dfbd48a2b`)

### 2026-12-15

**Fixes**

A clean startup no longer writes `colorSchemes.json` just because the shell
scans for color schemes. Settings migration retries preserve the work already
recorded and keep an in-flight migration process under its existing owner.

- Leave `colorSchemes.json` absent on a clean startup (`45b1761f8`)
- Preserve migration state and child process ownership during retries (`594fb87dd`)

**Packaging**

The Nix flake refreshes its locked inputs. Nix builds resolve those inputs
to the updated revisions.

- Update flake inputs (`e620a6988`)

### 2026-12-14

**Fixes**

Theme updates preserve custom Nano and TOML configuration, including Alacritty,
Walker, Yazi and Starship settings, and retain user palette fields during
migration. Color scheme scans run in order and installs and deletes use atomic
file operations, so overlapping requests no longer overwrite newer results.
Settings migrations record completed side effects and leave malformed keybind
rows intact; bar widgets use consistent global and monitor rules and keep
their original position when the displayed list is filtered. Plugin settings
schemas publish as complete cache files, NetworkManager reads recover after
transient failures and decode IPv6 DNS addresses, and Niri keeps its portal routing.

- Use the original widget index when a bar list is filtered (`9fc0d1149`)
- Record completed migration side effects in a durable ledger (`3dbad7caa`)
- Settle color scheme updates and protect TOML staging (`79b30ddf1`)
- Preserve Niri portal routing (`cd711e8bd`)
- Reconcile staged theme updates safely (`40d261365`)
- Install and delete color scheme files atomically (`35c4cdc5f`)
- Retry NetworkManager reads and decode IPv6 nameservers (`b13525aa0`)
- Publish plugin schema cache files atomically (`938670671`)
- Share bar widget settings rules across global and monitor views (`14550c5c1`)
- Serialize color scheme scans and keep results tied to their selections (`6572f9ed5`)
- Preserve malformed rows during keybind migration (`17522e407`)
- Preserve custom palette fields when migrating color schemes (`01ca54e87`)
- Preserve TOML documents when applying application themes (`8bb3dfb47`)
- Limit Nano theme changes to the managed color block (`3fd7f827e`)

**Docs**

The manual installation guide now explains how to assemble the runtime files
and set up the required desktop integrations. Manual installs can follow the
same runtime layout as packaged installs.

- Document the runtime layout and required integrations (`5c3ac9a98`)

## [0.15.5] - 2026-12-14

### 2026-12-14

**Fixes**

The shell now reacts to events from the desktop and system instead of
repeatedly checking for changes. BlueZ, MPRIS, logind and Evolution Data
Server notify it about Bluetooth, media, resume and calendar updates.
Clipboard history, input-method bindings and file chooser places refresh
when their inputs change. The battery tooltip updates from live readings,
the locker uses a single sleep-inhibitor deadline, and volume sliders
combine pending writes for the device being adjusted.

- Preserve media and BlueZ state across reconnects (`9d85e369b`)
- Recover file watchers and keep volume writes scoped to their device (`32b9f2da2`)
- Recover clipboard and calendar watchers and handle Bluetooth pairing transitions (`3bd428d1d`)
- Combine volume writes after slider input (`f80a50352`)
- Watch file chooser places and mounts for changes (`00723ab72`)
- Watch compositor input-method bindings for changes (`2125ffffa`)
- Update the battery tooltip from live readings (`21ea771e6`)
- React to MPRIS player changes (`d7da00d71`)
- Pair devices over BlueZ D-Bus (`8ea36087a`)
- Track BlueZ devices and adapters over D-Bus (`29bd8d85c`)
- Subscribe to Evolution Data Server calendar updates (`571e28899`)
- Observe system resume through logind (`db33c1b0a`)
- Watch the clipboard history database for changes (`3db251684`)
- Arm a single sleep-inhibitor deadline (`0fe22c8eb`)

### 2026-12-13

**Fixes**

Locking no longer pauses unrelated shell services. The event-driven locker
and the fix for repeated Location requests after HTTP 403 remain in place.
Bar context menus stay open when their widget resizes, and Workspace window
menus use stable window IDs to stay attached across updates.

- Remove unrelated polling pauses tied to the lock screen (`a3d9e6ae3`)
- Keep bar context menus open when their widget resizes (`d2c188586`)
- Use stable window IDs for Workspace menu anchors (`69510a852`)

**Release tooling**

GitHub Releases now read their notes from the changelog at the tagged commit.
The publishing workflow checks that the public release body matches the
extracted notes.

- Extract and verify release notes from the tagged changelog (`f84e6cb8b`)

## [0.15.4] - 2026-12-13

### 2026-12-13

**Fix**

Locking the desktop no longer starts a stream of background processes or
rewrites the lock descriptor while idle. The shell reconnects to lock state
after watcher failures and pauses non-essential polling while locked. Location
lookups stop retrying on HTTP 403 until the location setting changes and back
off after other errors.

- Observe lock state changes instead of polling (`33a216a29`)
- Pause background pollers while locked (`7659b1ab2`)
- Stop retrying rejected geocoding requests (`71c096c5a`)
- Recover from repeated lock watcher failures (`a342a38a5`)
- Reconcile uncertain lock-start receipts and logout observations (`d2dd03338`)

## [0.15.3] - 2026-12-12

### 2026-12-12

**Breaking**

The Playground now colors its own code, so the Nix package no longer
adds KDE's syntax highlighter; remove `playgroundSyntaxSupport` from
Nix overrides. Wallhaven is no longer handled specially by the shell:
it no longer offers to install the plugin or copies legacy Wallhaven
preferences into plugin settings on installation.

- Drop the optional Playground syntax package from Nix (`ca520a311`)
- Remove the shell's Wallhaven install offer and settings import (`0f8db495d`)

**Docs**

The development guide now tells Nix users how to update existing
overrides. Delete the old option rather than setting it to false.

- Document the Playground Nix override removal (`40f7adea8`)

## [0.15.2] - 2026-12-12

The packaged settings query works again, restoring Atmosphera's management
of Fcitx5 in Niri sessions it manages. Changing the shell language no longer
requires restarting the shell.

### 2026-12-12

**Fixes**

The installed settings query now includes all its QML and JavaScript
dependencies. Session helpers agree on which profile owns settings and
bindings, and recognize Fcitx5 launcher commands and Niri Lua bindings more
accurately. Plugin store operations use the retained catalog revision and
its checkout rules, reject invalid payload links, and preserve complete pins
when eviction fails. Plugin previews keep their theme sources tied to the
preview that owns them.

- Ship the full settings query import closure (`1798c5218`)
- Agree on the helper session profile and paths (`546c0316d`)
- Fix launcher detection and Lua binding parsing (`2ca9edcc5`)
- Preserve provisioning and elected profile ownership (`21c5d53d3`)
- Require retained objects for offline source commands (`7c8251728`)
- Apply pinned checkout attributes to plugin payloads (`7dcd8275a`)
- Validate payload links and bound catalog traversal (`23260998f`)
- Keep complete catalog pins after failed eviction (`c8a405411`)
- Tie preview theme sources to their preview (`bd92a8bc1`)

**Features**

Language changes now take effect without stopping the shell. Plugins can
read whether their bar uses a capsule and outline.

- Apply language changes without restarting (`f5f62b551`)
- Report bar capsule and outline settings to plugins (`97c3dce75`)

**Tests**

Session tests now derive the expected Niri hash from the shipped files.
Plugin tests preserve literal fixture paths and keep the worker diagnostics
needed to explain failures.

- Derive the shipped Niri hash in the A/B harness (`5721fb74f`)
- Preserve fixture paths and worker diagnostics (`9d69087b6`)

### 2026-12-11

**Features**

Plugin consumers can request a read-only snapshot of selected plugin
settings without taking ownership of the live settings object. The snapshot
also supports settings lookups for specific widget placements.

- Add a read-only plugin settings snapshot query (`1440eb374`)

## [0.15.1] - 2026-12-12

Corner plugin panels, including Niri Windows Map and dmenu, are embedded in
the frame again and grow from their corner. With panel attachment turned off
or no frame visible, they open as floating panels.

### 2026-12-11

**Fixes**

Corner panels finish opening even if their placement changes mid-animation.
The plugin preview also recognizes root properties declared across multiple
lines, so splitting a declaration no longer prevents it from loading.

- Complete interrupted corner reveals (`2b075e8d7`)
- Recognize multiline QML root property declarations (`b16ceab6a`)

**Features**

The shell now handles corner placement and the reveal animation for plugins,
so panels can join the frame without each plugin managing its own placement.
The plugin preview can also load a single QML file without registering it as
an installed plugin.

- Let the shell place corner plugin panels (`12286dfb8`)
- Grow and shrink panels from their corner (`2810d7f6f`)
- Preview a single QML file (`d28194b10`)

**Dependencies**

The Nix flake now pins a newer nixpkgs revision. This updates the Nix inputs
without changing the Arch package recipe.

- Update the nixpkgs lock (`2ddd0de1d`)

## [0.15.0] - 2026-12-11

Wallpaper sources are now plugins. Local Disk and Built-in ship with the
shell, and Atmosphera Wallpapers is available in the plugin catalog. Its
collection starts empty. The built-in Wallhaven source has been removed and
will return as a plugin in a future release.

The file chooser no longer crashes while opening. Plugin updates no longer
hang or show raw commands in their results, and disabling a plugin keeps its
widget placements so they can return when you enable it again.

### 2026-12-11

**Fixes**

Wallpaper source views now accept actions from the current plugin instance,
so choosing a picture in Local Disk or Built-in applies it to the desktop.
The action picker loads its command list on the shipped Qt engine.

- Restore wallpaper application from the source panel (regression from `adecfaa57`).
- Reuse the ready-plugin map when rebuilding the action registry (regression from `adecfaa57`).

### 2026-12-10

**Fixes**

Plugin widgets now follow the plugin's lifecycle, so the bar and lock screen
can tell when a widget is ready or unavailable. Disabling a plugin hides its
widgets without deleting their placements. Wallpaper downloads with a supplied
SHA-256 checksum are verified before they are saved.

- Use plugin availability in the lock screen picker and preview (`f3b2fc3df`)
- Derive widget placements from the ready plugin runtime (`adecfaa57`)
- Keep widget placements when a plugin is disabled (`62294311b`)
- Acquire placements from the current plugin policy (`35ca5aa6e`)
- Verify wallpaper download checksums before saving (`02f221a7c`)
- Restore bar widgets after settings change (`12b81184d`)
- Wait for placement settings before displaying widgets (`f754b95a2`)

**Refactor**

Plugin views and services now read one lifecycle record per plugin, including
when a plugin is still loading. This keeps them from combining separate
snapshots of the plugin's state.

- Publish one lifecycle record per plugin (`32ab882f5`)

**Tests**

The regression checks cover an unavailable lock screen widget and the final
settings write in an update. An update must not report success before that
write finishes.

- Check lock screen preview fallback for unavailable plugins (`3018997b7`)
- Check that updates wait for the final settings save (`255c16746`)

### 2026-12-09

**Breaking changes**

The wallpaper panel now uses plugin sources instead of the old native sources
and wallpaper pools. Existing wallpaper settings migrate to Local Disk, and
any already applied wallpaper stays in place. Wallhaven is no longer built in.

- Replace the native wallpaper sources and pools (`f78cc7a86`)

**Fixes**

The plugin store now uses one reporter for individual and batch outcomes. It
reports failures without showing raw commands and keeps cache cleanup from
interrupting the update. Wallpaper migration handles retries and existing
files, preserves the user's plugin enablement, and keeps chooser history and
favorite changes in order.

- Own batch update summaries and isolate cache eviction (`fcdfff634`)
- Recover plugin cache swaps and cancel local reads (`c5cf8f79d`)
- Report typed plugin store outcomes through one reporter (`709231f2a`)
- Dispatch configured wallpaper picker commands (`d68791c55`)
- Recheck picker command execution and report failures (`6b3b6dac7`)
- Order favorite changes by wallpaper path (`48f096741`)
- Refuse wallpaper source migration when a target conflicts (`a318fa156`)
- Preserve explicit plugin enablement on migration retry (`aadccd5ed`)
- Coalesce migrated chooser history (`b5c95937c`)
- Handle Escape in the chooser's location field (`263bc1558`)
- Report malformed plugin entry points during lint (`9264f2017`)

**Features**

Wallpaper plugins now supply their own views and can use shared controls for
folder browsing, downloads and favorites. The wallpaper panel remembers the
active source. The plugin store uses the same source snapshot to list and stage
plugins so an operation works from one revision.

- Share source snapshots between plugin listing and staging (`df203a4ef`)
- Expose wallpaper favorites to source plugins (`17841b24a`)
- Remember the active wallpaper source (`5ab471d1e`)
- Add wallpaper downloads and a shared folder browser (`5da2c6d4f`)
- Load wallpaper views supplied by plugins (`290f6ef65`)

**Build and tests**

Release checks now cover the shipped plugins and older profiles. The wallpaper
tests own their guest shell teardown, and the plugin tests wait for the correct
tab and isolate a refused Hot Corners backup. The Nix lockfile was refreshed.

- Contain wallpaper upgrade test teardown (`ccff9510b`)
- Track owned shell processes during test teardown (`f44e90040`)
- Check the shipped plugin inventory and older profiles (`b52726de7`)
- Wait for the Installed tab in plugin tests (`23cdc0f7c`)
- Isolate the Hot Corners backup refusal test (`8c083dea9`)
- Refresh the Nix lockfile (`5b1973999`)

### 2026-12-08

**Fixes**

The file chooser now publishes its directory listing only after its proxy is
initialized. This fixes a crash when opening the chooser before the view is
ready.

- Publish the listing after proxy initialization (`e34d66a27`)

**Tests**

The file chooser unit checks now use the same preview and settings behavior as
the shipped chooser. That keeps the tests aligned with the path users open.

- Align chooser tests with the shipped preview and settings (`94c53b25d`)

### 2026-12-07

**Fixes**

Plugin previews still use their implicit size when a plugin does not supply a
size. Plugins that rely on that fallback keep their intended preview dimensions.

- Preserve implicit sizing for plugin previews (`2a81a5b50`)

**Features**

Plugins can request desktop widget placement and a calendar month from the
shell. This gives plugins access to those operations without implementing
their own versions.

- Expose desktop placement and calendar month requests to plugins (`09d120fea`)

### 2026-12-06

**Fixes**

Installing a plugin for the first time no longer warns about unloading a
runtime that was never loaded. Plugin panel previews now honor the size the
plugin declares.

- Avoid runtime unload warnings on first install (`5ffa74141`)
- Honor declared plugin panel sizes in previews (`311bbf000`)

## [0.14.0] - 2026-12-06

Atmosphera 0.13.0 could not be installed alongside current Arch Hyprland
because both packages shipped `hyprland-session.target`. Atmosphera no
longer ships it. Most catalog plugins now require Atmosphera 0.14.0, so
upgrade Atmosphera before installing them from Settings > Plugins.
Manual installs also need `qt6-imvqml` 0.1.10 or newer.

### 2026-12-07

**Fixes**

- Fix plugin installs failing when idle catalog icons exhaust the open-file limit (ImvQml `be7d013`).

### 2026-12-06

**Fixes**

fcitx5 and macOS keyboard remapping now stop at logout. The new **Atmosphera
manages fcitx5** toggle is on by default; on niri, Atmosphera warns rather
than starting a second copy if your config starts fcitx5. If you already
use the Hyprland integration, run `atmosphera setup hypr` again and ensure
your session sources the refreshed fragment. Back up any custom edits to
the generated `atmosphera.conf` or `atmosphera.lua` before rerunning setup:
it overwrites the fragment without a backup. Reapply your edits afterward.
Asynchronous system resources are released when their owners go away, and the
packaged lock screen loads the imports it needs. Positioned niri moves verify
where the window landed.

- Bind input helpers to the graphical session and use Hyprland's own target (`9988bc263`)
- Include the lock screen's full import closure in packages (`a653575cb`)
- Stop and reap the Night Light process (`239ce429b`)
- Release owned Bluetooth discovery sessions (`6419ebc98`)
- Release idle inhibitors even when acquisition finishes late (`8da83c865`)
- Keep asynchronous acquisitions owned through release (`b01faadfb`)
- Verify positioned niri window moves before reporting success (`1fe0b1ac1`)

**Features**

Desktop widgets now fit the available screen, with anchor-based placement
so they can stay attached to the intended edge when the geometry changes.
Existing widget placements are migrated on upgrade.

- Fit and anchor desktop widgets across screen sizes (`89493103c`)

**Build and tests**

Lint now checks ownership of desktop leases and handles commands wrapped by
the QML formatter. The shell now advertises 0.14.0.

- Normalize wrapped lease commands in lint (`3b5211a90`)
- Enforce desktop lease ownership in lint (`578040cc5`)
- Set the shell version to 0.14.0 (`d7af2c223`)

### 2026-12-05

**Deprecations**

Plugin authors should migrate retired routes to the host API. In 0.14 the
loader and default plugin linter warn about retired routes without rejecting
otherwise valid plugins. Enforcement is planned for 0.15.

- Check retired plugin routes before loading components (`ee0501880`)
- Warn and continue loading otherwise valid plugins in 0.14 (`de290f337`)
- Flag retired routes during catalog review (`694296115`)
- Detect retired routes in plugin lint (`772ff8435`)
- Resolve retired-route aliases and regular expressions correctly (`167a4ec49`)
- Resolve QML script context and density aliases in lint (`8eec9ebf9`)
- Track aliases through repeated loop headers (`b74b9f22e`)
- Keep valid native plugins and retained settings usable (`0169a2f55`)

**Fixes**

Workspace labels stay in their delegate scope. Settings profile reloads go
through the owning host, and staging a plugin preserves the reload receipts.

- Keep workspace pill labels alive in their owning delegate (`d8388af0e`)
- Preserve profile-reload receipts through plugin staging (`6cd4c011a`)
- Reload profile palettes through the native host (`4345095f0`)

**Features**

Bar edge scrolling can be configured independently for the two axes. Plugins
can read bar placement without changing it, replace settings without owning
a settings item, and request positioned window moves between niri workspaces.

- Split horizontal and vertical edge scrolling (`6c2eee099`)
- Expose read-only bar placement to plugins (`ae72c37de`)
- Support itemless plugin settings replacement (`2f31c7317`)
- Position niri windows across workspaces (`5f0488120`)

**Docs and tests**

The bar placement examples distinguish a configured no-bar edge from an
explicitly selected output. Tests observe the actual bar tooltip owner and
provide a native theme to the workspace widget fixture.

- Use an explicit output in the placement example (`c041d8705`)
- Document the configured no-bar edge (`bbb7424a3`)
- Observe bar-owned tooltips in tests (`9e52f63ca`)
- Supply a native theme to the workspace widget fixture (`041e63ef9`)

### 2026-12-04

**Breaking changes**

The Plugin Manager plugin has been retired. Manage plugins through the shell's
Settings instead.

- Retire the Plugin Manager and migrate existing plugin state (`f88c87a7c`)

**Fixes**

Settings no longer repeatedly refreshes the Available tab. Preview surfaces
start in the host's scene, and dev previews and binding fixtures stay in the
selected workspace.

- Stop the Available tab's catalog refresh loop (`1c358aae1`)
- Create preview leases in the host scene (`dcc1586a4`)
- Keep loader previews inside the selected guest workspace (`f76402551`)
- Use the active VM profile for binding fixtures (`68796ccaf`)
- Repair plugin theme verification fixtures (`7ce0e03c8`)

**Features**

Plugins can use their host API as soon as an entry is constructed. The plugin
Playground can select owned working copies of disabled plugins and optionally
highlight source syntax.

- Provide the plugin API at entry construction (`803a9d042`)
- Select owned working copies for disabled plugins (`dc78a61f4`)
- Offer optional Playground syntax highlighting (`34ecf3e3c`)

### 2026-12-03

**Breaking changes**

Wallpaper transitions now use a plain fade; the old transition effects are
retired. Parallax and per-workspace wallpaper selection are built into the
shell instead of relying on the retired wallpaper plugins. Built-in parallax
only moves horizontally. If the old plugin was enabled with vertical-only
motion, its tuning is carried over to horizontal motion.

- Draw wallpapers with ImvQml and replace old transitions with a fade (`5b3408152`)
- Build parallax and per-workspace wallpapers into the shell (`123c65057`)

**Fixes**

Unloaded plugins stop receiving wallpaper events. Launcher commands stay
with their owner, and the lock screen bundles the imports and hosted feedback
dependencies it needs. The niri API reports support separately from readiness.

- Disconnect wallpaper events at plugin unload (`58d85ddf1`)
- Restore locker package imports (`4980e8ce0`)
- Bundle hosted feedback dependencies in the locker (`b5a880edb`)
- Preserve launcher command ownership (`5de92ecfb`)
- Separate niri capability from live readiness (`23b00fb6e`)

**Features**

Wallpaper pickers share one list, and a new carousel browses wallpapers.
Plugins can ask the shell for wallpapers, open panels and the launcher through
the host, and use live theme values and feedback outside mounted views. The
hosted preview surface reports where plugin content renders and which revision
loaded.

- Share wallpaper lists and add the carousel (`9dc080b14`)
- Let plugins ask the shell for wallpapers (`ccd297624`)
- Route plugin panel and launcher requests through the host (`e226bafce`)
- Expose live theme values to plugin hosts (`7b766f471`)
- Support feedback outside mounted plugin views (`1cc83d5cb`)
- Add a host for plugin preview surfaces (`5bae86b3b`)
- Report plugin surface placement and revision loading (`1ccd1be97`)

### 2026-12-02

**Fixes**

Plugin update and activation retries now keep the claimed payload and replay
in order. Registry saves no longer block writes unnecessarily, and plugin
data cleanup can be retried. Settings tooltips keep the right owner.

- Preserve claimed plugin update payloads (`a1677b5de`)
- Replay claimed plugin activation in order (`b4b031107`)
- Keep redundant registry saves from blocking writes (`c3ecb3347`)
- Make plugin data cleanup retryable (`8d24e9a34`)
- Fix Settings tooltip ownership and cover About feedback (`2315e5694`)

**Features**

The shell now renders plugin toasts and tooltips, and its own controls use
the same host route. Feedback remains optional for hosts that do not support it.

- Add host-rendered plugin toasts and tooltips (`00e73f3fc`)
- Move bar, dock, and common controls onto hosted feedback (`7bb118d2a`)
- Move panels and the file chooser onto hosted feedback (`d4c9612a1`)
- Keep host feedback capabilities optional (`f0d8b85e7`)

**Refactors and maintenance**

Named decisions keep feedback routing and presentation checks explicit.
Fixtures no longer carry obsolete calculator settings, and the Nix lockfile
was refreshed.

- Name and test hosted feedback decisions (`eb24ed108`)
- Name and test presentation feedback guards (`b426c95e7`)
- Name launcher and popup feedback decisions (`d23655a59`)
- Remove obsolete calculator fixture settings (`a8e0c801d`)
- Refresh the Nix flake lockfile (`e082457c8`)

### 2026-12-01

**Fixes**

Failed plugin working-copy switches restore the serving runtime. Quoted asset
paths and bar exclusion edge names survive the move to host-owned plugin
services. Regression copies exclude active sandboxes.

- Restore the serving runtime after a failed working-copy switch (`a76cee3cd`)
- Load plugin assets from quoted working-copy paths (`d846c0994`)
- Preserve bar exclusion edge names (`c41e3f25b`)
- Reclaim working copies before their owner goes away (`1d9cef63c`)
- Exclude active sandboxes from plugin regression copies (`4946284e1`)
- Check the image boundary for plugin file paths (`679333b96`)

**Features**

Plugins get host-provided layout, menus, and settings rather than building
those routes themselves. A plugin can open its settings and close its panel,
serve a working copy, or intercept updates for plugins it serves. Plugins also
get separate data directories and registry-provided file paths.

- Provide bar widget and panel layout through the plugin API (`995260c77`)
- Move built-in bar widgets onto the host layout API (`4df271838`)
- Let hosts render plugin context menus and settings (`4f41135fb`)
- Move built-in bar widgets onto host-owned menus (`04f1a291d`)
- Let plugins close their panel when settings open (`45fe5b67d`)
- Let plugin owners intercept updates for plugins they serve (`7108eaaea`)
- Give each plugin a data directory (`79c66eb13`)
- Serve plugins from working copies (`e3f32bfdd`)
- Resolve plugin file locations through the registry (`f217926db`)

## [0.13.0] - 2026-12-01

### 2026-12-01

**Fixes**

Niri sessions launched with Atmosphera's generated config no longer overwrite
that config with a recursive include. Atmosphera validates the replacement
before installing it and leaves your base config untouched. If 0.12.0 left a
recursive config, run `atmosphera setup niri` after upgrading, then restart niri.

- Validate niri session config before replacing it (`5e5d8a140`)

### 2026-11-30

**Fixes**

Dragging a window in the niri map can now reorder it in the same workspace,
even while the map has keyboard focus.

- Fix drag-reordering within a niri workspace (`d512c5b5a`)

### 2026-11-29

**Fixes**

The lock screen keeps typing in the password field and lets you try again if
authentication stalls for 15 seconds. Desktop shortcuts follow the main screen,
and the widget grid lines up with icon tiles. Atmosphera can start after a crash
even if another process reuses its old process ID.

- Keep keyboard focus in the lock screen password field (`4f79cdaf9`)
- Preserve keyboard input while authentication starts (`bef9e652c`)
- Recover from stalled authentication (`0d81484cd`)
- Preserve text that was not submitted when authentication times out (`8b9efad3d`)
- Align desktop widgets and shortcuts with the grid (`bc4e1c56d`)
- Keep shortcuts on the main screen after restart (`800355e1d`)
- Ignore stale process records after crashes (`d681b0540`)

**Features**

Plugins install into a separate folder for each version, with a Roll back
button when an older copy is available. "Check for updates" stays visible and
reports what it found, including when no updates are available or a source
could not be checked. The niri map can fit inside the space left by the bar
and screen margins.

- Install, check and roll back plugin versions (`8fe6315b7`)
- Let panels such as the niri map fit the available space (`dfcbce086`)

**Plugin fixes**

Hot corners, shortcuts and the bar now reach the same plugin panel instead of
opening separate copies. Plugin names from different sources no longer get
mixed up. Failed installs and reloads keep the selected version and provide a
clearer result; removing a plugin placement also cleans up its old state.

- Keep the selected version through plugin failures (`c8f0dca0a`)
- Tell plugins with the same name apart by source (`cbde35407`)
- Keep local plugin selectors intact (`490eb57a0`)
- Share plugin panels and report when they cannot open (`8739d6352`)
- Report plugin settings that cannot open (`de576eeb0`)
- Clean up plugin state when placements go away (`5d673755d`)
- Prevent stale plugin panel retries (`d3128bf7d`)
- Clean up failed panel opens after removal (`1d1ed9e29`)
- Keep translations tied to the current plugin load (`2e9314f77`)
- Manage each placed plugin load in one place (`1c166d694`)
- Check the selected plugin files before switching (`0bea5a10f`)
- Retry an unhealthy selected plugin (`5e71d0168`)
- Show the current version when reloading changes nothing (`c24cb618f`)
- Validate plugin registry entries in the shell (`2921d3991`)

### 2026-11-28

**Fixes**

Shell version checks follow GitHub redirects so they keep working after the
repository move.

- Follow GitHub redirects for version checks (`2b8ff0569`)

**Project move**

Atmosphera now lives at [atmosphera-dev/atmosphera](https://github.com/atmosphera-dev/atmosphera).
Existing clones can update their Git remote to the new address.

- Move repository links to atmosphera-dev (`4cf16b2ff`)
- Document how to update an older clone (`91eb01cf8`)

### 2026-11-27

**Features**

Plugins that only show a panel can declare their own actions for shortcuts
and hot corners. Existing niri map shortcuts keep working.

- Add actions for panel-only plugins (`3b6289b99`)
- Keep old panel shortcuts working (`528a9d660`)

## [0.12.0] - 2026-11-26

### 2026-11-26

**Upgrade notes**

Update to `qt6-imvqml>=0.1.6` and `qt6-mpvqml>=0.3.0`. Atmosphera no longer
requires ImageMagick or the ffmpeg command-line tool.

- Update the image and video dependencies (`80d9bf885`)

**Fixes**

Opening a plugin panel no longer creates a duplicate. On Nix, the image library
and its decoder load their packaged libraries rather than system copies.

- Fix duplicate plugin panels (`ce93f6213`)
- Fix the ImvQml Nix download and library paths (`bc7fb7b70`)

**Features**

ImvQml handles all supported image formats without separately installing Qt
image plugins. Decoding runs in a separate process so a decoder crash does not
take down the shell.

- Switch to ImvQml for images (`80d9bf885`)

**CI**

Arch CI now runs on Qt 6.12.1.

- Update the CI Qt version (`8c53ad59b`)

### 2026-11-25

**Features**

Video thumbnails use libmpv. On niri, moving and dropping windows works within
the same workspace, including between columns.

- Generate video thumbnails with MpvQml (`a29a7349d`)
- Improve window moves and drops on niri (`f51272362`)

## [0.11.0] - 2026-11-24

### 2026-11-24

**Upgrade notes**

Update to ConfigQml 0.5.5 or newer before upgrading Atmosphera. Avoid ConfigQml
0.5.4 because it has a lock-screen regression. On niri, update to NiriQml 0.3.0
or newer to keep workspace, window, and session controls working. Plugins that
adopt the new settings, image, or niri interfaces must set
`minAtmospheraVersion` to `0.11.0`; update the shell before installing those
plugin updates.

- Raise the ConfigQml minimum to 0.5.5 (`f8120ada8`)
- Switch niri integration to NiriQml 0.3 (`e0e15c407`)
- Host the new plugin settings and image interfaces (`dd18ef2d0`)

**Fix**

Plugin settings and widget settings now keep edits tied to the selected
instance. Unsaved edits stay available if a save fails, and saving one instance
does not overwrite inherited values or settings for another. On niri, workspace,
window, focus, and overview displays stay in sync, and moves report whether
niri accepted them. Thumbnail color sampling uses the same preview shown in the
shell.

- Keep plugin and widget settings tied to the selected instance (#33, `dd18ef2d0`)
- Keep niri state in sync and report move results (#36, `e0e15c407`)
- Sample colors from the decoded thumbnail (#37, `cae66502b`)

### 2026-11-23

**Fix**

WebP, HEIF/AVIF, and other supported images preview more reliably in wallpapers,
the file chooser, and plugins. An alternate decoder can open supported images
when Qt cannot, and animated previews keep moving. Invalid images show a failure
instead of a blank preview, and wallpaper changes report success only after the
new image appears.

- Make image previews and wallpaper selection more reliable (#34, `4de4684ea`)
- Include the image decoders in normal installs (#35, `4965a39a9`)

### 2026-11-21

**Fix**

Idle actions resume after real input rather than because the idle watcher was
disabled or rebuilt. This prevents an idle settings change from running a
resume command as if you had touched the keyboard or mouse.

- Resume idle actions only on input (#32, `8f2470567`)

### 2026-11-20

**Feature**

Each idle action can be turned on or off separately. You can temporarily
disable dimming, locking, or another stage without removing its settings.

- Add a toggle for each idle stage (#30, `702b62f22`)

## [0.10.0] - 2026-11-18

### 2026-11-18

**Fix**

Lock requests survive asynchronous replies and shell restarts without trusting
an old locker or an earlier sleep window. Standalone and emergency lock screens
use a local compose input context; closing a preview cannot release the real
lock's input-method suppression. Hot Corners migration preserves old commands
without overwriting newer edits, action pickers retain the selected choice,
and the niri backend recovers fresh window state after connecting or reconnecting.

- Retain lock requests until accepted (`5686c0cea`)
- Bind locker confirmation to its D-Bus owner (`6d95cba51`)
- Correlate sleep confirmation with the current lock (`176178e6c`)
- Isolate lock input contexts and preview demands (`dc104e19a`)
- Preserve Hot Corners profile migration (`9fe946023`)
- Retain picker choice identity (`cd1fafb5e`)
- Supersede stale action-editor input (`161ba1430`)
- Hand niri bootstrap state to its event stream (`0e590f15a`)
- Recover fresh niri seeds and derived window state (`ae3c0398f`)
- Reset niri connection state and refresh layout projections (`87d82f593`)

**Packaging**

The 0.10.0 settings stack uses the published ConfigQml 0.5.1 release for
packages, Nix, the development toolchain and lint metadata. The package floor
requires 0.5.1 or newer, including its scoped-save API.

- Require ConfigQml 0.5.1 (`ecbbc5d3d`)

### 2026-11-17

**Fix**

Saving one setting persists that edit's declared scope rather than unrelated
pending changes. Lock operations have one owner with managed locker units,
an emergency fallback and secure handover; authentication remains required
before unlocking. AUR and Nix installations include both named lock clients.

- Scope per-edit settings persistence (`b56cf09df`)
- Own lock operations through secure handover (`70002b60c`)
- Persist native locker outcomes before teardown (`5993b5638`)
- Assemble named lockers for Nix installs (`d1bc80f6a`)

**Feature**

Hot Corners are part of the shell, with per-corner actions and a configurable
dwell delay under Settings > General. A searchable action catalog offers shell
and supported plugin commands while retaining custom commands. Existing Hot
Corners plugin settings are backed up and imported before the plugin is retired.
Locker1 v2 correlates lock requests with their secured or unlocked state.

- Add the shell action catalog (`096cfb2bb`)
- Add Hot Corners settings (`c2c92cd89`)
- Add shell Hot Corners surfaces (`b8ed78a1a`)
- Import and retire the Hot Corners plugin (`d7bd80368`)
- Correlate Locker1 requests (`80ec3e17c`)

### 2026-11-16

**Fix**

Wi-Fi, connection and VPN views consume one event-driven NetworkManager state
owner instead of independent polling loops. Failed interface reads can recover,
certificate settings and network identities are retained, and unusual or empty
SSIDs are ordinary data. What's New reads bundled release notes and records
acknowledgment on dismissal instead of depending on an upgrade-log server.

- Centralize NetworkManager state (`4ccffc580`)
- Preserve certificate and Wi-Fi identities (`1d15b3f8f`)
- Handle empty SSIDs (`384aada50`)
- Treat every SSID as an ordinary map key (`945ea75e3`)
- Own bundled changelog content and acknowledgment (`3d858fd36`)

### 2026-11-15

**Fix**

Closing settings settles buffered input, including Clock format edits, before
releasing the editor. Rejected input can be discarded explicitly, and plugin
credentials use consistent metadata for portable profiles.

- Settle buffered input before closing (`84331db04`)
- Capture the current Clock format (`7660dd4c6`)
- Allow discarding rejected live input (`678e098a7`)
- Classify plugin credentials consistently (`8b0da825e`)

**Feature**

On niri, a framed bar can scroll windows and workspaces after a configurable
edge hold, with progress feedback. Edge sensors respect the overview, bar
visibility and reduced-motion settings, and retain a hold across surface handoffs.

- Add edge-scrolling settings (`e5efe625a`)
- Add edge-scrolling timing and geometry (`c827978fd`)
- Add framed edge sensors and glow (`c0093c977`)
- Preserve holds across surface handoffs (`02b5d17ea`)

### 2026-11-14

**Fix**

The file chooser preserves typed paths and selection intent, and replacing an
existing file requires explicit confirmation. External lock commands are checked
asynchronously, distinguishing shell comments from literal hash characters.
Shell ownership discovery retries across handoffs without treating lookup errors
as an empty queue.

- Preserve file path and selection intent (`eb10bfb3f`)
- Require confirmation before replacing files (`9628f0018`)
- Validate external lock commands asynchronously (`3c99ca906`)
- Preserve hashes in command checks (`ba212900f`)
- Inspect shell comments before validation (`54e546c4d`)
- Retry ownership discovery across handoffs (`0d289b2d5`)

**Feature**

The file chooser supports file operations, configurable views, local path
completion and save-name extensions. Its places rail supports bookmarks and
volumes, navigation can be restored, and keyboard focus is exposed through
native accessibility.

- Add file operations (`286c2cceb`)
- Add configurable views (`ddab18c9a`)
- Resolve and complete local paths (`4b6092087`)
- Handle save extensions (`00e5b2c03`)
- Manage places and restore navigation (`4a93f582c`)
- Expose accessible focus (`f17d76e51`)

### 2026-11-13

**Fix**

The file chooser scrolls without repeatedly rebuilding its listing, uses a
compact header and shows recent folders. Shell handoffs recover from a stuck
previous owner rather than waiting indefinitely.

- Improve chooser scrolling (`7d0f8fe0a`)
- Compact the chooser header (`b6073edae`)
- Show recent folders (`b0a1586fe`)
- Recover handoffs from stuck owners (`9fd8929e9`)

**Feature**

The file chooser adds range and toggle selection, folder creation and a listing
filter. These operations share its current navigation and selection state.

- Add range and toggle selection (`2e2a36601`)
- Create folders (`e6ae4d3a2`)
- Filter the listing by name (`71c4ebcfc`)

### 2026-11-12

**Fix**

Settings integration preserves the enabled notification server while restoring
preferences. Notification delivery keeps its selected owner.

- Preserve the enabled notification server (`c4e39a989`)

### 2026-11-11

**Refactor**

Settings and plugin preferences move to ConfigQml's native ownership, typed
sources and save receipts. Editors acknowledge completed saves, retain unknown
configuration data and keep live previews separate from committed preferences.
The shell continues to use the existing settings files and migration history.

- Switch settings and plugin preferences to native ownership (`d715a70f6`)

### 2026-11-10

**Fix**

Anchored panels keep their anchored edge still while resizing. Directory-watch
fallback reloads compare source identity so unrelated directory activity does
not repeatedly reload settings.

- Keep the anchored panel edge still (`9f5b6fc5f`)
- Filter directory fallback reloads by identity (`f68d9bc27`)

## [0.9.3] - 2026-11-12

### 2026-11-12

**Fix**

The file chooser, settings and idle-inhibit portals recover after a shell crash
or restart. Launcher and input-method shortcuts find the active shell even when
it runs from a development tree or has restarted. One shell instance is elected
to own the session and portals; a second instance waits instead of taking over.
Dialog delivery and response waits are bounded, including failed IPC and replies
without a final newline. Installed Nix dispatchers find their shared helpers,
and switching reports a competing shell takeover instead of false success.

- fix: elect one shell owner for portal recovery (`07dbf9b3f`)
- fix: route shell controls through the elected owner (`9e1b95957`)
- fix: bound shell control delivery and recovery teardown (`ae7bcf8f8`)

**Development**

The recovery runner restores configuration and reaps its children after a
deadline or a cleanup-command failure, recording restoration errors in its
receipt. Fault-injection checks cover those failure paths, installed CLI
dispatch, contested handoff and dialog delivery. CLI fixtures use a PID outside
the kernel's allocatable range instead of potentially aliasing a real process.

- fix: bound shell control delivery and recovery teardown (`ae7bcf8f8`)

### 2026-11-11

**Maintenance**

The pinned nixpkgs revision was refreshed for Nix-based development and packaging.

- chore(flake): update flake.lock (`9a3a0cd62`)

## [0.9.2] - 2026-11-09

### 2026-11-09

**Fix**

The AUR packages now declare everything the shell runs. `wl-clipboard` is
required for copy actions (network details, calculator, emoji, clipboard history)
and `git` for the plugin catalog and plugin installs. New optional dependencies
name the packages behind optional features: fcitx5 input, Bluetooth PIN pairing,
calendar events and their recurrence, and PDF previews in the file chooser.
The windows map fix from 2026-11-08 lands through PR #11.

- build(aur): declare wl-clipboard and git, add optional feature packages (`dbf77e2fb`)
- Merge pull request #11: Fix map panel input and unexpected dismissal (`033135582`)

**Development**

Test harnesses and the CI lint gate share one workspace check. It rejects
RAM-backed filesystems by the filesystem that actually backs a path, reserved
runtime directories and an empty `TMPDIR`, before creating anything.

- fix(tests): reject memory-backed workspaces by backing filesystem (`9c484b46b`)
- refactor(ci): use the shared workspace guard in QML lint (`7aac7079b`)

### 2026-11-08

**Fix**

Plugin panels that declare themselves non-exclusive, such as the niri windows
map, now take ownership only after their behavior is known. The map again reacts
to clicks, stays open next to other panels, and is no longer closed when another
panel opens.

- fix(panels): wait for plugin behavior before claiming ownership (`ea0021768`)

**Development**

GitHub's QML check now lints the whole tree with the project's Quickshell and Qt
toolchain and the real native QML modules. Earlier runs skipped linting on older
runner images. The check proves that a real property is accepted and a typo is
rejected before linting every file, and the read-only lint jobs keep no checkout
credentials. Harness workspace and `TMPDIR` checks run before any setup.

- ci(qml): run full-tree lint with complete native imports (`2d1363f7a`)
- ci(lint): tighten checkout and workspace boundaries (`69d2b78d6`)
- Merge pull request #12: Make QML CI run real full-tree lint (`37064877d`)
- fix(tests): reject memory-backed roots before harness setup (`98d26c406`)
- fix(tests): resolve memory-backed roots and validate paths before setup (`ea17782c9`)

**Maintenance**

The pinned nixpkgs revision was refreshed for Nix-based development and packaging.

- chore(flake): update flake.lock (`f83760597`)

### 2026-10-27 - 2026-11-07

**Maintenance**

Scheduled nixpkgs lockfile refreshes for Nix-based development and packaging.

- chore(flake): update flake.lock (`434addd51`)
- chore(flake): update flake.lock (`b96eac436`)
- chore(flake): update flake.lock (`d562c66c2`)
- chore(flake): update flake.lock (`fd715c6b6`)
- chore(flake): update flake.lock (`5e043d24a`)

## [0.9.1] — 2026-10-27

### 2026-10-27

**Development**

Launcher regression consumers now reset their shared probe on entry and exit,
including failures, so an activation spy or focus challenger cannot leak into
the next test. Passing and failing consumer checks also observe a real application
launch afterwards. The launcher typing improvements and their regression coverage
are integrated for this release.

- test(launcher): reset the key-owner probe when a consumer exits (`325cb9182`)
- Merge pull request #10: Launcher: no stalls while typing (`4ac3cdc54`)

### 2026-10-26

**Fix**

A refreshed launcher's selection highlight now moves immediately with its item,
instead of fading between the old and new row. Keyboard and pointer navigation
still animate; opening and background refreshes do not leave a stale highlight.

- fix(launcher): move a refreshed selection's highlight at once (`da9ed0976`)

**Performance**

Large result refreshes now switch to a fresh keyed view model when the incremental
update would touch more rows than one visible page. The view creates the rows it
shows and incubates the rest, avoiding synchronous work for a large re-rank or
first query. Small refreshes keep their existing delegates, and selection still
follows the same item.

- perf(launcher): reset the result view for refreshes larger than it shows (`305f9174a`)

**Development**

Selection tests wait for the key's acknowledgement before judging the highlight,
so they observe the completed interaction. Key-owner regression consumers also
restore saved launcher settings when they finish, keeping later tests independent
of their host, layout, animation and clipboard choices.

- test(launcher): judge selection keys after their acknowledgement (`79a521020`)
- test(launcher): restore console settings after key-owner consumers (`df60c6b03`)

### 2026-10-25

**Fix**

Pending tray menus are cancelled when another panel takes their place, even before
the menu becomes visible. Dock, tray and context menus track their anchor's
logical identity, so a surviving delegate reused for another item cannot keep an
old menu attached. Popup hosts now own content closure and release their state
before child callbacks run, preventing stale closures from affecting a replacement
menu or dialog.

- fix(presentations): cancel stale menus and own test lifetimes (`606713074`)
- fix(presentations): bind anchored menus to logical identity (`9fc7c7beb`)
- fix(popups): let hosts own content closure (`fcd9685b3`)

**Performance**

Launcher searches keep surviving result delegates, cache normalized application
fields and translated settings entries until their inputs change, and create
image and badge components only for rows that use them. This reduces the work
repeated on each keystroke without changing application ranking. Clipboard image
requests share one decode per item and notify only that item's rows, instead of
refreshing every preview when one thumbnail completes.

- perf(launcher): keep result delegates across refreshes (`e7a8bcd37`)
- perf(launcher): build provider search indexes when data changes (`54958bf44`)
- perf(launcher): create delegate parts only for rows that use them (`eae61f82d`)
- perf(clipboard): decode each image once and notify only its rows (`c3f413449`)

**Documentation**

The plugin guide describes stable launcher row identities, preparation while an
item is shown, and per-item image notifications. It also explains that providers
should derive expensive search data when their inputs change rather than on
every query.

- docs(plugins): describe launcher row identity and per-item images (`2986492ea`)

**Maintenance**

AUR release jobs retain queued releases and reject stable version downgrades
before preparing either package. Tag-derived recipe work runs in keyless workers
with scrubbed environments and bounded subprocesses, while authenticated publication
uses a pinned AUR host identity and concise failure summaries. The nixpkgs lockfile
was also refreshed for Nix-based development and packaging.

- fix(aur): retain queued releases and reject downgrades (`5b87654ea`)
- fix(aur): isolate recipe workers and bound subprocesses (`773b66940`)
- fix(aur): pin host identity and keep worker errors concise (`2337520e3`)
- chore(flake): update flake.lock (`6236e0045`)

**Development**

The presentation harness selftest now accepts an empty console without treating
the absence of a running shell as a command failure. The deferred-panel fixes
and repository-owned AUR publication changes were merged into the release base.

- test(panels): tolerate no console qs in the harness selftest (`50e82d5ef`)
- Merge pull request #8: Fix deferred panel work surviving its host (`6d37985aa`)
- Merge pull request #9: Publish AUR recipes from the repository (`caf6efad6`)

### 2026-10-24

**Fix**

Panels, menus, settings navigation and OSDs now own their deferred work for the
lifetime of the presenting host. Closing, replacing or unloading a presentation
cancels stale callbacks while carrying the latest valid open or close request
through to completion. Notifications retain their live window when new content
arrives during the close delay, avoiding a needless teardown and recreation.

- fix(panels): own deferred work for the host lifetime (`ee7c8d911`)
- fix(panels): invalidate stale presentation requests (`09ff1e03b`)
- fix(notifications): preserve the live window across reactivation (`840d13a00`)
- fix(panels): complete the latest presentation request (`ec7c096ea`)

**Maintenance**

Stable and development AUR packages now share repository-owned metadata and
installation recipes, including the dependency floor and exclusion of developer
tools. Release publication validates and builds both recipes and commits all
changed recipes before pushing either, with per-package summaries and resumable
partial publication. Unchanged development recipes keep their generated version
and do not receive an unnecessary pkgrel bump.

- ci(aur): publish recipes from the repository (`93b6ac7e0`)
- fix(aur): validate and resume recipe publication (`94d11ab9e`)

## [0.9.0] — 2026-10-24

### 2026-10-24

**Fix**

The shell's focused window is always the one the compositor has focused. On
niri, opening a window no longer leaves the previously focused window marked
as focused, so the bar title, taskbar highlight and launcher paste destination
follow the new window. All compositor backends report focus as a stable window
id; labwc and generic ext-workspace window ids no longer shift when another
window closes, sway windows gain ids, and mangowc window and focus updates are
no longer frozen at startup. Window list, focused window and bar title are
published together, so no update shows one without the other. A launcher
paste whose destination closed is only copied, never pasted into another
window; one whose destination does not get the keyboard back within two
seconds, or that is followed by a new launcher session, is only copied too,
never pasted late.

### 2026-10-23

**Feature**

Every colour scheme now has an editable standout accent and readable on-colour.
It complements primary and tertiary and keeps the same vivid fill in light and
dark mode; older and downloaded schemes receive it automatically when loaded.
Network folders and archive files in the file chooser now use this standout
colour, keeping their ink outlines in both modes.

**Fix**

File chooser icons and layered launcher outlines now have smooth vector edges
at normal and high-DPI scales. Hidden icons still fade as a finished picture.
All shell shapes share the same antialiased renderer.

The launcher owns its keyboard in both panel and overlay mode. Commands take
precedence over native search editing, shell shortcuts cannot intercept them,
and pointer interaction keeps the search focused. Input-method composition
keeps its Enter and Escape. Left/Right, Home/End and Delete now edit the search;
Tab/Shift+Tab move between results (sideways in grids), Ctrl+Tab/Ctrl+Shift+Tab
switch categories, Ctrl+Home/End select the first/last result, and Page Up/Down
move one visible page. Remove defaults to Shift+Delete; the old default is
upgraded while custom bindings are retained.

### 2026-10-22

**Fix**

The launcher opens on all installed applications and uses one matching and
ranking pipeline for names, executable names, keywords, descriptions and generic
names. Match quality comes before pinning, usage and alphabetical ties. Hidden
dialogs and settings windows no longer steal launcher keys; committed launches,
commands, paste and navigation are owned outside the closing launcher. Mouse and
keyboard share one highlighted selection, and background refreshes retain the
selected application's identity. Panel focus is requested before content loads,
and launcher result population waits for native keyboard focus. Keys delivered
to another application before the launcher acquires focus cannot be recovered.
### 2026-10-21

**Maintenance**

qt6-dbusqml 1.1.0 is now required: it fixes retained D-Bus reply lifetimes and
the input-method polling memory growth seen with fcitx5.

**Feature**

The file chooser has a one-line footer with a separate app-options band,
themed file and folder icons, and media controls in quick look. Video
thumbnails use the shared thumbnail cache as described below.

**Fix**

OwnedProcess compiles its child component once, preventing repeated process
creation from retaining compiled components and growing shell memory.

### 2026-10-19

**Feature**

The file chooser grid now shows video frames with a small play indicator,
using the shared freedesktop thumbnail cache, including valid thumbnails made
by other apps. Only visible tiles generate previews; scrolling and closing the
chooser cancel unused work. Failed videos keep their file icon and are retried
only after the file changes. Dropdowns retain their full labels at the
chooser's minimum width.

### 2026-10-17

**Fix**

The command-line IPC wrapper now decides success from Quickshell's reply rather
than its exit status alone. Short calls are padded to the handler's argument
count, so compositor input-method shortcuts can reach the intended handler.

- fix(cli): decide IPC success from quickshell's reply and pad short calls (`5e480d275`)

**Feature**

Settings → General → Shortcuts now edits input-method switches, their key
combinations, target, toggle/set mode and label, plus the next-input-method
shortcut. The recorder supports Super combinations and records Space by name;
the editor reports conflicts with Atmosphera-owned binds and offers Import for
a kept custom niri input-method file.

- feat(settings): edit input-method switches in Shortcuts (`32e3da1ad`)

**Development**

Real-key regression cases follow compositor binds through the CLI to fcitx5 and
check switching, toggle-back, refusal, unavailable fcitx5 and live bind changes.
Known limitation: mango 0.17.5 repeats a held input-method switch key; its
held-key case remains an accepted expected failure with the dispatch count
recorded, while niri and Hyprland require one switch per held press.

- test(inputmethod): key-press regression across compositors (`945505be2`)

### 2026-10-15

**Fix**

Every save acceptance now passes through the same target and overwrite checks,
including Enter and double-click. Existing files require explicit Replace,
directories produce an inline error, and portal regression cases check saved
paths and responses. Input-method switching now uses fcitx5's controller API,
reads back actual group and method state, remembers the previous pair for
toggle-back, and reconciles IME suppression and restoration with the lock state.
External fcitx5 changes are polled and published for shell and file consumers.

- fix(filepicker): route every save acceptance through overwrite checks (`b059a2b4e`)
- fix(inputmethod): use fcitx5's controller API and track its real state (`42898b1f9`)

**Feature**

Input-method switches are stored as settings and generate compositor binds for
niri, Hyprland's hyprlang and Lua routes, and mango. Changes regenerate binds
without restarting the shell or compositor, and switching waits for fcitx5's
method/group lists before deciding whether a target is usable. On niri the
unchanged shipped legacy file is backed up and retired, with matching configured
targets converted; a custom file is kept until explicitly imported.

- feat(inputmethod): configurable input-method switches with generated compositor binds (`7bce0820c`)

### 2026-10-14

**Fix**

Existing plugin profiles migrate to the current Built-in source and plugin
keys, with backups before changed folders and settings are moved; placement
references and per-instance overrides are carried across. Installed built-ins
refresh when their content differs from the shipped copy, even at the same
version or with an unreadable installed manifest, while retaining plugin
settings. Portal byte paths and file URIs now share strict UTF-8/NUL handling
and escaping, preserving filenames and navigation through spaces, non-ASCII
characters, percent signs, hashes and question marks.

- fix(plugins): migrate existing profiles to the current built-in plugin layout (`857a93c4b`)
- fix(plugins): refresh built-in plugin copies when their content changes (`80634316b`)
- fix(portal): own byte-path and file URI conversion in one helper (`3258c677a`)

**Feature**

Plugin entry points now use one shared loader and an explicit context contract,
supplying only declared root properties and keeping context values current.
Placements can have their own setting overrides and panels, with an editor and
confirmation before resetting overrides. A shared plugin-state API persists
state across instances and restarts, preserving malformed state files for
inspection; the plugin documentation describes these contracts.

- feat(plugins): create every plugin view through one shared loader (`38f4b76de`)
- feat(plugins): plugin instances with per-instance setting overrides (`e8e18ffee`)
- feat(plugins): shared plugin state API (`ee22f3bea`)

**Development**

The registry reactivity regression now exercises the shared control-center
loader and checks that unrelated registry changes keep its widget instance.
This extends the regression coverage for the registry fix already released in
0.8.2.

- test(plugins): run the registry reactivity regression through the shared loader (`ca363995e`)

**Plugin follow-ups**

Two unpublished companion-repository follow-ups correct Niri Outputs' bar-service
import and context declarations, and let Digest Watcher's panel show entries
while reporting a missing or failing index helper once until it succeeds.
These are separate plugin updates, not additional shell-bundled plugins.

- fix(niri-outputs): import the bar service (plugins `b8b14a6`)
- fix(digest-watcher): show the entries and log a missing index helper (plugins `913d57f`)

## [0.8.2] — 2026-10-16

### 2026-10-16

**Fix**

Plugin widgets no longer stay stuck as placeholders after startup. The bar,
control center, desktop, launcher and icon registries now publish each plugin
registration as a new map, so widget slots built before a plugin finished
loading pick up its widget when it registers. The control center also unloads
a widget when its plugin unregisters, and the bar and control-center widget
lists in settings update while open.

- fix(plugins): publish registry changes so widget loaders re-evaluate (`02b5c079c`)

**Development**

A regression run, executed in the test VM, drives every plugin registry and the
real bar and control-center widget loaders through register, unregister and
register-again.

- test(plugins): registry reactivity regression (`07fb98e09`)

### 2026-10-15

**Maintenance**

The pinned nixpkgs revision was refreshed for Nix-based development and packaging.
The lockfile records the updated revision and its corresponding source hash;
the Quickshell pin is unchanged.

- chore(flake): update flake.lock (`b45e36422`)

## [0.8.1] — 2026-10-14

### 2026-10-14

**Fix**

Development containers now size their CPU and memory caps to the host, so CI
runners with fewer resources can run the checks while retaining mandatory
resource limits. The development image now includes git, which the plugin
checker's tests need.

- fix(devcontainer): size container caps to the host (`dd48b23f5`)
- build(devcontainer): add git to the dev image (`8eebefff7`)

### 2026-10-13

**Development**

QML lint now resolves complete, source-backed native type metadata for the
supported Qt and Quickshell families, verifying artifact integrity without
changing installed runtime modules or diagnostic severities. The shell owns a
plugin compatibility checker for retired APIs, missing imports, palette members,
manifest/catalog agreement and required version bumps. Commit-time and CI checks
run in the development container; private index snapshots make the hooks check
the final staged content, including external repositories using a pinned shell.

- build(qmllint): resolve complete native type metadata (`c8554933c`)
- feat(dev): add plugin compatibility checker to the shell (`d3929bce8`)
- build(hooks): check staged built-in plugins at commit time (`582b7d8c2`)

**Fix**

The built-in plugin catalog now matches the shipped manifests, including the
icon theme's version and the demo lock screen's minimum shell requirements.
The demo lock screen is version 1.0.1, so older installed copies refresh with
the corrected metadata; CI also audits the complete built-in catalog.

- fix(builtin): align built-in plugin catalog and demo lock screen metadata (`ae341a86a`)

### 2026-10-12

**Maintenance**

The pinned nixpkgs revision was refreshed for Nix-based development and packaging.
The lockfile records the updated revision and its corresponding source hash;
the Quickshell pin is unchanged.

- chore(flake): update flake.lock (`b13f81e98`)

### 2026-10-11

**Development**

Version regression checks now read the current source's tracked release instead
of assuming every source archive is 0.8.0. They observe actual compatibility
decisions for that release and the next patch, exact changelog URLs and persisted
release identity, while retaining fixed 0.8.0 and 0.7.2 compatibility vectors.
This keeps verification valid across release bumps without changing runtime
behavior.

- test(version): keep regression fixtures release-independent (`f94dcb1c2`)

**Maintenance**

The pinned nixpkgs revision was refreshed for Nix-based development and packaging.
The lockfile records the updated revision and its corresponding source hash;
the Quickshell pin is unchanged.

- chore(flake): update flake.lock (`439158c71`)

### 2026-10-10

**Fix**

Source archives and copied installations now carry a tracked `VERSION`, giving
plugin compatibility checks a known release identity without Git metadata.
Checkouts append their own HEAD hash for display and diagnostics, while API
comparisons, changelog URLs and last-seen state use only the release version;
package-written build suffixes remain supported. The Codeberg mirror now restores
exact annotated tag objects, serializes runs and verifies refs before and after
mirroring, preserving signed-tag fidelity and preventing overlapping snapshots
from racing.

- fix(version): track release identity in source trees (`89e05fe26`)
- fix(ci): mirror exact tag objects and serialize Codeberg mirror runs (`600fd0755`)

## [0.8.0] — 2026-10-10

### 2026-10-10

**Breaking**

The palette singleton is now `AtmoColor`. Plugins and user QML must use
`AtmoColor.<member>` (for example `AtmoColor.mPrimary` or
`AtmoColor.smartAlpha(...)`); there is no `Color` alias, because on Qt 6.12+ a
bare `Color` resolves to Qt's own utility singleton. The palette file moved
unchanged from `Commons/Color.qml` to `Commons/AtmoColor.qml`, and all shell
references, including both `Connections` targets, were renamed mechanically.

- fix(commons): rename Color singleton to AtmoColor (`a3bc19fc7`)

**Fix**

Qt 6.12's QtQuick exports a C++ `Color` singleton, and Qt resolves imported
modules' C++ types before QML singletons, so every bare `Color` reached it
instead of Atmosphera's palette. Colors, palette helpers such as `smartAlpha`,
`adaptiveOpacity` and `resolveColorKeyOptional`, and theme bindings resolve again
across the bar, panels, settings, launcher, toasts, notifications, the setup
wizard and the lock screen, on both Qt 6.11 and Qt 6.12.

- fix(commons): rename Color singleton to AtmoColor (`a3bc19fc7`)

**Feature**

The shell and the bundled lock screen now verify at startup that `AtmoColor`
resolves to the palette service and log an error naming any missing members
if an imported module shadows it. Development gains a string-, comment-,
template- and regex-aware QML identifier rename tool and a scanner that reports
Atmosphera type names shadowed by imported Qt or Quickshell modules.

- feat(shell): verify AtmoColor resolves to the palette service at startup (`1b19f3574`)
- feat(dev): add string- and comment-aware QML identifier rename tool (`beaab2bf9`)
- feat(dev): report Atmosphera type names shadowed by imported modules (`4f65266ec`)

**Maintenance**

Files in the rename set that were not yet `qmlformat`-clean were formatted in a
separate commit, keeping the rename itself a pure identifier change. No
user-visible change.

- style(qml): apply qmlformat to files in the AtmoColor rename set (`f454f2db5`)

## [0.7.2] — 2026-10-09

### 2026-10-09

**Fix**

Filepicker entries now reserve measured space for both filename lines and fit
icons and thumbnails inside their own regions, preventing content from overlapping
neighboring entries. List and save-target rows grow with their contents, and
thumbnail visibility remains declarative when grid delegates are reused after an
image error.

- fix(filepicker): contain entry text and icons (`f6b31db3f`)

**Maintenance**

The Nix dependency pins were refreshed again for nixpkgs and Quickshell. The
lockfile records both updated revisions and their corresponding source hashes.

- chore(flake): update flake.lock (`d72938255`)

### 2026-10-07

**Maintenance**

The pinned nixpkgs revision was advanced for Nix-based development and packaging.
Its source hash was updated together with the revision in the lockfile.

- chore(flake): update flake.lock (`60b74b177`)

### 2026-10-06

**Fix**

Settings persistence and bindings deployment now have serialized owners, so rapid
environment choices and asynchronous completions retain their order. Pending
local edits and observed conflicting disk content are retained, and persistence
must finish before deployment and session-configuration handoff. The setup wizard
and shortcuts panel expose queued or stopped work with explicit retry instead of
advancing on an unconfirmed save.

- fix(bindings): preserve ordered persistence and deployment (`bb732d886`)

**Maintenance**

Nix builds now use newer pinned nixpkgs and Quickshell revisions. Their source
hashes were refreshed together with the revisions in the existing lockfile.

- chore(flake): update flake.lock (`108488d30`)

### 2026-10-05

**Maintenance**

The pinned nixpkgs revision was refreshed for Nix-based builds. Its source hash
was updated alongside the revision to keep dependency resolution pinned.

- chore(flake): update flake.lock (`e26d049c7`)

### 2026-10-04

**Maintenance**

Nix's Quickshell input was advanced to a newer upstream revision. The lockfile
records the corresponding source hash with that revision.

- chore(flake): update flake.lock (`2a07d34e2`)

### 2026-10-02

**Fix**

Settings startup and reload now ignore undeclared override keys while keeping
section overrides ahead of legacy settings and preserving pending local edits.
In macOS-style bindings, terminal copy/paste uses the terminal-specific mappings
and Cmd+Space opens the native Atmosphera launcher. The built-in catalog no longer
advertises the retired legacy icon set, and translated custom-button help names
the actual Atmosphera IPC shell.

- fix(settings): ignore unknown override keys (`af6986efb`)
- fix(bindings): repair macOS paste and launcher defaults (`3d9e583dd`)
- fix(plugins): drop retired icon set from built-in catalog (`42bafc189`)
- fix(i18n): correct custom-button IPC shell name (`44d973a41`)

**Development**

Developer validation now supports rootless Podman and Docker through one container
launcher, with engine checks, workspace ownership handling and resource limits.
Formatting runs before the lint overlay is mounted, avoiding writes beneath an
active overlay. A retained VM icon-startup diagnostic runner correlates icon
registration, resolution and rendering with consumer captures in disposable copies.

- chore(devcontainer): support Podman and Docker (`8e00a5653`)
- test(icons): retain startup diagnostic runner (`b3eecda11`)

**Maintenance**

The nixpkgs input was refreshed for Nix-based development and packaging. The
lockfile records its updated revision and source hash.

- chore(flake): update flake.lock (`a3d240465`)

## [0.7.1] — 2026-10-01

### 2026-09-29

**Feature**

Lock-screen actuation began moving out of the shell process: a D-Bus
contract locker integration let a standalone locker own the session lock
with an independent lifetime, proving on the fork that a shell crash
while locked no longer has to produce the niri locked-session background
lockout.

- feat(lockscreen): service-mode locker integration (`0718e8d75`)

### 2026-09-30

**Breaking**

The lock screen is now always out-of-process — there is no in-process
mode switch. Locking spawns the bundled per-lock locker by default (a
standalone `qs -c atmosphera-lockscreen` config rendering the same UIs),
an `externalLockCommand` when configured, or signals a running contract
locker (aerial-lock class) when its name is on the bus; lock state for
every class comes from niri's compositor-side `LockedHint`, and the
shell respawns a dead locker while locked (bounded) and recovers at
startup when the session is still locked. The in-process lock screen
survives only as the spawn-failure fallback, so a shell crash while
locked never locks the user out. The default clock format is now a
single-line "HH:mm" (the vertical "hh\nmm" remains available to explicit
setters), and existing stale `lockScreenPlugin` composite keys are
re-linked by bare id instead of silently falling back.

- feat(lockscreen): no-modes out-of-process routing with LockedHint state (`d29e0fdc8`)
- feat(lockscreen): bundled locker config (out-of-process default) (`a49db1208`)
- feat(lockscreen): lockScreenEnabled off switch (`0f0991c86`)
- feat(settings): default clockFormat to "HH:mm" (single-line clock) (`4845f110c`)

**Feature**

Plugin bar widgets are more honest about their lifecycle: enabling a
plugin that ships a bar widget announces the auto-add with a toast (no
surprise layout changes on re-enable), and a widget whose plugin is
installed but momentarily unloadable keeps its slot with a placeholder
instead of being deleted.

- feat(bar): announce auto-add of plugin widgets on enable (`fac4dfda3`)

**Fix**

Real-migration fallout and lock-screen rendering fixes from fork
verification: `atmosphera ipc` prints successful output again; the
lock-screen wallpaper resolves even when the lock surface's screen binds
late or the wallpaper cache is still loading; the demo lockscreen's
status row and clock layout no longer overlap or mis-space; stale
built-in plugin source paths self-heal at startup; unloadable plugin
widgets are marked and remembered rather than deleted. (Companion
registry fix in atmosphera-plugins: dead `qs.Services.Noctalia` imports
dropped across four plugins so they load at all.)

- fix(ipc): print successful output on atmosphera ipc (`6fec31f56`)
- fix(lockscreen): bare-id fallback + relink notice on legacy lockScreenPlugin (`6a2ca7d11`)
- fix(plugins): self-heal stale built-in source path (`95d65ae1b`)
- fix(bar): mark-and-remember widgets for unloadable plugins (`c678c32ca`)
- fix(lockscreen): resolve wallpaper when the lock surface screen binds late (`29f7b65be`)
- fix(lockscreen): demo lockscreen layout — icon slots and clock metrics (`2a367a02f`)

### 2026-09-27

**Fix**

Portal Session objects serve the spec-declared `version` property, and
the release workflow fetches tags so the tag-body release-notes path
fires.

- fix(portals): serve Session version property (`ee53b376c`)
- ci(release): fetch tags so the tag-body notes path fires (`dbf2adfe0`)

## [0.7.0] — 2026-09-27

### 2026-09-27

**Feature**

The shell now serves the xdg-desktop-portal Inhibit backend in-process:
applications hold idle-inhibit locks through the standard portal API, with
per-session CreateMonitor subscriptions streaming `StateChanged`
(screensaver-active, session-state) and crash containment that releases
the lock when a caller dies. KeepAwake now genuinely blocks the shell's
idle screen-off/lock/suspend on niri — idle stages gate on the inhibitor
service, and an fdo ScreenSaver cookie is held while inhibited so
ecosystem tools observe the hold too.

- feat(portals): Inhibit backend (`987b402ae`)
- feat(idle): hold fdo ScreenSaver cookie while inhibited (niri) (`7638d29ea`)
- feat(portals): adopt dbusqml 0.9.0 (`9aebf321e`)

**Fix**

The FileChooser cancel chain is hardened end to end: request entries are
stored before any early-settle path can fire, and Esc / popup self-close
now routes through the cancel channel so the portal reply settles exactly
once with no orphaned requests. The three portal adaptors capture their
subtree, closing the cross-backend race where a request object could be
answered by the wrong adaptor (the dbusqml 1.0.0 E1 fix's consumer half —
`qt6-dbusqml >= 1.0.0` is now required). The Settings backend's wire shape
is spec-correct: values are wrapped once with `u`-typed color-scheme
payloads, so GTK4/libadwaita apps reliably follow the shell's scheme, and
unknown namespaces or keys answer `org.freedesktop.portal.Error.NotFound`
instead of an empty-variant success.

- fix(idle): gate idle stages on IdleInhibitorService (`ce0f706ac`)
- fix(portals): FileChooser store request entry before early-settle (`8888b8111`)
- fix(filepicker): settle portal reply on Esc / popup self-close (`c3ea39ef7`)
- fix(filepicker): route popup self-close through the cancel channel (`fab96b72e`)
- Portals: set captureSubtree on the three desktop adaptors (`af01b7b02`)
- fix(portals): Settings single-wrap, u-typed replies (`299f8fe2b`)
- fix(portals): Settings unknown-key NotFound error replies (`2a8cde28d`)

**Refactor**

With dbusqml 1.0.0 two workarounds became unnecessary: the input-method
service has a single service-availability path (the name watcher owns the
flag), and the Inhibit portal drops its objectPath emission gadget — the
bundled catalog's declared types win at emission.

- refactor(inputmethod): single service-availability path (`708a7980f`)
- refactor(portals): drop objectPath gadget in InhibitPortal (`f24cce150`)

**Docs**

- docs(portals): README Inhibit section (`c920ef12c`)
- docs(portals): correct Settings wire-contract description (`b9af1224d`)

## [0.6.2] — 2026-08-30

### 2026-08-30

**Breaking**

Plugin identity is now uniform: every installed plugin is keyed by a hash of
its source's path or URL (`<source-hash>:<id>`), and the shell-shipped source
is hashed by its folder path the same way — the constant `builtin:` identity
is gone. Installed built-in plugins keep running until reinstalled, but their
old `builtin:`-keyed copies no longer match: re-install them from the
Available tab (one click; `defaultEnabled` plugins re-seed under the new key
on a fresh profile). No migration by design — the stale keys are simply
orphaned.

- refactor(plugins): uniform source-hash identity — drop builtin source-id special case (`0871cc30f`)

**Feature**

Two long-running tracks landed on main. The shell now serves
xdg-desktop-portal backends in-process: an appearance Settings backend
(color-scheme + accent-color with live `SettingChanged`) and a FileChooser
backend covering OpenFile/SaveFile/SaveFiles — deferred D-Bus replies hold
each call until the user finishes the layer-shell picker dialog, per-call
Request objects implement caller cancel, and the picker gained save mode
(filename field, inline overwrite confirm) plus a multi-target save list.
Backend routing is pinned by a shipped
`/etc/xdg/xdg-desktop-portal/niri-portals.conf` (niri's own stock file prefers
gnome/gtk). The shell can also run as a supervised systemd user service:
`atmosphera setup <compositor>` probes whether the session is systemd-driven
and wires `niri.service → atmosphera.service` (or the Hyprland session
target), falling back to the compositor spawn line on non-systemd sessions.

- Merge branch 'portal-filechooser' — in-shell xdg-desktop-portal backends (`4730ba719`)
- Merge branch 'shell-systemd-unit' — supervised shell as a systemd user service (`ad36dbb9e`)

**Fix**

The portal routing preference moved out of `/usr/share` (owned by the niri
package, which ships its own gnome/gtk preference) into `/etc/xdg`, where it
actually wins. The startup-route probe no longer mispicks the systemd route
on tty-spawned sessions — a merely-installed-but-inactive `niri.service` no
longer counts as systemd-driven. Lock-screen plugin selection resolves
correctly again: a bare plugin id in settings no longer silently falls back
to the built-in lock screen, and with uniform plugin keys the lookup is
strict.

- fix(pkg): install niri-portals.conf into /etc/xdg/xdg-desktop-portal (`477c6dd99`)
- fix(session): probe systemd route by active niri.service, not installed unit (`96ab9e48d`)
- fix(lockscreen): resolve bare lock-screen plugin id to its composite key (`8c3a5a9e1`)
- fix(lockscreen): strict plugin lookup (`5672b48c9`)

**Docs**

The Portals README documents the FileChooser backend (all three methods, the
deferred-reply request lifecycle, per-call Request objects), the shipped
routing configuration, and the correct dbusqml floor (>= 0.8.0).

- docs(portals): README FileChooser section + shipped routing conf (`047b112be`)

### 2026-08-26

**Feature**

The FileChooser backend itself: the shell serves
`org.freedesktop.impl.portal.FileChooser` (OpenFile, SaveFile, SaveFiles)
over deferred D-Bus replies, with a layer-shell picker dialog and per-call
Request objects for caller cancellation.

- feat(portals): FileChooser backend (`89b76eee3`)

**Refactor**

The file picker was renamed ahead of its save-mode revamp (house rule: no N*
Noctalia names on changed components).

- refactor(widgets): rename NFilePicker → AtmoFilePicker (`0bb9d944d`)

### 2026-08-25

**Feature**

The shell serves `org.freedesktop.impl.portal.Settings` in-process:
appearance queries (color-scheme, accent-color) answer with spec-shaped
replies and live `SettingChanged` signals, and the package declares
`xdg-desktop-portal-impl` and installs the backend manifest — no
GNOME/GTK/KDE portal package required on niri.

- feat(portals): Atmosphera Settings portal backend (`c87728e68`)
- build(pkg): provide xdg-desktop-portal-impl + install portal manifest (`f173c1bc8`)

### 2026-08-24

**Feature**

The shell can run as a supervised systemd user service: `atmosphera.service`
starts with the graphical session and restarts the shell on failure, and
`atmosphera setup <compositor>` wires it per compositor, probing
automatically and falling back to the compositor spawn line on non-systemd
sessions.

- feat(session): systemd user unit + per-compositor setup scripts (`695d916ff`)
- build(pkg): install systemd user units (`df20e1a51`)

### 2026-08-23

**Feature**

Built-in plugins now upgrade in place: when a shell update ships a newer
bundled manifest, the installed copy refreshes automatically (preserving the
plugin's settings and enabled state) — the same freshness run-from-source
gave, now that all plugins run from the user folder.

- feat: upgrade refresh for built-in plugins + uniform run-from-user-copy (`f26df1bb4`)

**Refactor**

The plugin framework moved to Services/Plugins with the payload at
builtin/plugins/, and GitHubService + UpdateService merged into
Services/Version.qml; the dead TelemetryService is gone.

- refactor: plugin payload Plugins/ → builtin/plugins/ + constant 'builtin' source id (`b1812d091`)
- refactor: merge GitHubService + UpdateService into Services/Version.qml (`65379a935`)
- refactor: move plugin framework to Services/Plugins (`1aef941b2`)
- refactor: remove dead TelemetryService; rename vestigial checkTelemetryWizardOrChangelog (`9d9ed160e`)

**Docs**

The session meta-package docs note the portal backends they pull in (and a
follow-up revert keeps the install lines in sync with the actual pkgrel).

- docs: meta packages now pull portal backends (gnome+gtk for niri, gtk+wlr for mangowc) (`90561d0a1`)
- revert portal backend mention in meta install lines (matches pkgrel 3 reverts) (`12bc2d119`)

## [0.6.1] — 2026-08-23

### 2026-08-23

**Feature**

Plugin management is now scriptable over IPC: `plugin list`,
`enable`, `disable`, `install`, and `uninstall` accept bare plugin ids
(no composite-key juggling) and auto-install from the catalog source when
needed — so enabling a bundled or registry plugin is a one-liner from
scripts and keybindings. The bundled-plugin bootstrap no longer uses a
hardcoded list: it scans `Plugins/*/manifest.json` and honors each
manifest's new `defaultEnabled` field, so adding a bundled plugin is just
adding its directory. The Niri Windows Map moved out of the shell repo
into the revived atmosphera-plugins registry — it installs from the
Available tab or IPC, and uninstalling returns it to Available, marked
Built-in.

- feat(ipc): plugin management over IPC — list/enable/disable/install/uninstall (`996412473`)
- refactor(plugins): scan bundled plugins from manifests instead of hardcoding (`e56b489ec`)
- feat(plugins): move niri-windows-map to the atmosphera-plugins repo (`60d55533a`)

**Fix**

Uninstalling a plugin no longer targets the wrong directory or crashes on
failure: the uninstall path used the loader's source-tree directory for
built-in plugins (a root-owned path) and its error branch referenced an
undefined variable. Both fixed — uninstall removes the user-owned copy and
reports failures properly. Also fixed the first-run seed so the Windows
Map plugin is materialized with the other bundled plugins.

- fix(plugins): uninstall removed the wrong directory and its error path crashed (`519bf19d3`)
- fix(plugins): include niri-windows-map in the first-run bundled seed (`61e02c149`)

### 2026-08-22

**Docs**

Session meta packages `atmosphera-niri` and `atmosphera-mangowc` were added
to the install docs — one AUR command pulls the shell plus the compositor
and its IPC module.

- docs: session meta packages atmosphera-niri / atmosphera-mangowc (`a0fd11067`)

## [0.6.0] — 2026-08-22

### 2026-08-22

**Breaking**

The shell no longer runs on the noctalia-qs fork: the compositor runtime is
upstream Quickshell ≥ 0.3.0, plus QML extension modules for the compositors
that need IPC (niriqml, mangowcqml) — both now packaged on the AUR. Per-corner
radius semantics were ported to upstream's PendingRegion behavior, the
spawn/dedup flag and IPC argument handling were aligned with upstream, and
the last noctalia-qs-only calls were removed. The plugin compatibility gate
learned to distinguish the Noctalia and Atmosphera tracks so a shell built on
upstream Quickshell reports itself correctly to plugin authors.

- feat: switch from noctalia-qs to upstream Quickshell (`82cb6f9a7`)
- feat: complete upstream quickshell migration — IPC padding, flake, no-dup (`66e1341e7`)
- feat: upstream Quickshell compat — inert MangoService, per-corner radius API (`08036c987`)
- feat: wire MangoService to mangowcqml with Loader pattern (`40ba83a45`)
- refactor(plugins): single compatibility gate for install and update (`71062d88f`)

**Feature**

MangoWC joins the compositor roster with a real IPC backend: the new
mangowcqml module speaks mmsg JSON over mangowc's socket, and MangoService
loads it via a graceful-degradation Loader (systems without the module still
boot). The SpectrumService audio visualizer moved off the fork's built-ins
onto the standalone PipewireSpectrum module.

- feat: wire MangoService to mangowcqml with Loader pattern (`40ba83a45`)
- Wire SpectrumService to PipewireSpectrum module (`a4dc29a68`)

**Fix**

Wallpaper plugin pools were unreachable on upstream Quickshell — a StdioCollector
property was invoked as a function (fork tolerated the call form) and no
rescan fired when pools registered — so monitorPools never reached the
wallpaper lists. Both fixed and verified per-screen on the dual-monitor VM.
Bluetooth soft-blocks are now unblocked with retry instead of failing the
service, mangowc wire-format keys (snake_case, 1-based tags) were corrected
in the backend, and flushWaylandState calls are guarded since the extension
does not exist upstream.

- fix: wallpaper pools unreachable on upstream Quickshell (`2ff9f82b0`)
- fix: correct mangowc wire-format keys in MangoServiceBackend (`90d3aa26d`)
- fix: guard flushWaylandState, add rfkill unblock for Bluetooth soft-blocks (`dcfdefbf3`)
- fix: use undefined for per-corner radius fallback (inherit base radius) (`8dcd3b469`)

**Docs**

Migration-branch install docs: manual (non-AUR) steps for the new dependency
set, the upstream Quickshell ≥ 0.3.0 requirement with the concrete API
differences spelled out, and per-compositor setup guides (Niri, Hyprland,
MangoWC) covering what each needs beyond the shell.

- docs: add manual install steps for upstream-quickshell migration branch (`7b69a10e7`)
- docs: require upstream quickshell >= 0.3.0, explain why (`c57eff07d`)
- docs: per-compositor setup section (Niri, Hyprland, MangoWC) (`4acea2fc2`)

### 2026-08-18

**Feature**

The Niri Windows Map plugin reached its initial ship state: a built-in map
panel with compact/regular/large sizes, corner placement, bounding-box
sizing, terminal foreground-app icons, favicon badges on browser tiles,
per-window audio indicators with play/pause and mute controls, right-click
context menus, hover info line, and long-press drag to move windows between
workspaces. The IPC target was renamed to niriWindowsMap to match the
plugin id. The plugin system gained a built-in source registry catalog for
the Available tab.

- feat(niri-map): drag windows between workspaces, with insert-above-first (wip) (`7a7066400`)
- feat(niri-map): play/pause tile button, combined speaker/mute button, color ladder (`0dd9fb7ee`)
- feat(niri-map): per-window audio indicators with sticky stream cache (`c95faef6f`)
- feat(niri-map): right-click context menu on the bar widget (`120dab5f4`)
- feat(niri-map): site favicon badges on browser tiles (`3b594093a`)
- feat(niri-map): terminal foreground-app icons on tiles (`c73f2d360`)
- feat(niri-map): bounding-box sizing, hide-icons and hide-on-click settings (`07c28afe6`)
- feat(niri-map): flat bar context menu, per-mode info line sizing, hoverInfo toggle (`89ab33848`)
- feat(niri-map): hover info line in the empty trailing workspace row (`005ac69da`)
- feat(widgets): per-item icon, reserved icon slot, separator rows in NPopupContextMenu (`51f346a76`)
- feat(ipc): rename niriMap target to niriWindowsMap to align with plugin id (`0df439c8f`)
- feat(plugins): Built-in source registry catalog for the Available tab (`63b9a7877`)

**Fix**

The plugin compatibility gate became version-aware and track-aware: it uses
noctaliaCompatVersion for Noctalia-track plugins, skips the native gate when
the shell version is unknown, and reports the two tracks with distinct
messages so authors get actionable errors.

- fix(plugins): use noctaliaCompatVersion for plugin compatibility checks (`39b755486`)
- fix(plugins): use version-aware comparison in the compatibility gate (`c67ab11c2`)
- fix(plugins): skip the native gate when the shell version is unknown (`3060fc425`)
- fix(plugins): distinct messaging for the Noctalia and Atmosphera tracks (`25c000def`)

**Refactor**

The plugin compatibility model was consolidated into a single gate with a v4
banner for Noctalia-track plugins and a minAtmospheraVersion track for native
ones, backed by an RFC in docs/planning.

- refactor(plugins): v4 banner for Noctalia plugin compat + minAtmospheraVersion track (`064558006`)
- docs(planning): RFC — plugin version compatibility model (v4 banner + native track) (`2e95e376e`)
- docs(planning): correct the plugin compat RFC (`be2e041b6`)

### 2026-08-03

**Feature**

The niri integration backend became fully reactive over niriqml (workspaces,
windows, and overview state stream live instead of polling), SmartPanel
learned to coexist with other overlay panels, and the first version of the
Niri Windows Map built-in plugin landed with a bar widget, map canvas, and
panel with size and corner settings.

- feat(niri-backend): fully reactive niri IPC backend (`149f423ff`)
- feat(SmartPanel): coexisting overlay panel support (`e72e4e832`)
- feat(niri-map): "Niri Windows Map" built-in plugin (`ce521512b`)
- feat(niri-map): panel size setting (compact/regular/large) (`d42605b18`)
- feat(niri-map): corner setting for the map panel (`4f4a3908d`)

## [0.5.1] — 2026-08-16

### 2026-08-16

**Feature**

A batch of curated defaults was promoted to the schema — framed bar, no bar
capsule, wallpaper-driven colors on by default, dimmer panels (0.55), and the
wallpaper overview/browse view enabled out of the box. Fresh installs get the
new defaults; existing users' explicit values keep winning under the two-layer
settings design. The Notifications settings page also gained a "Send test
notification" button that fires through the real D-Bus path so opacity,
density and location changes can be previewed live.

- feat(settings): promote curated defaults (framed bar, wallpaper colors, dimmer panels) (`7dfc971f4`)
- feat(settings): test-notification button on Notifications panel (`2745ece5d`)

### 2026-08-15

**Feature**

Hardware health landed: the shell reads hwmon labels/crit values and fan RPM
alongside temperatures, warns early when any sensor sustains near-critical
heat (crit-derived thresholds, sustained-poll + hysteresis + rate-limit +
per-sensor mute), keeps a self-trimming fsync'd thermal history log in user
space, and notices at login when the previous shutdown was not clean (given a
machine-side marker). A new System → Hardware health settings sub-tab exposes
the toggles, the power profile selector, live sensor readings, and a CPU
turbo-boost toggle driven by a new polkit-gated D-Bus helper,
`app.atmosphera.HwController`, that writes the pstate/boost sysfs node.
System monitor tooltip and the system stats panel now show hottest core, fan
speed and per-sensor temperatures.

- feat(system): hwmon crit/max/labels + fan RPM reads in SystemStatService (`0b34e5f18`)
- feat(health): HardwareHealthService — thermal early-warning + history logger + unclean-shutdown notice (`e5b73f458`)
- feat(hardware): app.atmosphera.HwController helper + turbo toggle (`8543c7981`)
- feat(settings): Hardware health sub-tab under System (`36c3ca964`)
- feat(visibility): fan/thermal details in SystemMonitor tooltip + SystemStatsPanel (`72a72e0fb`)

### 2026-08-13

**Feature**

The NetworkManager D-Bus migration completed: the wifi radio toggle and
new-network connections (including enterprise 802.1X) now go through raw
D-Bus with error toasts on polkit denial, and VPN connections are listed and
toggled over D-Bus as well. The demo lock screen plugin was rewritten as a
best-practices example of consuming shell domain objects instead of
hand-rolled CLI probes.

- feat(network): wifi radio toggle via raw D-Bus (phase 4) (`5b601808a`)
- feat(network): connect-new via D-Bus AddAndActivateConnection (phase 3 complete) (`45003dd9a`)
- refactor(network): VPNService over D-Bus, gates use nmManager.serviceAvailable (`10367a85d`)
- docs(demo): lockscreen consumes NetworkService domain objects (best practices) (`c0f76fffa`)

### 2026-08-12

**Feature**

The NetworkManager D-Bus migration began: nmcli left the network data plane.
Device/connection state, link details (IP, gateway, DNS, MAC, speed, bitrate),
the wifi AP list with security-type mapping, and connectivity now all come
from D-Bus signals and properties — and disconnect/forget/connect-saved/scan
moved to D-Bus calls as well, fixing the stuck-icon bug where cable-unplug
left the bar showing a stale network.

- feat(network): D-Bus event source for NetworkManager state (phase 1) (`2858b3793`)
- feat(network): device state, link details, wifi list, connectivity via D-Bus (phase 2) (`fa51f3c8d`)
- feat(network): disconnect/forget/connect-saved/scan via D-Bus (phase 3) (`378413466`)

## [0.5.0] — 2026-08-15

### 2026-08-15

**Feature**

The shell now ships with the [Atmosphera plugin registry](https://github.com/atmosphera-dev/atmosphera-plugins)
pre-linked as an enabled, out-of-the-box plugin source — a full conversion of
the upstream Noctalia plugin catalog plus plugins vendored from unmerged
upstream PRs. New installs can browse and install community plugins from
Settings → Plugins without adding a source by hand. The first-run bootstrap
seed was also fixed to actually write the configured default sources (it
previously hardcoded only the Built-in source).

- feat(plugins): add atmosphera-plugins as an out-of-the-box source (`7e4fcb50e`)

### 2026-08-13

**Feature**

The Settings → Appearance → Icons panel became a real icon-set manager:
installed sets can be enabled/disabled and drag-reordered for resolution
priority (persisted in the new `icons.setOrder` setting), with friendly names
instead of raw plugin ids, a live per-set preview filter, and a searchable
fixed-height icon grid. The bundled fallback set is protected from being
disabled since the shell's own UI icons resolve through it.

- feat(settings): Icons panel becomes the icon-set manager (`af4d883e0`)
- feat(settings): icons.setOrder schema + user-controlled icon-set priority (`7d4bd1045`)

### 2026-08-12

**Feature**

The About panel now reports the real installed version: packaged builds read
the VERSION file baked at package time, dev checkouts fall back to
`git describe`, and git-based installs compare the installed commit against
the latest main commit to offer updates.

- feat(version): detect real installed version (VERSION file / git describe) (`f034b1bd8`)

**Fix**

About-panel polish: the commit-hash link now points at this repository and is
clickable on packaged installs, and the QS component is correctly labeled.

- fix(about): point commit-hash link at our repo, make it always clickable (`e2bb9beb3`)
- fix(about): label the QS component as Noctalia QS (`7f40fe721`)

### 2026-08-11

**Feature**

Second wave of the settings overhaul: per-panel override files under
`~/.config/atmosphera/settings/` split user settings into one file per
section, and plugins get user-owned per-plugin settings/config under
`settings/plugins/` with a two-layer merge (plugin-shipped defaults plus user
overrides). The setup wizard's chrome was unified into a shared WizardPanel
component with consistent breadcrumbs, headers, and a guaranteed-scrollable
content area.

The icon set was rebuilt from scratch as per-icon SVGs — 6,114 icons converted
from the legacy Fontello font to individual SVG files (mostly Tabler-sourced),
retiring the `noctalia-icons-legacy` plugin as a separate set.

- feat(settings): per-panel override files under ~/.config/atmosphera/settings/ (`7cee45d56`)
- feat(plugins): user-owned per-plugin settings/config under settings/plugins/ (`a38be566e`)
- feat(icons): full Atmosphera icon set as per-icon SVGs (`88458dde1`)
- feat(icons): retire noctalia-icons-legacy, merged into atmosphera-icons (`a3d09d476`)
- feat(setup-wizard): shared WizardPanel component for wizard chrome (`26179e853`)

**Refactor**

The icon widget family was renamed for clarity: `NIcon*` → `AtmoIcon*` (shell
UI icons) and the app-icon renderer became `AtmoAppIcon`. No user-visible
change.

- refactor(icons): rename NIcon family to Atmo* (`04f2b3425`)
- refactor(icons): rename AtmoIcon to AtmoAppIcon (`1837f15ef`)

**Fix**

- fix(scripts): read bindings.environment from per-panel settings with legacy fallback (`f2864726f`)

### 2026-08-10

**Feature**

Settings became two-layer: the package ships schema-derived defaults and user
writes land as sparse overrides, so defaults track new releases instead of
freezing at first-run values. A per-tab reset-to-defaults button in the
settings header makes recovery one click.

- feat(settings): two-layer settings — schema defaults + sparse user overrides (`7d1a459d2`)
- feat(settings-ui): per-tab reset-to-defaults button in settings header (`89f1db745`)
- feat(plugins): pluginApi.getConfig — two-layer plugin config merge (`a1144063a`)

**Fix**

- fix(xremap): ship udev rule granting input group /dev/uinput access (`8201ea705`)

### 2026-08-09

**Feature**

The macOS bindings environment became self-managing: the shell owns the keyd
layer file (user-writable, applied without sudo) and reloads keyd through a
systemd D-Bus trigger, and xremap runs as an env-gated user service the shell
starts and stops over the session D-Bus. Switching shortcut environments no
longer needs a terminal. fcitx5 input-method state is published on change for
widgets and plugins.

- refactor(keyd): shell-owned layer + systemd D-Bus reload trigger (`258d5a467`)
- feat(keyd): systemd path unit auto-reloads keyd on layer change (`b7c6e4967`)
- feat(keyd): install-time hook + user-owned layer for sudo-less env switching (`b989349b4`)
- feat(xremap): env-gated user service, shell-controlled via session D-Bus (`e5579be77`)
- feat(inputmethod): publish fcitx5-input-state.json on IM change (`1deb5130b`)

**Fix**

- fix(keyd): strip [ids] from the include target; layer() form required (`5cf4b6fed`)
- fix(keyd): scope generated default.conf to built-in keyboard ids (`d7156c137`)
- fix(keyd): use reply.finished pattern for systemd D-Bus call (`4601769ed`)
- fix(inputmethod): use reply.finished for fcitx5 D-Bus calls (`b4c4952fa`)
- fix(inputmethod): accept array-like struct members, not just real Arrays (`525c7a46a`)
- fix(bindings): align macos pack to canonical 2-way Alt↔Super swap (`53215e346`)

### 2026-08-08

**Feature**

A dedicated fcitx5 i18n layer with an IM-switching IPC target, wired into the
niri setup flow.

- feat(i18n): dedicated fcitx5 i18n layer with IM-switching IPC target (`dd6532a51`)

**Fix**

- fix(i18n): add i18n layer to niri-setup CLI (was missing from previous commit) (`963d26586`)

**Docs**

- docs: add Arch Linux install section (AUR + GitHub mirrors) (`e6a85203e`)

### 2026-08-07

**Feature**

The niri session configuration is now composed by the shell through a QML init
chain — compositor includes and reloads are managed for the user.

- feat(session): QML init chain + session-composed niri config (`7810cc54d`)

**Refactor**

niri IPC moved to the typed niriqml API behind a Loader-based wrapper, with a
startup notification when the optional `qt6-niriqml` package is missing.

- refactor(session): drop niri msg CLI fallback, notify on missing niriqml (`468b09e3e`)
- refactor(scripts): session-config flow for niri setup, bindings, switcher (`18575f649`)

**Fix**

- fix(session): add missing Quickshell import for Singleton root (`595c96715`)
- fix(session): resolve socket owner via /proc/net/unix, not fs inode (`d154284e6`)
- fix(dev): declare qt6-xdgiconqml-git dependency (`9526c97b9`)
- chore(pkgbuild): optdepends qt6-niriqml for niri IPC integration (`1a938a559`)

### 2026-08-06

**Feature**

A VM local-dev test loop: the repo bind-mounts into the test VM and packages
build from the working tree, so unpushed commits are testable end-to-end.

- feat(dev): VM local-dev test loop (`382306e90`)

**Fix**

- fix(plugins): eliminate bootstrap seed race on first run (`53e1c0863`)
- fix(niri): spawn-at-startup, comment-safe include, restart hint (`b68d86d27`)
- fix(cli): SELF_DIR auto-detect for system-installed dispatcher (`142cfae4a`)
- fix(scroll-text): fix scrollState/state typo causing phantom marquee text (`32da38d4a`, `c39cbcbce`)
- fix(qml): getAppIconName in ActiveWindow, Color fallbacks in SetupBindingsStep (`f8d596dc5`)
- fix(dev): exclude dev/tmp from PKGBUILD install tree (`a1788a3ff`)

### 2026-08-04

**Fix**

- fix(popupmenu): pass shellScreen to PopupMenuWindow in AllScreens (`8508bd9a8`, `c765fc9f0`)

### 2026-08-02

**Feature**

A reactive `AtmoIcon` wrapper for app icons from XDG themes, and a typed
`NiriIpcBackend` for niri IPC via the niriqml library.

- feat(icons): add AtmoIcon reactive wrapper component (`b4bc15191`)
- feat(niri): add NiriIpcBackend wrapping niriqml typed API (`14259d475`)
- feat(icons): add ThemeIcons.iconNameForAppId helper (`28e1a1b8c`)

**Refactor**

Migrated icon consumers (Bar, Dock, Launcher, AudioPanel, NotificationService,
DesktopAppShortcut, HostService) to the reactive icon components, and replaced
the Quickshell.Niri plugin usage with the niriqml Loader wrapper.

- refactor(icons): migrate Bar widgets to AtmoIcon (`3f66a32cb`)
- refactor(icons): migrate NotificationService to AtmoIcon (`389f4c37f`)
- refactor(icons): migrate Launcher delegates to AtmoIcon (`4d6accf6b`)
- refactor(icons): migrate Dock to AtmoIcon (`854b6dc80`)
- refactor(icons): migrate AudioPanel to AtmoIcon (`d07948a5b`)
- refactor(icons): migrate HostService logo lookup to XdgIcon (`a138ce133`, `ae70b9604`)
- refactor(icons): remove legacy ThemeIcons functions (`85ef573cb`)
- refactor(niri): replace Quickshell.Niri with niriqml via Loader wrapper (`b73ae7d02`)
- refactor(niri): migrate NiriService to Loader-based wrapper (`cc90e4fca`)

**Fix**

- fix(icons): correct AtmoIcon size and path format in DesktopAppShortcut (`9b0b754eb`, `c70a08db3`)
- fix(icons): remove duplicate AtmoIcon in DesktopAppShortcut (`a07480ee4`, `dc6e3ba14`)
- fix(settings): add missing icons to tab entries (`459ee91b3`)

## [0.4.0] — 2026-08-01

### 2026-07-27

**Feature**

Integrated the atmosphera-bindings repository as a self-contained `Bindings/`
module organized by shortcut *environment*. A new step in the setup wizard and
a Settings → General → Shortcuts sub-tab let users opt into a **macOS-style**
shortcut environment that spans keyd (hardware Alt↔Super swap), xremap (text
navigation, word navigation, terminal fixes), niri (window management,
screenshots, Cmd+W close-tab helper), and Zed (editor keymap). Default remains
`"none"` — no behaviour changes for upgrading users. Migration60 seeds the new
`bindings.environment` field so existing settings.json files upgrade cleanly.

Two apply scripts orchestrate deployment: `atmosphera-bindings-apply` handles
all user-space layers (niri include, xremap config, zed keymap) without
elevation, and `atmosphera-bindings-apply-keyd` performs the one-time root
bootstrap that makes `/etc/keyd/atmosphera` an include-file managed by
subsequent user-level toggles. The wizard and settings-tab both fire the
user-space apply as a detached process on selection change, and request a
niri config reload when a niri socket is available.

Nix support: `programs.atmosphera.bindings.environment` (home-module) seeds
the per-user setting; `services.atmosphera.bindings.environment` (NixOS
module) declaratively enables `services.keyd` on `"macos"`, bypassing the
include-file mechanism entirely on NixOS installs. Windows- and KDE-style
environments are planned as additional folders under `Bindings/environments/`.

- Bindings module seeded from atmosphera-bindings + per-layer READMEs (`1e27531f2`, `a3350075a`, `4662d7f97`, `4163493ea`, `d82c016c4`, `13c4a399a`)
- Settings schema + defaults + Migration60 (`be4201733`, `667089935`, `7efdd1a11`)
- User-space + root-side apply scripts (`9665b6964`, `d329ff4da`)
- Wizard step + Shortcuts sub-tab + translations (`6f3c8f477`, `354c504dc`, `fcccca9cd`, `58b2f44f4`)
- Nix package + home-module + NixOS module (`41a1ba279`, `2d8e8a7e4`, `555ba67a9`)

**Chore**

Devcontainer infrastructure hardening. Added `runArgs` to `.devcontainer/devcontainer.json`
(`--memory=12g`, `--memory-swap=12g`, `--pids-limit=2048`, `--cpus=12`) and mirrored the
same caps into `.githooks/pre-commit`'s raw `docker run` so behavior is identical whether
the container is launched by VS Code or the git hook. Paired with a host-side raise of
`docker.slice` (48G/64G/16384) and `/etc/docker/daemon.json` `default-ulimits` (nproc
32768/65536, nofile 65536/131072) — landed separately at the OS level. Together these
make `docker run --user 1000:1000` on this host actually work again after the earlier
conservative post-fork-bomb defaults blocked every containerized dev workflow.

- devcontainer.json runArgs with memory/pids/cpu caps (`39e8802ea`)
- pre-commit hook mirrors container caps (`76474a2fc`)

**Breaking**

The scattered `atmosphera-*` helper scripts (lock, settings, prompt, confirm,
alert, survey, session, niri-setup, bindings-apply, bindings-apply-keyd,
close-tab-or-window) are consolidated into a single `atmosphera` multi-call
dispatcher using the matryoshka pattern. Use `atmosphera <subcommand>` instead
of the standalone script names. No backward-compat symlinks are shipped —
callers must update.

The Nix package's `$out/bin/atmosphera` is now the dispatcher script (was a
symlink to `qs`). `install/install_scripts.sh` now installs only the dispatcher
symlink instead of glob-symlinking all helpers individually.

- Unified CLI dispatcher with child routers for bindings, setup (`78334b0b6`)
- QML call sites updated to `atmosphera bindings apply` (`fb3ad808c`)
- niri spawn paths updated to `atmosphera close-tab` and `atmosphera lock` (`245aacde4`)
- Nix package simplified to dispatcher-only `$out/bin/` (`ca22c56be`)
- `install/install_scripts.sh` simplified (`fe8087313`)
- Install docs updated with dispatcher step (`56709a372`)
- Session module renamed: `atmosphera-session.sh` → `atmosphera-session` (`78334b0b6`)

### 2026-07-28

**Feature**

Session menu buttons now get a "Use shared panel opacity" toggle (Settings →
Session Menu → General), mirroring the Bar's `useSeparateOpacity` pattern.
When enabled, buttons share the panel's background opacity; when disabled, a
custom opacity slider appears. The LargeButton component default color uses
`Style.effectiveSessionMenuOpacity` which resolves reactively.

- Settings schema, Style property, GeneralSubTab toggle + slider (`bc17cb04d`)

**Fix**

The icon timing race condition is eliminated. `Icon.*` references inside JS
object literals — context menu models, action metadata, session menu entries,
bar widget lists, setup wizard step indicators — were capturing their value
at parse time (before plugin icon sets registered), resulting in permanently
`undefined` icons. The fix removes all `Icon.*` from model data, replacing
them with either action-based mapping functions (`_actionIcon()` in SessionMenu)
or plain string icon names (e.g. `"noctalia"` → `"home"` for Control Center).
`NPopupContextMenu` and `NContextMenu` delegates now resolve icons via live
`switch` bindings instead of reading pre-captured model data.

47 files changed across SessionMenu, NPopupContextMenu, NContextMenu, all bar
widgets, dock menu, desktop widgets, launcher, setup wizard, media card, and
settings panels. Zero `Icon.*` references remain in any JS model data.

- SessionMenu `_actionIcon()` bridge (`9d8e9c2a7`)
- NPopupContextMenu + NContextMenu action-based mapping (`db3aec66d`, `f4d0d6b90`)
- 27 bar widget model icon removals (`3e0aadf93`)
- 11 remaining file model icon removals (`4dfed51fb`)
- Property binding Icon.* → strings + DockMenu delegate fix (`1627b5738`)
- SetupWizard + SetupCustomizeStep model icon string migration (`f6ef0764f`)
- Control Center default icon `noctalia` → `home` (`aeca865e1`)

**Fix**

Progressive QML lint hardening. Nine categories enforced and all pre-existing
violations resolved across the codebase: `alias-cycle`, `confusing-expression-statement`,
`duplicate-property-binding`, `assignment-in-condition`, `unintentional-empty-block`,
`read-only-property`, `incompatible-type`, `property-override`, and `uncreatable-type`
(false-positive suppression). These took the codebase from zero lint enforcement
to 9 categories passing clean, with `missing-property` and `missing-type` known-
suppressed at the config level (JsonObject false positives).

- `alias-cycle` (3 resolved, `1f8e90a98`)
- `confusing-expression-statement` (3 resolved, `7362da283`)
- `duplicate-property-binding` (5 resolved, `78f18a55f`)
- `assignment-in-condition` (6 resolved, `077be6374`)
- `unintentional-empty-block` (1 resolved, `e45608e2d`)
- `read-only-property` (1 resolved, `b6e63f8a3`)
- `incompatible-type` (6 real + 6 false positives, `b60179f3b`)
- `property-override` (15 resolved, `3c9529aad`)
- `uncreatable-type` false-positive suppression (`e789cefc4`)

**Fix**

Dialog FIFO hardened against races, hangs, and missing dependencies. The `mktemp`
+ `mkfifo` + `trap cleanup EXIT` pattern ensures dialog scripts don't orphan FIFO
files or hang waiting for readers that never arrive (`169c29d50`).

CLI instance discovery: replace fragile PID-file crawling with config-path
resolution (`qs -c atmosphera` lookup), eliminating stale-PID false positives that
blocked `atmosphera-session launch` after a crash (`9f89a824d`).

Duplicate `hoverHandler` IDs in `SetupCustomizeStep` and duplicate `mouseArea` IDs
in `NFilePicker` resolved (`2abd994b8`, `3b6c872a7`).

**Chore**

Devcontainer tooling built from scratch. A Dockerfile with `archlinux:base-devel`,
Qt6 declarative tools, `quickshell`, `tree-sitter`, `rustup`, `shellcheck`, and
`shfmt`. The `atmo-dev.sh` wrapper provides overlay-based write isolation and
VFS generation via `qs -p`. The pre-commit hook runs `Docker run` into the
devcontainer with `qmllint` and `qmlformat` on staged `.qml` files, using
kernel overlay to keep host changes isolated.

- Dockerfile + atmo-dev + pre-commit hook (`0f02d727b`, `5f21645b4`)
- Devcontainer devcontainer.json (`39e8802ea`)

## [0.2.0] — 2026-07-19

### 2026-07-19

**Feature**

Two new services leverage `qt6-dbusqml` (now a first-class runtime dependency) to
close long-standing security gaps. InputMethodService deactivates fcitx5 when the
lock screen is active, preventing CJK IME composition from leaking unmasked text.
LogindService subscribes to systemd-logind's `PrepareForSleep` signal on the system
bus, locking the session before *every* suspend path — including lid-close,
`systemctl suspend`, and third-party triggers — where previously only
Atmosphera-initiated suspends triggered the lock. Both services are
idempotent and degrade gracefully when their backends are absent.

- InputMethodService with lock-screen IME suppression (`acc01b51`)
- Lock on external suspend via logind PrepareForSleep (`bc467ea0`)

**Chore**

- Update flake.lock (`1505b389`)

### 2026-07-18

**Feature**

Application Shortcuts graduate from a documentation recipe to a full
first-class feature. Right-click the desktop → "Add Application Shortcut"
opens a settings dialog with app-picker and terminal-command modes. Each
shortcut supports custom parameters (docker-style list, one argument per
row), environment variables, per-widget icon selection (auto / Icons
browser / file picker), and icon colorize controls. In terminal mode,
typing a command auto-derives its icon from `hicolor/scalable/apps`.
The settings dialog now positions itself beside the widget being edited
rather than at a fixed offset, using anchor-rect awareness (right → left
→ above → below → clamp fallback) to avoid covering the widget. Widget
creation placement follows grid-snap with on-screen clamping.

- First-class Application Shortcuts: terminal registry, params, modes, icons, env, defaults (`1580e7c9`)
- Position settings dialog beside its widget (`5589494a`)

**Refactor**

NSearchableComboBox gains an opt-in stacked layout. When `stacked: true`,
the label sits above a full-width ComboBox, preventing horizontal
overflow in narrow dialogs. The root widget changes from RowLayout to
GridLayout, toggling between 2-column (default, side-by-side) and
1-column (stacked) layouts with no child duplication.

- Add opt-in stacked layout to NSearchableComboBox (`1360dab2`)

### 2026-07-17

**Feature**

The battery widget now decouples fill level from UPower state, using raw
UPower signals for honest charge/discharge predicates. This prevents false
"empty" or "full" states during transitions.

- Decouple battery fill from state, use raw UPower signals (`76cd75b0`)

**Chore**

- Update flake.lock (`7d6f7ec0`)

### 2026-07-15

**Chore**

- Update flake.lock (`8711c9a7`)

### 2026-07-13

**Chore**

- Update flake.lock (`067bdf25`)

### 2026-07-11

**Feature**

Icons on desktop app shortcuts can now be tinted toward the theme color
via a hue-replace shader (mode 3.0) — colored features of the icon shift
to the primary color while neutrals stay untouched. A reusable
`NIconColorizeEffect` wraps the shader for dock, tray, and app-shortcut
use. Global and per-widget blend-strength and hue-adjustment controls
let users dial in the effect. Desktop widgets gain per-widget content
padding for finer visual control.

- Add hue-replace icon shader (mode 3.0) and reusable NIconColorizeEffect (`983d2819`)
- Icon colorize settings (global + per-widget for AppShortcut) (`d564cf96`)
- Desktop widget content padding, global + per-widget (`2f3bee18`)

**Fix**

Several layout and signal-naming corrections shipped in rapid succession:
widget and settings-panel background opacity now track the same source,
`AtmoWidgetAppearance` gets explicit `Layout.fillWidth`, QML mode
constants comply with lowercase naming, the `DesktopMenuSubTab` column
layout is properly filled, and `AtmoWidgetAppearance` signals are renamed
to avoid conflicting with QML auto-generated property-change signals.

- Unify widget and settings panel background opacity (`00547128`)
- Fix add Layout.fillWidth to AtmoWidgetAppearance root (`41b4d869`)
- Fix lowercase NIconColorizeEffect mode constants (`5c1dc169`)
- Fix add Layout.fillWidth to DesktopMenuSubTab root ColumnLayout (`121dbc69`)
- Fix rename AtmoWidgetAppearance signals to avoid QML property conflict (`12d5940e`)

**Refactor**

Shared widget-appearance controls (blend strength, hue adjustment,
content padding) are extracted into a single `AtmoWidgetAppearance`
component, reducing duplication across widget settings pages.

- Extract widget appearance controls into shared AtmoWidgetAppearance (`241cf0fa`)

**Chore**

- Update flake.lock (`c0be18db`)

### 2026-07-10

**Feature**

Desktop context menus and click-handling give the desktop its own action
surface, independent of the bar and dock. AppShortcut gains per-shortcut
environment-variable support for wrapping launched apps in custom env blocks.

- Desktop click handling, context menu, and AppShortcut env vars (`169c29d5`)

**Fix**

NiriService now applies keyboard layout data at startup rather than
waiting for the first layout-switch event — the lock-screen layout
indicator benefits from accurate initial state.

- Apply keyboard layout data at NiriService startup (`be2f01c2`)

**Docs**

- Settings persistence and desktop click handling plans (`5d99590f`)

### 2026-07-06

**Feature**

The demo custom lockscreen is moved from `Assets/Examples/` into a proper
`Plugins/` directory alongside system plugins. Default plugins are now
bootstrapped on first run, eliminating the need for manual plugin
installation.

- Move demo-custom-lockscreen to Plugins/, bootstrap default plugins (`891f2fe4`)

**Chore**

- Update flake.lock (`5b6aa58e`)

### 2026-07-05

**Feature**

A new `DesktopAppShortcut` widget replaces the manual-JSON-editing recipe
for placing app shortcuts on the desktop. `atmosphera-lock` and
`atmosphera-settings` IPC wrappers complement the existing session CLI.
The demo lock screen is replaced with "Marina," a feature-rich lock
screen example with adjusted icon sizing and button proportions.

- Add DesktopAppShortcut for launching apps from desktop (`8eea4739`)
- Add atmosphera-lock IPC wrapper (`9e1a581e`)
- Replace demo lock screen with Marina (`2833dba3`)

**Fix**

Multiple stability fixes: plugin initialization now survives a race
during early startup, bar opacity no longer diverges from the settings
slider, the "monitors" toggle on the lock screen works correctly, the
default theme defaults to MacOS, bundled plugins are bootstrapped on
first run, and niri's blur layer rule drops the `xray` flag for correct
compositor interaction.

- Fix plugin race, bar opacity, monitors toggle, default theme to MacOS (`e7e48b3d`)
- Fix bootstrap bundled plugins on first run (`d81b88b2`)
- Fix niri: disable xray in blur layer rule (`6b048783`)
- Fix battery: return string icon names uniformly from getIcon() (`bc3e76cb`)

### 2026-07-04

**Feature**

A `lockScreenApi` object provides plugin authors a scoped API surface
for lock-screen settings, avoiding global state leakage. A new icon
override plugin remaps suspend/hibernate/login icons with SVG rendering
support in `NIcon`.

- Add lockScreenApi object for scoped plugin settings (`9da08b48`)
- Add atmosphera-icons override plugin with suspend/hibernate/login remaps (`2e7f7be1`)
- SVG-based override plugin with Icon.login + NIcon SVG rendering (`bc57fbf7`)

**Fix**

Lock command editing is now disabled when an external locker is active,
with a settings link button for convenience.

- Fix disable lock command editing for external locker, add settings link button (`90918c1d`)

**Chore**

- Update flake.lock (`a90b8f3b`)

### 2026-07-02

**Fix**

The settings panel now navigates directly to the target tab when
`openToTab` is called while the panel window is already open,
rather than ignoring the call.

- Fix navigate directly when openToTab is called while panel is open (`746fc4f7`)

### 2026-07-01

**Fix**

Lock command editing is disabled when an external locker is active, with
an explanation note in the settings UI.

- Fix disable lock command editing when external locker is active (`d3a38e16`)

**Chore**

- Update flake.lock (`d2f0d23e`)

### 2026-06-30

**Feature**

An external lock screen mode lets Atmosphera delegate locking to an
external tool (e.g. `swaylock`, `hyprlock`). Diagnostics UI and polish
improve the lock screen control flow.

- Add external lock screen mode with diagnostics and UI polish (`24db4764`)

### 2026-06-29

**Feature**

The bar gains a `'none'` position option — hides stacked widgets while
preserving the framed border for visual consistency. The Widgets and
Behavior tabs in settings are disabled when the bar position is `'none'`,
preventing configuration that would have no visible effect.

- Add 'none' position to hide bar widgets while preserving framed border (`b0903b57`)
- Disable Widgets and Behavior tabs when bar position is 'none' (`450f9ae2`)

**Fix**

NTabButton now respects its `enabled` property, blocking mouse clicks
and dimming visually when disabled.

- Fix NTabButton: respect 'enabled' property (`2b5de8ed`)

**Chore**

- Update flake.lock (`85585862`)

### 2026-06-28

**Feature**

A reference-based icon API (`Icon.<name>`) replaces stringly-typed icon
lookups, providing compile-time validation for icon names. An
`atmosphera-settings` IPC wrapper joins the CLI family.

- Reference-based icon resolution with Icon.\<name\> API (`dadcc43e`)
- Add atmosphera-settings IPC wrapper (`b8c55930`)

**Refactor**

The About settings page removes the Contributors and Supporters tabs and
adds a Changelog sub-tab, reflecting the project's new fork identity.

- Remove Contributors and Supporters tabs, add Changelog sub-tab (`84dd607c`)

### 2026-06-25

**Feature**

Wallpapers graduate to first-class plugins. Packs and pools provide
unified lifecycle management — wallpaper sources (local folders, online
packs, dynamic pools) are treated as plugins with install, enable, and
update semantics matching the icon-set and lock-screen plugin model.

- Wallpapers as plugins (packs + pools), unified plugin lifecycle (`33ce2690`)

### 2026-06-24

**Feature**

`AtmoWallpaperBackground` provides a reusable widget for rendering
wallpapers, wired into the plugin lock-screen wallpaper pipeline so
lock screens can display per-plugin wallpapers.

- AtmoWallpaperBackground widget and plugin lock-screen wallpaper pipeline (`ff4426c5`)

### 2026-06-23

**Feature**

An icon set plugin infrastructure ships with a legacy icon set as the
first consumer. New icon sets can be added as plugins with the same
install/enable/update lifecycle as wallpapers and lock screens.

- Add icon set plugin infrastructure with legacy icon set (`a1f1cd5b`)

### 2026-06-22

**Chore**

- Update flake.lock (`7addee3a`)

### 2026-06-21

**Feature**

The color scheme panel gains a local customizer with inline editing and
custom scheme persistence. Users can tweak named colors directly in the
settings UI and save their edits as a custom scheme that survives updates.

- Add color scheme customizer with local editing and custom scheme persistence (`1fe318d0`)

### 2026-06-19

**Docs**

Project documentation expands with a TODO tracker, plugin architecture
overview, and development guidelines. README links are corrected for the
fork's repository layout.

- Add TODO, plugin overview, development guideline, fix README links (`5ab29e90`)

### 2026-06-17

**Feature**

A lock screen plugin infrastructure — plugin authors can create custom
lock screen UI components with their own settings and aux-buttons
API. Includes a style selector with live-preview button and IPC handler
for programmatic lock-screen control.

- Lock screen plugin infrastructure (`fec5385d`)
- Add lock screen style selector with preview button and IPC handler (`0e87f90f`)
- Add auxButtons API for plugin settings popup and example lock screen plugin (`b9222d2c`)

**Fix**

Plugin source paths migrate to `file://` URLs for reliable cross-machine
resolution. The source dialog is polished for clarity.

- Fix migrate plugin sources to file:// URLs and polish source dialog (`bd9ab55b`)

**Chore**

- Update flake.lock (`2e89bbd8`)

### 2026-06-15

**Chore**

- Update flake.lock (`585d98ba`)

### 2026-06-13

**Feature**

A CLI-UI dialog panel driven by IPC lets shell scripts present
interactive prompts (confirmations, text input, surveys with dynamic
fields) through the Atmosphera UI layer. Bash wrappers auto-focus the
dialog on invocation.

- CLI-UI dialog panel with IPC, bash wrappers, and auto-focus (`92a68826`)
- Add survey dialog with dynamic fields (`ee923b87`)

### 2026-06-12

**Chore**

- Update flake.lock (`8261286d`)

### 2026-06-11

**Feature**

A shell switcher script enables fast switching between development and
shipping shell builds for testing.

- Add shell switcher script and development docs (`9b8b99c4`)

**Style**

All QML files receive a uniform `qmlformat` pass for consistent coding
style across the project.

- Apply qmlformat to all QML files (`c29817c7`)

**Chore**

Telemetry is removed entirely from the project. A font rename and
setup wizard restructure clean up the post-fork codebase.

- Remove telemetry, rename font, restructure setup wizard (`904e8c52`)
- Limit signature check to post-fork commits, add remote confirmation (`557c9f41`)

### 2026-06-08

**Chore**

- Update flake.lock (`902528db`)

### 2026-06-07

**Fix**

The release workflow now uses the tag body for release notes instead of
the full git log, producing concise and accurate release descriptions.

- Fix use tag body for release notes instead of full git log (`288ae87`)

**Chore**

A pre-push hook enforces signed commits and tags. `DEVELOPMENT.md`
provides canonical setup, build, test, and code standards for new
contributors.

- Add pre-push hook to enforce signed commits and tags (`ba289bcd`)
- Add DEVELOPMENT.md with setup, build, test, and code standards (`46defd32`)
