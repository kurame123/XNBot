"""
XNBot WebUI 后端
可独立运行（端口 8081），也可挂载到 bot 的 FastAPI 上（/web/ 路径）

独立启动：
  python web/server.py

挂载到 bot：
  bot.py 中自动挂载，访问 http://host:8080/web/
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional

app = FastAPI(title="XNBot WebUI", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ========================
# 数据模型
# ========================

class ConfigUpdateRequest(BaseModel):
    content: str  # TOML 文本内容


# ========================
# 概览 API
# ========================

@app.get("/api/stats")
def get_stats():
    """获取总体统计数据 + 系统信息 + token 消耗"""
    from src.XN_Memory import get_store, get_graph_store
    import sqlite3, platform, psutil, datetime

    stats = {
        "memory_count": 0,
        "graph_entity_count": 0,
        "graph_relation_count": 0,
        "user_count": 0,
        "bot_name": "",
        "bot_status": "running",
        # 系统信息
        "sys": {},
        # token 统计
        "tokens": {},
    }

    # 记忆统计
    try:
        store = get_store()
        db_path = store.db_path
        conn = sqlite3.connect(str(db_path))
        cur = conn.execute("SELECT COUNT(*) FROM memories")
        stats["memory_count"] = cur.fetchone()[0]
        cur = conn.execute("SELECT COUNT(DISTINCT user_id) FROM memories")
        stats["user_count"] = cur.fetchone()[0]
        conn.close()
    except Exception:
        pass

    # 图统计
    try:
        gs = get_graph_store()
        if gs._conn:
            r = gs._conn.execute("MATCH (e:Entity) RETURN COUNT(e) AS cnt")
            stats["graph_entity_count"] = int(r.get_as_df().iloc[0]["cnt"])
            r = gs._conn.execute("MATCH ()-[r:Relation]->() RETURN COUNT(r) AS cnt")
            stats["graph_relation_count"] = int(r.get_as_df().iloc[0]["cnt"])
    except Exception:
        pass

    # bot 名称
    try:
        from src.bot.core.config_loader import get_bot_config
        cfg = get_bot_config()
        stats["bot_name"] = cfg.get("bot", {}).get("name", "小雫")
    except Exception:
        pass

    # 系统信息
    try:
        cpu_percent = psutil.cpu_percent(interval=0.2)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage('/')
        cpu_freq = psutil.cpu_freq()
        cpu_name = ""
        try:
            import subprocess
            if platform.system() == "Windows":
                result = subprocess.check_output(
                    "wmic cpu get Name /value", shell=True, text=True, timeout=3
                )
                for line in result.splitlines():
                    if "Name=" in line:
                        cpu_name = line.split("=", 1)[1].strip()
                        break
            else:
                with open("/proc/cpuinfo") as f:
                    for line in f:
                        if "model name" in line:
                            cpu_name = line.split(":", 1)[1].strip()
                            break
        except Exception:
            pass
        stats["sys"] = {
            "os": f"{platform.system()} {platform.release()}",
            "cpu_name": cpu_name,
            "cpu_percent": round(cpu_percent, 1),
            "cpu_cores": psutil.cpu_count(logical=False),
            "cpu_threads": psutil.cpu_count(logical=True),
            "cpu_freq_mhz": round(cpu_freq.current) if cpu_freq else None,
            "cpu_freq_max_mhz": round(cpu_freq.max) if cpu_freq and cpu_freq.max else None,
            "mem_total_gb": round(mem.total / 1024**3, 1),
            "mem_used_gb": round(mem.used / 1024**3, 1),
            "mem_percent": round(mem.percent, 1),
            "disk_total_gb": round(disk.total / 1024**3, 1),
            "disk_used_gb": round(disk.used / 1024**3, 1),
            "disk_percent": round(disk.percent, 1),
        }
    except Exception:
        pass

    # token 统计（从 LLM 日志解析）
    try:
        log_path = ROOT / "data" / "logs" / "LLM_LOG.log"
        if log_path.exists():
            today = datetime.date.today().strftime("%Y-%m-%d")
            total_prompt = total_completion = 0
            today_prompt = today_completion = 0
            model_totals: dict = {}

            for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
                # 格式: [model=xxx] prompt=N completion=N total=N
                import re
                m = re.search(r'\[model=([^\]]+)\].*?prompt=(\d+).*?completion=(\d+)', line)
                if m:
                    model = m.group(1)
                    p, c = int(m.group(2)), int(m.group(3))
                    total_prompt += p
                    total_completion += c
                    model_totals[model] = model_totals.get(model, {"prompt": 0, "completion": 0})
                    model_totals[model]["prompt"] += p
                    model_totals[model]["completion"] += c
                    if line.startswith(today) or f"[{today}" in line:
                        today_prompt += p
                        today_completion += c

            stats["tokens"] = {
                "total_prompt": total_prompt,
                "total_completion": total_completion,
                "total_all": total_prompt + total_completion,
                "today_prompt": today_prompt,
                "today_completion": today_completion,
                "today_all": today_prompt + today_completion,
                "by_model": model_totals,
            }
    except Exception:
        pass

    return stats


# ========================
# 记忆 API
# ========================

@app.get("/api/memories")
def list_memories(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user_id: Optional[str] = None,
    keyword: Optional[str] = None,
):
    """分页获取记忆列表"""
    import sqlite3
    from src.XN_Memory import get_store

    store = get_store()
    conn = sqlite3.connect(str(store.db_path))
    conn.row_factory = sqlite3.Row

    conditions = []
    params: list = []

    if user_id:
        conditions.append("user_id = ?")
        params.append(user_id)
    if keyword:
        conditions.append("(user_text LIKE ? OR bot_text LIKE ? OR keywords LIKE ?)")
        params.extend([f"%{keyword}%", f"%{keyword}%", f"%{keyword}%"])

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    total = conn.execute(f"SELECT COUNT(*) FROM memories {where}", params).fetchone()[0]

    offset = (page - 1) * page_size
    rows = conn.execute(
        f"SELECT * FROM memories {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
        params + [page_size, offset],
    ).fetchall()

    conn.close()

    from datetime import datetime
    items = []
    for row in rows:
        d = dict(row)
        d["created_at_str"] = datetime.fromtimestamp(d["created_at"]).strftime("%Y-%m-%d %H:%M:%S")
        items.append(d)

    return {"total": total, "page": page, "page_size": page_size, "items": items}


@app.delete("/api/memories/{memory_id}")
def delete_memory(memory_id: int):
    """删除单条记忆"""
    import sqlite3
    from src.XN_Memory import get_store

    store = get_store()
    conn = sqlite3.connect(str(store.db_path))
    conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/api/memories/users")
def list_users():
    """获取所有用户列表"""
    import sqlite3
    from src.XN_Memory import get_store

    store = get_store()
    conn = sqlite3.connect(str(store.db_path))
    rows = conn.execute(
        "SELECT user_id, nickname, COUNT(*) as count FROM memories GROUP BY user_id ORDER BY count DESC"
    ).fetchall()
    conn.close()
    return [{"user_id": r[0], "nickname": r[1], "count": r[2]} for r in rows]


# ========================
# 图谱 API
# ========================

@app.get("/api/graph/entities")
def list_entities(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user_id: Optional[str] = None,
    keyword: Optional[str] = None,
):
    """分页获取图实体列表"""
    from src.XN_Memory import get_graph_store

    gs = get_graph_store()
    if not gs._conn:
        return {"total": 0, "items": []}

    conditions = []
    params = {}

    if user_id:
        conditions.append("e.user_id = $uid")
        params["uid"] = user_id
    if keyword:
        conditions.append("(e.name CONTAINS $kw OR e.summary CONTAINS $kw)")
        params["kw"] = keyword

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    try:
        r_total = gs._conn.execute(
            f"MATCH (e:Entity) {where} RETURN COUNT(e) AS cnt", params
        )
        total = int(r_total.get_as_df().iloc[0]["cnt"])

        offset = (page - 1) * page_size
        r = gs._conn.execute(
            f"MATCH (e:Entity) {where} RETURN e.id, e.name, e.entity_type, e.summary, e.user_id, e.created_at "
            f"ORDER BY e.created_at DESC SKIP {offset} LIMIT {page_size}",
            params,
        )
        df = r.get_as_df()
        from datetime import datetime
        items = []
        for _, row in df.iterrows():
            items.append({
                "id": int(row["e.id"]),
                "name": row["e.name"],
                "entity_type": row["e.entity_type"],
                "summary": row["e.summary"],
                "user_id": row["e.user_id"],
                "created_at": datetime.fromtimestamp(float(row["e.created_at"])).strftime("%Y-%m-%d %H:%M:%S"),
            })
        return {"total": total, "page": page, "page_size": page_size, "items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/graph/relations")
def list_relations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user_id: Optional[str] = None,
):
    """分页获取图关系列表"""
    from src.XN_Memory import get_graph_store

    gs = get_graph_store()
    if not gs._conn:
        return {"total": 0, "items": []}

    conditions = []
    params = {}
    if user_id:
        conditions.append("r.user_id = $uid")
        params["uid"] = user_id

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    try:
        r_total = gs._conn.execute(
            f"MATCH (a:Entity)-[r:Relation]->(b:Entity) {where} RETURN COUNT(r) AS cnt", params
        )
        total = int(r_total.get_as_df().iloc[0]["cnt"])

        offset = (page - 1) * page_size
        r = gs._conn.execute(
            f"MATCH (a:Entity)-[r:Relation]->(b:Entity) {where} "
            f"RETURN a.name, b.name, r.rel_type, r.description, r.created_at "
            f"ORDER BY r.created_at DESC SKIP {offset} LIMIT {page_size}",
            params,
        )
        df = r.get_as_df()
        from datetime import datetime
        items = []
        for _, row in df.iterrows():
            items.append({
                "from": row["a.name"],
                "to": row["b.name"],
                "rel_type": row["r.rel_type"],
                "description": row["r.description"],
                "created_at": datetime.fromtimestamp(float(row["r.created_at"])).strftime("%Y-%m-%d %H:%M:%S"),
            })
        return {"total": total, "page": page, "page_size": page_size, "items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ========================
# 配置 API
# ========================

CONFIG_FILES = {
    "bot": ROOT / "config" / "bot_config.toml",
    "ai": ROOT / "config" / "ai_config.toml",
    "rey": ROOT / "config" / "rey_config.toml",
    "reply": ROOT / "config" / "reply_config.toml",
    "emotion": ROOT / "config" / "emotion_config.toml",
    "emoji": ROOT / "config" / "emoji_config.toml",
}


@app.get("/api/config/{name}")
def get_config(name: str):
    """获取配置文件内容"""
    if name not in CONFIG_FILES:
        raise HTTPException(status_code=404, detail="配置文件不存在")
    path = CONFIG_FILES[name]
    if not path.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    return {"name": name, "content": path.read_text(encoding="utf-8")}


@app.put("/api/config/{name}")
def update_config(name: str, body: ConfigUpdateRequest):
    """更新配置文件内容"""
    if name not in CONFIG_FILES:
        raise HTTPException(status_code=404, detail="配置文件不存在")
    path = CONFIG_FILES[name]
    # 备份
    backup = path.with_suffix(".toml.bak")
    if path.exists():
        backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    path.write_text(body.content, encoding="utf-8")
    return {"ok": True}


@app.get("/api/config")
def list_configs():
    """获取所有配置文件名"""
    return {"configs": list(CONFIG_FILES.keys())}


# ========================
# 日志 API
# ========================

LOG_FILES = {
    "llm": ROOT / "data" / "logs" / "LLM_LOG.log",
    "agent": ROOT / "data" / "logs" / "AGENT_LOG.log",
}


@app.get("/api/logs/{name}")
def get_log(
    name: str,
    lines: int = Query(200, ge=1, le=2000),
    filter: Optional[str] = None,
):
    """获取日志文件最后 N 行"""
    if name not in LOG_FILES:
        raise HTTPException(status_code=404, detail="日志文件不存在")
    path = LOG_FILES[name]
    if not path.exists():
        return {"lines": []}

    all_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if filter:
        all_lines = [l for l in all_lines if filter.lower() in l.lower()]
    return {"lines": all_lines[-lines:]}


@app.get("/api/logs")
def list_logs():
    return {"logs": list(LOG_FILES.keys())}


# ========================
# 静态文件（生产环境）
# ========================

DIST_DIR = Path(__file__).parent / "frontend" / "dist"


def _mount_static(sub_app: FastAPI):
    """挂载前端静态文件到子应用"""
    if DIST_DIR.exists():
        # vite base 是 /web/app/，所以资源路径是 /web/app/assets/...
        # sub_app 挂在 /web 下，这里挂 /app/assets 对应完整路径 /web/app/assets
        sub_app.mount("/app/assets", StaticFiles(directory=str(DIST_DIR / "assets")), name="assets")

        @sub_app.get("/app/{full_path:path}")
        def serve_spa(full_path: str):
            index = DIST_DIR / "index.html"
            return FileResponse(str(index))

        @sub_app.get("/app")
        def serve_spa_root():
            index = DIST_DIR / "index.html"
            return FileResponse(str(index))


_mount_static(app)


# ========================
# 挂载到 bot 的 FastAPI
# ========================

def include_web_routes(bot_app: FastAPI):
    """将 WebUI 挂载到 bot 的 FastAPI 上，路径为 /web"""
    bot_app.mount("/web", app)


# ========================
# 独立启动入口
# ========================

if __name__ == "__main__":
    # 独立运行时需要初始化配置
    from src.bot.core.config_loader import init_config
    init_config()
    import uvicorn
    uvicorn.run("web.server:app", host="0.0.0.0", port=8081, reload=True)
