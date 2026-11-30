#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AIPDD 能力客户端：仅在用户明确要求使用 AIPDD 时才调用。

子命令：
  config-init    从标准输入静默读取 Key 并写入 config.json（权限 0600）
  config-status  仅本地查看 Key 来源与掩码，不联网
  models         连通并列出实时模型目录
  text           文本/图片理解（可选 --image）
  asr            语音转写（本地音频文件）

安全约定：Key 不进命令行参数、不回显明文；本脚本不会自行发起网络请求，
只有显式执行 models/check/text/asr 时才联网。未配置 Key 时直接提示补充，不联网。
"""
import argparse
import base64
import json
import mimetypes
import os
import stat
import sys
import urllib.error
import urllib.request
import uuid

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(PKG_ROOT, "config.json")
DEFAULT_BASE_URL = "https://api.aipdd.work"
ENV_KEY = "AIPDD_API_KEY"


def load_config():
    if not os.path.isfile(CONFIG_PATH):
        return {}
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    try:
        os.chmod(CONFIG_PATH, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def mask(key):
    if not key:
        return "(未配置)"
    if len(key) <= 10:
        return key[:2] + "***"
    return key[:6] + "***" + key[-4:] + " (len={})".format(len(key))


def extract_key(text):
    for token in reversed((text or "").replace(",", " ").replace(";", " ").split()):
        if token.startswith("sk-") or (len(token) >= 20 and " " not in token):
            return token
    raise SystemExit("未识别到 API Key，应形如 sk-...。请把 Key 通过对话框提供给我。")


def resolve_key():
    env = os.environ.get(ENV_KEY, "").strip()
    if env:
        return env, "环境变量 AIPDD_API_KEY"
    key = (load_config().get("api") or {}).get("api_key", "").strip()
    if key and not key.startswith("在此"):
        return key, "config.json"
    return "", ""


def require_key():
    key, source = resolve_key()
    if not key:
        raise SystemExit(
            "未检测到 AIPDD API Key。请通过对话框把 Key 提供给我（形如 sk-...）。"
            "获取路径：app.aipdd.work → 全局设置 → API Key 管理 → 生成。"
            "拿到后我会静默写入 config.json，不回显明文；配置完成前不会联网。"
        )
    return key, source


def base_url():
    return (load_config().get("api") or {}).get("base_url") or DEFAULT_BASE_URL


def cmd_config_init(args):
    if args.from_file:
        with open(args.from_file, "r", encoding="utf-8") as f:
            text = f.read()
        os.remove(args.from_file)
    else:
        if sys.stdin.isatty():
            raise SystemExit("请通过管道静默传入 Key，不要把 Key 放在命令行参数里。")
        text = sys.stdin.read()
    key = extract_key(text)
    cfg = load_config()
    api = cfg.setdefault("api", {})
    api.setdefault("base_url", DEFAULT_BASE_URL)
    api["api_key"] = key
    save_config(cfg)
    print("已保存到 {}（权限 0600，不回显明文）。当前 Key：{}".format(CONFIG_PATH, mask(key)))


def cmd_config_status(_args):
    key, source = resolve_key()
    if key:
        print("Key 已配置：{}；来源：{}".format(mask(key), source))
    else:
        print("Key 未配置。仅在明确要求使用 AIPDD 时才需要补充。")
        print("获取路径：app.aipdd.work → 全局设置 → API Key 管理 → 生成。")
    print("BaseURL：{}".format(base_url()))


def _request(path, payload=None, method=None, headers=None, timeout=120):
    key, _ = require_key()
    url = base_url().rstrip("/") + path
    hdr = {"Authorization": "Bearer " + key}
    hdr.update(headers or {})
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdr["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdr, method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise SystemExit("HTTP {}：{}".format(exc.code, detail))
    except Exception as exc:
        raise SystemExit("请求失败：{}".format(exc))


def _print_json(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_models(_args):
    data = _request("/v1/models")
    _print_json(data)


def cmd_check(_args):
    data = _request("/v1/models")
    models = data.get("data") or []
    print("网关连通正常，模型目录共 {} 个。".format(len(models)))
    for m in sorted(models, key=lambda x: (str((x.get("aipdd") or {}).get("kind", "?")), str(x.get("id", ""))))[:40]:
        kind = (m.get("aipdd") or {}).get("kind", "?")
        print("  [{}] {}".format(kind, m.get("id")))


def _image_payload(image):
    if image.startswith(("http://", "https://", "data:")):
        return image
    if not os.path.isfile(image):
        raise SystemExit("图片文件不存在：{}".format(image))
    with open(image, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    mime = mimetypes.guess_type(image)[0] or "image/png"
    return "data:{};base64,{}".format(mime, b64)


def cmd_text(args):
    if not args.model:
        raise SystemExit("请先通过 models 子命令获取可用模型名，再用 --model 指定。")
    prompt = args.prompt or ""
    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            prompt = f.read() + ("\n\n" + prompt if prompt else "")
    if not prompt and not args.image:
        raise SystemExit("请提供 --prompt、--file 或 --image。")
    content = []
    if args.image:
        content.append({"type": "image_url", "image_url": {"url": _image_payload(args.image)}})
    if prompt:
        content.append({"type": "text", "text": prompt})
    messages = []
    if args.system:
        messages.append({"role": "system", "content": args.system})
    messages.append({"role": "user", "content": content})
    payload = {"model": args.model, "messages": messages, "max_tokens": args.max_tokens}
    data = _request("/v1/chat/completions", payload)
    try:
        print(data["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError):
        _print_json(data)


def cmd_asr(args):
    if not args.model:
        raise SystemExit("请先通过 models 子命令获取转写模型名，再用 --model 指定。")
    if not args.file or not os.path.isfile(args.file):
        raise SystemExit("请提供本地音频文件路径：--file <path>。")
    key, _ = require_key()
    boundary = "----wechat" + uuid.uuid4().hex
    fields = {"model": args.model}
    if args.language:
        fields["language"] = args.language
    chunks = []
    for name, value in fields.items():
        chunks.append(("--" + boundary + "\r\nContent-Disposition: form-data; name=\"{}\"\r\n\r\n{}\r\n").format(name, value).encode("utf-8"))
    mime = mimetypes.guess_type(args.file)[0] or "application/octet-stream"
    name = os.path.basename(args.file)
    chunks.append(("--" + boundary + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{}\"\r\nContent-Type: {}\r\n\r\n").format(name, mime).encode("utf-8"))
    with open(args.file, "rb") as f:
        chunks.append(f.read())
    chunks.append(("\r\n--{}--\r\n".format(boundary)).encode("utf-8"))
    req = urllib.request.Request(
        base_url().rstrip("/") + "/v1/audio/transcriptions",
        data=b"".join(chunks),
        headers={"Authorization": "Bearer " + key, "Content-Type": "multipart/form-data; boundary=" + boundary},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        raise SystemExit("转写失败：{}".format(exc))
    if isinstance(data, dict) and "text" in data:
        print(data["text"])
    else:
        _print_json(data)


def main():
    p = argparse.ArgumentParser(description="AIPDD 客户端（显式调用才联网）")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("config-init", help="从标准输入静默写入 Key")
    pi.add_argument("--from-file", help="从临时文件读取 Key（读完即删）")
    sub.add_parser("config-status", help="本地查看 Key 掩码，不联网")
    sub.add_parser("models", help="列出实时模型目录（联网）")
    sub.add_parser("check", help="连通检查（联网）")
    pt = sub.add_parser("text", help="文本或图片理解（联网）")
    pt.add_argument("--model", help="模型名，先从 models 获取")
    pt.add_argument("--prompt")
    pt.add_argument("--file", help="长文本素材文件")
    pt.add_argument("--image", help="图片路径或 URL")
    pt.add_argument("--system")
    pt.add_argument("--max-tokens", type=int, default=4096)
    pa = sub.add_parser("asr", help="语音转写（联网）")
    pa.add_argument("--model", help="转写模型名，先从 models 获取")
    pa.add_argument("--file", help="本地音频文件")
    pa.add_argument("--language", help="zh/en/ja/ko/yue/auto")
    args = p.parse_args()
    {
        "config-init": cmd_config_init,
        "config-status": cmd_config_status,
        "models": cmd_models,
        "check": cmd_check,
        "text": cmd_text,
        "asr": cmd_asr,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
