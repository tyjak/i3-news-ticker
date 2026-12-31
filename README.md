# i3-news-ticker

A transient, one-line notification bar at the bottom of the screen showing the
titles of articles that newsboat has just pulled, for a reading time computed
from each title. It is visible on all i3 workspaces and disappears as soon as
there is nothing left to show.

The project is a single self-contained Python 3 script (`news-ticker`) plus
tests, so the tested script can be copied directly to `~/share/bin/i3/` for
use by the i3 configuration.

## Behaviour

- **Source of truth**: `~/.local/share/newsboat/cache.db` (newsboat's SQLite
  cache). New rows in `rss_item` (`id > cursor`, `deleted = 0`) are picked up
  by polling the file every second. No newsboat configuration change is
  needed; newsboat's existing `auto-reload` inserts the rows.
- **No backlog flood**: the cursor starts at `MAX(rss_item.id)` when the daemon
  starts, so articles already in the cache are never shown.
- **Only while the news app is running**: the daemon checks the i3 tree for a
  window with class `news` (the alacritty window opened by
  `~/share/bin/i3/news`). When it is not running, pending titles are dropped
  and the bar is hidden.
- **Large batches**: a single poll that finds more than 3 new items is
  collapsed into the newest title followed by `(+N)` (N = the other new
  items), so a large startup refresh cannot cover the bottom of the screen for
  minutes. Smaller batches are shown one title after another in pull order.
- **Reading time**: `clamp(base + words / wpm * 60, min, max)` seconds, defaults
  `1.5 + words / 200 * 60`, clamped to 4–12 seconds.
- **Display**: a borderless, non-focusable, full-width, 24 px window at the
  bottom of the primary active output. Text is single-line, left aligned,
  Pango-ellipsized if too long, and HTML entities are unescaped before
  escaping for Pango markup. Each headline is prefixed with its feed source
  (`Source — Title`, joined from `rss_feed.title` via `rss_item.feedurl`).
  The source name is shortened to at most three significant words: the part
  before comma/pipe/colon/dash separators, then at most three words with
  trailing connector words (`de`, `et`, …) dropped (e.g.
  `Reporterre, le média de l'écologie - Indépendant…` → `Reporterre`).
  Colours follow the Solarized top i3bar (`#002b36` background, `#93a1a1`
  bold text, matching the top bar status line and newsboat unread titles).
- **All workspaces, transient**: i3 makes the window floating, borderless and
  sticky (`for_window [class="newsbar"] ...`), so it follows every workspace
  switch. It is unmapped when the queue is empty or the news app exits: no
  space is reserved and nothing is resized while hidden.
- **Re-display past news (`--older`)**: `~/share/bin/i3/news-ticker --older`
  signals the running daemon with `SIGUSR1`. Bound to `$capsLock+Shift+n`,
  each press walks through the articles that were actually displayed, newest
  to oldest: the first press re-displays the latest one, then each press
  shows one older, with a fresh reading duration. At the oldest entry the bar
  stays there until its time expires (no wrap-around). Items hidden by a
  collapsed `(+N)` batch are included individually. The history is in memory
  only (last `NEWS_TICKER_HISTORY` entries, default 100), is not persisted
  across daemon restarts, and a history lookup keeps working even if the news
  app window is closed. Pending live titles wait in the queue and resume
  after the history entry expires; bar idle restarts the walk at the newest.
- **Single instance**: a lock file (`~/.local/state/news-ticker/news-ticker.lock`)
  prevents duplicate daemons after an i3 reload/restart, and stores the PID
  used by `--older`.

## Requirements

- Python 3
- PyGObject with GTK 3 (`python-gobject`, `gtk3`)
- `i3-msg` on `PATH`
- `sqlite3` standard library module

Tested with i3 4.25.1, Python 3.14 and GTK 3.24 on X11.

## i3 configuration

Add these lines to `~/.config/i3/config` (source: `~/src/archlinux/.config/i3/config`):

```i3config
# allow the 24 px news ticker to be a floating window
floating_minimum_size 75 x 24

# transient one-line news ticker at the bottom, visible on all workspaces
no_focus [class="newsbar"]
for_window [class="newsbar"] floating enable, border none, sticky enable

exec --no-startup-id ~/share/bin/i3/news-ticker

# re-display past news, one press per older headline
bindsym $capsLock+Shift+n exec ~/share/bin/i3/news-ticker --older
```

