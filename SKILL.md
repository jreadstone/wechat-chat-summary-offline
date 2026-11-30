---
name: wechat-chat-summary-offline
description: 读取、汇总或总结本机电脑版微信聊天记录，也支持把用户主动提供的导出聊天记录做深度分析。当用户说“总结今天和我有关的微信”“读取某群/某联系人记录”“获取最新的聊天记录”“看看首次使用还缺什么”“把这份微信导出做成周报/纪要/行动项”“用 AIPDD 转写语音或理解图片”等场景时使用。技能先自动预检解密路径与配置，解密异常时先修复再读取；默认按“全局与我相关”或“指定对话”输出统一 JSON 与中文摘要，可选落盘 Markdown 报告。第三方能力仅当用户明确要求时才启用。仅限用户本人设备、本人账号且已完成解密的场景，或用户明确提供的本地聊天文件。
version: 2.0.0
agent_created: true
---

# 微信聊天记录读取与总结

## 用途与触发场景

读取本机**已解密**的微信聊天数据库，或解析用户主动提供的本地聊天导出，按用户意图生成中文摘要与报告。业务模式：

- **全局与我相关（mine）**：“总结今天和我有关的聊天”“今天微信上聊了啥”。遍历近 N 天全部会话，聚合“我发出的”与“提及我的”消息。
- **指定对话（chat）**：给出群/联系人名称时，仅在该对话范围内读取总结。
- **时间范围**：用户明确说“今天 / 昨天 / 近2天 / 近3天 / 近7天 / 近一个月”时，用 `--range` 只取该范围；未指定时默认近2天（当天和昨天）。`--days N` 作为显式天数覆盖默认值。
- **图片型记录**：解密库 `mine`/`chat` 默认同步附带本地解密后的图片记录；首次执行自动完成图片密钥获取与固化，导入模式不受影响。
- **获取最新聊天记录（显式刷新）**：用户明确说“获取最新的聊天记录”“重新解密聊天记录”“刷新聊天记录”时，加 `--refresh` 重新解密后读取，返回最新解密结果；普通“读取/总结”仍只读现有快照。
- **首次使用预检（preflight）**：自动发现仓库、数据目录、解密库与密钥状态，缺失时精确告诉用户需要补什么、去哪里找。
- **导入模式（import）**：用户给出导出文件或粘贴文本时，解析为统一消息列表后再分析；默认数据源仍是解密库。
- **深度模式**：用户要“分析/复盘/周报/纪要/行动项/全都要”时，按模板产出结构化 Markdown 报告。
- **AIPDD 增强**：仅当用户**明确点名** AIPDD 时，才检查配置并按需转写语音、理解图片或生成分析初稿。

不触发：发送消息、导出发给第三方、读取他人设备、绕过微信登录或解密机制；未明确要求时使用 AIPDD 或其他第三方服务。

## 首次使用：自动预检

新会话或环境变化时，先运行预检，不要直接问用户“仓库在哪”。

```bash
<REPO_PYTHON> <SKILL_DIR>/scripts/summarize.py --mode preflight --json
```

`data` 关键字段：`repo`、`repo_candidates`、`data_dirs`、`decrypted_db_count`、`key`、`aliases`、`ready`、`missing`、`gateway_config`、`next_action`。

处理规则：

- `ready=true`：告诉用户已自动发现哪些路径，再跑 `--mode check` 复核。
- `ready=false`：逐条输出 `missing[]`，每项含 `item` 与 `how_to_find`；按表补齐后重跑预检。
- `gateway_config` 固定显示“未检查”：AIPDD 配置只在用户明确要求 AIPDD 时才校验，不要主动索要从属信息。

常见缺失项与定位方式：

