# 统一 JSON 输出示例（虚构数据）

> 本文件所有人名、群名、账号标识、时间与聊天内容均为**公开演示数据**，不对应任何真实个人或会话。实际使用时，输出内容来自用户本人本机解密库。

## 1. `check` 成功

```json
{
  "skill": "wechat-chat-summary-offline",
  "version": "2.0.0",
  "status": "ok",
  "mode": "check",
  "generated_at": "2026-01-01T09:00:00",
  "data": {
    "repo": "<REPO>",
    "repo_ok": true,
    "key": {
      "key_file": "<REPO>/key_windows.txt",
      "key_valid": true,
      "verified_against": "<DATA_ROOT>/demo_account/db_storage/message/message_0.db",
      "raw_db_count": 1
    },
    "raw_db_mtime": "2026-01-01 08:55:00",
    "action": "状态正常，可直接读取聊天记录。"
  },
  "freshness": {
    "data_as_of": "2026-01-01 08:50:00",
    "stale_days": 0,
    "decrypted_at": "2026-01-01 08:58:00",
    "decrypt_age_seconds": 120,
    "refresh_needed": false,
    "refresh_reason": "fresh",
    "clock_skew": false,
    "warning": null
  },
  "warning": null
}
```

## 2. `mine` 成功

```json
{
  "skill": "wechat-chat-summary-offline",
  "version": "2.0.0",
  "status": "ok",
  "mode": "mine",
  "generated_at": "2026-01-01T09:30:00",
  "data": {
    "days": 1,
    "aliases": ["示例用户A", "示例称呼A"],
    "date": "2026-01-01",
    "conversations": [
      {
        "display": "示例项目群",
        "wxid": "demo_group_001@chatroom",
        "count": 2,
        "messages": [
          {
            "role": "我发出",
            "time": "2026-01-01 09:12:00",
            "type": "文本",
            "content": "示例：角色清单我下午统一发出来。"
          },
          {
            "role": "提及我",
            "time": "2026-01-01 09:20:00",
            "type": "文本",
            "content": "@示例称呼A 示例：材料已经更新，麻烦看一下。"
          }
        ]
      }
    ]
  },
  "freshness": {
    "data_as_of": "2026-01-01 09:25:00",
    "stale_days": 0,
    "decrypted_at": "2026-01-01 09:28:00",
    "decrypt_age_seconds": 120,
    "refresh_needed": false,
    "refresh_reason": "fresh",
    "clock_skew": false,
    "warning": null
  },
  "warning": null
}
```

## 3. `chat` 成功

```json
{
  "skill": "wechat-chat-summary-offline",
  "version": "2.0.0",
  "status": "ok",
  "mode": "chat",
  "generated_at": "2026-01-01T10:00:00",
  "data": {
    "contact": "示例项目群",
    "days": 1,
    "date": "2026-01-01",
    "result": {
      "chats": [
        {
          "wxid": "demo_group_001@chatroom",
          "display": "示例项目群",
          "messages": [
            {
              "time": "2026-01-01 09:12:00",
              "direction": "[我]",
              "type": "文本",
              "content": "示例：角色清单我下午统一发出来。"
            },
            {
              "time": "2026-01-01 09:20:00",
              "direction": "[对方]",
              "type": "文本",
              "content": "@示例称呼A 示例：收到。"
            }
          ]
        }
      ]
    }
  },
  "freshness": {
    "data_as_of": "2026-01-01 09:25:00",
    "stale_days": 0,
    "decrypted_at": "2026-01-01 09:58:00",
    "decrypt_age_seconds": 120,
    "refresh_needed": false,
    "refresh_reason": "fresh",
    "clock_skew": false,
    "warning": null
  },
  "warning": null
}
```

## 4. `blocked`（解密异常）

```json
{
  "skill": "wechat-chat-summary-offline",
  "version": "2.0.0",
  "status": "blocked",
  "mode": "read",
  "generated_at": "2026-01-01T10:05:00",
  "data": {
    "blocked": true,
    "error": "解密状态异常，已暂停读取聊天记录；请先修复解密问题，再处理原需求。",
    "issues": ["解密快照已 1500 秒未更新，超过 15 分钟阈值（生成于 2026-01-01 09:40:00）"],
    "key": {
      "key_file": "<REPO>/key_windows.txt",
      "key_valid": true,
      "verified_against": "<DATA_ROOT>/demo_account/db_storage/message/message_0.db",
      "raw_db_count": 1
    },
    "action": "密钥仍有效，直接运行 decrypt_all.py 重新解密，把 decrypted_user 同步到 decrypted/ 并降完整性标签，再重跑 --mode check。",
    "override": "仅快照超阈值可显式加 --allow-stale 读历史记录；密钥失效/库缺失无法绕过。"
  },
  "freshness": {
    "data_as_of": "2025-12-27 09:00:00",
    "stale_days": 5,
    "decrypted_at": "2026-01-01 09:40:00",
    "decrypt_age_seconds": 1500,
    "refresh_needed": true,
    "refresh_reason": "stale",
    "clock_skew": false,
    "warning": "解密快照生成于 2026-01-01 09:40:00，距今 1500 秒，已超过 15 分钟阈值；当前读到的是旧数据，请先按 SKILL.md 重新解密后再读取。"
  },
  "warning": "解密快照生成于 2026-01-01 09:40:00，距今 1500 秒，已超过 15 分钟阈值；当前读到的是旧数据，请先按 SKILL.md 重新解密后再读取。"
}
```

