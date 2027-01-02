# i3-news-ticker

A transient, one-line notification bar at the bottom of the screen showing the
titles of articles that newsboat has just pulled, for a reading time computed
from each title. It is visible on all i3 workspaces and disappears as soon as
there is nothing left to show.

The project is a single self-contained Python 3 script (`news-ticker`) plus
tests and an optional example configuration (`config.example.toml`), so the
tested script can be copied directly to `~/share/bin/i3/` for use by the i3
configuration. All appearance, timing and behaviour settings are optional and
have built-in defaults.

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
- **Display**: a borderless, non-focusable, full-width window (24 px high by
  default) at the bottom of the configured output (the primary active output
  by default). Text is single-line, left aligned by default
  (`appearance.text_align` accepts `left`, `center` or `right`),
  Pango-ellipsized if too long, and HTML entities are unescaped before
  escaping for Pango markup. Each headline is prefixed with its feed source
  (`Source — Title`, joined from `rss_feed.title` via `rss_item.feedurl`).
  The source name is shortened to at most three significant words: the part
  before comma/pipe/colon/dash separators, then at most three words with
  trailing connector words (`de`, `et`, …) dropped (e.g.
  `Reporterre, le média de l'écologie - Indépendant…` → `Reporterre`).
  Default colours follow the Solarized top i3bar (`#002b36` background,
  `#93a1a1` bold text, matching the top bar status line and newsboat unread
  titles); colours, fonts, padding, border and height are configurable.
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
  only (last `general.history_size` entries, default 100), is not persisted
  across daemon restarts, and a history lookup keeps working even if the news
  app window is closed. Pending live titles wait in the queue and resume
  after the history entry expires; bar idle restarts the walk at the newest.
- **Single instance**: a lock file (`~/.local/state/news-ticker/news-ticker.lock`)
  prevents duplicate daemons after an i3 reload/restart, and stores the PID
  used by `--older`.

## Requirements

- Python 3.11+ (`tomllib` is used for the configuration file)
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
50 px and hangs below the screen edge. If `appearance.height` is raised above
24 in the configuration file, raise this i3 minimum too. While the ticker is
being validated it can be started from the checkout instead
(`~/src/i3-news-ticker/news-ticker`).

Reload with `i3-msg reload`. The window geometry is set by the daemon with
`i3-msg` to the bottom of the configured output (the primary active output by
default; on `eDP-1`, 1920×1200 → `y=1176` for a 24 px bar).

## Usage

```sh
~/src/i3-news-ticker/news-ticker [--config PATH] [--db PATH] [--debug] [--older] [--version]
```

`--config PATH` selects a TOML configuration file (see below). `--db PATH`
selects the newsboat cache and overrides `db_path`; tests use a temporary copy
via `--db`.

`--older` does not start a second daemon: it reads the PID from
`~/.local/state/news-ticker/news-ticker.lock` and sends `SIGUSR1` to the
running daemon, which then shows the next older history entry. It exits
non-zero with `news-ticker: no running daemon` on stderr when no daemon is
running.

`--debug` logs at debug level to stderr (and the log file); without it
informational messages go to `~/.local/state/news-ticker/news-ticker.log`
(rotated at 200 kB, one backup). Each pulled batch, displayed title (with its
duration, truncated to 120 chars) and hide is logged at INFO level so a missed
notification can be checked after the fact. Configuration warnings are logged
there as well.

## Configuration

The daemon reads an optional TOML file from
`${XDG_CONFIG_HOME:-~/.config}/news-ticker/config.toml`. An annotated copy of
all defaults is provided in [`config.example.toml`](config.example.toml); copy
it there and edit as needed. Without a file, the built-in defaults below apply.
The daemon only reads the file at startup: restart it after editing.

Settings are layered, lowest to highest precedence:

1. built-in defaults;
2. configuration file selected by `--config PATH`, else `NEWS_TICKER_CONFIG`,
   else the XDG path above;
3. the `NEWS_TICKER_*` environment variables listed below;
4. CLI flags (`--db`, `--debug`).

The environment overrides exist for deployment scripts and only cover the
original timing, polling, queue, history, height and debug settings; new
display/appearance settings are file-only. Relative `db_path` values in the
file are resolved against the directory containing the config file; `~` is
expanded.