| 缺失项 | 告知用户如何找到 |
|---|---|
| wechat-decrypt 仓库 | 回忆下载/克隆位置；搜索 `scripts/common/query.py`；设置 `WECHAT_DECRYPT_REPO` 或传 `--repo` |
| 微信数据目录 | 微信 → 设置 → 文件管理 → 文件存储位置；默认 `~/Documents/xwechat_files`；设置 `WECHAT_DATA_ROOT` 或 `WECHAT_DATA_DIR` |
| 解密库快照 | 以管理员权限运行 `decrypt_all.py`；若输出在 `decrypted_user/`，同步到 `decrypted/` |
| 微信 raw key | 管理员权限运行密钥提取脚本，按提示从桌面重启微信并扫码；AI 不能代扫码 |
| 群内别名（可选） | 漏掉“提及我”时设置 `WECHAT_MY_NAMES=群内称呼1,称呼2` |

## 前置条件

1. 用户本机已安装 `sqwu/wechat-decrypt`（或兼容仓库），含 `scripts/common/query.py`。
2. 目标微信账号已完成密钥提取与数据库解密，产物在仓库 `decrypted/` 目录。
3. 密钥提取需用户本人以管理员权限完成（桌面会话启动微信并扫码）。该步骤不可由 AI 代执行。
4. 导入模式不要求解密库，但要求用户主动提供本地文件/文本，并确认其有权处理这些内容。

安装与排错见 `references/install.md`。`--mode check` 失败时先修复，再处理原始需求。

## 配置项

解密相关全部可选；命令行参数优先于环境变量。脚本不硬编码账号、路径或联系人。

| 环境变量 | 用途 | 默认值 |
|---|---|---|
| `WECHAT_DECRYPT_REPO` | 直接指定解密仓库根目录 | 自动发现 |
| `WECHAT_REPO_ROOT` | 自动发现仓库的父目录 | 当前目录父级、`~/Documents`、`~` |
| `WECHAT_DATA_ROOT` | `xwechat_files` 所在父目录 | `~/Documents/xwechat_files` |
| `WECHAT_DATA_DIR` | 直接指定账号目录或 `db_storage` 目录 | 未设置 |
| `WECHAT_MY_NAMES` | 补充“提及我”识别用的别名，逗号分隔 | 仅用微信显示名 |

AIPDD 配置仅存于包根 `config.json`（模板 `config.example.json`），仅在用户明确要求 AIPDD 时才检查与补充；详见 `references/gateway.md`。

图片记录不写入技能目录或 `config.json`：首次从解密库读取时自动从本机发现所需参数、派生并验证图片密钥，固化到用户级本地目录（Windows 为 `%APPDATA%\wechat-chat-summary-offline\image_state.json`），仅存于使用者本地。密钥失效时自动重新派生/扫描并覆盖更新；失败时只给出警告，聊天记录照常返回。技能代码、配置与测试中不含任何账号标识或固定密钥值。

## 统一调用方式

使用解密仓库自带的 Python 解释器运行本技能脚本：

```bash
# 首次使用预检
<REPO_PYTHON> <SKILL_DIR>/scripts/summarize.py --mode preflight --json

# 读取前体检（每次读取前必做）
<REPO_PYTHON> <SKILL_DIR>/scripts/summarize.py --mode check --json

# 全局与我相关 / 指定对话（默认近2天：当天和昨天）
<REPO_PYTHON> <SKILL_DIR>/scripts/summarize.py --mode mine --json
<REPO_PYTHON> <SKILL_DIR>/scripts/summarize.py --mode chat --contact "示例项目群" --limit 400 --json

# 用户明确提出时间范围
<REPO_PYTHON> <SKILL_DIR>/scripts/summarize.py --mode mine --range "昨天" --json
<REPO_PYTHON> <SKILL_DIR>/scripts/summarize.py --mode mine --range "近7天" --json

# 导入模式：用户主动提供导出文件
python3 <SKILL_DIR>/scripts/parse_chat.py <输入文件> [--out-dir <目录>] [--json]

# AIPDD：仅用户明确点名时使用
python3 <SKILL_DIR>/scripts/aipdd_client.py config-status
python3 <SKILL_DIR>/scripts/aipdd_client.py models
```

