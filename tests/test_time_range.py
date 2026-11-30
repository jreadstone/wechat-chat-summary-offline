#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""聊天记录时间范围解析与过滤测试。"""
import importlib.util
import io
import json
import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock
from contextlib import redirect_stdout

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
_spec = importlib.util.spec_from_file_location("summarize_time_test", SCRIPTS / "summarize.py")
summarize = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(summarize)

NOW = datetime(2026, 11, 30, 15, 0, 0)


class ResolveTimeRangeTest(unittest.TestCase):
    def test_default_is_last_two_days(self):
        window = summarize.resolve_time_range(None, now=NOW)
        self.assertEqual(window["label"], "近2天")
        self.assertEqual(window["days"], 2)
        self.assertEqual(window["start"].date(), date(2026, 11, 29))
        self.assertEqual(window["end"], NOW)

    def test_today_and_yesterday_are_distinct(self):
        today = summarize.resolve_time_range("今天", now=NOW)
        yesterday = summarize.resolve_time_range("昨天", now=NOW)
        self.assertEqual(today["start"].date(), date(2026, 11, 30))
        self.assertEqual(yesterday["start"].date(), date(2026, 11, 29))
        self.assertEqual(yesterday["end"].date(), date(2026, 11, 30))

    def test_week_and_month_durations(self):
        self.assertEqual(summarize.resolve_time_range("近7天", now=NOW)["days"], 7)
        self.assertEqual(summarize.resolve_time_range("近一个月", now=NOW)["days"], 30)

    def test_unknown_phrase_is_rejected(self):
        with self.assertRaises(ValueError):
            summarize.resolve_time_range("随便什么时候", now=NOW)


class FilterMessagesTest(unittest.TestCase):
    def test_yesterday_window_excludes_today(self):
        window = summarize.resolve_time_range("昨天", now=NOW)
        messages = [
            {"time": "2026-11-30 09:00:00", "content": "today"},
            {"time": "2026-11-29 09:00:00", "content": "yesterday"},
        ]
        kept = summarize.filter_messages_by_range(messages, window)
        self.assertEqual([m["content"] for m in kept], ["yesterday"])


class MainTimeRangeTest(unittest.TestCase):
    def setUp(self):
        self.repo = "/tmp/repo"
        image_module = mock.Mock()
        image_module.enrich_payload.return_value = {"attached": 0, "warning": None}
        patchers = [
            mock.patch.object(summarize, "freshness", return_value={
                "data_as_of": "2026-11-30 10:00:00", "warning": None,
                "refresh_needed": False,
            }),
            mock.patch.object(summarize, "check_key", return_value={"key_valid": True}),
            mock.patch.object(summarize, "decryption_gate", return_value=None),
            mock.patch.object(summarize, "load_query", return_value=mock.Mock()),
            mock.patch.object(summarize, "is_valid_repo", return_value=True),
            mock.patch.object(summarize, "_image_module", return_value=image_module, create=True),
            mock.patch.object(summarize, "mode_mine", return_value={
                "mode": "mine", "conversations": [],
            }),
            mock.patch.object(summarize, "datetime", wraps=datetime),
        ]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)

    def _run(self, *args):
        argv = ["summarize.py", "--mode", "mine", "--repo", self.repo] + list(args)
        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), redirect_stdout(out):
            try:
                summarize.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        return code, json.loads(out.getvalue())

    def test_explicit_range_is_reported(self):
        code, env = self._run("--range", "昨天")
        self.assertEqual(code, 0)
        self.assertEqual(env["data"]["time_range"]["label"], "昨天")

    def test_unknown_range_returns_error(self):
        code, env = self._run("--range", "随便什么时候")
        self.assertEqual(code, 2)
        self.assertEqual(env["status"], "error")


if __name__ == "__main__":
    unittest.main()
