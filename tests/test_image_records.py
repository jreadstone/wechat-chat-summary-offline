#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图片型记录：运行时密钥固化、失效重取与消息关联的测试。"""
import hashlib
import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
_spec = importlib.util.spec_from_file_location(
    "image_records_under_test", SCRIPTS / "image_records.py"
)
image_records = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(image_records)

CODE = 12345678
ACCOUNT_DIR = "acct_ab12"
CONV_HASH = "hash1"


def _dat_bytes(magic=b"\xff\xd8\xff"):
    """构造 V2 结构；测试注入的 AES 提供者为恒等变换。"""
    aligned = 32
    head = magic + b"\x00" * (aligned - len(magic))
    data = bytearray(b"\x07\x08V2" + b"\x00\x00")
    data += (16).to_bytes(4, "little")
    data += (4).to_bytes(4, "little")
    data += b"\x00"
    data += head
    data += b"\x00" * 16
    data += b"\x00" * 4
    return bytes(data)


def _identity_decrypt(data, key):
    return data


def _layout(tmp, state_name="state", app_name="appdata"):
    root = Path(tmp)
    state_dir = root / state_name
    appdata = root / app_name
    kvcomm = appdata / "Tencent" / "xwechat" / "net" / "kvcomm"
    kvcomm.mkdir(parents=True)
    (kvcomm / "key_{}_x.statistic".format(CODE)).write_text("", encoding="utf-8")
    data_root = root / "xwechat_files"
    img = data_root / ACCOUNT_DIR / "msg" / "attach" / CONV_HASH / "2026-11" / "Img"
    img.mkdir(parents=True)
    return root, state_dir, appdata, data_root, img


class EnsureStateTest(unittest.TestCase):
    def test_first_run_derives_key_from_runtime_files_and_persists_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, state_dir, appdata, data_root, img = _layout(tmp)
            dat = img / "sample_t.dat"
            dat.write_bytes(_dat_bytes())
            os.utime(dat, (time.time(), time.time()))

            state, meta = image_records.ensure_state(
                data_root=str(data_root), state_dir=str(state_dir),
                appdata=str(appdata), aes_decrypt=_identity_decrypt,
            )

            self.assertEqual(meta["source"], "created")
            self.assertEqual(state["code"], CODE)
            self.assertEqual(state["wxid"], "acct")
            self.assertEqual(state["xor_key"], CODE & 0xFF)
            expected = hashlib.md5("{}{}".format(CODE, "acct").encode()).hexdigest()[:16]
            self.assertEqual(state["aes_key"], expected)
            saved = json.loads((state_dir / "image_state.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["aes_key"], expected)

    def test_invalid_state_key_is_rederived_and_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, state_dir, appdata, data_root, img = _layout(tmp)
            dat = img / "sample_t.dat"
            dat.write_bytes(_dat_bytes())
            state_dir.mkdir(parents=True)
            stale = {
                "schema_version": 1, "code": CODE, "wxid": "acct",
                "aes_key": "00" * 16, "xor_key": 0,
                "verified_at": "2000-01-01 00:00:00",
            }
            (state_dir / "image_state.json").write_text(
                json.dumps(stale), encoding="utf-8"
            )

            with mock.patch.object(
                image_records, "_verify_sample", side_effect=[False, True]
            ):
                state, meta = image_records.ensure_state(
                    data_root=str(data_root), state_dir=str(state_dir),
                    appdata=str(appdata), aes_decrypt=_identity_decrypt,
                )

            self.assertEqual(meta["source"], "renewed")
            self.assertNotEqual(state["aes_key"], stale["aes_key"])
            saved = json.loads((state_dir / "image_state.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["aes_key"], state["aes_key"])


class EnrichPayloadTest(unittest.TestCase):
    def test_attaches_decrypted_images_by_message_mtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, state_dir, appdata, data_root, img = _layout(tmp)
            now = time.time()
            dat = img / "abc_t.dat"
            dat.write_bytes(_dat_bytes())
            os.utime(dat, (now, now))
            state, _ = image_records.ensure_state(
                data_root=str(data_root), state_dir=str(state_dir),
                appdata=str(appdata), aes_decrypt=_identity_decrypt,
            )
            message_time = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
            payload = {
                "mode": "chat",
                "conversations": [{"messages": [{
                    "time": message_time, "type": "image", "content": "[图片]"
                }]}],
            }

            info = image_records.enrich_payload(
                payload, days=1, state_dir=str(state_dir),
                data_root=str(data_root), aes_decrypt=_identity_decrypt,
            )

            msg = payload["conversations"][0]["messages"][0]
            self.assertEqual(len(msg["images"]), 1)
            self.assertTrue(os.path.isfile(msg["images"][0]["path"]))
            self.assertEqual(msg["images"][0]["kind"], "_t")
            self.assertEqual(info["attached"], 1)

    def test_failure_degrades_without_changing_messages(self):
        payload = {"mode": "mine", "conversations": [{"messages": [{
            "time": "2026-11-30 10:00:00", "type": "image", "content": "[图片]"
        }]}]}
        with mock.patch.object(
            image_records, "ensure_state", side_effect=RuntimeError("no key")
        ):
            info = image_records.enrich_payload(payload, days=1)

        msg = payload["conversations"][0]["messages"][0]
        self.assertNotIn("images", msg)
        self.assertIn("no key", info["warning"])


if __name__ == "__main__":
    unittest.main()