`--mode` 取 `preflight / check / mine / chat`；`--contact` 仅 `chat` 必填；`--range` 支持 `今天 / 昨天 / 近N天 / 近一个月`，`--days N` 作为显式天数覆盖，二者都不传时默认近2天；`--limit` 默认 400；`--allow-stale` 仅在用户明确接受旧数据时豁免“快照过期/内容过期”判定，不能绕过密钥失效或仓库缺失。`--json` 是兼容参数，脚本始终输出统一 JSON 信封。

## 统一输入输出契约

**输入**：解密库模式通过 CLI 参数与环境变量；导入模式通过用户提供的本地文件；AIPDD 通过用户明确点名后提供的 Key 与素材。

**输出**：`summarize.py` 与 `parse_chat.py` 都输出一个统一 JSON 信封，字段固定：

| 字段 | 类型 | 含义 |
|---|---|---|
| `skill` | string | 固定 `wechat-chat-summary-offline` |
| `version` | string | `2.0.0` |
| `status` | string | `ok` / `blocked` / `error` |
| `mode` | string | `preflight` / `check` / `mine` / `chat` / `import` / `read`（阻断时） |
| `generated_at` | string | ISO 时间 |
| `data` | object | 模式专属结果 |
| `freshness` | object | `data_as_of`、`stale_days`、`decrypted_at`、`decrypt_age_seconds`、`refresh_needed`、`refresh_reason`、`clock_skew`；`warning` 由判定结果派生 |
| `warning` | string/null | 与 `freshness.warning` 一致 |

各模式 `data`：

- `preflight`：`repo`、`repo_candidates`、`data_dirs`、`decrypted_db_count`、`key`、`aliases`、`ready`、`missing`、`gateway_config`、`next_action`
- `check`：`repo`、`repo_ok`、`key`、`raw_db_mtime`、`action`
- `mine`：`days`、`aliases`、`date`、`conversations[]`（`display`/`wxid`/`count`/`messages[]`）
- `chat`：`contact`、`days`、`date`、`result.chats[]`；匹配过多返回 `error` 与 `candidates[]`
- `import`：`input`、`messages_json`、`timeline_md`、`total`、`speakers`、`time_range`、`unparsed`、`unparsed_ratio_pct`、`truncated`
- `blocked`：`error`、`issues[]`、`key`、`action`、`override`；显式刷新失败时另含 `refresh`
- `error`：`error`、`hint`（如有）
- 显式刷新成功：`data.refresh` 含 `refreshed`、`repo`、`script`、`stdout`、`stderr`、`synced_from`、`error`
- 时间范围：`data.time_range` 含 `label`、`days`、`start`、`end`；默认 `近2天`
- 图片记录：`data.image_records` 含 `attached`、`decrypted`、`skipped`、`warning`、`state_source`；图片型消息带 `images[]`（`path`、`ext`、`kind`、`source`、`mtime`、`match=mtime`）

退出码：`2` 参数错或对话匹配过多；`3` 解密阻断；导入模式 `2` 表示未解析行 >5%。完整示例见 `references/output-examples.md`。

## 执行流程（强制顺序）

1. **预检**：首次使用或环境变化时运行 `--mode preflight`；按 `missing` 指引补齐。
2. **体检**：每次从解密库读取内容前运行 `--mode check`。按“快照时效判定”处理 `freshness`；同时检查 `status`、`data.key.key_valid`。
3. **阻断先修**：`status=blocked/error` 时暂停原始需求，禁止输出“没有相关聊天”；按 `data.action` 修复解密，重跑体检直到 `ok`。
4. **取数**：`mine` / `chat` 读取解密库；用户明确要求最新记录时在读取命令上加 `--refresh`，按“显式获取最新聊天记录”执行。或按用户提供的文件运行导入模式。导入后先把统计与样例消息交给用户核对。
5. **总结**：普通模式按下方规则输出；用户要求深度模式时读取 `references/deep-analysis.md` 并按模板产出。
6. **导出**：用户要文件时落盘 Markdown，并继续保留统一 JSON 结果。
7. **可选增强**：仅当用户明确要求 AIPDD，才读取 `references/gateway.md` 检查配置、征询额度与隐私范围后调用。

