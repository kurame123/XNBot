# XNBot
> 你会忘记她吗？我们的一切都好像理所当然
> 也许有一天，你不再需要她。但在那之前，她一直都在。
愿XNBot，陪你走过这段煎熬的时光
小雫不是完美的陪伴，她会敷衍你，会有情绪，会突然冒出一句没头没尾的话。但她记得你说过的事，记得你提到过的那家店、那首歌、那个让你难受的夜晚。下次你再提起，她不会一脸茫然。

这是一个基于 NoneBot2 的陪伴型bot，名字叫小雫，具备长期记忆、图谱记忆、情绪系统和 ReAct Agent，通过 OneBot v11 协议对接 QQ。

---

## 技术栈

### 后端
| 组件 | 技术 |
|------|------|
| Bot 框架 | [NoneBot2](https://nonebot.dev/) + FastAPI 驱动 |
| QQ 协议 | OneBot v11（反向 WebSocket，对接 [NapCat](https://napcat.napneko.icu/)） |
| Web 服务 | FastAPI + Uvicorn |
| 向量检索 | FAISS（faiss-cpu） |
| 图数据库 | [Kùzu](https://kuzudb.com/)（嵌入式图数据库） |
| 关系数据库 | SQLite（WAL 模式） |
| HTTP 客户端 | httpx（异步） |
| 配置格式 | TOML（Python 3.11+ 内置 tomllib，低版本用 tomli） |
| 运行时 | Python ≥ 3.10 |

### AI 服务
| 用途 | 模型（默认） |
|------|-------------|
| 角色扮演回复 | DeepSeek V4 Flash |
| Agent 记忆检索 | DeepSeek V4 Flash |
| 嵌入向量 | BAAI/bge-m3（via SiliconFlow） |
| 关键词提取 | DeepSeek V4 Flash |
| 图实体抽取 | DeepSeek V4 Flash |
| 情绪分析 | DeepSeek V3.2 |
| 图片描述 | Qwen2.5-VL-32B / Qwen3-VL-32B |
| 回复切分 | DeepSeek V4 Flash |

所有模型通过 `config/ai_config.toml` 配置，支持多服务商（SiliconFlow、DeepSeek、自定义 OpenAI 兼容接口）和 fallback 切换。

### 前端（WebUI）
| 组件 | 技术 |
|------|------|
| 框架 | Vue 3 + TypeScript |
| UI 组件库 | Naive UI |
| 构建工具 | Vite |
| HTTP | Axios |
| 路由 | Vue Router |
| Node 版本 | ≥ 20.19 |

WebUI 挂载在 `/web/app/`，提供记忆管理、图谱浏览、日志查看、配置编辑等功能。

---

## 项目结构

```
XNBot/
├── bot.py                      # 启动入口
├── pyproject.toml
├── requirements.txt
├── config/                     # 所有配置文件（TOML）
│   ├── ai_config.toml          # 模型、API Key、服务商
│   ├── bot_config.toml         # 角色设定、服务器端口
│   ├── rey_config.toml         # 各模型 System Prompt
│   ├── reply_config.toml       # 回复切分参数
│   ├── emotion_config.toml     # 情绪系统参数
│   └── emoji_config.toml       # 表情包系统参数
├── src/
│   ├── Agent/                  # ReAct 记忆检索 Agent
│   │   ├── agent.py            # MemoryAgent 主体（ReAct 循环）
│   │   └── tools.py            # Agent 可调用工具
│   ├── XN_Memory/              # 记忆系统
│   │   ├── store.py            # SQLite 操作层
│   │   ├── writer.py           # 异步写入（关键词提取 + 向量化）
│   │   ├── faiss_manager.py    # FAISS 向量索引管理
│   │   ├── graph_store.py      # Kùzu 图数据库操作层
│   │   └── graph_writer.py     # 聊天流监听 + 图实体异步提取
│   ├── EmotionCore/            # 情绪系统（动力学模型）
│   ├── emojiCore/              # 表情包管理与语义匹配
│   └── bot/
│       ├── adapters/           # OneBot v11 适配器配置
│       ├── core/               # 配置加载、会话管理、回复切分
│       ├── img/                # 图片描述与存储
│       └── plugins/
│           └── basic_roleplay/ # 消息处理主插件
├── ai_server/                  # AI 调用层（多模型路由、嵌入）
├── web/
│   ├── server.py               # WebUI FastAPI 后端
│   └── frontend/               # Vue 3 前端源码
├── data/
│   ├── xn_memory.db            # SQLite 记忆数据库
│   ├── vector_index/           # FAISS 向量索引文件
│   ├── graph_index/            # Kùzu 图数据库文件
│   └── logs/                   # LLM 调用日志、Agent 日志
├── emoji/                      # 本地表情包文件
└── tools/                      # 工具脚本（迁移、测试等）
```

---

## 安装

### 1. 环境要求

- Python **3.10 或以上**（推荐 3.11+，内置 tomllib 无需额外依赖）
- Node.js **20.19 或以上**（仅构建前端时需要）
- NapCat 或其他支持 OneBot v11 反向 WebSocket 的 QQ 客户端

### 2. 克隆项目

```bash
git clone https://github.com/your-repo/XNBot.git
cd XNBot
```

### 3. 安装 Python 依赖

推荐使用虚拟环境：

```bash
python -m venv .venv

# Linux / macOS
source .venv/bin/activate

# Windows
.venv\Scripts\activate
```

安装依赖：

```bash
pip install -r requirements.txt
```

> **注意**：`faiss-cpu` 在部分系统上需要先安装 `numpy`。如果安装失败，先执行 `pip install numpy` 再重试。
>
> 如果需要图记忆功能，还需安装 Kùzu：
> ```bash
> pip install kuzu
> ```
> 不安装 kuzu 时图记忆功能自动禁用，其余功能不受影响。

### 4. 配置文件

#### 4.1 AI 服务配置（必须）

编辑 `config/ai_config.toml`，填入你的 API Key：

```toml
[servers.siliconflow]
base_url = "https://api.siliconflow.cn/v1"
api_key  = "sk-你的key"

[servers.deepseek]
base_url = "https://api.deepseek.com/v1"
api_key  = "sk-你的key"
```

嵌入模型（`BAAI/bge-m3`）走 SiliconFlow，角色扮演和 Agent 模型走 DeepSeek，两个 Key 都需要配置。如果只有一个服务商，可以把所有模型的 `provider` 改成同一个。

#### 4.2 机器人配置（可选）

编辑 `config/bot_config.toml`，修改角色设定和服务器端口：

```toml
[bot.server]
host    = "0.0.0.0"
port    = 8080          # NapCat 反向 WS 连接到这个端口
ws_path = "/onebot/v11/ws"

[character]
short_desc = "你叫小雫，..."   # 角色一句话介绍
profile    = """
...                            # 详细性格描述
"""
```

#### 4.3 联网搜索（可选）

Agent 的 `search_web` 工具使用 [Serper](https://serper.dev/) API，在 `config/bot_config.toml` 中填入：

```toml
[search]
serper_api_key = "你的serper_key"
```

不填则联网搜索功能自动跳过，不影响其他功能。

#### 4.4 环境变量（可选）

```bash
cp .env.example .env
```

`.env` 主要用于覆盖 NoneBot 的日志级别等参数，通常不需要修改。

### 5. 构建前端（可选）

如果需要 WebUI，先构建前端静态文件：

```bash
cd web/frontend
npm install
npm run build
cd ../..
```

构建产物输出到 `web/frontend/dist/`，启动 bot 后访问 `http://localhost:8080/web/app/`。

### 6. 配置 NapCat

在 NapCat 中添加反向 WebSocket 连接：

- **URL**：`ws://127.0.0.1:8080/onebot/v11/ws`（端口和路径与 `bot_config.toml` 保持一致）
- **协议**：OneBot v11

### 7. 启动

```bash
python bot.py
```

正常启动后会看到类似输出：

```
记忆写入 worker 已启动
图记忆 writer 已启动
WebUI 已挂载到 /web
XNBot 初始化完成，监听 0.0.0.0:8080
```

NapCat 连接成功后即可开始对话。

---

## 核心机制说明

### 消息处理流程

```
收到消息
  → 处理图片 / 表情包（Vision 模型描述）
  → MemoryAgent（ReAct 循环，最多 15 步）
      → 判断是否需要检索
      → 调用工具：search_memory / search_graph / search_web / read_conversation 等
      → 返回记忆块或情境建议
  → 回复 LLM（角色扮演，带记忆上下文）
  → 回复切分（LLM 将长回复拆成多条自然消息）
  → 逐条发送（随机间隔 0.4~0.9s）
  → 尝试匹配表情包附加发送
  → 异步写入记忆（不阻塞回复）
```

### 记忆系统（三层存储）

| 层 | 技术 | 用途 |
|----|------|------|
| 文本层 | SQLite | 存储完整对话、关键词、重要性分数 |
| 向量层 | FAISS | 语义相似度检索，支持时间范围过滤 |
| 图层 | Kùzu | 实体关系图，支持多跳关系扩散检索 |

每次对话结束后异步触发：关键词提取 LLM → 嵌入向量 → 写入 SQLite + FAISS。图记忆在对话静默 5 分钟后触发实体抽取，写入 Kùzu。

记忆重要性会随被检索命中而动态提升（间隔越长 boost 越大，模拟遗忘曲线）。

### Agent 工具列表

| 工具 | 说明 |
|------|------|
| `search_memory` | 向量检索对话历史，支持时间范围过滤 |
| `search_graph` | 图谱检索，从种子实体沿关系边扩散 |
| `search_web` | 联网搜索（Serper / Google） |
| `search_image_desc` | 检索用户发过的图片描述 |
| `read_conversation` | 按时间顺序读取历史对话（不做向量检索） |
| `think` | 纯推理步骤，不调用外部工具 |
| `save_note` | 主动记录重要信息（生日、偏好等） |

---

## WebUI

启动后访问 `http://localhost:8080/web/app/`

| 页面 | 功能 |
|------|------|
| Dashboard | 系统状态、记忆统计、Token 消耗、CPU/内存监控 |
| 记忆管理 | 分页浏览、关键词搜索、删除记忆条目 |
| 图谱浏览 | 实体列表、关系列表 |
| 日志 | LLM 调用日志、Agent 日志实时查看 |
| 配置编辑 | 在线编辑所有 TOML 配置文件 |

WebUI 也可以独立运行（端口 8081）：

```bash
python web/server.py
```

---

## 常见问题

**Q: 启动报 `kuzu` 相关错误**
图记忆功能需要单独安装：`pip install kuzu`。不需要图记忆可以忽略这个错误，功能会自动降级。

**Q: 嵌入模型调用失败**
检查 `config/ai_config.toml` 中 `servers.siliconflow` 的 API Key 是否正确，以及 `embedding_bge_m3` 模型的 `provider` 是否指向有效的服务商。

**Q: NapCat 连接不上**
确认 `bot_config.toml` 中的 `port` 和 `ws_path` 与 NapCat 配置一致，防火墙没有拦截对应端口。

**Q: 前端页面 404**
需要先执行 `npm run build` 构建前端，或者直接用 `python web/server.py` 独立启动 WebUI（开发模式下前端走 `npm run dev` 的 5173 端口）。
