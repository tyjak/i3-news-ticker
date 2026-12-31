#!/usr/bin/env python3
"""Unit tests for i3-news-ticker (run: python3 -m unittest discover -s tests -v)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "news-ticker"

loader = importlib.machinery.SourceFileLoader("news_ticker", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
ticker = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = ticker
loader.exec_module(ticker)


def make_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE rss_feed ("
        "rssurl VARCHAR(1024) PRIMARY KEY NOT NULL, "
        "url VARCHAR(1024) NOT NULL, "
        "title VARCHAR(1024) NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE rss_item ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, "
        "title VARCHAR(1024) NOT NULL, deleted INTEGER(1) NOT NULL DEFAULT 0, "
        "feedurl VARCHAR(1024) NOT NULL DEFAULT '')"
    )
    conn.commit()
    conn.close()


def insert_feed(path: Path, rssurl: str, title: str) -> None:
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO rss_feed (rssurl, url, title) VALUES (?, ?, ?)", (rssurl, rssurl, title))
    conn.commit()
    conn.close()


def insert_item(path: Path, title: str, deleted: int = 0, feedurl: str = "") -> int:
    conn = sqlite3.connect(path)
    cur = conn.execute(
        "INSERT INTO rss_item (title, deleted, feedurl) VALUES (?, ?, ?)",
        (title, deleted, feedurl),
    )
    conn.commit()
    row_id = cur.lastrowid
    conn.close()
    return int(row_id)


class ReadingTimeTests(unittest.TestCase):
    def setUp(self):
        self.cfg = ticker.Config()

    def test_short_title_gets_minimum(self):
        self.assertEqual(ticker.reading_seconds("Breaking", self.cfg), 4.0)

    def test_empty_title_gets_minimum(self):
        self.assertEqual(ticker.reading_seconds("", self.cfg), 4.0)

    def test_average_title_uses_formula(self):
        title = " ".join(["word"] * 20)  # 1.5 + 20/200*60 = 7.5
        self.assertAlmostEqual(ticker.reading_seconds(title, self.cfg), 7.5)

    def test_very_long_title_is_capped(self):
        title = " ".join(["word"] * 200)
        self.assertEqual(ticker.reading_seconds(title, self.cfg), 12.0)

    def test_tunable_values(self):
        cfg = ticker.Config(wpm=120.0, base_seconds=1.0, min_seconds=2.0, max_seconds=30.0)
        title = " ".join(["mot"] * 10)  # 1 + 10/120*60 = 6
        self.assertAlmostEqual(ticker.reading_seconds(title, cfg), 6.0)


class TitleAndBatchTests(unittest.TestCase):
    def setUp(self):
        self.cfg = ticker.Config()

    def test_clean_title_unescapes_and_flattens(self):
        self.assertEqual(ticker.clean_title("  Foo &amp; bar\n\tbaz  "), "Foo & bar baz")

    def test_clean_title_handles_empty(self):
        self.assertEqual(ticker.clean_title(""), "(untitled)")
        self.assertEqual(ticker.clean_title("   \n "), "(untitled)")
        self.assertEqual(ticker.clean_title(None), "(untitled)")

    def test_small_batch_is_shown_item_by_item(self):
        items = [ticker.NewsItem(1, "One"), ticker.NewsItem(2, "Two &amp; more"), ticker.NewsItem(3, "Three")]
        entries = ticker.plan_display(items, self.cfg)
        self.assertEqual([e.title for e in entries], ["One", "Two & more", "Three"])
        self.assertTrue(all(e.duration == 4.0 for e in entries))

    def test_large_batch_collapses_to_newest_with_counter(self):
        cfg = ticker.Config(collapse_threshold=3)
        words = " ".join(["word"] * 20)
        items = [ticker.NewsItem(i, f"Item {i}") for i in range(1, 4)]
        items.append(ticker.NewsItem(4, words))
        entries = ticker.plan_display(items, cfg)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].title, f"{words} (+3)")
        # Duration is based on the newest title itself, not on the suffix.
        self.assertAlmostEqual(entries[0].duration, ticker.reading_seconds(words, cfg))

    def test_batch_equal_to_threshold_is_not_collapsed(self):
        cfg = ticker.Config(collapse_threshold=3)
        items = [ticker.NewsItem(i, f"Item {i}") for i in range(1, 4)]
        self.assertEqual(len(ticker.plan_display(items, cfg)), 3)

    def test_empty_batch(self):
        self.assertEqual(ticker.plan_display([], self.cfg), [])

    def test_source_prefixes_title(self):
        items = [ticker.NewsItem(1, "Headline", "Le Monde diplomatique"), ticker.NewsItem(2, "Other")]
        entries = ticker.plan_display(items, self.cfg)
        self.assertEqual([e.title for e in entries], ["Le Monde diplomatique — Headline", "Other"])

    def test_source_is_cleaned_and_escaped_fields_do_not_break_reading_time(self):
        items = [ticker.NewsItem(1, "Headline &amp; more", "  Feed\n Name  ")]
        entries = ticker.plan_display(items, self.cfg)
        self.assertEqual(entries[0].title, "Feed Name — Headline & more")

    def test_collapsed_batch_keeps_source_prefix(self):
        cfg = ticker.Config(collapse_threshold=2)
        items = [
            ticker.NewsItem(1, "First", "Feed A"),
            ticker.NewsItem(2, "Second", "Feed B"),
            ticker.NewsItem(3, "Newest", "Feed C"),
        ]
        entries = ticker.plan_display(items, cfg)
        self.assertEqual([e.title for e in entries], ["Feed C — Newest (+2)"])

    def test_format_display_without_source(self):
        self.assertEqual(ticker.format_display("", "Title"), "Title")
        self.assertEqual(ticker.format_display("   ", "Title"), "Title")
        self.assertEqual(ticker.format_display(" Contretemps ", "Title"), "Contretemps — Title")

    def test_shorten_source_to_three_words_max(self):
        cases = {
            "Le Monde diplomatique": "Le Monde diplomatique",
            "Fédération Nationale de la Libre Pensée": "Fédération Nationale",
            "Pièces et Main d'Œuvre": "Pièces et Main",
            "Intelligence Artificielle et Transhumanisme": "Intelligence Artificielle",
            "Acrimed | Action Critique Médias": "Acrimed",
            "Blast - Le souffle de l’info": "Blast",
            "Reporterre, le média de l'écologie - Indépendant et en accès libre": "Reporterre",
            "A Contretemps, Bulletin bibliographique": "A Contretemps",
            "CQFD, mensuel de critique et d'expérimentation sociales": "CQFD",
            "FNLP – Fédération Nationale de la Libre Pensée": "FNLP",
            "freeCodeCamp Programming Tutorials: Python, JavaScript, Git & More": "freeCodeCamp Programming Tutorials",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(ticker.shorten_source(raw), expected)

    def test_shortened_source_used_in_display(self):
        self.assertEqual(
            ticker.format_display("Reporterre, le média de l'écologie - Indépendant", "Headline"),
            "Reporterre — Headline",
        )


class ConfigTests(unittest.TestCase):
    ENV_KEYS = [
        "NEWS_TICKER_WPM",
        "NEWS_TICKER_BASE_SECONDS",
        "NEWS_TICKER_MIN_SECONDS",
        "NEWS_TICKER_MAX_SECONDS",
        "NEWS_TICKER_COLLAPSE_THRESHOLD",
        "NEWS_TICKER_HEIGHT",
        "NEWS_TICKER_POLL_INTERVAL",
        "NEWS_TICKER_DEBUG",
    ]

    def test_defaults(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for key in self.ENV_KEYS:
                os.environ.pop(key, None)
            cfg = ticker.Config.from_env()
        self.assertEqual(cfg.db_path, ticker.DEFAULT_DB)
        self.assertEqual(cfg.wpm, 200.0)
        self.assertEqual(cfg.min_seconds, 4.0)
        self.assertEqual(cfg.max_seconds, 12.0)
        self.assertEqual(cfg.collapse_threshold, 3)
        self.assertEqual(cfg.height, 24)

    def test_env_overrides_and_invalid_values(self):
        env = {
            "NEWS_TICKER_WPM": "150",
            "NEWS_TICKER_MIN_SECONDS": "3",
            "NEWS_TICKER_MAX_SECONDS": "20",
            "NEWS_TICKER_COLLAPSE_THRESHOLD": "2",
            "NEWS_TICKER_HEIGHT": "30",
            "NEWS_TICKER_POLL_INTERVAL": "0.5",
            "NEWS_TICKER_WPM_BOGUS": "x",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            cfg = ticker.Config.from_env(db_path=Path("~/tmp/cache.db"))
        self.assertEqual(cfg.wpm, 150.0)
        self.assertEqual(cfg.min_seconds, 3.0)
        self.assertEqual(cfg.max_seconds, 20.0)
        self.assertEqual(cfg.collapse_threshold, 2)
        self.assertEqual(cfg.height, 30)
        self.assertEqual(cfg.poll_interval, 0.5)
        self.assertEqual(cfg.db_path, Path("~/tmp/cache.db").expanduser())

    def test_max_is_raised_to_min(self):
        with mock.patch.dict(
            os.environ,
            {"NEWS_TICKER_MIN_SECONDS": "10", "NEWS_TICKER_MAX_SECONDS": "5"},
            clear=False,
        ):
            cfg = ticker.Config.from_env()
        self.assertEqual(cfg.max_seconds, 10.0)

    def test_invalid_values_fall_back_to_defaults(self):
        with mock.patch.dict(
            os.environ,
            {
                "NEWS_TICKER_WPM": "fast",
                "NEWS_TICKER_HEIGHT": "3",
                "NEWS_TICKER_POLL_INTERVAL": "0",
            },
            clear=False,
        ):
            cfg = ticker.Config.from_env()
        self.assertEqual(cfg.wpm, 200.0)
        self.assertEqual(cfg.height, 24)
        self.assertEqual(cfg.poll_interval, 1.0)


class CacheReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "cache.db"
        make_db(self.db)
        self.reader = ticker.CacheReader(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_max_id_and_fetch_after(self):
        self.assertEqual(self.reader.max_id(), 0)
        self.assertEqual(self.reader.fetch_after(0), [])
        id1 = insert_item(self.db, "First")
        id2 = insert_item(self.db, "Second")
        id_deleted = insert_item(self.db, "Gone", deleted=1)
        id3 = insert_item(self.db, "Third")
        self.assertEqual(self.reader.max_id(), id3)
        self.assertEqual(
            self.reader.fetch_after(0),
            [
                ticker.NewsItem(id1, "First"),
                ticker.NewsItem(id2, "Second"),
                ticker.NewsItem(id3, "Third"),
            ],
        )
        self.assertEqual(self.reader.fetch_after(id2), [ticker.NewsItem(id3, "Third")])
        self.assertEqual(self.reader.fetch_after(id3), [])
        self.assertNotIn(id_deleted, [item.id for item in self.reader.fetch_after(0)])

    def test_fetch_after_joins_feed_source(self):
        insert_feed(self.db, "https://example.org/rss", "Example Feed")
        insert_feed(self.db, "https://other.org/rss", "Other Feed")
        id1 = insert_item(self.db, "With source", feedurl="https://example.org/rss")
        id2 = insert_item(self.db, "Unknown source", feedurl="https://missing.org/rss")
        self.assertEqual(
            self.reader.fetch_after(0),
            [
                ticker.NewsItem(id1, "With source", "Example Feed"),
                ticker.NewsItem(id2, "Unknown source", ""),
            ],
        )

    def test_missing_database_raises_operational_error(self):
        missing = ticker.CacheReader(Path(self.tmp.name) / "nope.db")
        with self.assertRaises(sqlite3.OperationalError):
            missing.max_id()
        with self.assertRaises(sqlite3.OperationalError):
            missing.fetch_after(0)

    def test_fingerprint_changes_after_insert(self):
        before = ticker.db_fingerprint(self.db)
        self.assertIsNotNone(before)
        insert_item(self.db, "New")
        after = ticker.db_fingerprint(self.db)
        self.assertNotEqual(before, after)
        self.assertIsNone(ticker.db_fingerprint(Path(self.tmp.name) / "nope.db"))


class I3Tests(unittest.TestCase):
    def test_tree_has_class_searches_nodes_and_floating_nodes(self):
        tree = {
            "window_properties": {"class": "Alacritty"},
            "nodes": [
                {"nodes": [{"window_properties": {"class": "news"}}]},
            ],
            "floating_nodes": [{"window_properties": {"class": "something"}}],
        }
        self.assertTrue(ticker.tree_has_class(tree, "news"))
        self.assertFalse(ticker.tree_has_class(tree, "firefox"))
        self.assertTrue(ticker.tree_has_class({"floating_nodes": [{"window_properties": {"class": "news"}}]}, "news"))

    def test_bar_geometry_uses_primary_active_output(self):
        outputs = [
            {"name": "HDMI-1", "active": False, "primary": False, "rect": {"x": 0, "y": 0, "width": 800, "height": 600}},
            {"name": "eDP-1", "active": True, "primary": True, "rect": {"x": 0, "y": 0, "width": 1920, "height": 1200}},
        ]
        i3 = ticker.I3()
        with mock.patch.object(i3, "_msg", return_value=json.dumps(outputs)):
            self.assertEqual(i3.bar_geometry(24), ticker.Geometry(0, 1176, 1920, 24))

    def test_bar_geometry_offsets_secondary_output(self):
        outputs = [
            {"name": "HDMI-1", "active": True, "primary": False, "rect": {"x": 1920, "y": 100, "width": 1280, "height": 800}},
        ]
        i3 = ticker.I3()
        with mock.patch.object(i3, "_msg", return_value=json.dumps(outputs)):
            self.assertEqual(i3.bar_geometry(24), ticker.Geometry(1920, 100 + 800 - 24, 1280, 24))

    def test_bar_geometry_without_outputs(self):
        i3 = ticker.I3()
        with mock.patch.object(i3, "_msg", return_value=None):
            self.assertIsNone(i3.bar_geometry(24))

    def test_news_app_running_parses_tree(self):
        i3 = ticker.I3()
        running_tree = {"nodes": [{"window_properties": {"class": "news"}}]}
        with mock.patch.object(i3, "_msg", return_value=json.dumps(running_tree)):
            self.assertTrue(i3.news_app_running())
        with mock.patch.object(i3, "_msg", return_value=json.dumps({"nodes": []})):
            self.assertFalse(i3.news_app_running())
        with mock.patch.object(i3, "_msg", return_value=None):
            self.assertIsNone(i3.news_app_running())

    def test_place_bar_sends_absolute_geometry(self):
        i3 = ticker.I3()
        captured = {}

        def fake_msg(command, **kwargs):
            captured["command"] = command
            return json.dumps([{"success": True}])

        with mock.patch.object(i3, "_msg", side_effect=fake_msg):
            i3.place_bar(ticker.Geometry(0, 1176, 1920, 24))
        self.assertIn('[class="newsbar"]', captured["command"])
        self.assertIn("move absolute position 0 px 1176 px", captured["command"])
        self.assertIn("resize set 1920 px 24 px", captured["command"])


class FakeBar:
    def __init__(self):
        self.visible = False
        self.entries = []

    def show_entry(self, entry):
        self.entries.append(entry)
        self.visible = True

    def hide(self):
        self.visible = False


class FakeI3:
    def __init__(self, active=None):
        self.active = active

    def news_app_running(self):
        return self.active


class TickerAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "cache.db"
        make_db(self.db)
        self.cfg = ticker.Config(db_path=self.db)
        self.bar = FakeBar()
        self.i3 = FakeI3(active=True)
        self.reader = ticker.CacheReader(self.db)
        self.app = ticker.TickerApp(self.cfg, self.reader, self.i3, self.bar)

    def tearDown(self):
        self.tmp.cleanup()

    def test_poll_queues_only_rows_after_cursor(self):
        insert_item(self.db, "Old")
        self.app.start()  # cursor initialized to max(id), no queue
        self.assertEqual(self.app.cursor, 1)
        self.assertEqual(len(self.app.queue), 0)
        insert_item(self.db, "New one")
        insert_item(self.db, "New two")
        self.app._poll(100.0)
        self.assertEqual(self.app.cursor, 3)
        self.assertEqual([e.title for e in self.app.queue], ["New one", "New two"])

    def test_poll_sets_cursor_even_when_batch_is_collapsed(self):
        self.app.start()
        for i in range(4):
            insert_item(self.db, f"Item {i}")
        self.app._poll(100.0)
        self.assertEqual(self.app.cursor, 4)
        self.assertEqual(len(self.app.queue), 1)
        self.assertTrue(self.app.queue[0].title.endswith("(+3)"))

    def test_advance_shows_then_hides_after_duration(self):
        self.app._active = True
        self.app.queue.append(ticker.BarEntry("Title", 4.0))
        self.app._advance(100.0)
        self.assertTrue(self.bar.visible)
        self.assertEqual(self.bar.entries[0].title, "Title")
        self.app._advance(103.9)
        self.assertTrue(self.bar.visible)
        self.app._advance(104.1)
        self.assertFalse(self.bar.visible)
        self.assertAlmostEqual(self.app.current_expiry, None)

    def test_advance_moves_to_next_queue_entry_without_hiding_between(self):
        self.app._active = True
        self.app.queue.extend([ticker.BarEntry("First", 4.0), ticker.BarEntry("Second", 5.0)])
        self.app._advance(100.0)
        self.app._advance(104.1)
        self.assertTrue(self.bar.visible)
        self.assertEqual([e.title for e in self.bar.entries], ["First", "Second"])
        self.app._advance(109.2)
        self.assertFalse(self.bar.visible)

    def test_news_app_closed_hides_and_drops_queue(self):
        self.app._active = True
        self.app.queue.append(ticker.BarEntry("Title", 4.0))
        self.app._advance(100.0)
        self.app.queue.append(ticker.BarEntry("Queued", 4.0))
        self.app._active = False
        self.app._advance(101.0)
        self.assertFalse(self.bar.visible)
        self.assertEqual(len(self.app.queue), 0)
        self.assertIsNone(self.app.current_expiry)

    def test_inactive_app_queues_nothing(self):
        self.app.start()
        self.app._active = False
        insert_item(self.db, "New")
        self.app._poll(100.0)
        self.app._advance(100.0)
        self.assertFalse(self.bar.visible)
        self.assertEqual(len(self.app.queue), 0)
        self.assertEqual(self.app.cursor, 1)


if __name__ == "__main__":
    unittest.main()