`floating_minimum_size 75 x 24` is required because i3 defaults to a 50 px
minimum height for floating windows; without it the 24 px bar is forced to
50 px and hangs below the screen edge. While the ticker is being validated it
can be started from the checkout instead (`~/src/i3-news-ticker/news-ticker`).

Reload with `i3-msg reload`. The window geometry is set by the daemon with
`i3-msg` to the bottom of the primary active output (currently `eDP-1`,
1920×1200 → `y=1176`, height 24).

## Usage

```sh
~/src/i3-news-ticker/news-ticker [--db PATH] [--debug] [--older] [--version]
```

`--older` does not start a second daemon: it reads the PID from
`~/.local/state/news-ticker/news-ticker.lock` and sends `SIGUSR1` to the
running daemon, which then shows the next older history entry. It exits
non-zero with `news-ticker: no running daemon` on stderr when no daemon is
running.

`--debug` logs at debug level to stderr (and the log file); without it
informational messages go to `~/.local/state/news-ticker/news-ticker.log`
(rotated at 200 kB, one backup). Each pulled batch, displayed title (with its
duration, truncated to 120 chars) and hide is logged at INFO level so a missed
notification can be checked after the fact.

### Tunables (environment variables)

| Variable | Default | Meaning |
| --- | --- | --- |
| `NEWS_TICKER_WPM` | `200` | Reading speed in words per minute |
| `NEWS_TICKER_BASE_SECONDS` | `1.5` | Fixed time added to every title |
| `NEWS_TICKER_MIN_SECONDS` | `4` | Minimum display time |
| `NEWS_TICKER_MAX_SECONDS` | `12` | Maximum display time |
| `NEWS_TICKER_COLLAPSE_THRESHOLD` | `3` | More new items than this in one poll are collapsed to newest + `(+N)` |
| `NEWS_TICKER_HISTORY` | `100` | Number of displayed entries kept in memory for `--older` |
| `NEWS_TICKER_HEIGHT` | `24` | Bar height in pixels |
| `NEWS_TICKER_POLL_INTERVAL` | `1.0` | Cache poll interval in seconds |
| `NEWS_TICKER_DEBUG` | unset | Same as `--debug` when non-empty/non-zero |

`--db PATH` (or the default `~/.local/share/newsboat/cache.db`) selects the
newsboat cache; tests use a temporary copy via `--db`.

## Tests

```sh
cd ~/src/i3-news-ticker
python3 -m unittest discover -s tests -v
```

The suite covers reading-time computation, title cleanup, batch collapse,
environment configuration, the read-only SQLite reader (including missing DB
and fingerprint changes), i3 tree/output parsing and placement command,
queue/expiry transitions, clearing when the news app is not running, history
retention/stepping, collapsed-batch expansion and `--older` daemon lookup and
signalling.

For a manual GUI smoke test, use a copy of the cache in `/tmp` and insert rows
there; never write to the real newsboat cache:

```sh
cp ~/.local/share/newsboat/cache.db /tmp/opencode/news-ticker-test.db
NEWS_TICKER_POLL_INTERVAL=0.2 ~/src/i3-news-ticker/news-ticker \
    --db /tmp/opencode/news-ticker-test.db --debug &
sqlite3 /tmp/opencode/news-ticker-test.db \
    "INSERT INTO rss_item (title) VALUES ('Test headline');"
```

## Deployment

The single script is deployed (not as a symlink, since `~/share` is
Syncthing-synced and other machines do not have the `~/src` checkout):

```sh
install -m 755 ~/src/i3-news-ticker/news-ticker ~/share/bin/i3/news-ticker
```

The i3 `exec` line runs `env NEWS_TICKER_MIN_SECONDS=6 ~/share/bin/i3/news-ticker`.
Since plain `exec` lines are not restarted by `i3-msg reload`, restart the
daemon manually after redeploying. The source and tests remain in
`~/src/i3-news-ticker/`.

See [ROADMAP.md](ROADMAP.md) for release history.

## Limitations

- The overlay is anchored to the primary active output. Multi-output setups
  would need one bar per active output (currently only `eDP-1` is active).
- While a title is shown, the 24 px bar overlays the bottom 24 px of whatever
  is on screen; it covers, but does not resize, the underlying window.
- Detection relies on the news app's i3 window class being `news`.
- No click action. History is kept in memory only (no persistence across
  daemon restarts) and capped at `NEWS_TICKER_HISTORY` entries.
