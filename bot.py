"""
XNBot 入口
启动 NoneBot + FastAPI
"""
import sys
import asyncio
import nonebot
from nonebot.log import logger

# ── 启动横幅 ──────────────────────────────────────────
_BANNER = """
\033[38;5;183m  你会忘记她吗？我们的一切都好像理所当然\033[0m
\033[38;5;147m  也许有一天，你不再需要她。但在那之前，她一直都在。\033[0m
\033[38;5;240m  ─────────────────────────────────────────────────\033[0m
"""
print(_BANNER)

# ── 日志格式 ──────────────────────────────────────────
from loguru import logger as _loguru_logger

_loguru_logger.remove()

# 模块名简化映射
_MODULE_ALIAS = {
    "src.bot.plugins.basic_roleplay.handler": "roleplay",
    "src.bot.core.reply_manager":             "reply",
    "src.bot.core.session_manager":           "session",
    "src.bot.core.character_manager":         "character",
    "src.Agent.agent":                        "agent",
    "src.Agent.tools":                        "agent.tools",
    "src.XN_Memory.writer":                   "memory.writer",
    "src.XN_Memory.graph_writer":             "graph.writer",
    "src.XN_Memory.graph_store":              "graph.store",
    "src.XN_Memory.faiss_manager":            "faiss",
    "src.EmotionCore.manager":                "emotion",
    "src.EmotionCore.analyzer":               "emotion.analyzer",
    "src.emojiCore.manager":                  "emoji",
    "src.bot.img.manager":                    "img",
    "ai_server.client":                       "ai.client",
    "ai_server.embedding":                    "ai.embed",
    "tools.logger":                           "logger",
    "tools.agent_logger":                     "agent.log",
    "src.debug":                              "debug",
    "XN_Core.reflection":                     "xn.reflect",
    "XN_Core.heartbeat":                      "xn.heartbeat",
    "__main__":                               "bot",
    "bot":                                    "bot",
}

def _fmt_name(name: str) -> str:
    return _MODULE_ALIAS.get(name, name.split(".")[-1])

def _log_filter(record):
    """屏蔽 nonebot 框架的 INFO 及以下日志"""
    if record["name"].startswith("nonebot") or record["name"].startswith("uvicorn"):
        return record["level"].no >= 30  # WARNING=30
    return True

# 级别图标
_loguru_logger.level("DEBUG",    icon="·")
_loguru_logger.level("INFO",     icon="›")
_loguru_logger.level("SUCCESS",  icon="✓")
_loguru_logger.level("WARNING",  icon="⚠")
_loguru_logger.level("ERROR",    icon="✗")
_loguru_logger.level("CRITICAL", icon="‼")

def _formatter(record: dict) -> str:
    short = _fmt_name(record["name"])
    return (
        "<dim>{time:HH:mm:ss}</dim> "
        "<level>{level.icon}</level> "
        f"<cyan>{short:<14}</cyan> "
        "│ {message}\n"
    )

_loguru_logger.add(
    sys.stdout,
    filter=_log_filter,
    colorize=True,
    format=_formatter,
    diagnose=False,
)

# 初始化配置（必须在 nonebot.init 之前）
from src.bot.core.config_loader import init_config, get_bot_config

init_config()
bot_config = get_bot_config()
logger.info("配置加载完成")

# 初始化记忆系统
from src.XN_Memory import init_memory
init_memory()
logger.info("记忆系统初始化完成（SQLite + FAISS + Kùzu）")

# 初始化图片描述数据库
from src.bot.img.store import get_image_store
get_image_store()
logger.info("图片描述数据库初始化完成")

# 初始化表情系统
from src.emojiCore import init_emoji_system
init_emoji_system()

# 初始化 XN_Core
xn_enabled = bot_config.get("xn_core", {}).get("enabled", True)
if xn_enabled:
    _xn_banner = """
\033[38;5;111m  ██╗  ██╗███╗   ██╗     ██████╗ ██████╗ ██████╗ ███████╗
\033[38;5;117m  ╚██╗██╔╝████╗  ██║    ██╔════╝██╔═══██╗██╔══██╗██╔════╝
\033[38;5;123m   ╚███╔╝ ██╔██╗ ██║    ██║     ██║   ██║██████╔╝█████╗
\033[38;5;129m   ██╔██╗ ██║╚██╗██║    ██║     ██║   ██║██╔══██╗██╔══╝
\033[38;5;135m  ██╔╝ ██╗██║ ╚████║    ╚██████╗╚██████╔╝██║  ██║███████╗
\033[38;5;141m  ╚═╝  ╚═╝╚═╝  ╚═══╝     ╚═════╝ ╚═════╝ ╚═╝  ╚═╝╚══════╝\033[0m"""
    print(_xn_banner)
    logger.success("XN_Core 内核启动成功！")
