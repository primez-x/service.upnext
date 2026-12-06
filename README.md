# Up Next

Up Next shows an episode countdown near the end of Kodi video playback. The prompt can start the next episode, stop playback, or ask whether you are still watching after several automatic plays.

This fork follows [im85288's upstream Up Next](https://github.com/im85288/service.upnext) and adds a small set of Primez fixes. The version adds a fork revision to the upstream release: `1.5.0.1` is upstream `1.5.0` plus Primez revision 1. The add-on manifest imports Kodi's `xbmc.python` API at version `3.0.0`.

## Install

1. Install the [Primez repository ZIP](https://primez-x.github.io/kodi.addons/repository.primez.addons/repository.primez.addons-1.0.0.zip) in Kodi.
2. Open **Add-ons → Install from repository → Primez Kodi Add-ons → Services**.
3. Install **Up Next** and open the add-on settings from Kodi's Services list.

If Up Next came from the official Kodi repository, install the add-on once from the Primez repository. Kodi updates an add-on only from the repository that installed the add-on.

See the [Primez repository site](https://primez-x.github.io/kodi.addons/) and the [central repository guide](https://github.com/primez-x/kodi.addons/blob/main/README.md) for repository setup.

## Playback and provider support

The service watches Kodi's video player for episodes. Kodi's video library can supply the next episode. The **Enable on playlists** setting also permits prompts for playlist items, including videos outside the library; the default is off.

Third-party providers must send Kodi's `Other.upnext_data` notification with next-episode data to use the provider path. The service reads `current_episode`, `next_episode`, and optional `notification_time`, `notification_offset`, `notification_duration`, `skip_segments`, `play_url`, or `play_info` fields. Provider support depends on each add-on's implementation. See the upstream [integration guide](https://github.com/im85288/service.upnext/wiki/Integration).

For an existing playlist item, Kodi keeps control of the queue and advances normally. Outside a playlist, Up Next queues an unwatched Kodi library episode or a provider `play_url`. Up Next starts a watched next episode after the current file closes, because Kodi skips a queued watched episode. If a provider supplies only `play_info`, Up Next sends the play action to that provider. Up Next removes only the playlist entry that Up Next added when playback does not advance.

Up Next stops tracking external players and optical-disc sources. The service does not provide provider playback or guarantee support from every provider add-on.

## Primez changes

The fork keeps these changes on top of upstream:

- Start a watched next episode after the current file closes, with a short wait for Kodi's end-of-file cleanup.
- Close the popup when you rewind out of the countdown, or when a recording grows, and show the popup again at the new end.
- Play the next episode when the file ends before the countdown does.
- Remove only the playlist entry Up Next added; keep the other playlist entries.
- Show no popup while Kodi repeats the current item.
- Honor an add-on's `notification_duration` countdown (60 seconds maximum). In Ask mode, the popup closes at the end of the countdown and the video plays on.
- Ignore add-on timing values that are not numbers, and malformed add-on data.
- Keep playback URLs and add-on data out of the Kodi log.
- Use one player for the service, so each Kodi player event runs once.

## Settings

Each setting has a help text at the bottom of Kodi's settings window. The main settings are:

- **Popup style:** Fancy (default), Classic, or Simple.
- **Binge mode:** Skip intros and recaps, play the next episode, and move on during the end credits.
- **When the countdown ends:** Play the next episode, or stop playing.
- **Are you still watching?:** Ask after a number of episodes, after a viewing time, or after bedtime.
- **Countdown length:** One length for all episodes, or a length by episode length.
- **Enable on playlists** and **Include already watched episodes:** Off by default.

## Source layout

- `resources/lib/service_entry.py` starts the background service.
- `resources/lib/monitor.py`, `playbackmanager.py`, and `api.py` track playback, show prompts, and handle provider or Kodi data.
- `resources/settings.xml` defines settings.
- `resources/skins/default/1080i/` contains popup layouts.
- `tests/` contains Python tests with Kodi stubs. `tests/test_primez_playback.py` covers the Primez changes.

## Tests and maintenance

The configured publish test is:

```sh
PYTHONPATH=resources/lib:tests python3 -m pytest -q -o addopts= tests
```

The tracked branch is `master`. A configured source webhook forwards tracked-branch pushes to the central publish workflow. If the webhook is absent or rejected, use the manual workflow described in the central guide. Enable local publish checks with `git config core.hooksPath .githooks`.

README-only edits do not need an add-on version bump. Changes to shipped behavior need a new `addon.xml` version and a matching first line in `<news>`. Follow the central [versioning rules](https://github.com/primez-x/kodi.addons/blob/main/VERSIONING.md).

To take a new upstream release, merge `upstream/master` and keep the Primez changes listed above. Use the upstream version with fork revision 1, for example `1.5.1.1`, and add a `Version-Jump:` line to the commit message.

The Primez fork is maintained in [primez-x/service.upnext](https://github.com/primez-x/service.upnext) and uses [GPL-2.0-only](LICENSE).