## 5. `error`（对话匹配过多）

```json
{
  "skill": "wechat-chat-summary-offline",
  "version": "2.0.0",
  "status": "error",
  "mode": "chat",
  "generated_at": "2026-01-01T10:10:00",
  "data": {
    "error": "匹配 '示例' 的联系人太多(2)",
    "candidates": [
      { "wxid": "demo_group_001@chatroom", "display": "示例项目群" },
      { "wxid": "demo_user_002", "display": "示例联系人B" }
    ]
  },
  "freshness": {
    "data_as_of": "2026-01-01 09:25:00",
    "stale_days": 0,
    "decrypted_at": "2026-01-01 09:58:00",
    "decrypt_age_seconds": 720,
    "refresh_needed": false,
    "refresh_reason": "fresh",
    "clock_skew": false,
    "warning": null
  },
  "warning": null
}
```

## 6. 中文摘要示例（基于虚构数据）

```markdown
# 示例项目群｜1 月 1 日与你相关聊天速览

## 一句话总览
你当天发了 1 条消息，被 @ 1 次，主题是角色清单与材料更新。

## 你说了什么
- 09:12 你：角色清单我下午统一发出来。

## 被提及
- 09:20 示例联系人B @示例称呼A：材料已经更新，麻烦看一下。

## 待办
1. 下午发出角色清单。
2. 查看更新后的材料。
```

实际摘要应始终标注数据截止时间；若 `warning` 非空，必须在摘要开头声明数据为旧快照。

## 7. `preflight` 成功但有缺失项（虚构数据）

```json
{
  "skill": "wechat-chat-summary-offline",
  "version": "2.0.0",
  "status": "ok",
  "mode": "preflight",
  "generated_at": "2026-01-01T09:00:00",
  "data": {
    "repo": null,
    "repo_candidates": [],
    "data_dirs": [],
    "decrypted_db_count": 0,
    "key": {"key_file": null, "key_valid": false, "reason": "仓库未就绪，暂无法检查密钥"},
    "aliases": [],
    "ready": false,
    "missing": [
      {
        "item": "wechat-decrypt 仓库",
        "how_to_find": "回忆下载/克隆 wechat-decrypt 的目录；也可搜索 scripts/common/query.py。找到后设置 WECHAT_DECRYPT_REPO=<仓库根目录>。"
      },
      {
        "item": "微信数据目录",
        "how_to_find": "微信 → 设置 → 文件管理 → 文件存储位置；默认 ~/Documents/xwechat_files。设置 WECHAT_DATA_ROOT=<父目录>。"
      }
    ],
    "gateway_config": "未检查：仅在明确要求 AIPDD 能力时检查",
    "next_action": "按 missing 列表补齐后重跑 --mode preflight。"
  },
  "freshness": {"data_as_of": null, "stale_days": null, "decrypted_at": null, "decrypt_age_seconds": null, "refresh_needed": false, "refresh_reason": "missing", "clock_skew": false, "warning": "未找到解密仓库；先运行 --mode preflight 查看如何定位或补齐。"},
  "warning": "未找到解密仓库；先运行 --mode preflight 查看如何定位或补齐。"
}
```

## 8. `import` 成功（虚构数据）

```json
{
  "skill": "wechat-chat-summary-offline",
  "version": "2.0.0",
  "status": "ok",
  "mode": "import",
  "generated_at": "2026-01-01T10:00:00",
  "data": {
    "input": "C:/demo/sample_chat.txt",
    "messages_json": "C:/demo/sample_chat_messages.json",
    "timeline_md": "C:/demo/sample_chat_消息列表.md",
    "total": 12,
    "speakers": 5,
    "time_range": ["2026-11-23 09:10:12", "2026-11-25 15:00:00"],
    "unparsed": 0,
    "unparsed_ratio_pct": 0.0,
    "truncated": false
  },
  "freshness": {"data_as_of": null, "stale_days": null, "decrypted_at": null, "decrypt_age_seconds": null, "refresh_needed": false, "refresh_reason": null, "clock_skew": false, "warning": null},
  "warning": null
}
```

`_messages.json` 中每条消息形如 `{"time":"...","speaker":"...","type":"text","content":"...","reply_to":"..."}`。

## 9. 深度报告片段（虚构数据）

```markdown
# 周报：示例项目群
基于 2026-11-23 至 2026-11-25 共 12 条消息。

## 本周概览
评审时间调整、接口文档与评审清单两项准备工作推进中。

## 待办与风险
- 整理评审清单：群友A，周三前（2026-11-23 09:18:45 + 群友A）
- 接口文档补发：群友B，时间未定（2026-11-24 10:05:12 + 群友C 追问）

## 沟通纪要·行动项
| # | 行动项 | 负责人 | 截止时间 | 来源 | 状态 |
|---|---|---|---|---|---|
| 1 | 整理评审清单 | 群友A | 周三前 | 2026-11-23 09:18:45 + 群友A | 待办 |
```

## 10. AIPDD 未配置时的对话补充示例

助手话术：

> 这项能力需要调用 AIPDD。请通过对话框把 API Key 发给我（形如 `sk-...`）。获取路径：`app.aipdd.work` → 全局设置 → API Key 管理 → 生成。我会静默写入本地 `config.json`，只回报掩码；拿到 Key 前不会联网，也不会输出转写结果。

用户给出 Key 后，只输出：

```
已保存到 <SKILL_DIR>/config.json（权限 0600，不回显明文）。当前 Key：sk-a1b2***wxyz (len=32)
```