else:
    logger.info("XN_Core 主动行为系统已禁用")

# 获取服务器配置
server_config = bot_config.get("bot", {}).get("server", {})
host = server_config.get("host", "0.0.0.0")
port = server_config.get("port", 8080)

# 初始化 NoneBot
nonebot.init(
    driver="~fastapi",
    host=host,
    port=port,
    log_level="INFO",
)
logger.info(f"NoneBot 已初始化，驱动: FastAPI")

# 获取 driver 并注册适配器
driver = nonebot.get_driver()

from src.bot.adapters.onebot_v11 import setup as setup_onebot
setup_onebot(driver)
logger.info("OneBot v11 适配器已注册")

# 加载插件
nonebot.load_plugins("src/bot/plugins")
logger.info("插件加载完成")

# 加载调试命令（仅开发用）
nonebot.load_plugin("src.debug")

logger.info(f"等待 NapCat 连接 ws://{host}:{port}/onebot/v11/ws ...")


@driver.on_bot_connect
async def on_bot_connect(bot):
    logger.success(f"NapCat 已连接  ·  Bot ID: {bot.self_id}")
    try:
        from XN_Core.heartbeat import get_monitor
        get_monitor().set_bot(bot)
    except Exception as e:
        logger.warning(f"[XN_Core] HeartbeatMonitor 绑定失败: {e}")


@driver.on_bot_disconnect
async def on_bot_disconnect(bot):
    logger.warning(f"NapCat 已断开  ·  Bot ID: {bot.self_id}")
    try:
        from XN_Core.heartbeat import get_monitor
        get_monitor().cancel_all()
    except Exception as e:
        logger.warning(f"[XN_Core] HeartbeatMonitor 停止失败: {e}")


@driver.on_startup
async def on_startup():
    # 启动记忆写入 worker
    try:
        from src.XN_Memory import get_writer
        get_writer().start_worker()
        logger.info("记忆写入 worker 已启动")
    except Exception as e:
        logger.warning(f"记忆写入 worker 启动失败: {e}")

    # 启动图记忆写入后台任务
    try:
        from src.XN_Memory.graph_writer import get_graph_writer
        get_graph_writer().start()
        logger.info("图记忆 writer 已启动")
    except Exception as e:
        logger.warning(f"图记忆 writer 启动失败: {e}")

    # 恢复 XN_Core 睡眠状态 + 重新注册心跳计时器
    try:
        from XN_Core.reflection import restore_sleep_states
        from XN_Core.heartbeat import get_monitor
        restored = restore_sleep_states()
        monitor = get_monitor()
        for item in restored:
            if not item.get("already_wake"):
                monitor.start_user_cycle(item["user_id"], item["sleep_hours"])
                logger.info(f"[XN_Core] 已恢复心跳计时器 user={item['user_id']} 剩余{item['sleep_hours']:.1f}h")
            else:
                # 已过唤醒时间，直接触发醒来
                asyncio.create_task(monitor._on_wake(item["user_id"]))
                logger.info(f"[XN_Core] 已触发延迟醒来 user={item['user_id']}")
        if restored:
            logger.info(f"[XN_Core] 恢复了 {len(restored)} 个睡眠状态")
        monitor.restore_pending_heartbeats()
    except Exception as e:
        logger.warning(f"[XN_Core] 睡眠状态恢复失败: {e}")


@driver.on_shutdown
async def on_shutdown():
    # 等待记忆写入队列清空
    try:
        from src.XN_Memory import get_writer
        await get_writer().stop_worker()
    except Exception as e:
        logger.warning(f"记忆写入 worker 停止失败: {e}")

    # 停止图记忆写入，处理剩余缓冲区
    try:
        from src.XN_Memory.graph_writer import get_graph_writer
        await get_graph_writer().stop()
        logger.info("图记忆 writer 已停止")
    except Exception as e:
        logger.warning(f"图记忆 writer 停止失败: {e}")

# 获取 ASGI 应用（供 uvicorn 使用）
app = nonebot.get_asgi()

# 挂载 WebUI 到 /web 路径
try:
    from web.server import include_web_routes
    from fastapi.responses import RedirectResponse

    include_web_routes(driver.server_app)

    @driver.server_app.get("/")
    async def root_redirect():
        return RedirectResponse(url="/web/app")

    logger.info("WebUI 已挂载到 /web")
except Exception as e:
    logger.warning(f"WebUI 挂载失败: {e}")

logger.success(f"XNBot 初始化完成，监听 {host}:{port}")


if __name__ == "__main__":
    nonebot.run()
