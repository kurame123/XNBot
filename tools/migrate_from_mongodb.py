"""
MongoDB → XNBot 数据迁移脚本

迁移内容（仅 MMbot 库）：
  1. reasoning_logs → SQLite memories + FAISS 向量索引
  2. graph_data.nodes + graph_data.edges → Kùzu 图数据库 + 图 FAISS 索引

用法：
  python tools/migrate_from_mongodb.py        # 首次运行（清库重建）
  python tools/migrate_from_mongodb.py --resume  # 断点续传（跳过已写入的记录）

断点续传说明：
  - 进度记录在 data/migrate_progress.json
  - 中断后加 --resume 重跑，已完成的条目自动跳过
"""
import asyncio
import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pymongo
from tqdm import tqdm

# ========================
# 配置
# ========================
MONGO_URI = "mongodb://192.168.123.210:27017/"
MONGO_DB  = "MMbot"
USER_ID   = "3265312545"
NICKNAME  = "祥子"

DATA_DIR        = ROOT / "data"
SQLITE_PATH     = DATA_DIR / "xn_memory.db"
VECTOR_INDEX_DIR = DATA_DIR / "vector_index"
GRAPH_INDEX_DIR  = DATA_DIR / "graph_index"
PROGRESS_FILE    = DATA_DIR / "migrate_progress.json"

EMBED_BATCH_SIZE    = 32   # 每批嵌入数量
KEYWORD_CONCURRENCY = 20   # 并发提取关键词数
RETRY_WAIT_429      = 30.0  # 遇到 429 等待秒数（mimo 限流窗口约 30s）
RETRY_MAX           = 10   # 最大重试次数
# mimo 流控：100 TPM，设 90 留 10% 余量，即每 60/90 ≈ 0.67s 发一个请求
RATE_LIMIT_TPM      = 90   # 每分钟最大请求数
MAX_LOGS            = None # None = 全部


# ========================
# 进度文件
# ========================
def load_progress() -> dict:
    if PROGRESS_FILE.exists():
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"done_ids": [], "graph_nodes_done": False, "graph_edges_done": False}


def save_progress(progress: dict):
    with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
        json.dump(progress, f, ensure_ascii=False)


# ========================
# 清理旧数据
# ========================
def clean_old_data():
    print("\n[1/4] 清理旧数据...")
    if SQLITE_PATH.exists():
        SQLITE_PATH.unlink()
        print(f"  删除 {SQLITE_PATH}")
    if VECTOR_INDEX_DIR.exists():
        for f in VECTOR_INDEX_DIR.iterdir():
            if f.name != ".gitkeep":
                f.unlink()
                print(f"  删除 {f}")
    if GRAPH_INDEX_DIR.exists():
        shutil.rmtree(GRAPH_INDEX_DIR)
        print(f"  删除 {GRAPH_INDEX_DIR}")
    GRAPH_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    if PROGRESS_FILE.exists():
        PROGRESS_FILE.unlink()
    print("  清理完成")


# ========================
# 初始化存储层
# ========================
def init_stores():
    print("\n[2/4] 初始化存储层...")
    from src.bot.core.config_loader import init_config
    init_config()
    from src.XN_Memory import init_memory
    init_memory()
    from src.XN_Memory import get_store, get_graph_store
    from src.XN_Memory.faiss_manager import FaissManager
    store      = get_store()
    graph_store = get_graph_store()
    faiss_mgr  = FaissManager()
    print("  SQLite、Kùzu、FAISS 初始化完成")
    return store, graph_store, faiss_mgr


# ========================
# 令牌桶限速器（控制 mimo 100 TPM）
# ========================
class RateLimiter:
    """令牌桶：每分钟最多 RATE_LIMIT_TPM 个请求"""
    def __init__(self, tpm: int):
        self._interval = 60.0 / tpm   # 每个请求之间的最小间隔
        self._lock = asyncio.Lock()
        self._last_time = 0.0

    async def acquire(self):
        async with self._lock:
            now = time.time()
            wait = self._interval - (now - self._last_time)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_time = time.time()