Invalid input never prevents the ticker from running: a missing explicitly
selected file, invalid TOML, unknown sections/keys, wrong types, out-of-range
numbers, malformed colours (`#rgb` or `#rrggbb` only) and empty font lists are
logged as warnings and ignored, falling back to the next lower layer. A missing
file at the default XDG path is silent. `max_seconds` below `min_seconds` is
raised to `min_seconds` with a warning.

| TOML setting | Environment override | Default | Meaning |
| --- | --- | --- | --- |
| `general.db_path` | — | `~/.local/share/newsboat/cache.db` | Newsboat cache to watch |
| `general.output` | — | `primary` | Target i3 output name, or `primary`; falls back to primary if unavailable |
| `general.poll_interval` | `NEWS_TICKER_POLL_INTERVAL` | `1.0` | Cache poll interval in seconds (minimum 0.1) |
| `general.history_size` | `NEWS_TICKER_HISTORY` | `100` | Displayed entries kept in memory for `--older` |
| `general.collapse_threshold` | `NEWS_TICKER_COLLAPSE_THRESHOLD` | `3` | More new items than this in one poll collapse to newest + `(+N)` |
| `general.debug` | `NEWS_TICKER_DEBUG` | `false` | Debug logging; env value enables it unless empty or `0` |
| `timing.wpm` | `NEWS_TICKER_WPM` | `200.0` | Reading speed in words per minute |
| `timing.base_seconds` | `NEWS_TICKER_BASE_SECONDS` | `1.5` | Fixed time added to every title |
| `timing.min_seconds` | `NEWS_TICKER_MIN_SECONDS` | `4.0` | Minimum display time in seconds |
| `timing.max_seconds` | `NEWS_TICKER_MAX_SECONDS` | `12.0` | Maximum display time in seconds |
| `display.show_source` | — | `true` | Prefix headlines with the feed source |
| `display.source_max_words` | — | `3` | Significant words kept in the shortened source name |
| `display.separator` | — | `" — "` | Literal text between source and title |
| `appearance.height` | `NEWS_TICKER_HEIGHT` | `24` | Bar height in pixels (minimum 8) |
| `appearance.background_color` | — | `"#002b36"` | Bar background colour |
| `appearance.text_color` | — | `"#93a1a1"` | Headline text colour |
| `appearance.text_align` | — | `"left"` | Text alignment: `"left"`, `"center"` or `"right"` |
| `appearance.border_color` | — | `"#586e75"` | Top border colour |
| `appearance.border_width` | — | `1` | Top border width in pixels; `0` removes it |
| `appearance.font_family` | — | `["Meslo LG S DZ", "DejaVu Sans Mono", "monospace"]` | CSS font family fallback list |
| `appearance.font_size` | — | `10` | Font size in points |
| `appearance.font_weight` | — | `"bold"` | `"normal"` or `"bold"` |
| `appearance.padding` | — | `12` | Horizontal label padding in pixels |

## Tests

```sh
cd ~/src/i3-news-ticker
python3 -m unittest discover -s tests -v
```

The suite covers reading-time computation, title cleanup, batch collapse,
configuration loading/precedence/validation, CSS generation, display settings,
the read-only SQLite reader (including missing DB and fingerprint changes), i3
tree/output parsing and placement command, queue/expiry transitions, clearing
when the news app is not running, history retention/stepping, collapsed-batch
expansion and `--older` daemon lookup and signalling.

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

The i3 `exec` line runs `~/share/bin/i3/news-ticker` without environment
overrides. Timing and appearance come from the optional user config at
`~/.config/news-ticker/config.toml` (not installed from the checkout; copy
`config.example.toml` if desired; the local configuration sets
`min_seconds = 10.0`). Environment overrides remain supported. Since plain
`exec` lines are not restarted by `i3-msg reload`, restart the daemon manually
after redeploying or changing the configuration. The source and tests remain
in `~/src/i3-news-ticker/`.

See [ROADMAP.md](ROADMAP.md) for release history.

## Limitations

- There is one overlay, anchored to one configured output (primary by default,
  or a named output via `general.output`). Multi-output setups would need one
  bar per active output.
- While a title is shown, the 24 px bar overlays the bottom 24 px of whatever
  is on screen; it covers, but does not resize, the underlying window.
- Detection relies on the news app's i3 window class being `news`.
- No click action. History is kept in memory only (no persistence across
  daemon restarts) and capped at `general.history_size` entries.
