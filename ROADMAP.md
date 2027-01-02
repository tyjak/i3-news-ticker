# Roadmap

## 0.3.0 — configuration file and text alignment (implemented)

- **Configuration file**: optional TOML at
  `${XDG_CONFIG_HOME:-~/.config}/news-ticker/config.toml`, selected by
  `--config`, `NEWS_TICKER_CONFIG`, or the XDG default. An annotated example
  with all defaults lives in `config.example.toml`.
- **Settings**: database path, target output, polling, history and collapse
  threshold, reading timing, source display, colours, border, font, padding,
  bar height and text alignment.
- **Precedence**: built-in defaults, then the config file, then the existing
  `NEWS_TICKER_*` overrides, then `--db`/`--debug`.
- **Validation**: invalid files, unknown keys, wrong types, colours or ranges
  are logged as warnings and fall back to the next lower layer.
- **Text alignment**: `appearance.text_align` accepts `left` (default),
  `center` or `right`.

### Implementation checklist

- [x] Layered TOML loader with per-setting validation and collected warnings.
- [x] Generate GTK CSS from validated colours and safely escaped font families.
- [x] Configurable output selection with fallback to the primary output.
- [x] Text alignment through the label's `xalign`.
- [x] `config.example.toml`, README configuration reference and tests.

## 0.2.0 — re-display past news via a shortcut (implemented)

Goal: pressing a shortcut shows the last news that was displayed; each further
press shows an older one.

### Proposed behaviour

- **Trigger**: i3 keybinding `$capsLock+Shift+n` running
  `~/share/bin/i3/news-ticker --older` (next to the existing `$capsLock+n`
  news reader binding; currently free).
- **IPC**: `--older` reads the daemon PID from
  `~/.local/state/news-ticker/news-ticker.lock` and sends `SIGUSR1`. The
  daemon installs a `SIGUSR1` handler that schedules a step on the GLib main
  loop via `GLib.idle_add`. No sockets or extra files needed.
- **History**: in-memory deque capped at 100 entries (configurable via
  `NEWS_TICKER_HISTORY`). Entries are appended when they are actually shown
  on the bar, not when queued.
- **Collapsed batches**: when a pull of more than 3 items was collapsed to
  `(Newest (+N))`, the individual items are still kept in history so the
  shortcut can walk through the hidden ones.
- **Stepping**: the first press after idle or after a new live item shows the
  newest history entry; each further press moves one step older and replaces
  the bar text immediately with a fresh reading duration (6 s minimum as
  configured). At the oldest entry the bar stays there until its duration
  expires (no wrap-around).
- **Interaction with live news**: a history press replaces what is currently
  on the bar; the pending live queue is preserved and resumes after the
  history entry expires. New pulls arriving while browsing are queued and
  shown later. Displaying a live item resets the history cursor to newest.
- **Availability**: the explicit shortcut works whenever the daemon is
  running, even if the news app window is closed; the bar still hides after
  the history entry expires.
- **Persistence**: none; history resets on daemon restart.

### Implementation checklist

- [x] Keep the full list of pulled `BarEntry` items alongside the collapsed
      bar output in `plan_display` (or add a helper returning both).
- [x] Add a bounded history deque to `TickerApp`, appended in `_advance` when
      an entry is displayed; add `history_pos` stepping and reset on live show.
- [x] Install the `SIGUSR1` handler and handle presses in the main loop.
- [x] Add `--older` CLI mode (and log a clear message when the daemon is not
      running).
- [x] Add the i3 binding in `~/src/archlinux/.config/i3/config`.
- [x] Unit tests: history cap/order, stepping and end-of-history, expanded
      collapsed batches, `--older` without daemon, reset on live display.
- [x] Live test with the temp DB copy: show several entries, press shortcut
      repeatedly, verify text/duration in screenshots and log lines such as
      `history: showing older … (1 back)`.
- [x] README section, version bump, commit, push, redeploy, restart daemon.
