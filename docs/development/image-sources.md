# Image sources

Every image that can come from outside the shell (user files, theme and
tray icons, notification and media art, remote URLs, data URLs, plugin
content) is decoded by ImvQml (`qt6-imvqml`) in its own helper process.
`AtmoImage` presents the result; `ImageInput` admits local, provider and data
sources and owns remote downloads. `ImageCacheService` configures ImvQml's
cache and supplies retained originals and exported video frames. There is
no ImageMagick or FFmpeg fallback. A failure is shown with its reason,
never replaced by an ordinary icon that looks like success. Quick look
preserves animated images; video playback uses Qt Multimedia instead.

## Components

| Component | Use |
| --- | --- |
| `AtmoImage` | The renderer. Takes `source`, `sourceSize`, `fillMode`, `animationIntent` (`still` or `preserve`) and reports `status`, `imageState`, `errorCode`, `errorReason`, `imageResult`. |
| `NImageRounded` | Avatars, media and other rounded artwork, with an optional fallback icon and the warning badge on failure. |
| `NImageIcon` | Small resolved icons, logos and provider textures (tray, menus), with the warning badge on failure. |
| `AtmoAppIcon` | App icons by name: XdgIcon theme lookup, then `NImageIcon`. A theme file that cannot be decoded falls back to `fallbackName` and stays marked as failed. |
| `AtmoIcon` | Icon-set glyphs; SVG/image entries render their mask through `AtmoImage`. |
| `NImageText` | Rich text (`format: "rich"`) or Markdown (`format: "markdown"`) that can contain images. |

Rounded artwork uses ImvQml's rounded mask through `AtmoImage.roundedRadius`.
ImvQml owns decoding, texture upload, animation and masks; the shell supplies
presentation and input policy.

## Images held by plugins

A display-only delegate opens its source through `AtmoImage`, including a video
when it needs a still frame. A plugin that needs a real video thumbnail file
(for example, a video wallpaper used for color generation) calls
`ImageCacheService.exportVideoFrame` with a local video path or file URL:

```qml
property var thumbnailRequest: null

function requestVideoThumbnail(path) {
  cancelVideoThumbnail() // a cancelled request never calls back
  thumbnailRequest = ImageCacheService.exportVideoFrame(path, (file, ok, detail) => {
    thumbnailRequest = null
    if (ok)
      startUsingThumbnail(file)
    else
      showThumbnailFailure(detail.code, detail.reason)
  })
}

// Also call this before the consumer is destroyed.
function cancelVideoThumbnail() {
  thumbnailRequest?.cancel()
  thumbnailRequest = null
}
```

`startUsingThumbnail` and `showThumbnailFailure` are the plugin's own
callbacks. The completion arguments are a local file path (empty on failure),
`ok`, and a detail object. Success details include `originalPath`,
`originalFormat` and `contentSha256`; failures include `code` and `reason`.
The request object supports `cancel()` while pending. A completed export
is a retained PNG, not an acquired interest requiring `releaseSource`.

`ImageRetention` asks ImvQml to render a frame at video position `0.1`,
bounded to 1024 x 1024, then publishes it under the shell's video frame
directory. Video frames use ImvQml's libmpv adapter, not
`MpvQml.MpvFrameCapture`. If the video backend is unavailable, the request
reports a failure. Plugins do not run their own converters or keep their
own thumbnail folders.
`ImageCacheService.isGeneratedImage(path)` tells a thumbnail or
representation apart from a user's own image, for example so that a
thumbnail is never saved as the wallpaper to restore.

## Text with images: NImageText, not NText

`NText` is a plain QML `Text`. Qt's text layout loads and decodes every image
in rich text or Markdown by itself, so `NText` never shows images.

- Use `NImageText` for any rich text or Markdown whose content can come from
  outside the shell: notification bodies and history, the changelog,
  tooltips with such content, plugin README, chat and quote text.
- `NText` (and `Text`) with a rich-text or Markdown format is only for
  strings the shell writes itself, such as translations with `<b>` or `<a>`.
  The image boundary checker enforces a reviewed list of these sites.

This is an orchestrator decision during the image-decoding work; the user
can override it.

Two more orchestrator decisions (the user can override them):

- Notification bodies and summaries keep their images stripped by
  `NotificationService` (`<img>` dropped, Markdown images reduced to their
  alt text). A remote image would be a read receipt and a local path would
  read arbitrary files into the shell. Their text is kept; attachments
  (`image-path`, `image-data`, the app icon) go through the owner.
- `hermes-ssh-chat`'s terminal stays an interactive rich-text `TextEdit`:
  it is plugin-generated markup in which every character of the remote
  output is escaped, so image markup in that output stays text.

Plain `Text` and `Label` default to `AutoText`, which also lays out markup
(and loads its images) when the string looks like HTML. Text that shows data
sets `textFormat: Text.PlainText`.

## Notification replacement

On an observable replacement of an existing notification, the shell attempts
a fresh producer-time image capture even if the URL did not change. A
successful capture replaces the snapshot shown in popup and history; if the
source is gone or capture fails, the previous snapshot remains.

Known limitation: Quickshell reports field changes, not identical-field
replacements. If no field changes, new pixels at a stable URL cannot be
observed. Keeping Quickshell unchanged for this publication is an orchestrator
decision; the user can override it. An upstream replacement event or content
generation would supply the missing edge.

## The boundary check

