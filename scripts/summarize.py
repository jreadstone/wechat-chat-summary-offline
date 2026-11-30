#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
wechat-chat-summary-offline 核心脚本。

读取用户本机已解密的微信聊天数据库, 统一输出 JSON 信封:
  --mode check : 体检仓库/密钥/解密数据时效, 不读聊天内容
  --mode mine  : 汇总"与我有关"的聊天(我发出的 + 提及我的)
  --mode chat  : 仅指定对话(群/联系人)范围内读取
  --refresh    : 用户明确要求最新记录时, 读取前重新解密并同步快照, 返回最新结果

依赖: 用户自行安装 sqwu/wechat-decrypt 并完成解密 (见 SKILL.md / references/install.md)。
本脚本不含任何账号、路径或联系人硬编码; 运行时数据仅来自用户本机。
"""
import sys
import os
import re
import json
import glob
import time
import sqlite3
import argparse
import shutil
import subprocess
from pathlib import Path
from datetime import datetime, timedelta
from importlib import util as _ilu

SKILL_NAME = "wechat-chat-summary-offline"
SKILL_VERSION = "2.0.0"

# 解密快照超过该秒数即需重新解密; 严格大于才触发, 等于不触发。
STALE_THRESHOLD_SECONDS = 15 * 60
DECRYPT_SCRIPT_REL = os.path.join("scripts", "windows", "decrypt_all.py")
DEFAULT_TIME_RANGE = "近2天"

_DATA_AS_OF_CACHE = {}
_DECRYPTED_AT_CACHE = {}
_IMAGE_MODULE_CACHE = None


def _expand(path):
    return os.path.abspath(os.path.expanduser(path)) if path else None


def _raw_db_patterns(filename):
    """生成微信原始加密库的搜索模式; 全部来自环境变量或通用默认位置。"""
    patterns = []
    data_dir = _expand(os.environ.get("WECHAT_DATA_DIR"))
    if data_dir:
        patterns.extend([
            os.path.join(data_dir, "message", filename),
            os.path.join(data_dir, "db_storage", "message", filename),
            os.path.join(data_dir, "*", "db_storage", "message", filename),
        ])
    roots = []
    env_root = os.environ.get("WECHAT_DATA_ROOT")
    if env_root:
        roots.append(_expand(env_root))
    roots.append(_expand("~/Documents/xwechat_files"))
    for root in roots:
        patterns.extend([
            os.path.join(root, "*", "db_storage", "message", filename),
            os.path.join(root, "db_storage", "message", filename),
        ])
    return list(dict.fromkeys(patterns))


def load_query(repo):
    """加载 wechat-decrypt 的 query 模块, 复用其 import 链与 db/contacts 依赖。"""
    repo = os.path.abspath(repo)
    common = os.path.join(repo, "scripts", "common")
    for p in (repo, common):
        if p not in sys.path:
            sys.path.insert(0, p)
    qp = os.path.join(common, "query.py")
    if not os.path.exists(qp):
        raise FileNotFoundError(
            "找不到 {}, 请确认 --repo 指向正确的 wechat-decrypt 仓库".format(qp)
        )
    spec = _ilu.spec_from_file_location("wd_query", qp)
    mod = _ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def is_valid_repo(repo):
    return bool(repo) and os.path.isfile(
        os.path.join(repo, "scripts", "common", "query.py")
    )


def _candidate_repos():
    """按显式配置 > 当前目录 > 常见目录的顺序枚举候选仓库。"""
    seen = set()

    def add(p):
        p = _expand(p)
        if not p:
            return
        key = p.lower()
        if key not in seen:
            seen.add(key)
            yield p

    yield from add(os.environ.get("WECHAT_DECRYPT_REPO"))
    yield from add(os.path.join(os.getcwd(), "wechat-decrypt"))

    repo_root = os.environ.get("WECHAT_REPO_ROOT")
    if repo_root:
        root = _expand(repo_root)
        yield from add(os.path.join(root, "wechat-decrypt"))
        for p in sorted(glob.glob(os.path.join(root, "*", "wechat-decrypt"))):
            yield from add(p)

    bases = [os.path.dirname(os.getcwd()), _expand("~/Documents"), _expand("~")]
    for base in bases:
        for pattern in ("wechat-decrypt", "*/wechat-decrypt", "*/*/wechat-decrypt"):
            for p in sorted(glob.glob(os.path.join(base, pattern))):
                yield from add(p)


def find_repo():
    """按解密数据新鲜度自动选择可用的 wechat-decrypt 仓库。"""
    best = None
    best_score = -1
    for repo in _candidate_repos():
        if not is_valid_repo(repo):
            continue
        dbs = glob.glob(
            os.path.join(repo, "decrypted", "**", "message", "message_*.db"),
            recursive=True,
        )
        score = max((os.path.getmtime(p) for p in dbs), default=0)
        if score > best_score:
            best, best_score = repo, score
    return best


def data_as_of(repo):
    """返回解密库最新消息时间 (epoch, 文本时间); 失败时返回 (0, '')。"""
    repo = os.path.abspath(repo)
    if repo in _DATA_AS_OF_CACHE:
        return _DATA_AS_OF_CACHE[repo]
    newest = 0
    for p in glob.glob(
        os.path.join(repo, "decrypted", "**", "message", "message_*.db"),
        recursive=True,
    ):
        try:
            mtime = os.path.getmtime(p)
            if mtime > newest:
                newest = mtime  # 退化兜底: 至少反映解密产物时间
            con = sqlite3.connect(Path(p).as_uri() + "?mode=ro", uri=True, timeout=2)
            try:
                tables = [r[0] for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Msg_%'"
                )]
                for t in tables:
                    row = con.execute(
                        'SELECT max(create_time) FROM "{}"'.format(t.replace('"', '""'))
                    ).fetchone()
                    if row and row[0] and row[0] > newest:
                        newest = row[0]
            finally:
                con.close()
        except Exception:
            continue
    result = (
        newest,
        datetime.fromtimestamp(newest).strftime("%Y-%m-%d %H:%M:%S") if newest else "",
    )
    _DATA_AS_OF_CACHE[repo] = result
    return result


def decrypted_at(repo):
    """返回解密快照的生成时间 (取最新 message_*.db 的 mtime); 失败返回 (0, '')。

    这是"解密时间"，与库内最新消息时间 data_as_of 分开: 快照可能是刚生成的，
    但内容截止到几天前；刷新判断必须基于前者，内容提示基于后者。
    """
    repo = os.path.abspath(repo)
    if repo in _DECRYPTED_AT_CACHE:
        return _DECRYPTED_AT_CACHE[repo]
    newest = 0
    for p in glob.glob(
        os.path.join(repo, "decrypted", "**", "message", "message_*.db"),
        recursive=True,
    ):
        try:
            mtime = os.path.getmtime(p)
            if mtime > newest:
                newest = mtime
        except OSError:
            continue
    result = (
        newest,
        datetime.fromtimestamp(newest).strftime("%Y-%m-%d %H:%M:%S") if newest else "",
    )
    _DECRYPTED_AT_CACHE[repo] = result
    return result


def freshness(repo):
    """计算快照时效: 解密时间差(秒) 与是否需重新解密。

    边界: 只有 decrypt_age_seconds 严格大于 STALE_THRESHOLD_SECONDS 才需刷新;
    等于阈值视为未超阈值; 时钟回拨(解密时间在未来)只警告不刷新, 避免死循环。
    """
    if not repo:
        return {
            "data_as_of": None,
            "stale_days": None,
            "decrypted_at": None,
            "decrypt_age_seconds": None,
            "refresh_needed": False,
            "refresh_reason": "missing",
            "clock_skew": False,
            "warning": "未找到解密仓库；先运行 --mode preflight 查看如何定位或补齐。",
        }

    ts, iso = data_as_of(repo)
    dec_ts, dec_iso = decrypted_at(repo)
    stale_days = max(0, int((time.time() - ts) // 86400)) if ts else None
    warning = None
    refresh_needed = False
    refresh_reason = "fresh"
    clock_skew = False
    decrypt_age_seconds = None

    if not dec_ts:
        refresh_reason = "missing"
        warning = "未找到解密后的聊天库；请先完成解密（见 SKILL.md / references/install.md）。"
    else:
        delta = time.time() - dec_ts
        if delta < 0:
            clock_skew = True
            refresh_reason = "clock_skew"
            warning = (
                "解密快照时间 {} 晚于当前系统时间，疑似时钟回拨或跨时区拷贝，"
                "未触发重新解密；请核对系统时间后再判断。"
            ).format(dec_iso)
        else:
            decrypt_age_seconds = int(delta)
            if decrypt_age_seconds > STALE_THRESHOLD_SECONDS:
                refresh_needed = True
                refresh_reason = "stale"
                warning = (
                    "解密快照生成于 {}，距今 {} 秒，已超过 15 分钟阈值；"
                    "当前读到的是旧数据，请先按 SKILL.md 重新解密后再读取。"
                ).format(dec_iso, decrypt_age_seconds)
            elif stale_days is not None and stale_days >= 2:
                warning = (
                    "解密库最新消息停在 {}，已 {} 天未更新；快照本身未超 15 分钟阈值，"
                    "但内容截止较早，摘要需标注数据截止时间。"
                ).format(iso, stale_days)

    return {
        "data_as_of": iso or None,
        "stale_days": stale_days,
        "decrypted_at": dec_iso or None,
        "decrypt_age_seconds": decrypt_age_seconds,
        "refresh_needed": refresh_needed,
        "refresh_reason": refresh_reason,
        "clock_skew": clock_skew,
        "warning": warning,
    }


def check_key(repo):
    """用保存的 raw key 试解原始库第 1 页首块, 判断密钥是否已轮换。"""
    key_path = os.path.join(repo, "key_windows.txt")
    info = {"key_file": key_path, "key_valid": False, "verified_against": None}
    if not os.path.isfile(key_path):
        info["reason"] = "key_windows.txt 不存在"
        return info
    try:
        raw = bytes.fromhex(open(key_path, encoding="ascii").read().strip())
        if len(raw) != 32:
            info["reason"] = "key 长度不是 32 字节"
            return info
    except Exception as exc:
        info["reason"] = "key 文件损坏: {}".format(exc)
        return info

    common = os.path.join(repo, "scripts", "common")
    if common not in sys.path:
        sys.path.insert(0, common)
    try:
        from crypto_backend import aes_cbc_decrypt
    except Exception as exc:
        info["reason"] = "无法加载解密后端: {}".format(exc)
        return info

    import hashlib
    dbs = []
    for pat in _raw_db_patterns("message_0.db"):
        dbs.extend(glob.glob(pat))
    dbs = list(dict.fromkeys(dbs))
    info["raw_db_count"] = len(dbs)
    for p in dbs:
        try:
            with open(p, "rb") as f:
                page1 = f.read(4096)
            salt, iv, ct = page1[:16], page1[4016:4032], page1[16:32]
            enc = hashlib.pbkdf2_hmac("sha512", raw, salt, 256000, 32)
            pt = aes_cbc_decrypt(enc, iv, ct)
            if (pt[0] == 0x10 and pt[1] == 0x00 and pt[4] == 0x50
                    and pt[5] == 0x40 and pt[7] == 0x20):
                info["key_valid"] = True
                info["verified_against"] = p
                return info
        except Exception:
            continue
    info["reason"] = "保存的 key 解不开当前原始库，密钥可能已轮换"
    return info


def decryption_gate(repo, fresh, allow_stale=False):
    """读取聊天前的硬闸: 解密不健康就阻断。allow_stale 仅豁免数据过期。"""
    issues = []
    key = None
    if not is_valid_repo(repo):
        issues.append("找不到可用的 wechat-decrypt 仓库")
    if not fresh.get("data_as_of"):
        issues.append("未找到解密后的聊天库快照")
    else:
        key = check_key(repo)
        if not key.get("key_valid"):
            issues.append("保存的密钥已失效: {}".format(key.get("reason") or "解不开当前原始库"))
        if not allow_stale and fresh.get("refresh_needed"):
            issues.append(
                "解密快照已 {} 秒未更新，超过 15 分钟阈值（生成于 {}）".format(
                    fresh.get("decrypt_age_seconds"), fresh.get("decrypted_at")
                )
            )

    if not issues:
        return None

    if key and not key.get("key_valid"):
        action = (
            "以管理员权限运行仓库的密钥提取脚本重新提取密钥（会关闭微信，"
            "需用户从桌面重启微信并扫码），再运行 decrypt_all.py 解密并同步到 decrypted/，"
            "最后重跑 --mode check。"
        )
    elif not fresh.get("data_as_of"):
        action = "先完成解密：以管理员权限运行密钥提取脚本，按提示重启微信并扫码。"
    else:
        action = (
            "密钥仍有效，直接运行 decrypt_all.py 重新解密，"
            "把 decrypted_user 同步到 decrypted/ 并降完整性标签，再重跑 --mode check。"
        )
    return {
        "blocked": True,
        "error": "解密状态异常，已暂停读取聊天记录；请先修复解密问题，再处理原需求。",
        "issues": issues,
        "key": key,
        "freshness": fresh,
        "action": action,
        "override": "仅快照超阈值可显式加 --allow-stale 读历史记录；密钥失效/库缺失无法绕过。",
    }


def _sync_decrypted(src, dst):
    """把 decrypted_user/ 内容覆盖同步到 decrypted/，保留目录结构。"""
    for root, _, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(target, exist_ok=True)
        for name in files:
            shutil.copy2(os.path.join(root, name), os.path.join(target, name))


def refresh_decryption(repo):
    """显式请求最新记录时重新解密并同步快照；失败返回 error，不读旧库。"""
    repo = os.path.abspath(repo) if repo else None
    result = {
        "refreshed": False, "repo": repo, "script": None,
        "stdout": "", "stderr": "", "synced_from": None, "error": None,
    }
    if not is_valid_repo(repo):
        result["error"] = "找不到可用的 wechat-decrypt 仓库"
        return result

    script = os.path.join(repo, DECRYPT_SCRIPT_REL)
    result["script"] = script
    if not os.path.isfile(script):
        result["error"] = "找不到解密脚本 {}".format(script)
        return result

    try:
        proc = subprocess.run(
            [sys.executable, script], cwd=repo, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=600,
        )
    except Exception as exc:
        result["error"] = "重新解密执行失败: {}".format(exc)
        return result
    result["stdout"] = proc.stdout or ""
    result["stderr"] = proc.stderr or ""
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[:500]
        result["error"] = "decrypt_all.py 退出码 {}；{}".format(proc.returncode, detail)
        return result

    user_dir = os.path.join(repo, "decrypted_user")
    dec_dir = os.path.join(repo, "decrypted")
    if os.path.isdir(user_dir):
        try:
            _sync_decrypted(user_dir, dec_dir)
            result["synced_from"] = user_dir
        except OSError as exc:
            result["error"] = "同步 decrypted_user 到 decrypted 失败: {}".format(exc)
            return result
    if not glob.glob(os.path.join(dec_dir, "**", "message", "message_*.db"), recursive=True):
        result["error"] = "重新解密后未找到 decrypted/ 下的聊天库"
        return result

    _DATA_AS_OF_CACHE.pop(repo, None)
    _DECRYPTED_AT_CACHE.pop(repo, None)
    result["refreshed"] = True
    return result


def my_aliases(q):
    """返回用于识别"提及我"的称呼列表; 可用 WECHAT_MY_NAMES 补充别名。"""
    aliases = []
    try:
        wxid = q.db.get_my_wxid()
        name = q.contacts.resolve_contact_name(wxid)
        if name:
            aliases.append(name)
    except Exception:
        pass
    for name in os.environ.get("WECHAT_MY_NAMES", "").split(","):
        name = name.strip()
        if name and name not in aliases:
            aliases.append(name)
    return aliases


def mode_preflight(repo):
    """首次使用预检：自动发现路径与解密状态，并对缺失项给出精确指引。"""
    candidates = [p for p in _candidate_repos() if is_valid_repo(p)]
    fresh = freshness(repo)
    key = check_key(repo) if is_valid_repo(repo) else {
        "key_file": os.path.join(repo, "key_windows.txt") if repo else None,
        "key_valid": False,
        "reason": "仓库未就绪，暂无法检查密钥",
    }

    decrypted = []
    if repo:
        decrypted = glob.glob(
            os.path.join(repo, "decrypted", "**", "message", "message_*.db"),
            recursive=True,
        )

    roots = []
    env_root = os.environ.get("WECHAT_DATA_ROOT")
    if env_root:
        roots.append(_expand(env_root))
    roots.append(_expand("~/Documents/xwechat_files"))
    data_dirs = []
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        found = sorted(glob.glob(os.path.join(root, "*", "db_storage")))
        found += sorted(glob.glob(os.path.join(root, "db_storage")))
        for p in found:
            if p not in data_dirs:
                data_dirs.append(p)

    missing = []
    if not candidates:
        missing.append({
            "item": "wechat-decrypt 仓库",
            "how_to_find": "回忆下载/克隆 wechat-decrypt 的目录；也可在常用盘符搜索 scripts/common/query.py。找到后设置 WECHAT_DECRYPT_REPO=<仓库根目录>，或调用时传 --repo=<仓库根目录>。",
        })
    if not data_dirs:
        missing.append({
            "item": "微信数据目录",
            "how_to_find": "打开微信 → 设置 → 文件管理 → 文件存储位置，复制该路径；默认通常是 ~/Documents/xwechat_files。设置 WECHAT_DATA_ROOT=<xwechat_files 所在父目录>，或直接设置 WECHAT_DATA_DIR=<账号目录或 db_storage 目录>。",
        })
    if not decrypted:
        missing.append({
            "item": "解密库快照",
            "how_to_find": "在仓库目录以管理员权限运行 scripts/windows/decrypt_all.py；若输出在 decrypted_user/，把内容同步到 decrypted/ 后再重跑预检。",
        })
    if not key.get("key_valid"):
        missing.append({
            "item": "微信 raw key",
            "how_to_find": "以管理员权限运行仓库的密钥提取脚本，按提示从桌面会话重启微信并扫码；AI 不能代扫码。完成后重跑 --mode preflight。",
        })

    aliases = []
    if is_valid_repo(repo):
        try:
            aliases = my_aliases(load_query(repo))
        except Exception:
            aliases = []
    if len(aliases) <= 1 and not os.environ.get("WECHAT_MY_NAMES"):
        missing.append({
            "item": "群内别名（可选）",
            "how_to_find": "若摘要中漏掉“提及我”的消息，设置 WECHAT_MY_NAMES=群内称呼1,称呼2。微信昵称与群内 @称呼 常不一致。",
        })

    blocking = {"wechat-decrypt 仓库", "微信数据目录", "解密库快照", "微信 raw key"}
    ready = not any(m["item"] in blocking for m in missing)
    return {
        "mode": "preflight",
        "repo": repo,
        "repo_candidates": candidates,
        "data_dirs": data_dirs,
        "decrypted_db_count": len(decrypted),
        "key": key,
        "freshness": fresh,
        "aliases": aliases,
        "ready": ready,
        "missing": missing,
        "gateway_config": "未检查：仅在明确要求 AIPDD 能力时检查",
        "next_action": "全部就绪后运行 --mode check 复核，再执行 mine/chat。" if ready else "按 missing 列表补齐后重跑 --mode preflight。",
    }


def mode_check(repo, fresh):
    key = check_key(repo)
    dbs = []
    for pat in _raw_db_patterns("message_*.db"):
        dbs.extend(glob.glob(pat))
    dbs = list(dict.fromkeys(dbs))
    raw_mtime = max((os.path.getmtime(p) for p in dbs), default=0)

    if not fresh["data_as_of"]:
        action = "先完成解密：以管理员权限运行密钥提取脚本，按提示重启微信并扫码。"
    elif not key["key_valid"]:
        action = "密钥已轮换：重新提取密钥，再运行 decrypt_all.py 解密并同步到 decrypted/。"
    elif fresh.get("refresh_needed"):
        action = "密钥仍有效：直接运行 decrypt_all.py 重新解密，并把 decrypted_user 同步到 decrypted/；每个读取请求只做一次。"
    else:
        action = "状态正常，可直接读取聊天记录。"

    return {
        "mode": "check",
        "repo": repo,
        "repo_ok": is_valid_repo(repo),
        "key": key,
        "raw_db_mtime": datetime.fromtimestamp(raw_mtime).strftime("%Y-%m-%d %H:%M:%S") if raw_mtime else None,
        "freshness": fresh,
        "action": action,
    }


def mode_mine(q, days):
    """汇总近 N 天内"与我有关"的全部聊天。"""
    aliases = my_aliases(q)
    data = q.recent(days=days, limit=50000)
    convs = []
    for conv in data.get("conversations", []):
        related = []
        for m in conv.get("messages", []):
            role = None
            if m.get("direction") == "[我]":
                role = "我发出"
            elif any(a and a in (m.get("content") or "") for a in aliases):
                role = "提及我"
            if role:
                related.append({
                    "role": role,
                    "time": m.get("time"),
                    "type": m.get("type"),
                    "content": m.get("content"),
                })
        if related:
            convs.append({
                "display": conv.get("display"),
                "wxid": conv.get("wxid"),
                "count": len(related),
                "messages": related,
            })
    convs.sort(key=lambda c: c["count"], reverse=True)
    return {
        "mode": "mine",
        "days": days,
        "aliases": aliases,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "conversations": convs,
    }


def mode_chat(q, contact, days, limit):
    """仅指定对话范围内读取。"""
    res = q.read_chat(contact, limit=limit, days=days)
    if res.get("error"):
        return {"mode": "chat", "error": res.get("error"), "candidates": res.get("candidates", [])}
    return {
        "mode": "chat",
        "contact": contact,
        "days": days,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "result": res,
    }


def _envelope(payload, fresh, status="ok"):
    """统一 JSON 信封; 所有模式共用同一外层字段。"""
    p = dict(payload)
    mode = p.pop("mode", None)
    data = {k: v for k, v in p.items() if k not in ("freshness", "warning")}
    return {
        "skill": SKILL_NAME,
        "version": SKILL_VERSION,
        "status": status,
        "mode": mode,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "data": data,
        "freshness": fresh,
        "warning": fresh.get("warning"),
    }


def _print_envelope(env):
    print(json.dumps(env, ensure_ascii=False, indent=2, default=str))


def resolve_time_range(text=None, now=None):
    """把用户明确的时间范围短语解析为半开区间 [start, end)。"""
    now = now or datetime.now()
    phrase = (text or "").strip() or DEFAULT_TIME_RANGE
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if phrase == "今天":
        return {"label": phrase, "days": 1, "start": today, "end": now}
    if phrase == "昨天":
        return {
            "label": phrase, "days": 2,
            "start": today - timedelta(days=1), "end": today,
        }
    m = re.fullmatch(r"近(\d+)天", phrase)
    if m:
        days = int(m.group(1))
        if days < 1:
            raise ValueError("天数必须大于 0")
        return {
            "label": phrase, "days": days,
            "start": today - timedelta(days=days - 1), "end": now,
        }
    if phrase in ("近一个月", "最近一个月", "一个月"):
        return {
            "label": "近一个月", "days": 30,
            "start": today - timedelta(days=29), "end": now,
        }
    raise ValueError(
        "无法识别的时间范围：{}；支持 今天 / 昨天 / 近N天 / 近一个月".format(phrase)
    )


def _message_time(value):
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value)
    if isinstance(value, str):
        for fmt in (
            "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
        ):
            try:
                return datetime.strptime(value[:19], fmt)
            except ValueError:
                continue
    return None


def filter_messages_by_range(messages, window):
    """只保留落在时间窗内的消息；无时间的消息保留，避免误删。"""
    kept = []
    for message in messages or []:
        ts = _message_time(message.get("time"))
        if ts is None or window["start"] <= ts < window["end"]:
            kept.append(message)
    return kept


def filter_payload_by_range(payload, window):
    for conv in payload.get("conversations", []) or []:
        messages = conv.get("messages")
        if isinstance(messages, list):
            conv["messages"] = filter_messages_by_range(messages, window)
            if "count" in conv:
                conv["count"] = len(conv["messages"])
    result = payload.get("result") or {}
    if isinstance(result.get("messages"), list):
        result["messages"] = filter_messages_by_range(result["messages"], window)
    return payload


def _image_module():
    global _IMAGE_MODULE_CACHE
    if _IMAGE_MODULE_CACHE is None:
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "image_records.py"
        )
        spec = _ilu.spec_from_file_location("wechat_image_records", path)
        module = _ilu.module_from_spec(spec)
        spec.loader.exec_module(module)
        _IMAGE_MODULE_CACHE = module
    return _IMAGE_MODULE_CACHE


def main():
    ap = argparse.ArgumentParser(description="微信聊天记录读取与总结（统一 JSON 输出）")
    ap.add_argument("--repo", help="wechat-decrypt 仓库路径；省略时自动定位")
    ap.add_argument("--mode", required=True, choices=["preflight", "mine", "chat", "check"])
    ap.add_argument("--contact", help="mode=chat 时的对话名/关键词")
    ap.add_argument("--days", type=int, help="显式天数；未指定 --range 时生效，缺省为近2天")
    ap.add_argument("--range", help="明确时间范围：今天 / 昨天 / 近N天 / 近一个月")
    ap.add_argument("--limit", type=int, default=400)
    ap.add_argument("--json", action="store_true", help="兼容参数；本脚本始终输出统一 JSON 信封")
    ap.add_argument("--allow-stale", action="store_true",
                    help="仅显式读历史记录时豁免数据过期；不能绕过密钥失效或库缺失")
    ap.add_argument("--refresh", action="store_true",
                    help="用户明确要求最新聊天记录时：读取前重新解密并同步快照，返回最新解密结果")
    a = ap.parse_args()

    try:
        range_text = a.range or ("近{}天".format(a.days) if a.days is not None else None)
        time_window = resolve_time_range(range_text)
    except ValueError as exc:
        _print_envelope(_envelope({
            "mode": a.mode, "error": str(exc),
        }, freshness(None), status="error"))
        sys.exit(2)

    repo = _expand(a.repo) if a.repo else find_repo()
    if a.refresh and a.mode not in ("mine", "chat"):
        _print_envelope(_envelope({
            "mode": a.mode,
            "error": "--refresh 仅用于 mine/chat 读取；check/preflight 不会重新解密。",
        }, freshness(repo), status="error"))
        sys.exit(2)

    refresh_info = None
    if a.refresh and a.mode in ("mine", "chat"):
        key = check_key(repo) if is_valid_repo(repo) else {
            "key_valid": False, "reason": "仓库不可用",
        }
        if not key.get("key_valid"):
            _print_envelope(_envelope({
                "mode": a.mode,
                "error": "密钥无效，禁止自动重新解密；请先重新提取密钥并扫码。",
                "key": key,
                "action": "以管理员权限运行密钥提取脚本并扫码，再显式请求最新记录。",
                "refresh": {"refreshed": False, "error": "key_invalid"},
            }, freshness(repo), status="blocked"))
            sys.exit(3)
        refresh_info = refresh_decryption(repo)
        if not refresh_info.get("refreshed"):
            _print_envelope(_envelope({
                "mode": a.mode,
                "error": "重新解密失败，已停止读取；不会用旧快照冒充最新结果。",
                "refresh": refresh_info,
            }, freshness(repo), status="blocked"))
            sys.exit(3)
    fresh = freshness(repo)

    if a.mode == "preflight":
        _print_envelope(_envelope(mode_preflight(repo), fresh))
        return

    if a.mode == "check":
        if not is_valid_repo(repo):
            _print_envelope(_envelope({
                "mode": "check",
                "error": "找不到可用的 wechat-decrypt 仓库",
                "hint": "用 --repo 明确指定，或设置环境变量 WECHAT_DECRYPT_REPO",
            }, fresh, status="error"))
            sys.exit(2)
        _print_envelope(_envelope(mode_check(repo, fresh), fresh))
        return

    blocked = decryption_gate(
        repo, fresh, allow_stale=a.allow_stale and not a.refresh
    )
    if blocked:
        blocked["mode"] = "read"
        _print_envelope(_envelope(blocked, fresh, status="blocked"))
        sys.exit(3)

    if a.mode == "mine":
        out = mode_mine(load_query(repo), time_window["days"])
    else:
        if not a.contact:
            _print_envelope(_envelope({
                "mode": "chat", "error": "mode=chat 必须指定 --contact",
            }, fresh, status="error"))
            sys.exit(2)
        out = mode_chat(load_query(repo), a.contact, time_window["days"], a.limit)
        if out.get("error"):
            _print_envelope(_envelope(out, fresh, status="error"))
            sys.exit(2)

    out = filter_payload_by_range(out, time_window)
    out["time_range"] = {
        "label": time_window["label"],
        "days": time_window["days"],
        "start": time_window["start"].strftime("%Y-%m-%d %H:%M:%S"),
        "end": time_window["end"].strftime("%Y-%m-%d %H:%M:%S"),
    }
    out["image_records"] = _image_module().enrich_payload(
        out, days=time_window["days"]
    )

    if refresh_info is not None:
        out["refresh"] = refresh_info
    _print_envelope(_envelope(out, fresh))


if __name__ == "__main__":
    main()
