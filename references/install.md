# wechat-decrypt 安装与解密排错指南（微信 4.x 电脑版）

> 本技能依赖 `sqwu/wechat-decrypt` 读取微信 4.x 本地数据库。本文档记录从零到可用的通用步骤与常见故障。文中 `<REPO>` 表示用户本机解密仓库根目录，`<REPO_PYTHON>` 表示该仓库隔离环境中的 Python 解释器。

## 0. 背景

微信 4.x 调整了密钥存储机制，旧版内存扫描方案对 4.1+ 失效。主流开源导出工具多数已停止维护或下架；`sqwu/wechat-decrypt` 通过 frida hook 从 HMAC ipad 块提取 raw key，本地优先，对微信小版本相对不敏感。

使用者应自行确认所用工具来源、许可与本地合规性；本技能只负责读取已解密产物。

## 1. 安装（隔离环境）

```bash
# 1) 下载源码到 <REPO>
python -c "import urllib.request,tarfile,os,shutil;
u='https://github.com/sqwu/wechat-decrypt-/archive/refs/heads/main.tar.gz';
d=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'python'}),timeout=90).read();
open('wechat-decrypt.tar.gz','wb').write(d);
with tarfile.open('wechat-decrypt.tar.gz') as t: t.extractall('.');
[shutil.move(n,'wechat-decrypt') for n in os.listdir('.') if n.startswith('sqwu-wechat-decrypt-')]"

# 2) 建隔离 venv 并安装依赖
<MANAGED_PYTHON> -m venv <REPO>/.venv
<REPO_PYTHON> -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple frida pycryptodome zstandard mcp
```

可跳过 `pilk`（语音 Silk 解码，需 MSVC 编译器）与 `faster-whisper` / `onnxruntime`（语音转写，体积大），只读文字聊天时用不到。

## 2. 路径配置

脚本不硬编码任何数据盘路径。按实际安装位置设置环境变量：

| 场景 | 设置 |
|---|---|
| 仓库不在自动发现目录 | `WECHAT_DECRYPT_REPO=<REPO>`，或调用时传 `--repo <REPO>` |
| 微信数据不在默认位置 | `WECHAT_DATA_ROOT=<xwechat_files 所在父目录>` |
| 已知具体账号目录 | `WECHAT_DATA_DIR=<账号目录或 db_storage 目录>` |
| 群内 @称呼与微信显示名不同 | `WECHAT_MY_NAMES=别名1,别名2` |

默认从 `~/Documents/xwechat_files/*/db_storage/message/message_*.db` 搜索原始库。若仓库自带脚本里的 glob 与本机不一致，需相应修改仓库的 `config.py`、`scripts/windows/decrypt_all.py`、`scripts/windows/extract_raw_key.py`。

## 3. 解密步骤（需用户本人操作）

密钥提取必须：①管理员权限注入进程；②微信处于登录态且由桌面会话启动；③用户扫码完成身份校验。AI 不能代执行。

1. 准备**纯 ASCII** 的启动 bat（bat 内写中文会因 GBK 编码报“不是内部或外部命令”），通过提权调用 PowerShell 脚本。
2. PowerShell 脚本依次执行：
   - `extract_raw_key.py`：关闭微信 → 提示用户从桌面双击重启并扫码 → race-attach 抓取 raw key → 写 `key_windows.txt`。
   - `decrypt_all.py`：解密修改时间最新的账号全部库到 `decrypted_user/`（部分版本直接写 `decrypted/`）。
   - `query.py list`：列出会话验证。
3. PowerShell 脚本必须带 **UTF-8 BOM**，否则 Windows PowerShell 5.1 会按 GBK 读取导致中文提示乱码。
4. 若 `decrypt_all.py` 输出在 `decrypted_user/`，需同步到 `decrypted/` 后才能被 `query.py` 读取。

## 4. 完整性标签问题

管理员运行的提权进程创建的文件带 High 强制完整性标签，普通 Medium 进程读取会报 `PermissionError 13`。解决方式二选一：

- 以管理员身份运行工作台/终端；
- 管理员 PowerShell 执行：
  ```powershell
  icacls "<REPO>\key_windows.txt" /setintegritylevel M /C
  icacls "<REPO>\decrypted" /setintegritylevel M /T /C
  ```

判断提权状态用 `net session`，不要用 `fltmc`（可能误判）。

## 5. 验证