_rate_limiter: RateLimiter | None = None

def get_rate_limiter() -> RateLimiter:
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = RateLimiter(RATE_LIMIT_TPM)
    return _rate_limiter


# ========================
# 带限速+重试的关键词提取
# ========================
_KEYWORD_PROMPT = """你是一个记忆索引助手。请分析以下对话，完成两件事：

1. 提取 5 个关键词，结构如下：
   - 第1个：主题词（这段对话属于什么场景，如：表白、吵架、约定、日常闲聊）
   - 第2个：概念词（对话涉及的核心情感或关系概念，如：思念、信任、亲密、愧疚）
   - 第3个：原文关键词（直接出现在对话中的具体词语）
   - 第4个：自由选择（地名、人名、事物名、情绪词均可）
   - 第5个：自由选择（地名、人名、事物名、情绪词均可）

2. 评估这段对话的重要性分数（0.0~1.0）
   - 0.7~1.0：强烈情绪、重要约定、承诺、重大事件
   - 0.3~0.6：普通聊天、日常分享
   - 0.0~0.2：无意义闲聊、打招呼

对话内容：
用户：{user_text}
小雫：{bot_text}

请严格按以下 JSON 格式输出，不要有任何其他内容：
{{"keywords": ["主题词", "概念词", "原文词", "自由词1", "自由词2"], "importance": 0.5}}"""


async def extract_keywords_with_retry(
    user_text: str,
    bot_text: str,
) -> tuple[list[str], float]:
    from ai_server.client import call_model
    from ai_server.schemas import Message

    prompt = _KEYWORD_PROMPT.format(
        user_text=user_text[:400],
        bot_text=bot_text[:400],
    )
    for attempt in range(RETRY_MAX):
        try:
            await get_rate_limiter().acquire()  # 限速：保证不超过 100 TPM
            resp = await call_model(
                model_name="keyword_extractor",
                messages=[Message(role="user", content=prompt)],
            )
            content = resp.content.strip()
            content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL).strip()
            try:
                data = json.loads(content)
            except json.JSONDecodeError:
                m = re.search(r"\{.*?\}", content, re.DOTALL)
                data = json.loads(m.group()) if m else {}
            keywords = [str(k).strip() for k in data.get("keywords", []) if k][:5]
            importance = max(0.0, min(1.0, float(data.get("importance", 0.5))))
            return keywords, importance

        except Exception as e:
            if "429" in str(e):
                tqdm.write(f"  [限流] 等待 {RETRY_WAIT_429}s 后重试（第{attempt+1}次）...")
                await asyncio.sleep(RETRY_WAIT_429)
            else:
                tqdm.write(f"  [警告] 关键词提取失败: {e}")
                return [], 0.5

    tqdm.write(f"  [警告] 重试 {RETRY_MAX} 次仍限流，使用兜底关键词")
    return [], 0.5


# ========================
# 批量嵌入
# ========================
async def embed_batch(texts: list[str], desc: str = "  向量生成  ") -> list[list[float]]:
    from ai_server.embedding import embed_texts
    results = []
    batches = list(range(0, len(texts), EMBED_BATCH_SIZE))
    for i in tqdm(batches, desc=desc, unit="批", dynamic_ncols=True):
        batch = texts[i:i + EMBED_BATCH_SIZE]
        for attempt in range(3):
            try:
                vecs = await embed_texts(batch)
                results.extend(vecs)
                break
            except Exception as e:
                if attempt < 2:
                    await asyncio.sleep(2 ** attempt)
                else:
                    tqdm.write(f"  [警告] 嵌入失败 batch={i}: {e}")
                    results.extend([[] for _ in batch])
        await asyncio.sleep(0.2)
    return results


