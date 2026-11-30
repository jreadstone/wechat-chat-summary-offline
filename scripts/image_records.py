#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信聊天图片型记录的本地获取与关联。

本模块不保存任何账号标识或固定密钥：code 从本机 statistic 文件名发现，
账号目录从微信数据根目录发现，AES/XOR key 由运行时派生并用本地样本验证，
结果只固化到用户级本地目录（默认 %APPDATA%/wechat-chat-summary-offline）。
"""
import glob
import hashlib
import json
import os
import re
import stat
import subprocess
import time
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 1
STATE_FILENAME = "image_state.json"
DEFAULT_TOLERANCE_SECONDS = 120
MAGICS = (
    (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG", "png"),
    (b"GIF8", "gif"),
    (b"RIFF", "webp"),
    (b"wxgf", "wxgf"),
    (b"II*\x00", "tiff"),
)
IMAGE_TYPE_HINTS = ("image", "图片", "[图片]", "image/gif")


class ImageRecordsError(Exception):
    """图片记录获取失败；调用方应降级为占位而不中断聊天读取。"""


def _default_state_dir():
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~/AppData/Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "wechat-chat-summary-offline")


def _default_data_root():
    return os.environ.get("WECHAT_DATA_ROOT") or os.path.expanduser(
        "~/Documents/xwechat_files"
    )


def _aes_ecb_decrypt(block, key):
    """默认 AES-128-ECB 解密提供者；测试可注入等价实现。"""
    try:
        from Crypto.Cipher import AES
    except ImportError as exc:
        raise ImageRecordsError(
            "缺少 pycryptodome：请在 wechat-decrypt 的 venv 中运行技能，"
            "或安装 pycryptodome 后再获取图片记录。"
        ) from exc
    return AES.new(key, AES.MODE_ECB).decrypt(block)


def _key_bytes(state):
    raw = state.get("aes_key") or ""
    if state.get("aes_key_encoding") == "hex":
        return bytes.fromhex(raw)
    return raw.encode("ascii")


def detect_magic(buf):
    for magic, ext in MAGICS:
        if buf.startswith(magic):
            return ext
    return None


def decrypt_dat(data, aes_key, xor_key, aes_decrypt=None):
    """解密微信图片 .dat；返回 (明文, 扩展名) 或 (None, None)。"""
    decrypt = aes_decrypt or _aes_ecb_decrypt
    if data[:4] == b"\x07\x08V2" or data[:4] == b"\x07\x08V1":
        aes_len = int.from_bytes(data[6:10], "little")
        xor_len = int.from_bytes(data[10:14], "little")
        aligned = ((aes_len // 16) + 1) * 16
        if len(data) != 15 + aligned + 16 + xor_len:
            return None, None
        try:
            head = decrypt(data[15:15 + aligned], aes_key)
        except Exception:
            return None, None
        pad = head[-1] if head else 0
        if 1 <= pad <= 16 and head[-pad:] == bytes([pad]) * pad:
            head = head[:-pad]
        mid = data[15 + aligned:len(data) - xor_len]
        tail = bytes(b ^ xor_key for b in data[len(data) - xor_len:])
        plain = head + mid + tail
        ext = detect_magic(plain)
        return (plain, ext) if ext else (None, None)
    for magic, ext in MAGICS:
        k = data[0] ^ magic[0]
        if all(data[i] ^ k == magic[i] for i in range(len(magic))):
            return bytes(b ^ k for b in data), ext
    return None, None


def _discover_code(appdata):
    root = Path(appdata) / "Tencent" / "xwechat" / "net" / "kvcomm"
    found = []
    for path in glob.glob(str(root / "key_*.statistic")):
        m = re.search(r"key_(\d+)_", os.path.basename(path))
        if m:
            found.append(int(m.group(1)))
    return max(found) if found else None


def _discover_account_dir(data_root, preferred=None):
    if preferred and (Path(data_root) / preferred / "msg" / "attach").is_dir():
        return preferred
    dirs = []
    for attach in glob.glob(os.path.join(str(data_root), "*", "msg", "attach")):
        dirs.append((os.path.getmtime(attach), os.path.basename(os.path.dirname(os.path.dirname(attach)))))
    if not dirs:
        raise ImageRecordsError(
            "未在微信数据目录下找到 msg/attach；请检查 WECHAT_DATA_ROOT / WECHAT_DATA_DIR。"
        )
    return max(dirs)[1]


def _normalize_wxid(account_dir):
    return re.sub(r"_[0-9a-fA-F]{4,}$", "", account_dir)


def _sample_paths(data_root, account_dir, limit=8):
    attach = Path(data_root) / account_dir / "msg" / "attach"
    patterns = (
        str(attach / "**" / "Img" / "*_t.dat"),
        str(attach / "**" / "Img" / "*.dat"),
    )
    found = []
    for pattern in patterns:
        for path in sorted(glob.glob(pattern, recursive=True)):
            if path not in found:
                found.append(path)
            if len(found) >= limit:
                return found
    return found


def _candidate_keys(code, wxid):
    variants = list(dict.fromkeys([
        wxid,
        "wxid_" + wxid,
        re.sub(r"^wxid_", "", wxid),
    ]))
    for w in variants:
        for formula in (
            lambda c, x: "{}{}".format(c, x),
            lambda c, x: "{}{}".format(x, c),
            lambda c, x: "{}_{}".format(c, x),
        ):
            digest = hashlib.md5(formula(code, w).encode("utf-8")).hexdigest()
            yield digest[:16].encode("ascii"), code & 0xFF, "derived"
            yield bytes.fromhex(digest[:32]), code & 0xFF, "derived-hex"
    for xor in (0x51, 0x50, 0xC9):
        digest = hashlib.md5("{}{}".format(code, wxid).encode("utf-8")).hexdigest()
        yield digest[:16].encode("ascii"), xor, "fallback-xor"


def _verify_sample(aes_key, xor_key, samples, aes_decrypt=None):
    hits = 0
    for path in samples:
        try:
            with open(path, "rb") as f:
                plain, _ = decrypt_dat(f.read(), aes_key, xor_key, aes_decrypt)
        except OSError:
            continue
        if plain:
            hits += 1
    return hits > 0


def _scan_memory_key(samples, aes_decrypt=None):
    """Windows 只读内存扫描兜底；失败返回 None。"""
    if os.name != "nt" or not samples:
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return None

    class MBI(ctypes.Structure):
        _fields_ = [
            ("BaseAddress", ctypes.c_void_p),
            ("AllocationBase", ctypes.c_void_p),
            ("AllocationProtect", wintypes.DWORD),
            ("_pad1", wintypes.DWORD),
            ("RegionSize", ctypes.c_size_t),
            ("State", wintypes.DWORD),
            ("Protect", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("_pad2", wintypes.DWORD),
        ]

    try:
        with open(samples[0], "rb") as f:
            sample = f.read()[15:31]
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.VirtualQueryEx.restype = ctypes.c_size_t
        k32.VirtualQueryEx.argtypes = [
            wintypes.HANDLE, ctypes.c_ulonglong, ctypes.POINTER(MBI), ctypes.c_size_t
        ]
        k32.ReadProcessMemory.restype = wintypes.BOOL
        k32.ReadProcessMemory.argtypes = [
            wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
        ]
        listing = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Weixin.exe", "/FO", "CSV"],
            capture_output=True, text=True, errors="ignore", timeout=15,
        ).stdout
        pids = [int(m.group(1)) for m in re.finditer(r'"Weixin\.exe","(\d+)"', listing)]
        pattern = re.compile(rb"[0-9a-fA-F]{32}")
        decrypt = aes_decrypt or _aes_ecb_decrypt
        for pid in pids:
            handle = k32.OpenProcess(0x0410, False, pid)
            if not handle:
                continue
            addr, mbi = 0, MBI()
            try:
                while k32.VirtualQueryEx(handle, addr, ctypes.byref(mbi), ctypes.sizeof(mbi)):
                    base = int(mbi.BaseAddress or 0)
                    size = mbi.RegionSize
                    if mbi.State == 0x1000 and mbi.Protect not in (0, 1) and size:
                        buf = ctypes.create_string_buffer(size)
                        got = ctypes.c_size_t()
                        if k32.ReadProcessMemory(handle, ctypes.c_void_p(base), buf, size, ctypes.byref(got)):
                            for m in pattern.finditer(buf.raw[:got.value]):
                                try:
                                    key = bytes.fromhex(m.group().decode("ascii"))
                                    if detect_magic(decrypt(sample, key)):
                                        return key
                                except Exception:
                                    continue
                    addr = base + size
            finally:
                k32.CloseHandle(handle)
    except Exception:
        return None
    return None


def _derive_state(data_root, appdata, aes_decrypt=None):
    code = _discover_code(appdata)
    account_dir = _discover_account_dir(data_root)
    wxid = _normalize_wxid(account_dir)
    samples = _sample_paths(data_root, account_dir)
    if not samples:
        raise ImageRecordsError("未找到图片样本 .dat，无法派生或验证图片密钥。")

    if code:
        for key, xor, _ in _candidate_keys(code, wxid):
            if _verify_sample(key, xor, samples, aes_decrypt):
                return _make_state(code, wxid, key, xor, data_root, account_dir)

    scanned = _scan_memory_key(samples, aes_decrypt)
    if scanned:
        for xor in ((code & 0xFF) if code else 0x51, 0x50, 0xC9):
            if _verify_sample(scanned, xor, samples, aes_decrypt):
                return _make_state(code, wxid, scanned, xor, data_root, account_dir)
    raise ImageRecordsError(
        "未能从本机派生或扫描到有效的图片密钥；请确认微信数据目录包含图片样本。"
    )


def _make_state(code, wxid, key, xor, data_root, account_dir):
    if all(32 <= b < 127 for b in key):
        aes_key, encoding = key.decode("ascii"), "ascii"
    else:
        aes_key, encoding = key.hex(), "hex"
    return {
        "schema_version": SCHEMA_VERSION,
        "code": code,
        "wxid": wxid,
        "aes_key": aes_key,
        "aes_key_encoding": encoding,
        "xor_key": xor,
        "data_root": os.path.abspath(str(data_root)),
        "account_dir": account_dir,
        "verified_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def load_state(state_dir=None):
    path = Path(state_dir or _default_state_dir()) / STATE_FILENAME
    if not path.is_file():
        return None
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if state.get("schema_version") != SCHEMA_VERSION or not state.get("aes_key"):
        return None
    return state


def save_state(state, state_dir=None):
    target = Path(state_dir or _default_state_dir())
    target.mkdir(parents=True, exist_ok=True)
    path = target / STATE_FILENAME
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    return path


def ensure_state(data_root=None, state_dir=None, appdata=None, aes_decrypt=None):
    """返回 (state, meta)；密钥失效时自动重取并覆盖本地状态。"""
    data_root = data_root or _default_data_root()
    state_dir = state_dir or _default_state_dir()
    appdata = appdata or (
        os.environ.get("APPDATA") or os.path.expanduser("~/AppData/Roaming")
    )
    state = load_state(state_dir)
    account_dir = state.get("account_dir") if state else None
    samples = []
    if state:
        try:
            samples = _sample_paths(state["data_root"], account_dir)
            valid = _verify_sample(
                _key_bytes(state), state["xor_key"], samples, aes_decrypt
            )
        except Exception:
            valid = False
        if valid:
            return state, {"source": "valid"}
    new_state = _derive_state(data_root, appdata, aes_decrypt)
    save_state(new_state, state_dir)
    return new_state, {"source": "renewed" if state else "created"}


def _parse_time(value):
    if isinstance(value, datetime):
        return value.timestamp()
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None
    for fmt in (
        "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
    ):
        try:
            return datetime.strptime(value[:19], fmt).timestamp()
        except ValueError:
            continue
    return None


def _is_image_message(message):
    kind = str(message.get("type") or "").lower()
    content = str(message.get("content") or "")
    return any(hint in kind or content.startswith(hint) for hint in IMAGE_TYPE_HINTS)


def _iter_messages(payload):
    for conv in payload.get("conversations", []) or []:
        for message in conv.get("messages", []) or []:
            yield message
    result = payload.get("result") or {}
    for message in result.get("messages", []) or []:
        yield message


def enrich_payload(payload, days=1, state_dir=None, data_root=None,
                   aes_decrypt=None, tolerance_seconds=DEFAULT_TOLERANCE_SECONDS):
    """为图片型消息附带本地解密结果；失败时降级为占位并给出 warning。"""
    info = {"attached": 0, "decrypted": 0, "skipped": 0, "warning": None}
    messages = [m for m in _iter_messages(payload) if _is_image_message(m)]
    if not messages:
        return info

    try:
        state, meta = ensure_state(
            data_root=data_root, state_dir=state_dir, aes_decrypt=aes_decrypt
        )
    except Exception as exc:
        info["warning"] = str(exc)
        return info
    info["state_source"] = meta["source"]

    times = [t for t in (_parse_time(m.get("time")) for m in messages) if t is not None]
    now = time.time()
    start = min(times) - tolerance_seconds if times else now - days * 86400
    end = max(times) + tolerance_seconds if times else now
    attach = Path(state["data_root"]) / state["account_dir"] / "msg" / "attach"
    cache = (Path(state_dir or _default_state_dir()).parent / "images")

    entries = []
    for path in glob.glob(str(attach / "**" / "Img" / "*.dat"), recursive=True):
        mtime = os.path.getmtime(path)
        if not (start <= mtime <= end):
            continue
        try:
            with open(path, "rb") as f:
                plain, ext = decrypt_dat(f.read(), _key_bytes(state), state["xor_key"], aes_decrypt)
        except OSError:
            plain, ext = None, None
        if not plain:
            info["skipped"] += 1
            continue
        rel = Path(os.path.relpath(path, str(attach))).with_suffix("." + ext)
        out = cache / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(plain)
        base = os.path.basename(path)
        entries.append({
            "path": str(out),
            "ext": ext,
            "kind": "_t" if base.endswith("_t.dat") else ("_h" if base.endswith("_h.dat") else "main"),
            "source": os.path.relpath(path, str(attach)),
            "mtime": mtime,
        })
        info["decrypted"] += 1

    used = set()
    for message in messages:
        ts = _parse_time(message.get("time"))
        matched = []
        if ts is not None:
            for idx, entry in enumerate(entries):
                if idx in used:
                    continue
                if abs(entry["mtime"] - ts) <= tolerance_seconds:
                    matched.append({
                        "path": entry["path"], "ext": entry["ext"],
                        "kind": entry["kind"], "source": entry["source"],
                        "mtime": datetime.fromtimestamp(entry["mtime"]).strftime("%Y-%m-%d %H:%M:%S"),
                        "match": "mtime",
                    })
                    used.add(idx)
        if matched:
            message["images"] = matched
            info["attached"] += len(matched)
    return info
