"""
单独重跑图数据迁移（节点 + 边）
用于图迁移失败后单独补跑，不影响已有的对话记忆数据

用法：
  python tools/migrate_graph_only.py
"""
import asyncio
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pymongo
from tqdm import tqdm

MONGO_URI       = "mongodb://192.168.123.210:27017/"
MONGO_DB        = "MMbot"
USER_ID         = "3265312545"
GRAPH_INDEX_DIR = ROOT / "data" / "graph_index"
EMBED_BATCH_SIZE = 32


async def embed_batch(texts: list[str], desc: str = "  向量生成") -> list[list[float]]:
    from ai_server.embedding import embed_texts
    results = []
    for i in tqdm(range(0, len(texts), EMBED_BATCH_SIZE), desc=desc, unit="批", dynamic_ncols=True):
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


async def main():
    print("=" * 50)
    print("图数据单独迁移工具（MMbot → Kùzu）")
    print("=" * 50)

    # 连接 MongoDB
    print("\n连接 MongoDB...")
    client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    client.server_info()
    db = client[MONGO_DB]
    print("  连接成功")

    # 清空旧图数据库
    print(f"\n清空旧图数据库: {GRAPH_INDEX_DIR}")
    if GRAPH_INDEX_DIR.exists():
        shutil.rmtree(GRAPH_INDEX_DIR)
    GRAPH_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    print("  清空完成")

    # 初始化
    print("\n初始化存储层...")
    from src.bot.core.config_loader import init_config
    init_config()
    from src.XN_Memory.graph_store import GraphStore
    graph_store = GraphStore()
    print("  Kùzu 初始化完成")

    t0 = time.time()

    # ── 节点 ──────────────────────────────────────────────
    nodes = list(db["graph_data.nodes"].find({}))
    print(f"\n节点数: {len(nodes)}，生成向量中...")

    node_texts = [
        f"人物或概念 {n.get('concept','')} {(n.get('memory_items') or [''])[0][:100]}"
        for n in nodes
    ]
    node_vectors = await embed_batch(node_texts, desc="  节点向量")

    node_ok = 0
    for node, vec in tqdm(zip(nodes, node_vectors), total=len(nodes),
                          desc="  图节点写入", unit="个", dynamic_ncols=True):
        concept = (node.get("concept") or "").strip()
        if not concept:
            continue
        items = node.get("memory_items", [])
        summary = "；".join(items[:3])[:300] if items else ""
        graph_store.upsert_entity(
            name=concept,
            entity_type="概念",
            summary=summary,
            user_id=USER_ID,
            vector=vec if vec else None,
        )
        node_ok += 1
    print(f"  节点写入完成: {node_ok}/{len(nodes)}")

    # ── 边 ────────────────────────────────────────────────
    edges = list(db["graph_data.edges"].find({}))
    print(f"\n边数: {len(edges)}")

    edge_ok = edge_skip = 0
    for edge in tqdm(edges, desc="  图边写入  ", unit="条", dynamic_ncols=True):
        source = (edge.get("source") or "").strip()
        target = (edge.get("target") or "").strip()
        if not source or not target:
            edge_skip += 1
            continue
        ok = graph_store.add_relation(
            from_name=source,
            to_name=target,
            rel_type="相关",
            description=f"关联强度={edge.get('strength', 1)}",
            user_id=USER_ID,
        )
        if ok:
            edge_ok += 1
        else:
            edge_skip += 1

    print(f"  边写入完成: 成功={edge_ok}, 失败={edge_skip}")

    elapsed = time.time() - t0
    print(f"\n完成！耗时: {elapsed:.1f}s")
    print(f"Kùzu: {GRAPH_INDEX_DIR}")
    client.close()


if __name__ == "__main__":
    asyncio.run(main())
