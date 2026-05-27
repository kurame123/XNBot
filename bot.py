"""
XNBot 入口
启动 NoneBot + FastAPI
"""
import nonebot
from nonebot.log import logger

# 初始化配置（必须在 nonebot.init 之前）
from src.bot.core.config_loader import init_config, get_bot_config

init_config()
bot_config = get_bot_config()

# 初始化记忆系统
from src.XN_Memory import init_memory
init_memory()

# 初始化图片描述数据库
from src.bot.img.store import get_image_store
get_image_store()

# 初始化表情系统
from src.emojiCore import init_emoji_system
init_emoji_system()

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

# 获取 driver 并注册适配器
driver = nonebot.get_driver()

from src.bot.adapters.onebot_v11 import setup as setup_onebot
setup_onebot(driver)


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

# 加载插件
nonebot.load_plugins("src/bot/plugins")

# 获取 ASGI 应用（供 uvicorn 使用）
app = nonebot.get_asgi()

# 挂载 WebUI 到 /web 路径
try:
    from web.server import include_web_routes
    include_web_routes(driver.server_app)
    logger.info("WebUI 已挂载到 /web")
except Exception as e:
    logger.warning(f"WebUI 挂载失败: {e}")

logger.info(f"XNBot 初始化完成，监听 {host}:{port}")


if __name__ == "__main__":
    nonebot.run()