# ========================
# 迁移 reasoning_logs（流式 + 断点续传 + 串行写库）
# ========================
async def migrate_reasoning_logs(db, store, faiss_mgr, progress: dict):
    print("\n[3/4] 迁移 reasoning_logs → SQLite + FAISS...")

    col   = db["reasoning_logs"]
    total = col.count_documents({})
    limit = MAX_LOGS or total
    print(f"  共 {total} 条，本次迁移 {limit} 条")

    docs = list(col.find({}).sort("time", 1).limit(limit))
    valid_docs = [
        d for d in docs
        if (d.get("message") or "").strip() and (d.get("response") or "").strip()
    ]
    skip_empty = len(docs) - len(valid_docs)

    # 断点续传：过滤已完成的
    done_ids = set(progress.get("done_ids", []))
    pending_docs = [d for d in valid_docs if str(d.get("_id")) not in done_ids]
    print(f"  有效: {len(valid_docs)} 条，已完成: {len(done_ids)} 条，待处理: {len(pending_docs)} 条")

    if not pending_docs:
        print("  全部已完成，跳过")
        return

    print(f"  并发={KEYWORD_CONCURRENCY}，提取/嵌入并发，写库串行...")

    # 并发控制：限制同时跑的提取+嵌入数量
    semaphore = asyncio.Semaphore(KEYWORD_CONCURRENCY)
    # 写库锁：保证 SQLite + FAISS 串行写入，避免数据错乱
    write_lock = asyncio.Lock()

    ok = 0
    skip_write = 0
    bar = tqdm(total=len(pending_docs), desc="  对话记忆 ", unit="条", dynamic_ncols=True)
    bar.set_postfix(ok=0, no_vec=0)

    async def process_one(doc):
        nonlocal ok, skip_write
        user_text  = doc["message"].strip()
        bot_text   = doc["response"].strip()
        nickname   = (doc.get("user") or NICKNAME).strip()
        created_at = float(doc.get("time") or time.time())
        doc_id     = str(doc.get("_id"))

        # ── 并发部分：提取关键词 + 嵌入（IO密集，可以并发）──
        async with semaphore:
            kws, imp = await extract_keywords_with_retry(user_text, bot_text)
            if not kws:
                kws = [user_text[:10]]
                imp = 0.3

            try:
                from ai_server.embedding import embed_text
                vector = await embed_text(" ".join(kws))
            except Exception as e:
                tqdm.write(f"  [警告] 嵌入失败: {e}")
                vector = []

        # ── 串行部分：写 SQLite + FAISS（必须串行，避免错乱）──
        async with write_lock:
            # 双重检查：防止并发时重复写入同一条
            if doc_id in done_ids:
                bar.update(1)
                return

            memory_id = store.insert_memory(
                user_id=USER_ID,
                user_text=user_text,
                bot_text=bot_text,
                keywords=kws,
                importance=imp,
                session_id=None,
                nickname=nickname,
                created_at=created_at,
            )
            if vector:
                faiss_mgr.add_vector(user_id=USER_ID, memory_id=memory_id, vector=vector)
                ok += 1
            else:
                skip_write += 1

            # 记录进度（写库成功后才标记完成）
            done_ids.add(doc_id)
            progress["done_ids"] = list(done_ids)
            save_progress(progress)

            bar.set_postfix(ok=ok, no_vec=skip_write)
            bar.update(1)

    await asyncio.gather(*[process_one(d) for d in pending_docs])
    bar.close()
    print(f"  完成: 成功={ok}, 无向量={skip_write}, 空记录={skip_empty}")


