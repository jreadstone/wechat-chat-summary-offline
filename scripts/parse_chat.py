#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""聊天记录导入归一化：把导出的 txt/md/csv/tsv/json/docx 转为统一消息列表。

输出：
  {文件名}_messages.json   完整统一 schema 数据
  {文件名}_消息列表.md     人读时间线（>500 条截断前 300 条）
  stdout                   统一 JSON 信封（固定字段）

用法：
  python3 <SKILL_DIR>/scripts/parse_chat.py <输入文件> [--out-dir <目录>] [--json]

退出码：0 正常；2 未解析行 >5%（需向用户确认格式）；1 解析失败。
本脚本只处理用户主动提供的本地文件，不联网、不上传。
"""
import argparse
import csv
import html
import json
import os
import re
import sys
import warnings
import zipfile
from datetime import datetime

SKILL_NAME = "wechat-chat-summary-offline"
SKILL_VERSION = "2.0.0"

TS_PATTERNS = [
    re.compile(r"^\[?(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\]?\s+(.*)$"),
    re.compile(r"^\[?(\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\]?\s+(.*)$"),
    re.compile(r"^\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?\s+(.*)$"),
]
TS_FORMATS = [
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M",
    "%m-%d %H:%M:%S", "%m-%d %H:%M", "%m/%d %H:%M:%S", "%m/%d %H:%M",
    "%H:%M:%S", "%H:%M",
]
SYSTEM_MARKERS = [
    "加入了群聊", "邀请你加入了群聊", "邀请你加入群聊", "你已成为新群主",
    "撤回了一条消息", "移出了群聊", "修改群名为", "群公告", "已成为好友",
    "进群方式", "拍了拍",
]


def _parse_time(token):
    raw = (token or "").strip().rstrip("]")
    if not raw:
        return None
    for fmt in TS_FORMATS:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                dt = datetime.strptime(raw, fmt)
            if "%Y" not in fmt:
                dt = dt.replace(year=datetime.now().year)
            return dt.strftime("%Y-%m-%d %H:%M:%S"), ""
        except ValueError:
            continue
    for pat in TS_PATTERNS:
        m = pat.match(raw)
        if not m:
            continue
        tstr, rest = m.group(1), m.group(2)
        for fmt in TS_FORMATS:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", DeprecationWarning)
                    dt = datetime.strptime(tstr, fmt)
                if "%Y" not in fmt:
                    dt = dt.replace(year=datetime.now().year)
                return dt.strftime("%Y-%m-%d %H:%M:%S"), rest
            except ValueError:
                continue
    return None


def _reply_to(content):
    m = re.match(r"^@([\u4e00-\u9fff\w.-]+)", (content or "").strip())
    return m.group(1) if m else ""


def _guess_type(content, prev_link=False):
    c = (content or "").strip()
    if c.startswith(("[图片]", "[表情]", "[动画表情]", "[视频]")):
        return "image", False
    if c.startswith(("[文件]", "[语音]")):
        return "file", False
    if c.startswith("[链接]") or prev_link or c.startswith("链接：") or c.startswith("链接:"):
        return "link", c.startswith("[链接]")
    if any(k in c for k in SYSTEM_MARKERS) or c.startswith("["):
        return "system", False
    return "text", False


def _finalize(msg):
    if msg["type"] == "system":
        return
    if any(k in msg["content"] for k in SYSTEM_MARKERS):
        msg["type"] = "system"
        msg["speaker"] = ""
        return
    msg["type"], _ = _guess_type(msg["content"])


def parse_lines(lines):
    messages, unparsed = [], []
    cur, pending_link = None, False

    def flush():
        nonlocal cur
        if cur is not None:
            messages.append(cur)
            cur = None

    for raw in lines:
        line = raw.rstrip("\n").strip()
        if not line or line.startswith("#") or line in ("---", "***"):
            continue
        parsed = _parse_time(line)
        if parsed:
            tstr, rest = parsed
            flush()
            sep = None
            for candidate in (": ", "："):
                if candidate in rest:
                    sep = candidate
                    break
            if sep:
                speaker, content = rest.split(sep, 1)
                speaker, content = speaker.strip(), content.strip()
            else:
                speaker, content = rest.strip(), ""
            mtype, pending_link = _guess_type(content, pending_link)
            cur = {
                "time": tstr,
                "speaker": speaker,
                "type": mtype,
                "content": content,
                "unparsed": False,
            }
            if content:
                _finalize(cur)
                cur["reply_to"] = _reply_to(cur["content"])
            continue
        if cur is not None:
            if not cur["content"] and cur["speaker"] and cur["type"] == "text":
                cur["content"] = line
            else:
                cur["content"] = (cur["content"] + "\n" + line).strip()
            _finalize(cur)
            cur["reply_to"] = _reply_to(cur["content"])
        else:
            unparsed.append(line)
    flush()
    return messages, unparsed


def parse_text(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        text = f.read()
    return parse_lines(text.splitlines())


def parse_docx(path):
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"</w:p[^>]*>", "\n", xml)
    parts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml, flags=re.S)
    text = html.unescape("".join(parts))
    return parse_lines(text.splitlines())


def parse_csv(path):
    messages, unparsed = [], []
    with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        sep = "\t" if "\t" in sample and "," not in sample else ","
        rows = [r for r in csv.reader(f, delimiter=sep) if any(c.strip() for c in r)]
    if not rows:
        return messages, unparsed
    header = [h.strip().lower() for h in rows[0]]
    has_header = any(k in header for k in ("time", "timestamp", "date", "时间", "speaker", "昵称", "发言人", "content", "内容"))
    idx_time = next((header.index(k) for k in ("time", "timestamp", "date", "ts", "createdat", "时间") if k in header), 0)
    idx_speaker = next((header.index(k) for k in ("speaker", "name", "from", "nickname", "user", "昵称", "发言人") if k in header), 1)
    body = rows[1:] if has_header else rows
    for r in body:
        content = " ".join(c for i, c in enumerate(r) if i not in (idx_time, idx_speaker) and c.strip()).strip()
        t = _parse_time(r[idx_time]) if idx_time < len(r) else None
        msg = {
            "time": t[0] if t else "",
            "speaker": r[idx_speaker].strip() if idx_speaker < len(r) else "",
            "type": "text",
            "content": content,
            "unparsed": False,
        }
        _finalize(msg)
        if msg["type"] == "text":
            msg["reply_to"] = _reply_to(content)
        messages.append(msg)
    return messages, unparsed


def parse_json(path):
    messages, unparsed = [], []
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        data = json.load(f)
    if isinstance(data, dict):
        for key in ("messages", "records", "list", "chats", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            raise ValueError("JSON 对象中未找到消息列表键")
    if not isinstance(data, list):
        raise ValueError("JSON 顶层不是数组")
    for item in data:
        if not isinstance(item, dict):
            unparsed.append(str(item)[:120])
            continue
        low = {str(k).lower(): v for k, v in item.items()}
        tval = next((low[k] for k in ("time", "timestamp", "date", "ts", "createdat", "时间") if k in low), "")
        sval = next((low[k] for k in ("speaker", "name", "from", "nickname", "user", "sender", "昵称", "发言人") if k in low), "")
        cval = next((low[k] for k in ("content", "text", "msg", "message", "body", "raw", "内容", "消息") if k in low), "")
        mt = next((low[k] for k in ("msgtype", "type", "消息类型") if k in low), "text")
        tstr = ""
        if isinstance(tval, (int, float)):
            tstr = datetime.fromtimestamp(tval / 1000 if tval > 1e10 else tval).strftime("%Y-%m-%d %H:%M:%S")
        elif isinstance(tval, str):
            p = _parse_time(tval)
            tstr = p[0] if p else ""
        msg = {
            "time": tstr,
            "speaker": str(sval).strip() if sval else "",
            "type": str(mt).lower() if isinstance(mt, str) else "text",
            "content": str(cval) if cval is not None else "",
            "unparsed": False,
        }
        if msg["type"] == "text":
            msg["reply_to"] = _reply_to(msg["content"])
        messages.append(msg)
    return messages, unparsed


def _envelope(payload, status="ok", warning=None):
    return {
        "skill": SKILL_NAME,
        "version": SKILL_VERSION,
        "status": status,
        "mode": "import",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "data": payload,
        "freshness": {
            "data_as_of": None,
            "stale_days": None,
            "decrypted_at": None,
            "decrypt_age_seconds": None,
            "refresh_needed": False,
            "refresh_reason": None,
            "clock_skew": False,
            "warning": warning,
        },
        "warning": warning,
    }


def main():
    ap = argparse.ArgumentParser(description="聊天记录导入归一化（本地文件，不联网）")
    ap.add_argument("input", help="输入文件 .txt/.md/.csv/.tsv/.json/.docx")
    ap.add_argument("--out-dir", help="输出目录，默认与输入文件同目录")
    ap.add_argument("--json", action="store_true", help="兼容参数；始终输出统一 JSON 信封")
    args = ap.parse_args()

    path = os.path.abspath(args.input)
    if not os.path.isfile(path):
        print(json.dumps(_envelope({"error": "文件不存在: " + path}, status="error"), ensure_ascii=False, indent=2))
        return 1
    ext = os.path.splitext(path)[1].lower()
    base = os.path.splitext(os.path.basename(path))[0]
    out_dir = os.path.abspath(args.out_dir) if args.out_dir else os.path.dirname(path)
    try:
        os.makedirs(out_dir, exist_ok=True)
        if ext == ".docx":
            messages, unparsed = parse_docx(path)
        elif ext == ".json":
            messages, unparsed = parse_json(path)
        elif ext in (".csv", ".tsv"):
            messages, unparsed = parse_csv(path)
        else:
            messages, unparsed = parse_text(path)
    except Exception as exc:
        print(json.dumps(_envelope({"error": "解析失败: {}".format(exc)}, status="error"), ensure_ascii=False, indent=2))
        return 1
    if not messages:
        print(json.dumps(_envelope({"error": "未解析出任何消息"}, status="error"), ensure_ascii=False, indent=2))
        return 1

    messages.sort(key=lambda m: (m["time"] == "", m["time"]))
    json_path = os.path.join(out_dir, base + "_messages.json")
    md_path = os.path.join(out_dir, base + "_消息列表.md")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(messages, f, ensure_ascii=False, indent=2)

    total = len(messages)
    truncated = total > 500
    shown = messages[:300] if truncated else messages
    lines = ["# 消息列表：{}".format(base), "", "- 共 {} 条消息".format(total)
             + ("（Markdown 视图截断为前 300 条，完整数据见 {}_messages.json）".format(base) if truncated else "") + "。",
             "- 未解析行：{} 条".format(len(unparsed)), "", "```"]
    for m in shown:
        tag = "[{}]".format(m["type"]) if m["type"] != "text" else ""
        lines.append("{} {}{}: {}".format(m["time"], m["speaker"], tag, m["content"].replace("\n", " ")[:80]))
    if truncated:
        lines.append("…")
    lines.append("```")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    speakers = {}
    for m in messages:
        if m["type"] != "system" and m["speaker"]:
            speakers[m["speaker"]] = speakers.get(m["speaker"], 0) + 1
    times = [m["time"] for m in messages if m["time"]]
    ratio = round(len(unparsed) / max(total + len(unparsed), 1) * 100, 1)
    warning = None
    if ratio > 5:
        warning = "未解析行占比 {}% > 5%，请先与用户确认输入格式或手工整理关键行。".format(ratio)
    payload = {
        "input": path,
        "messages_json": json_path,
        "timeline_md": md_path,
        "total": total,
        "speakers": len(speakers),
        "top_speakers": sorted(speakers.items(), key=lambda kv: -kv[1])[:5],
        "time_range": [min(times), max(times)] if times else [],
        "unparsed": len(unparsed),
        "unparsed_ratio_pct": ratio,
        "truncated": truncated,
    }
    print(json.dumps(_envelope(payload, warning=warning), ensure_ascii=False, indent=2))
    return 2 if ratio > 5 else 0


if __name__ == "__main__":
    sys.exit(main())