`Scripts/dev/image-decoding-boundary-check.py` parses the production QML/JS
of the shell and the plugins and lists every place where Qt or a process
would decode image bytes by itself: `Image`, `AnimatedImage`, `IconImage`
and their local wrappers, text laid out as markup, `ColorQuantizer`, QML
built from strings, direct `MpvFrameCapture` construction, and
`magick`/`ffmpeg` commands. Each must match a
reviewed entry in `Scripts/dev/fixtures/image-decoding/consumers.json`
(fixed packaged assets with their hashes, the owner's own renderers,
reviewed shell-authored markup, ...). A new site, a changed asset or a
changed exempt source fails the check. Fixed/finite asset entries also pin the
complete selecting QML file in `sourceSelectionFiles`, so a sibling handler
cannot change the source while the image node remains unchanged. Cross-file
selection helpers retain their explicit definition pins. Inventory adoption
requires an exact current owner site, not just a historical renderer name.
The manifest also keeps the inventory this work started from (`baseline` and
`researchRows`). It describes pinned revisions, so its rows and hashes never
change, not even when a site is removed; the check fails if they do.
Run it in the dev container:

```sh
python3 -B Scripts/dev/image-decoding-boundary-check.py --source . \
  --plugins ../atmosphera-plugins \
  --manifest Scripts/dev/fixtures/image-decoding/consumers.json \
  --selftest --report "$TMPDIR/image-boundary.json"
```

`NImageText` keeps Qt's own text, link and style handling. Each image
(`<img>`, Markdown inline, reference and inline-HTML images; relative
sources resolve against `baseUrl`) becomes a sized transparent slot in the
text, and an `AtmoImage` is laid over the slot, so ImvQml decoding and
animation work. Images inside links still activate the link. An image that
cannot be displayed is a labelled placeholder. Code spans, code blocks,
comments and escaped image syntax stay text. Text without images creates no
image work.

Qt's rich text would also load background images by itself (`background`
attributes, CSS `background-image` in style attributes, `<style>` blocks and
linked style sheets). `NImageText` does not load those; the text stays.
With `maximumLineCount`, rich text with images is cut after that many lines
(no ellipsis); styled text without images keeps Qt's elide.

## End-consumer qualification

Run builds and probes inside the owned `atmosphera-image-decoding` VM on
`ark.home`, workspace `/home/tester/Projects/image-decoding`, using its pinned
`ark-user-vms` access route. Set `TMPDIR` inside that disk workspace. The
headless Wayland CI profile is a separate, additive container route; see
[regression profiles](regression-profiles.md).

`Scripts/dev/image-decoding-regression.py` provides `owner`,
`chooser-wallpaper`, `shell`, `plugins`, `packaging`, `all` and `review-results`.
Use genuine installed/removed `qt6-imageformats` conditions, never a simulated
Qt error. Every invocation needs explicit `--guest-profile`, `--source`,
`--plugins`, `--qt-webp`, fresh `--work-root` and `--output` paths.
Plugin cohorts also need `--baseline-plugins`. For changed-QML reporting use
`--lint-baseline-source`; `--baseline-source` instead requests historical red
controls in cases that support them.
The `cache-clear-red` control requires a tree before owner-scoped clearing,
for example `8bf58daf94e53a0810b4ab558871fbf60ee41d81` (the parent of
`f42031db3`), not the integration branch's merge base.

Long cohorts run in an owned guest user unit with an exclusive lock, captured
PID/start/cgroup, durable logs and exit receipts. Repeating the identical
invocation joins that run; it does not retry a failed run or start a duplicate.
The last owned job restores the original Linger value. Private notification
buses use the profile's short runtime root, independent of evidence path depth.
Their explicit bus configuration exposes only fixture-owned servers/producers,
not login-session service directories or portal/a11y activation. The original
consumer watchdogs and ten-second bus teardown deadline are unchanged. A cleanup
failure retains the primary consumer error and reaps only the captured daemon
group; activation-isolation and failure controls run in
`Scripts/dev/image-decoding-bus-selftest.py` and the final `all` aggregate.

The wizard fixture needs a guest without a managed keyd layer or an installed
xremap unit. The `packaging` cohort reads metadata only: the dependencies that
`makepkg --printsrcinfo` reports for both AUR recipes, and the build inputs and
wrapper paths of the Nix package as `nix eval` computes them from the lock file.
It builds, installs and starts nothing, neither a package nor the tooling
container, so a pass says nothing about an installed shell or lock screen.

`review-results --results <saved-artifacts>` checks exact current input hashes,
all IDs in `fixtures/image-decoding/required-cases.json`, raw Qt observations,
saved PNGs, animation frame colors and the saved package metadata. Historical trees
cannot satisfy a current cohort. Its rejection controls and real guest Linger
lease checks are in `Scripts/dev/image-decoding-review-selftest.py`.

## Source resources and fixture preservation

The originating image-decoding orchestrator made these decisions, both
overridable by the user:

- Remote source bytes are bounded by the image owner's existing decode
  allocation limit, or Qt's `QImageReader` allocation limit when the owner has
  no separate limit. `images/limits.py` derives bytes from Qt 6's 256 MiB
  default allocation budget and honors positive `QT_IMAGEIO_MAXALLOC` (MiB)
  overrides. A disabled Qt allocation check retains that finite default for
  network admission. One derived source-byte budget covers the declared
  Content-Length and the running streamed byte count. Exceeding it is an
  explicit `source-too-large` terminal failure; partial files are removed,
  never silently truncated or read wholly into memory by the downloader.
  HTTP(S) sources enter that owner before rendering; Qt is offered the
  validated local representation, never a second unbounded network URL.
  Container inspection uses read-only mapped views and incremental SVG root
  parsing, not a second whole-file Python allocation.
- Guest fixture retirement retains immutable content-addressed base objects
  (deduplicated) and atomic complete reconstruction receipts on the guest's
  disk workspace. Canonical source mutation and receipt-write failures must
  not destroy reconstructable fixture bytes. This is test-harness custody,
  not product cache policy.