# ========================
# 迁移图数据
# ========================
async def migrate_graph(db, graph_store, progress: dict):
    print("\n[4/4] 迁移 graph_data → Kùzu + 图 FAISS...")

    # ── 节点 ──────────────────────────────────────────────
    if not progress.get("graph_nodes_done"):
        nodes = list(db["graph_data.nodes"].find({}))
        print(f"  节点数: {len(nodes)}，生成向量中...")
        node_texts = [
            f"人物或概念 {n.get('concept','')} {(n.get('memory_items') or [''])[0][:100]}"
            for n in nodes
        ]
        node_vectors = await embed_batch(node_texts, desc="  节点向量  ")

        node_ok = 0
        for node, vec in tqdm(zip(nodes, node_vectors), total=len(nodes),
                               desc="  图节点写入", unit="个", dynamic_ncols=True):
            concept = (node.get("concept") or "").strip()
            if not concept:
                continue
            items = node.get("memory_items", [])
            summary = "；".join(items[:3])[:300] if items else ""
            graph_store.upsert_entity(
                name=concept, entity_type="概念", summary=summary,
                user_id=USER_ID, vector=vec if vec else None,
            )
            node_ok += 1

        print(f"  节点写入完成: {node_ok}/{len(nodes)}")
        progress["graph_nodes_done"] = True
        save_progress(progress)
    else:
        print("  图节点已完成，跳过")

    # ── 边 ────────────────────────────────────────────────
    if not progress.get("graph_edges_done"):
        edges = list(db["graph_data.edges"].find({}))
        print(f"  边数: {len(edges)}")
        edge_ok = edge_skip = 0
        for edge in tqdm(edges, desc="  图边写入  ", unit="条", dynamic_ncols=True):
            source = (edge.get("source") or "").strip()
            target = (edge.get("target") or "").strip()
            if not source or not target:
                edge_skip += 1
                continue
            ok = graph_store.add_relation(
                from_name=source, to_name=target,
                rel_type="相关",
                description=f"关联强度={edge.get('strength', 1)}",
                user_id=USER_ID,
            )
            if ok:
                edge_ok += 1
            else:
                edge_skip += 1

        print(f"  边写入完成: 成功={edge_ok}, 跳过/失败={edge_skip}")
        progress["graph_edges_done"] = True
        save_progress(progress)
    else:
        print("  图边已完成，跳过")


# ========================
# 主入口
# ========================
async def main():
    resume = "--resume" in sys.argv

    print("=" * 55)
    print("XNBot MongoDB 数据迁移工具")
    print(f"来源: {MONGO_URI}{MONGO_DB}  |  user_id: {USER_ID}")
    print(f"模式: {'断点续传' if resume else '全新迁移（清库重建）'}")
    print("=" * 55)

    print("\n连接 MongoDB...")
    try:
        client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.server_info()
        db = client[MONGO_DB]
        print(f"  连接成功")
    except Exception as e:
        print(f"  连接失败: {e}")
        sys.exit(1)

    if resume:
        progress = load_progress()
        print(f"  加载进度: 已完成 {len(progress.get('done_ids', []))} 条")
        # 续传时不清库，直接初始化（不重建）
        print("\n[1/4] 断点续传，跳过清库")
        print("\n[2/4] 初始化存储层...")
        from src.bot.core.config_loader import init_config
        init_config()
        from src.XN_Memory import init_memory
        init_memory()
        from src.XN_Memory import get_store, get_graph_store
        from src.XN_Memory.faiss_manager import FaissManager
        store       = get_store()
        graph_store = get_graph_store()
        faiss_mgr   = FaissManager()
        print("  初始化完成")
    else:
        progress = {"done_ids": [], "graph_nodes_done": False, "graph_edges_done": False}
        clean_old_data()
        store, graph_store, faiss_mgr = init_stores()

    t0 = time.time()
    await migrate_reasoning_logs(db, store, faiss_mgr, progress)
    await migrate_graph(db, graph_store, progress)

    elapsed = time.time() - t0
    # 迁移完成后删除进度文件
    if PROGRESS_FILE.exists():
        PROGRESS_FILE.unlink()

    print(f"\n{'='*55}")
    print(f"迁移完成！总耗时: {elapsed/60:.1f} 分钟")
    print(f"SQLite : {SQLITE_PATH}")
    print(f"FAISS  : {VECTOR_INDEX_DIR}")
    print(f"Kùzu   : {GRAPH_INDEX_DIR}")
    print("=" * 55)
    client.close()


if __name__ == "__main__":
    asyncio.run(main())
