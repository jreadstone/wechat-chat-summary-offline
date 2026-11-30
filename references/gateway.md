# AIPDD 能力使用规则（显式授权才启用）

> 本技能默认**完全本地**。只有用户明确说“用 AIPDD 转写 / 用 AIPDD 理解这张图 / 用 AIPDD 分析”等，才进入本文件流程。普通总结、体检、导入、写报告都不检查配置、不联网、不发送任何数据。

## 1. 懒校验原则

- 用户没有明确提到 AIPDD：**不要**运行 `config-status`、`models`、`check`、`text`、`asr`，也不要提示 Key 缺失。
- 用户明确要求 AIPDD：先检查配置状态。未配置时通过对话框告诉用户：
  1. 访问 `app.aipdd.work` 注册；
  2. 进入“全局设置 → API Key 管理”生成形如 `sk-...` 的 Key；
  3. 把 Key 通过对话框发给我，我会静默写入本地 `config.json`，不回显明文；拿到前不会联网。
- 用户给出 Key 后，用管道静默写入，不要把 Key 放进命令行参数：
  ```powershell
  @'
  sk-xxxxxxxx
  '@ | python3 <SKILL_DIR>/scripts/aipdd_client.py config-init
  ```
  写入后只回报掩码。已存在的真实 `config.json` 不入库、不分发。

## 2. 能力与使用

脚本：`scripts/aipdd_client.py`，纯标准库。模型名一律从实时目录获取，不写死。

```bash
python3 <SKILL_DIR>/scripts/aipdd_client.py config-status   # 本地查看，不联网
python3 <SKILL_DIR>/scripts/aipdd_client.py models          # 列模型（联网）
python3 <SKILL_DIR>/scripts/aipdd_client.py check           # 连通检查（联网）
python3 <SKILL_DIR>/scripts/aipdd_client.py asr --model <转写模型> --file <音频> --language zh
python3 <SKILL_DIR>/scripts/aipdd_client.py text --model <多模态模型> --image <图片路径> --prompt "描述关键信息"
python3 <SKILL_DIR>/scripts/aipdd_client.py text --model <文本模型> --file <消息列表.md> --system "你是聊天分析助手"
```

- ASR 结果作为 `voice_text` 消息并入同一 schema；图片描述写入 `content` 并标注“（AI 图片描述，待人工核实）”。
- 文本模型只产出分析初稿；结论、行动项必须回到原始消息核对时间与发言人后再交付。
- 模型目录变化无需改本技能文件；报错时先看 `models` 返回的可用模型。

## 3. 红线

1. 调用网关即把素材提交到 `api.aipdd.work`。含他人言论、隐私或敏感信息前，先匿名化并向用户确认范围；不确定就不送。
2. 转写、图片理解、文本生成会消耗额度，调用前告知用户会产生调用。
3. 音色克隆类能力不得伪造群内他人声音；本技能不提供公众号/腾讯文档发布能力，AIPDD 仅用于内容增强。
4. Key 不进命令行、不回显明文；若用户怀疑 Key 已暴露，提醒其到后台轮换。
5. 任何网关产物都不改变“默认本地、不发送、不发布”的总体边界。

## 4. 排错

| 现象 | 处理 |
|---|---|
| 未检测到 Key | 按第 1 节通过对话框补充，配置完成前不联网 |
| 401 unauthorized | Key 失效或写错；重新补充并确认环境变量 `AIPDD_API_KEY` 未覆盖 |
| 400 缺少 model | 先跑 `models` 取真实模型名 |
| 503 无可用媒体服务 | 换目录中 `available` 的同类模型或稍后重试 |
| 图片文件不存在 | 用本地绝对路径，或提供 `http(s)` 图片直链 |
