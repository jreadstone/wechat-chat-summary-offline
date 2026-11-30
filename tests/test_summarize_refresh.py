#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""显式请求最新聊天记录时的重新解密行为测试。"""
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
_spec = importlib.util.spec_from_file_location("summarize_under_test", SCRIPTS / "summarize.py")
summarize = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(summarize)

DB_REL = Path("acct") / "db_storage" / "message" / "message_1.db"


def _fresh():
    return {
        "data_as_of": "2026-11-30 10:00:00",
        "stale_days": 0,
        "decrypted_at": "2026-11-30 10:00:00",
        "decrypt_age_seconds": 1,
        "refresh_needed": False,
        "refresh_reason": "fresh",
        "clock_skew": False,
        "warning": None,
    }


class FakeQuery:
    def recent(self, days, limit):
        return {"conversations": [{
            "display": "示例群",
            "wxid": "group@chatroom",
            "messages": [{
                "direction": "[我]",
                "time": "2026-11-30 10:00:00",
                "type": "text",
                "content": "刚解密出来的最新消息",
            }],
        }]}


class RefreshDecryptionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.abspath(self.tmp.name)
        (Path(self.repo) / "scripts" / "common").mkdir(parents=True)
        (Path(self.repo) / "scripts" / "windows").mkdir(parents=True)
        (Path(self.repo) / "scripts" / "common" / "query.py").write_text("", encoding="utf-8")
        (Path(self.repo) / "scripts" / "windows" / "decrypt_all.py").write_text("", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()
        summarize._DATA_AS_OF_CACHE.pop(self.repo, None)
        summarize._DECRYPTED_AT_CACHE.pop(self.repo, None)

    def test_refresh_runs_decrypt_syncs_snapshot_and_clears_caches(self):
        user_db = Path(self.repo) / "decrypted_user" / DB_REL
        user_db.parent.mkdir(parents=True)
        user_db.write_bytes(b"new-snapshot")

        def fake_run(cmd, **kwargs):
            user_db.write_bytes(b"new-snapshot")
            return subprocess.CompletedProcess(cmd, 0, "decrypted 1 db", "")

        summarize._DATA_AS_OF_CACHE[self.repo] = (1, "old")
        summarize._DECRYPTED_AT_CACHE[self.repo] = (1, "old")

        with mock.patch.object(summarize, "subprocess", create=True) as sp:
            sp.run.side_effect = fake_run
            result = summarize.refresh_decryption(self.repo)

        self.assertTrue(result["refreshed"])
        self.assertEqual(result["error"], None)
        self.assertEqual(
            (Path(self.repo) / "decrypted" / DB_REL).read_bytes(), b"new-snapshot"
        )
        self.assertNotIn(self.repo, summarize._DATA_AS_OF_CACHE)
        self.assertNotIn(self.repo, summarize._DECRYPTED_AT_CACHE)
        self.assertIn("decrypt_all.py", sp.run.call_args.args[0][-1])

    def test_refresh_failure_does_not_sync_or_mark_refreshed(self):
        user_db = Path(self.repo) / "decrypted_user" / DB_REL
        user_db.parent.mkdir(parents=True)
        user_db.write_bytes(b"new-snapshot")

        with mock.patch.object(
            summarize, "subprocess", create=True
        ) as sp:
            sp.run.return_value = subprocess.CompletedProcess([], 1, "", "decrypt failed")
            result = summarize.refresh_decryption(self.repo)

        self.assertFalse(result["refreshed"])
        self.assertIn("decrypt failed", result["error"])
        self.assertFalse((Path(self.repo) / "decrypted" / DB_REL).exists())


class MainRefreshTest(unittest.TestCase):
    def setUp(self):
        self.repo = os.path.abspath(tempfile.mkdtemp())
        self.refresh_mock = mock.Mock(return_value={
            "refreshed": True, "stdout": "ok", "stderr": "",
            "synced_from": None, "error": None,
        })
        image_module = mock.Mock()
        image_module.enrich_payload.return_value = {"attached": 0, "warning": None}
        self.image_module = image_module
        patchers = [
            mock.patch.object(summarize, "freshness", return_value=_fresh()),
            mock.patch.object(summarize, "check_key", return_value={"key_valid": True}),
            mock.patch.object(summarize, "decryption_gate", return_value=None),
            mock.patch.object(summarize, "load_query", return_value=FakeQuery()),
            mock.patch.object(summarize, "is_valid_repo", return_value=True),
            mock.patch.object(summarize, "refresh_decryption", self.refresh_mock, create=True),
            mock.patch.object(summarize, "_image_module", return_value=image_module, create=True),
        ]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)

    def _run(self, *extra):
        argv = ["summarize.py", "--mode", "mine", "--days", "1", "--repo", self.repo]
        argv.extend(extra)
        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), redirect_stdout(out):
            try:
                summarize.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        return code, json.loads(out.getvalue())

    def test_explicit_refresh_returns_newly_decrypted_messages(self):
        code, env = self._run("--refresh")

        self.assertEqual(code, 0)
        self.assertEqual(env["status"], "ok")
        self.assertIn("刚解密出来的最新消息", json.dumps(env, ensure_ascii=False))
        self.assertTrue(env["data"]["refresh"]["refreshed"])
        self.refresh_mock.assert_called_once_with(self.repo)

    def test_default_read_does_not_run_refresh(self):
        code, env = self._run()

        self.assertEqual(code, 0)
        self.assertEqual(env["status"], "ok")
        self.assertIn("刚解密出来的最新消息", json.dumps(env, ensure_ascii=False))
        self.assertNotIn("refresh", env["data"])
        self.refresh_mock.assert_not_called()

    def test_read_enriches_image_records(self):
        code, env = self._run()

        self.assertEqual(code, 0)
        self.assertIn("image_records", env["data"])
        self.image_module.enrich_payload.assert_called_once()

    def test_explicit_refresh_with_invalid_key_is_blocked(self):
        with mock.patch.object(
            summarize, "check_key", return_value={"key_valid": False, "reason": "key rotated"}
        ):
            code, env = self._run("--refresh")

        self.assertEqual(code, 3)
        self.assertEqual(env["status"], "blocked")
        self.refresh_mock.assert_not_called()

    def test_refresh_on_check_mode_is_rejected(self):
        out = io.StringIO()
        argv = ["summarize.py", "--mode", "check", "--refresh", "--repo", self.repo]
        with mock.patch.object(sys, "argv", argv), redirect_stdout(out):
            try:
                summarize.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        env = json.loads(out.getvalue())

        self.assertEqual(code, 2)
        self.assertEqual(env["status"], "error")
        self.assertIn("--refresh", env["data"]["error"])
        self.refresh_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