```bash
<REPO_PYTHON> <REPO>/scripts/common/query.py list
<REPO_PYTHON> <SKILL_DIR>/scripts/summarize.py --mode check --json
```

第一条能看到会话列表，第二条返回 `status=ok`，即解密链路可用。

## 6. 首次使用预检

新会话先运行，不必先向用户索要路径：

```bash
<REPO_PYTHON> <SKILL_DIR>/scripts/summarize.py --mode preflight --json
```

预检自动枚举候选仓库、微信数据目录、`decrypted/` 快照、密钥有效性与别名，并在 `data.missing[]` 中给出每项的 `how_to_find`。逐项补齐后重跑，`data.ready=true` 再进入 `--mode check`。`gateway_config` 固定为“未检查”，AIPDD 配置只在用户明确要求该能力时补充。

## 7. 本技能调用

脚本始终输出统一 JSON 信封，`--json` 为兼容参数：

- `--mode preflight`：首次使用自动发现与缺失项指引。
- `--mode check`：体检仓库、密钥、解密数据时效；读取聊天前必做。
- `--mode mine`：全局“与我相关”，默认近2天（当天和昨天）。
- `--mode chat --contact "示例项目群" --limit 400`：指定对话，默认近2天。
- `--mode mine --range "昨天"`：只取用户明确指定的时间范围；支持 `今天 / 昨天 / 近N天 / 近一个月`。
- `--mode mine --days 1 --refresh`：用户明确说“获取最新的聊天记录”时，读取前重新解密并返回最新结果。
- `scripts/parse_chat.py <文件>`：用户主动提供导出文件时的导入模式；默认仍走解密库。
- `scripts/aipdd_client.py ...`：仅用户明确点名 AIPDD 时使用。

字段定义与虚构示例见 `SKILL.md` 与 `references/output-examples.md`；深度报告模板见 `references/deep-analysis.md`。

## 8. 解密库刷新

`decrypted/` 是一次性快照，不会随新消息自动更新。技能设有硬闸：解密不健康时 `mine`/`chat` 返回 `status=blocked`、退出码 3，不会输出聊天内容。

时效判定只基于 `--mode check` 的 `freshness`：以解密快照生成时间 `decrypted_at` 与当前系统时间之差 `decrypt_age_seconds` 为准，严格大于 900 秒（15 分钟）才置 `refresh_needed=true`；等于阈值、时钟回拨（`clock_skew=true`）都不触发重新解密。库内最新消息时间 `data_as_of` / `stale_days` 仅作内容截止参考，不再作为刷新依据。

处理顺序：

1. `status=blocked` 时先读 `data.issues` 与 `data.action`，确认是否 `refresh_needed=true`。
2. `key_valid=true` 且 `refresh_needed=true`：重新运行 `decrypt_all.py`，同步到 `decrypted/`，降完整性标签，重跑 `--mode check`；每个读取请求最多做一次，复核仍超阈值时用当前快照并标注截止时间，不循环重试。
3. `key_valid=false`：密钥已轮换，需用户以管理员权限重新提取密钥并扫码，再执行第 2 步；此路径不自动解密。
4. 仅当用户明确接受旧数据时，才在 `mine`/`chat` 加 `--allow-stale`；该参数只豁免时效判定，不能绕过密钥失效或仓库缺失。
5. 用户明确要求“获取最新的聊天记录”时，在 `mine`/`chat` 加 `--refresh`：无论当前快照是否新鲜，都会先校验密钥，再运行仓库的 `decrypt_all.py`，把 `decrypted_user/` 同步到 `decrypted/`，清除旧缓存后读取，`data.refresh` 带出本次重新解密结果。密钥失效时禁止自动解密；脚本报错、产物缺失或同步失败时返回 `status=blocked`、退出码 3，不会用旧快照冒充最新结果。每个读取请求只执行一次，失败不重试。未加 `--refresh` 时行为完全不变。

校验密钥有效性请使用 `--mode check`：它只解密原始库第 1 页首块并核对 SQLite 头偏移 0/1/4/5/7，避免手工拼整页头部字节造成误判。

## 9. 安全与隐私

- 默认所有数据留在用户本机；技能不联网上传聊天内容。仅当用户明确点名 AIPDD 时，才把指定素材发往该网关。
- 输出 JSON 与摘要可能含个人身份信息与账号标识，对外分享前必须脱敏。
- 使用者需自行确认对聊天数据的合法访问权限，并遵守适用法律法规与平台条款。