`freshness.warning` 非空时，摘要开头必须说明数据截止时间，不得当作实时数据。

## 快照时效判定与刷新（每次读取前强制）

解密库是一次性快照，不会自动跟随新消息。旧规则只按“最新消息时间”算 `stale_days` 且以天取整，无法表达“15 分钟”粒度，也把“解密时间”与“消息时间”混为一谈；本规则取代该判断。所有字段由 `--mode check` 输出的 `freshness` 提供，AI 不自行用文件时间做估算。

### 1. 判断触发条件

- **适用范围**：仅当本次任务要从解密库读取内容（`mine` / `chat`）时判定。`preflight`、单独的 `check`、导入模式、纯 AIPDD 请求都不触发刷新；`check` 只输出判定结果。
- **判定时机**：**每个读取请求**判定一次——在执行 `mine`/`chat` 之前先运行 `--mode check`，依据其 `freshness` 决定后续动作。同一请求内多轮对话复用该结果，不逐条消息重复判定。
- **刷新上限**：每个读取请求最多执行一次“重新解密 + 重新读取”，不因仍超阈值而循环重试。
- **前置顺序**：首次使用先 `preflight` 再 `check`；本规则不抢在预检之前，也不绕过 `decryption_gate` 对密钥/仓库的检查。

### 显式获取最新聊天记录（用户明确要求时）

- **触发条件（明确可识别）**：用户原话明确含“获取最新的聊天记录”“重新解密聊天记录”“刷新聊天记录”“读取最新消息”等要求最新数据或重新解密的表述时触发。普通“读取/总结今天聊天”不算；表述含糊时先向用户确认，不擅自重新解密。
- **执行方式**：直接在读取命令加 `--refresh`，如 `--mode mine --days 1 --refresh` 或 `--mode chat --contact "群名" --days 1 --refresh`。`--refresh` 仅用于 `mine`/`chat`，用在 `check`/`preflight` 会返回 `status=error`、退出码 2。脚本先校验密钥，再运行仓库的 `decrypt_all.py`，把 `decrypted_user/` 同步到 `decrypted/`，清除旧快照缓存后读取，并在 `data.refresh` 返回 `refreshed` / `stdout` / `stderr` / `synced_from` / `error`。
- **优先级**：显式 `--refresh` 不受 900 秒阈值和 `refresh_needed=false` 限制；即使快照刚生成也重新解密一次。`--allow-stale` 不能与本次刷新叠加豁免旧数据。
- **阻断规则**：`key_valid=false`（密钥轮换需用户扫码）时不自动解密；解密脚本报错、产物缺失或同步失败时返回 `status=blocked`、退出码 3，禁止把旧快照当最新结果交付。每个读取请求只解密一次，失败不重试、不循环。
- **默认行为不变**：未加 `--refresh` 时仍按下方“快照时效判定与刷新”执行；未超阈值直接用现有快照读取，不运行 `decrypt_all.py`。

### 2. 时间基准与阈值处理

- **解密时间**（`decrypted_at`）：`decrypted/` 下最新 `message_*.db` 的修改时间，即快照生成时刻。**不是**库内最新消息时间（`data_as_of`），后者只描述内容截止点。
- **时间差**（`decrypt_age_seconds`）：`当前系统时间 - decrypted_at`，秒级取整，不再按天截断。
- **阈值**：`STALE_THRESHOLD_SECONDS = 900`（15 分钟）。`refresh_needed = decrypt_age_seconds > 900`，严格大于；恰好等于 900 秒**不触发**刷新。
- **时钟回拨**：若 `decrypted_at` 晚于当前系统时间（`decrypt_age_seconds < 0`），标记 `clock_skew=true`，**不触发**刷新，仅给出警告。目的是避免异常时钟导致无限刷新。
- **无解密库**：`decrypted_at` 为空时记 `refresh_reason=missing`，走预检/阻断路径，不按“过期”处理。
- **时间源**：以 `check` 运行时读取的系统时间为准；`generated_at` 与 `decrypted_at` 使用同一时区格式化。

