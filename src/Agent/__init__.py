"""
Agent - 记忆检索 Agent
负责判断是否需要检索、执行检索、验证结果、生成情境建议
"""
from src.Agent.agent import MemoryAgent

_agent: MemoryAgent | None = None


def get_agent() -> MemoryAgent:
    global _agent
    if _agent is None:
        _agent = MemoryAgent()
    return _agent
