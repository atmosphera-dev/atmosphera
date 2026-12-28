# Image cohort case names

`Scripts/dev/fixtures/image-decoding/required-cases.json` names every case an
image cohort has to report. `image-decoding-regression.py --case
review-results` accepts a saved cohort only if it has exactly those names, each
once, and all passed. The list is written by hand: a name goes in after reading
what the runner asserts under it, never by copying a result.
`image-decoding-vocabulary-regression.py` keeps the list and the check honest.

## Changed names

| Cohort | Change |
| --- | --- |
| `desktop-wallpaper` | Retired `desktop-` and `overview-` for `wipe`, `disc`, `stripes`, `pixelate` and `honeycomb`: the shell has only a fade and no transition since 2026-12-01, by the user's decision. The cases for both, at startup, between pictures and in the overview, are listed instead. |
| `parallax-wallpaper` | Added the order of acknowledgments and what a new overview shows. |
| `notification-service` | Added a provider that reuses its URL, and the end of the last reference. |
| `wallpaper-setup` | Added returning to the displayed wallpaper during validation. |
| `backdrops` | Added the end of the shared download worker, in the source tree and as installed. |
| `owner` | Added the source-size limits, their badges, and the two uses ImvQml took over. |
| `text` | Added parser boundaries, kept image sizes and blocked backgrounds. |
| `launcher` | Added that all six captures exist. |
| `chooser` | Added the large video, recovery after a broken file, a rotated video, and the end of the views. |
| `plugins` | `plugin-mpv-tiles-...` is `plugin-mpv-panel-...`, as the plugin's view is called now. Added browsing during an export, the exported files and a literal file name. |

## Seen from the decoder's side

ImvQml decodes in helper processes. `image_decoding_observer.py` preloads a small
library that notes every request and reply of these helpers and can hold a
request, so these names no longer rest on what a view shows:

| Cohort | Name | What is asserted |
| --- | --- | --- |
| `chooser` | `two-pickers-use-one-worker-request` | Two windows wait for one held request; its one reply fills both. |
| `chooser` | `last-picker-close-shuts-shared-worker` | The helper goes on when the first picker closes and is ended with the last, without a reply. |
| `chooser` | `chooser-close-retires-interests` | Closing a chooser ends the helpers at work for its three views; nothing is asked for afterwards. |
| `notification-body` | `notification-body-no-image-interest` | A body's local and remote pictures are never asked for; a picture shown afterwards is, once. |

An idle helper stays for the next picture. That is ImvQml's design, so only a
helper that is still decoding has to end.