### 3. 超阈值时的具体行为（`refresh_needed=true`）

1. **先验密钥**：`data.key.key_valid=false` 时**禁止自动重新解密**（密钥轮换需用户扫码），按 `data.action` 阻断并等待用户操作。
2. **重新解密**：`key_valid=true` 时运行解密仓库的 `decrypt_all.py`；若产物在 `decrypted_user/`，同步到 `decrypted/`；按 `references/install.md` 处理完整性标签。
3. **复核**：重跑 `--mode check`。`refresh_needed=false` 时用新快照继续执行 `mine` / `chat`。
4. **刷新后仍超阈值**：不再次解密；用当前快照继续，但摘要开头必须标注“已尝试刷新，仍为旧快照”及 `data_as_of` 截止时间；或按用户明确意愿加 `--allow-stale`。
5. **刷新失败**：脚本报错、未生成产物或复核仍为 `status=error/blocked` 时，阻断本次读取并输出原始错误，**禁止把旧快照当最新数据交付**。
6. **禁止循环**：上述流程每个读取请求只走一遍；再次读取是新的请求，可重新判定。

### 4. 未超阈值时的预期表现（`refresh_needed=false`）

- **不运行** `decrypt_all.py`、不同步 `decrypted/`、不改动完整性标签；例外是用户显式要求最新记录并加了 `--refresh`，走上方“显式获取最新聊天记录”。
- 直接用现有快照执行 `mine` / `chat`，按普通摘要规则输出。
- `freshness` 正常带出 `decrypted_at`、`decrypt_age_seconds`、`data_as_of`、`stale_days`；`warning` 为 `null`，不做“数据过期”提示。
- 密钥检查仍然必做：`key_valid=false` 与时效无关，独立阻断。

### 5. 边界情况

| 情况 | 预期表现 |
|---|---|
| 恰好 15 分钟（900 秒） | 不刷新，视为未超阈值 |
| 时钟回拨 / 解密时间在未来 | `clock_skew=true`，警告但不刷新，不循环 |
| `--allow-stale` | 用户明确接受旧数据时跳过刷新；摘要仍标注 `data_as_of` 截止时间 |
| 无解密快照 / 仓库缺失 | `refresh_reason=missing`，走 `preflight` / 阻断，不算“过期” |
| 导入模式 / 用户提供的文件 | 无解密时间概念，`freshness` 为 `null`，本规则不适用 |
| 刷新后仍超阈值 | 用当前快照交付并显著标注，不重复解密 |
| 密钥失效 | 一律阻断并要求用户扫码，不自动解密 |

### 6. 输出字段

`freshness` 新增：`decrypted_at`（ISO 时间）、`decrypt_age_seconds`（整数秒）、`refresh_needed`（bool）、`refresh_reason`（`fresh` / `stale` / `clock_skew` / `missing`；导入模式为 `null`）、`clock_skew`（bool）。原有 `data_as_of`、`stale_days`、`warning` 保留以兼容旧调用方；`stale_days` 仍按消息时间计算，仅作内容截止参考，不再作为刷新依据。

## 普通摘要规则

- `mine`：按对话列出“我发出的 / 提及我的”要点，标注时间，末尾给关注点。
- `chat`：按时间线梳理，区分“我方 / 对方”，提取结论、待办、待跟进。
- 非文本消息默认给类型与时间；解密库读取时图片型消息会附带本地解密后的图片路径，图片内容仍需人工核实，不编造语音/文件正文。

## 深度模式与 Markdown 报告

用户说“分析、复盘、周报、纪要、行动项、全都要”时，读取 `references/deep-analysis.md`，按“分析 → 总结 → 纪要”依赖顺序复用同一份数据，交付结构化报告。文件命名 `{名称}_内容分析.md`、`{名称}_总结.md`、`{名称}_沟通纪要.md`；未指定目录时写当前工作目录下 `outputs/`。报告中每条结论、行动项都带消息时间 + 发言人（或我方/对方方向）；涉他人言论默认匿名化。

