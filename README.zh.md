# Holographic：Hermes Agent 的本地记忆

[![Hermes Agent: Plugin](https://img.shields.io/badge/Hermes%20Agent-Plugin-purple)](https://github.com/NousResearch/hermes-agent)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue)](LICENSE)
[![Hermes: v0.21.7+](https://img.shields.io/badge/Hermes-v0.21.7%2B-green)](#安装)
[![Tests](https://github.com/itpartypattaya/hermes-plugin-holographic/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/itpartypattaya/hermes-plugin-holographic/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/itpartypattaya/hermes-plugin-holographic)](https://github.com/itpartypattaya/hermes-plugin-holographic/releases/latest)

[English](README.md) · [Русский](README.ru.md) · **中文**

这是 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 的长期记忆插件。Agent（智能体）把关于人、项目和约定的事实存进你电脑或服务器上的一个文件，回答之前自动取出相关的几条。默认情况下数据全部留在本地：不需要 API 密钥，不联网，也不调用模型。

本文是精简版，列出了全部功能、操作、设置和命令。细节、实测数据和少见情况请看[英文 README](README.md) 和 [docs](docs) 目录。

这个插件原先是 Hermes 内核的一部分，2026 年 10 月起由 [itpartypattaya](https://github.com/itpartypattaya) 维护。名称、设置和数据库都没有变，原有的事实会保留。

## 功能

- **回答前自动回忆。** 每条消息最多取出五条相关事实，作为数据而不是指令交给模型。遇到“好的，谢谢”之类的话不会回忆任何内容；已经给模型看过的事实，几轮之内不再重复。
- **事实变了会提醒。** 如果之前给模型看过的事实在别的聊天里被修改，下一条消息会带上它的新内容。
- **保留历史。** 事实可以更改、结束、更正、撤销，也可以查询某一天有效的是哪个版本。
- **彻底忘记。** `forget` 会删除事实及其所有版本，并重写数据库文件，不留残余文本。
- **区分来源。** 是本人说的、本人确认的，还是 Agent 自己推断的，会影响事实的可信度。未经确认的推断会标上 `(inferred)`。
- **发现重复和矛盾。** 会提示合并重复的事实；如果合并会丢掉数字、日期或否定词，插件会拒绝。
- **关联名称。** 同一个人或项目的不同叫法归为一条记录，还能查找同时涉及多个名称的事实。
- **支持三十种语言，不要求逐字相同**（见[语言](#语言)）。
- **不保存机密。** 带有具体值的密码、密钥、令牌和 PIN 码、银行卡号，以及写给 Agent 的命令，在写入时会被拒绝，回忆和发送前还会再查一遍。检查依靠规则匹配，不能保证全部拦住。
- **分开存放。** 可以按 profile（配置）、用户、聊天或话题使用独立的数据库。
- **可选功能，默认全部关闭：** 语义搜索、重排序、自动提取偏好和决定、事实关联图、任务结果日志、与电脑端记忆互通、记忆地图。

![架构图：消息如何经过检索和筛选，写入如何经过检查](diagram/architecture.svg)

**每一轮都要遵守的规则，请写进 Hermes 的内置记忆**（`MEMORY.md`、`USER.md`）。Holographic 只在消息与事实相关时才会回忆，“始终用中文回答”这类规则很容易被漏掉。

## 安装

```bash
hermes plugins install holographic          # 从插件目录安装
hermes config set memory.provider holographic
```

也可以运行 `hermes memory setup`，然后选择 `holographic`。完成后重启 gateway 或新开一个 CLI 会话，再用 `hermes memory status` 检查。

插件目录里的版本可能比最新发布版旧。要安装指定版本：

```bash
hermes plugins install holographic --ref <标签对应的 40 位提交哈希> --force
```

**运行 `hermes update` 之后记忆不见了？** 事实没有丢，`memory_store.db` 还在原处。重新安装插件（已有副本时加 `--force`），从 `config.yaml` 的 `plugins.disabled` 中删除 `holographic`，设置 `memory.provider: holographic`，然后重启 gateway。

## 命令

在终端中：

| 命令 | 作用 |
|---|---|
| `hermes plugins install holographic` | 安装或更新插件；`--ref` 指定提交，`--force` 覆盖已有副本 |
| `hermes config set memory.provider holographic` | 启用这套记忆 |
| `hermes memory setup` | 设置向导，询问主要参数 |
| `hermes memory status` | 显示当前启用的记忆及其状态 |
| `hermes holographic map --json` | 记忆地图：把数据库导出为 JSON 快照，自动找到数据库。其他参数：`--tz`、`--max-facts` |
| `hermes holographic stats --json` | 只输出两个数字：当前有多少条事实，其中最近七天新增多少。其他参数：`--home` |
| `python <插件目录>/memory_map.py --store PATH --json` | 同上，用于指定的任意数据库。其他参数：`--hermes-home`、`--tz`、`--now`、`--config`、`--max-facts`、`--max-entities` |
| `python <插件目录>/bridge_endpoint.py endpoint --hermes-home <home> --db <store>` | 记忆互通的 Hermes 端；完整命令由 `holomem bridge setup` 给出 |
| `python -m bridge_endpoint candidates --hermes-home <home>` | 查看有多少事实在等你决定是否发往电脑，不显示内容。需在插件目录下运行 |
| `python tools/compare_embeddings.py --db PATH --questions FILE --candidate <名称> <url> <模型> <密钥变量名>` | 用数据库副本比较不同的语义搜索模型。加上 `--yes` 后，事实文本会发送给这些服务商。其他参数：`--env-file`、`--config`、`--set`、`--json`、`--no-words`、`--keep-vectors`、`--verbose` |

开发者命令（`pytest`、`ruff check .`、`hermes plugins validate`，以及评测脚本 `tools/benchmark_rerank.py`、`tools/provenance_probe.py`、`tools/mcnemar_gate.py`）见 [Development](README.md#development)。

在聊天里不用记命令，直接说就行：“记住……”“这个已经不对了”“忘掉关于……的事”“关于……你知道什么”“看看这条事实的历史”“把这两条合并”“整理一下记忆”。Agent 会自己选择合适的操作。

## Agent 的工具

### `fact_store`

| 操作 | 作用 |
|---|---|
| `add` | 保存一条事实：一句简短、独立成立的话。会提示相似的事实、可能的矛盾和旧版本 |
| `search` | 按词搜索，不限词形；`as_of` 查询某天有效的内容，`explain` 说明为什么找到这条事实 |
| `probe` | 某个人或事物的全部事实 |
| `reason` | 同时涉及所有给定名称的事实 |
| `related` | 通过内部向量与某个名称关联的事实，即使没有相同的词 |
| `contradict` | 可能互相矛盾的事实对 |
| `change` | 情况变了：旧内容转入历史 |
| `end` | 不再成立，也没有新内容替代 |
| `correct` | 当初记错了 |
| `revert` | 撤销最近一次更改、结束或更正 |
| `merge` | 合并说同一件事的事实；会丢失细节时拒绝（`accept_loss: true` 可强制合并） |
| `forget` | 连同历史永久删除 |
| `history` | 事实的所有版本：日期、状态、来源 |
| `update` | 修改关键词、标签、类别或可信度 |
| `list` | 事实列表；`as_of` 查询某一天 |
| `stats` | 存了多少、哪些被回忆过、语义搜索是否正常 |
| `export` | 以 Markdown 导出事实，可信度高的在前：每次 10 条，用 `limit` 最多 100 条 |
| `review` | 值得清理的内容：可信度低、60 天没有被回忆、重复、未确认的推断、可疑的名称和别名 |
| `enrich` | 还没有关键词的事实 |
| `entities` | 已知名称及其别名 |
| `alias` | 为人或事物添加别名 |
| `rename` | 改名 |
| `split` | 把误认为同一个的两者分开 |
| `delete_entity` | 移除其实不是名称的条目；事实不受影响 |
| `rebuild_entities` | 重建名称索引 |
| `remove` | 与 `forget` 相同，供旧提示词使用 |
| `help` | 操作的完整说明；仅在 `compact_tools: true` 时可用 |

常用字段：`content` 是正文；`query` 是搜索内容；`fact_id` 是事实编号；`origin` 说明来源（`said` 本人说的，`confirmed` 本人确认的，`inferred` Agent 推断的）；`entities` 说明事实涉及谁或什么，名称只有一个词时，需要在这里写明才能关联；`entity` 是单个名称；`keywords` 是别人可能用来提问、但正文里没有的词；`valid_from` 和 `valid_to` 是开始成立和不再成立的日期；`category` 可取 `user_pref`、`project`、`tool` 或 `general`；此外还有 `tags`、`trust_delta`、`min_trust`、`limit`、`status`；`from` 是 `merge` 时要并入的事实；`expect` 表示只有事实自读取后没有变过才写入；`resume: true` 与 `expect` 一起使用，恢复已结束的事实；`dates: keep` 表示不在“明天”后面补日期；`supersedes` 是 `change` 的旧写法；`store` 指定从电脑收到的数据库，例如 `received:pc`。`fact_feedback` 也支持 `expect` 和 `store`。

### 其他工具

| 工具 | 操作 | 何时可用 |
|---|---|---|
| `fact_feedback` | `helpful` 有用，`unhelpful` 误导，`confirmed` 本人已确认 | 始终可用 |
| `fact_experience` | `recent`、`outcome`、`explain`：某个任务回忆了什么、结果如何 | 设置 `experience: on` 后 |
| `fact_bridge` | `show`、`exclude`、`resolve`、`undo`：哪些事实可以发往电脑 | 配置了向电脑发送后；仅限所有者本人，而且只能在与 Agent 的私聊中使用 |

## 设置

写在 `config.yaml` 的 `plugins.hermes-memory-store` 下。在 Hermes Desktop 中，位置是 **Settings → Memory & Context → Holographic settings → Full config…**。设置在启动时读取，修改后请重启 gateway。

```yaml
memory:
  provider: holographic
plugins:
  hermes-memory-store:
    auto_extract: true
    prefetch_skip_phrases: ["继续", "可以"]
```

数字或取值写错时，记忆会停用，直到改正为止，Agent 会告诉你是哪个参数有问题。有两类例外：`embedding_*` 和 `rerank_*` 中的数字参数会改用默认值或最接近的允许值；`prefetch_clause_coverage`、`prefetch_presence_gate`、`graph_expansion`、`compact_tools`、`embedding_floor_admits` 和 `embedding_long_messages` 遇到无法识别的值时保持关闭。

### 存储与写入

| 参数 | 默认值 | 作用 |
|---|---|---|
| `db_path` | `$HERMES_HOME/memory_store.db` | 数据库位置 |
| `scope` | `profile` | 每个 profile 一个数据库；`user` 每人一个，`chat` 每个聊天一个，`thread` 每个话题一个 |
| `auto_extract` | `false` | 自动保存表达偏好或决定的句子（英语、俄语、乌克兰语、中文、法语、西班牙语、韩语、德语、印尼语）。对助手的命令和行为规则（“始终用德语回答”、“规则：……”）在任何语言中都不会保存：这类规则应放在内置记忆中 |
| `mirror_memory_writes` | `false` | 把内置记忆的条目也复制到这里 |
| `cron_writes` | `true` | 允许定时任务通过明确调用写入事实 |
| `absolute_dates` | `on` | 在“今天”“明天”后面补上日期：`明天 (2026-11-28)` |
| `default_trust` | `0.5` | 新事实的初始可信度；本人说过或确认过的高 0.1，Agent 推断的低 0.1 |
| `compact_tools` | `false` | 使用简短的工具说明：每次请求约 2.5 KB，而不是 9.7 KB |

### 回答前回忆什么

| 参数 | 默认值 | 作用 |
|---|---|---|
| `min_trust_threshold` | `0.3` | 可信度低于此值的事实不会被回忆 |
| `prefetch_min_coverage` | `0.3` | 事实与消息的匹配程度；越高，取出的事实越少、越贴切 |
| `prefetch_repeat_turns` | `6` | 已给出的事实在多少轮内不重复 |
| `prefetch_max_tokens` | `0` | 回忆内容的 token 上限；`0` 表示不设上限，最多五条事实 |
| `prefetch_line_chars` | `600` | 每条事实显示多少字符；`0` 表示显示全文 |
| `prefetch_max_hints` | `0` | 最多允许多少条 wiki 页面指引；`0` 表示不限制 |
| `prefetch_skip_phrases` | — | 遇到这些简短回复时不回忆，例如 `["继续", "可以"]` |
| `prefetch_clause_coverage` | `off` | 实验性：把一条消息里的两个问题分开匹配（俄语和英语） |
| `prefetch_presence_gate` | `false` | 实验性：模型还看得到某条事实时，不再重复给出 |
| `graph_expansion` | `off` | 搜索时补充与关联名称有关的事实，即曾和消息中的名称出现在同一条事实里的名称 |
| `recall_history` | `on` | 标出最近 90 天内改动过的事实 |
| `recall_source` | `off` | 设为 `short` 时显示事实在何时、由谁记录，以及是在本聊天还是其他聊天中 |
| `recall_workspace` | `off` | 标出来自另一个 Git 工作树的事实 |
| `recall_indicator` | `true` | 在聊天中显示“回忆了 2 条事实”之类的提示 |
| `feedback_hint` | `off` | 提醒模型评价用上的事实 |
| `temporal_decay_half_life` | `0` | 事实的权重经过多少天减半；`0` 表示不衰减 |
| `hrr_dim` | `1024` | 内部向量（HRR）的维度，用于查找名称与事实的关联 |
| `hrr_weight` | `0.3` | HRR 在搜索排序中的权重 |

### 任务日志

| 参数 | 默认值 | 作用 |
|---|---|---|
| `experience` | `off` | 记录回忆了哪些事实、任务结果如何：最多保存 30 天，每个数据库最多 1000 条 |
| `experience_trace` | `off` | 同时记录还考虑过哪些事实 |

日志不影响可信度，也不影响搜索。详见 [docs/experience.md](docs/experience.md)。

### 语义搜索（联网）

即使问题和事实没有一个共同的词，也能找到。**事实文本、消息和搜索内容会发送到你指定的地址**；疑似机密的内容不会发送。

```yaml
    embeddings: on
    embedding_url: https://api.openai.com/v1
    embedding_model: text-embedding-3-small
```

| 参数 | 默认值 | 作用 |
|---|---|---|
| `embeddings` | `off` | 启用语义搜索 |
| `embedding_url` | `https://api.openai.com/v1` | 任何兼容 OpenAI 接口的地址，也可以是本地服务器（Ollama） |
| `embedding_model` | `text-embedding-3-small` | 模型；更换后会重新计算所有向量 |
| `embedding_key_env` | — | 存放密钥的环境变量**名称**，不是密钥本身。`OPENAI_API_KEY` 只会自动发往 OpenAI 自己的地址。如果您为其他服务填写了这个名称，请更改：OpenAI 密钥会被发往该服务。请为该服务的密钥使用单独的变量，例如 `GEMINI_API_KEY` |
| `embedding_fallback_url`、`embedding_fallback_model`、`embedding_fallback_key_env` | — | **同一**模型的备用地址 |
| `embedding_reserve_url`、`embedding_reserve_model`、`embedding_reserve_key_env` | — | **另一个**后备模型，使用自己的向量 |
| `embedding_prefetch_facts` | `1` | 仅凭语义可补充多少条事实（0–3） |
| `embedding_long_messages` | `off` | 超过 500 个字符的消息逐句比较 |
| `embedding_weight` | `0.3` | 语义在总分中的权重（最高 0.8） |
| `embedding_min_score` | — | 最低相似度 |
| `embedding_floor_admits` | `off` | 只要达到最低相似度就采用 |
| `embedding_timeout` | `3` | 等待响应的秒数（最多 6） |
| `embedding_catch_up_seconds` | `8` | 每轮结束后用多少秒计算新事实的向量（2–60） |
| `embedding_dimensions` | — | 缩短向量，需要模型支持 |
| `embedding_space` | — | 自定义标记：服务器以原来的名称改用了另一个模型时，请更换它 |

### 重排序（联网，实验性）

由另一个模型在回答前重新排列找到的事实。实测中，无关事实减少约 40%，但找到的相关事实并没有增加，偶尔还会丢掉一条需要的。

| 参数 | 默认值 | 作用 |
|---|---|---|
| `rerank` | `off` | 启用重排序 |
| `rerank_url` | `http://127.0.0.1:8080/v1/rerank` | 不需要密钥的服务器地址，例如 llama-server |
| `rerank_model` | `local-reranker` | 服务器上的模型名称 |
| `rerank_window` | `0.05` | 去掉明显不如最佳结果的事实；`0` 表示不去掉 |
| `rerank_top_k` | `40` | 评估多少条候选事实 |
| `rerank_weight` | `0` | `0` 表示只调整顺序；大于 0 时把得分计入总分 |
| `rerank_scale` | `logit` | 服务器的评分类型：`logit` 或 `unit` |
| `rerank_timeout` | `3` | 等待响应的秒数 |

## 与电脑端记忆互通

[holographic-memory](https://github.com/itpartypattaya/holographic-memory)（`holomem`）是给 Claude Code 和 Codex 用的同类记忆。互通功能只在两者之间传递你选定的事实，并让两边的副本保持一致。支持两种情况：Hermes 和这些 Agent 在同一台电脑上；或者 Hermes 在服务器上，这些 Agent 在你的电脑上（通过 `ssh` 密钥连接）。

1. 在电脑上运行 `holomem bridge setup`。它不会改动任何东西，只会给出现成的配置和命令。
2. 把配置粘贴到 Hermes 的 `config.yaml`，然后重启 gateway：

   ```yaml
   plugins:
     hermes-memory-store:
       bridge_received:
         my-bridge:
           owner_platform: telegram
           owner_user_id: "<你的 id>"
           owner_profile: default     # 可选：只用于这个 profile
           dm_chat_id: "<你的 id>"    # 可选：与 Agent 的私聊
           inbox_chats: []            # 可选：你的其他私聊
           send_from: [profile]       # 可选：允许发往电脑
   ```

3. 在电脑上添加配对：`holomem bridge pair-add <配对名> --config <文件>.json`。
4. 先试运行，不会改动数据：`holomem bridge sync <配对名> --dry-run`；然后正式运行 `holomem bridge sync <配对名>`。查看状态：`holomem bridge status <配对名>`。

没有你的答复，任何事实都不会发往电脑。在私聊中让 Agent 列出等待决定的事实，然后回答“全部”“除了 3 都可以”“都不要”或“这类永远不要”。从电脑收到的事实存放在单独的文件里，只有你能看到。`forget` 会在下次同步时传到对方的副本。详见 [docs/bridge.md](docs/bridge.md)。

## 记忆地图（实验性）

`hermes holographic map --json` 为数据库生成快照：有哪些事实、是谁说的、涉及哪些人和主题、有哪些矛盾、这一周有什么变化。数据库本身不会被改动。[hermes-dashboard](https://github.com/itpartypattaya/hermes-dashboard) 可以把它显示成现成的页面。快照包含个人数据，页面请用密码保护。

```bash
hermes holographic map --json                                 # 完整地图
hermes holographic map --json --tz=+07:00 --max-facts 400     # 日期按此时区显示，最多 400 条事实
hermes -p work holographic map --json > map.json              # 另一个 profile，保存到文件
```

启用这套记忆（`memory.provider: holographic`）后即可使用该命令，它会自动找到数据库和设置。退出码 0：地图已输出。2：没有可显示的地图，即数据库尚不存在，或 `scope` 不是 `profile`，每个人或每个聊天各有自己的数据库。1：数据库无法读取。原因写入 stderr，不包含任何事实文本。要查看某个人或某个聊天的数据库，请指定文件：`memory_map.py --store PATH`。详见 [docs/memory-map.md](docs/memory-map.md)。

## 夜间整理

[hermes-dreaming](https://github.com/itpartypattaya/hermes-dreaming) 每晚把事实与对话相互核对，补充关键词，推荐值得写入内置记忆的内容，询问哪些已经过时、哪些重复，并在 `forget` 之后清除自己的副本。需要单独安装 2.4.0 或更高版本。

## 语言

比较时不要求逐字相同：`deploys` 能找到 `deploy`，“Маши”能找到“Маша”。

- **欧洲：** 英语、俄语、乌克兰语、白俄罗斯语、西班牙语、法语、葡萄牙语、意大利语、德语、荷兰语、波兰语、土耳其语、芬兰语、爱沙尼亚语。
- **亚洲：** 中文、日语、韩语、泰语、印尼语、印地语、孟加拉语、阿拉伯语。
- **非洲：** 阿姆哈拉语、提格里尼亚语、豪萨语、斯瓦希里语、约鲁巴语、索马里语、祖鲁语、南非荷兰语。

各语言的支持程度不同，有些只处理虚词或词尾。同义词和译文不会自动匹配，请使用 `keywords` 或语义搜索。详见 [Languages](README.md#languages)。

## 数据与隐私

- 事实保存在一个 SQLite 文件中，只有文件所有者可以读取。不启用 `embeddings`、`rerank` 和互通功能时，插件不向任何地方发送数据，也没有遥测。
- 被回忆的事实会和整个对话一样，交给 Agent 所用的模型。
- 每个版本都会记录平台、聊天、话题和会话的 ID，以及作者（ID 与显示名）。聊天名称不会记录。
- 子 Agent 只能读取记忆。定时任务只能通过明确调用写入事实（`cron_writes`）。启用语义搜索时，定时任务还会补算缺少的向量，也就是把事实文本发送到你指定的地址。
- `forget` 只清理这个文件，不会清理 Hermes 的对话历史、备份和其他工具的缓存。
- 如果机密还是进了记忆，请用 `forget` 删除那条事实，并更换该机密。

## 限制

- 执行第一次 `merge` 之后，不能直接降级到 0.19.0 以下：0.15–0.18 会拒绝写入这个数据库，Agent 的记忆随之停用。如需降级，要用合并之前的备份。
- 只有在用词、名称或（启用后）语义上与消息相关的事实才会被回忆。消息没有提到的规则不会出现。
- 重复和矛盾是根据特征判断的，只是给你的提示，不是最终结论。
- 需要 `numpy` 和 `snowballstemmer`。没有 `numpy` 时只能按词搜索，没有 `snowballstemmer` 时只能逐字比较。

## 更多资料

[历史与忘记](docs/history.md) · [上下文预算](docs/context-budget.md) · [事实关联图](docs/memory-graph.md) · [任务日志](docs/experience.md) · [记忆互通](docs/bridge.md) · [记忆地图](docs/memory-map.md) · [一条消息两个问题](docs/two-topics.md) · [不重复模型仍能看到的事实](docs/presence-gate.md) · [实测数据](results/BENCHMARK.md) · [版本变更](CHANGELOG.md)

详细文档为英文。许可证：[MIT](LICENSE)；词典的许可证见 [LICENSES](LICENSES) 目录。