## 导入模式

用户主动给出导出文件或粘贴文本时，读取 `references/import-normalize.md`，运行 `scripts/parse_chat.py`。支持 `.txt/.md/.csv/.tsv/.json/.docx` 与粘贴文本；产出统一 schema 消息列表与 Markdown 时间线。未解析行 >5% 时先向用户确认格式，不把脏数据直接喂给分析。导入内容只在本机处理，默认不上传。

## AIPDD 显式增强

默认不检查、不提示、不调用 AIPDD。只有用户明确说“用 AIPDD 转写/理解/分析”时：先本地检查配置；未配置则通过对话框告知获取路径（`app.aipdd.work` → 全局设置 → API Key 管理）并请用户提供 Key，静默写入 `config.json` 后掩码确认；拿到 Key 前不联网、不出转写结果。详见 `references/gateway.md`。

## 解密修复路径

- **密钥有效但快照超阈值**（`key_valid=true` 且 `refresh_needed=true`）：AI 可重新运行 `decrypt_all.py`，把 `decrypted_user/` 同步到 `decrypted/`，降低完整性标签，再重跑体检；按“快照时效判定与刷新”执行，每个读取请求最多一次。
- **密钥失效**（`key_valid=false`）：引导用户以管理员权限运行密钥提取脚本，按提示从桌面重启微信并扫码；AI 不能代扫码，也不自动重新解密。
- **仓库缺失 / 无快照**（`refresh_reason=missing`）：用 `--repo` 或 `WECHAT_DECRYPT_REPO` 指定路径；仍失败按 `references/install.md` 安装。
- 仅当用户明确接受旧数据时才加 `--allow-stale`；该参数只豁免时效判定，不能绕过密钥失效或库缺失。

## 使用说明与限制声明

- **本地只读**：解密库模式只读取用户本机已解密数据库，不发送消息、不改聊天记录、不上传数据。
- **本人数据**：仅用于用户本人账号与设备；处理他人内容前用户需自行确认合法授权。
- **第三方边界**：除非用户明确点名 AIPDD，否则不检查第三方配置、不联网、不发送任何聊天内容。AIPDD 调用仅用于内容增强，不用于发布。
- **不绕过安全机制**：不提供密钥破解、登录绕过或第三方数据获取能力；密钥必须由用户本人提取。
- **快照时效**：解密库是一次性快照，不会自动跟随新消息；每次从解密库读取前必须体检，按“快照时效判定与刷新”以解密时间差（15 分钟阈值）决定是否重新解密。
- **识别局限**：“提及我”基于显示名与 `WECHAT_MY_NAMES` 文本匹配，可能漏判非文本 @、群昵称或图片内文字。
- **内容范围**：语音、文件、表情与系统消息通常无可读正文；图片型消息会附带已解密的本地图片路径，但内容识别仍需人工核实或用户明确启用 AIPDD 增强。
- **图片记录边界**：图片密钥与参数只固化在用户级本地目录，不写入技能代码或配置；图片与消息按文件修改时间就近匹配，`wxgf` 动图不提供动态解码；获取失败只警告，不影响聊天记录交付。
- **时间范围**：未指定时间范围时按近2天（当天和昨天）分析；`--range` 明确指定时严格按该范围过滤消息。
- **隐私提醒**：JSON 与 Markdown 报告可能含个人身份信息、账号标识与聊天原文；对外分享前必须脱敏。
- **兼容性**：依赖微信 4.x 与 `sqwu/wechat-decrypt` 具体实现；微信升级或密钥轮换后需重新提取密钥。

## 参考资源

- `references/install.md`：安装、路径适配、解密、完整性标签、刷新流程。
- `references/output-examples.md`：统一 JSON 信封与报告示例（虚构数据）。
- `references/deep-analysis.md`：分析框架、总结与纪要模板、质量自检。
- `references/import-normalize.md`：导入格式、统一 schema、解析质量检查。
- `references/gateway.md`：AIPDD 懒校验、密钥补充、调用与隐私边界。
