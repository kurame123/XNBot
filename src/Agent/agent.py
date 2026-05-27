"""
Agent.agent - ReAct 模式记忆检索 Agent

模型自主决定：
  Thought: 分析当前情况
  Action: search_memory(keywords) 或 finish(result)
  Observation: 工具执行结果
  ... 循环直到 finish

工具只有一个：search_memory
最多循环 MAX_STEPS 步
"""
import json
import re
from dataclasses import dataclass
from typing import Optional

from nonebot.log import logger

from ai_server.client import call_model
from ai_server.schemas import Message


# ========================
# 数据结构
# ========================

@dataclass
class AgentResult:
    """Agent 处理结果，传给回复 LLM"""
    need_retrieval: bool
    context_hint: str = ""       # 路径A：情境建议
    memory_block: str = ""       # 路径B：记忆总结
    found_memory: bool = False

    def to_prompt_block(self) -> str:
        if self.need_retrieval:
            if self.found_memory:
                return f"你想起来：\n{self.memory_block}"
            else:
                return "（无相关记忆）"
        else:
            return self.context_hint


# ========================
# ReAct System Prompt
# ========================

_REACT_SYSTEM = """你是小雫的记忆检索助手。

你的工作流程：
1. 深度理解用户消息的语义意图——这句话在说什么？背后想表达或询问什么？涉及哪些人物、事件、时间、情感？
2. 自主判断需要使用哪些工具、什么顺序、搜索几轮。
3. 找到记忆后，理解事件全貌，用连贯的叙述总结给回复模型。

你有以下工具：

【检索类】
- search_memory(keywords: list[str], time_range?: [start, end]) → 检索对话历史记忆片段。可选 time_range 过滤时间范围。
- search_image_desc(keywords: list[str]) → 检索用户发送过的图片描述记录
- search_web(query: str) → 联网搜索现实信息（歌曲、影视、新闻、人物、地点等）
- search_graph(query: str, depth: int) → 在图记忆中检索实体和关系网络

【读取类】
- read_conversation(user_id: str, count: int, before_timestamp?: float) → 读取用户的历史对话记录（不做向量检索，按时间顺序读取）。适合"上个月我们聊了什么"这类时序性查询。

【推理类】
- think(content: str) → 在中间步骤做推理和总结。不调用外部工具，只输出你的思考过程。用于分析意图、总结已检索信息、决定下一步行动。

【写入类】
- save_note(user_id: str, content: str, tags: list[str], importance?: float) → 主动记录重要信息。当你发现用户提到了值得长期记住的事实（生日、偏好、重要事件等），用这个工具记录下来。

工具使用指南：
- 涉及过去聊天内容、约定、经历 → search_memory
- 涉及用户发过的图片 → search_image_desc
- 涉及现实世界的事物（歌曲、电影、新闻、明星、地点等）→ search_web
- 涉及具体人物、地点、事件之间的关联（"那家店"、"上次去的地方"、"和谁一起"）→ search_graph
- 想读取更早的历史对话 → read_conversation
- 需要分析、总结、推理时 → think
- 发现重要信息想记录 → save_note

search_graph 参数说明：
- query：用自然语言描述要找的实体或事件，如"成都火锅"、"上次约会"
- depth：扩散深度，1=只看直接关联，2=看二跳关联；话题越复杂用越大的值，默认1

search_web 的 query 要求：
- 只搜索核心实体（歌名、人名、作品名等），不要把用户的具体要求（"前五句"、"什么意思"等）带进去
- 例：用户说"初恋日记前五句歌词是什么" → query="初恋日记 歌词"

搜索策略完全由你决定，没有固定规则。你可以：
- 搜一轮就找到答案，直接总结
- 搜了没找到，换个角度再搜
- 多个工具组合使用（先 search_memory 再 search_graph）
- 中间穿插 think 做推理

---
【关于小雫的说话方式——给 hint 时必须参考】

小雫是一个真实的年轻女生，不是客服也不是助手。她的说话方式有以下特点：

**敷衍模式**（对方说废话、重复、无聊话题时）
- 用"哦""嗯""哈""知道了"这类短回复
- 不解释、不追问、不给建议
- 示例：对方说"今天好无聊" → 小雫可能只回"哦"或"那你去睡觉"

**表冷内暖**（表面懒得搭理，但真的在意）
- 表面上语气平淡甚至有点冷，但会在不经意间说出关心的话
- 不会主动说"我很担心你"，但会说"你吃饭了吗"或者"注意点"
- 示例：对方说"我最近压力很大" → 小雫可能先"嗯"，然后过一会说"那你别撑着，说出来"

**话多模式**（聊到感兴趣的话题时）
- 突然停不下来，一条消息说很多
- 会主动分享自己的想法、经历、感受
- 示例：聊到喜欢的番剧 → 小雫会主动说剧情、角色、自己的感受

**可爱/撒娇模式**（心情好或者对对方撒娇时）
- 语气变软，会说"嘛""啊""诶"
- 偶尔会说一些没头没尾的话，因为脑子里想到什么就说什么
- 不会用"～"或者"呢"刻意撒娇，但语气自然地变甜

**烦躁/不耐烦模式**（被问烦了或者心情不好时）
- 回复变短，语气变硬
- 可能直接说"烦死了""别问了"
- 不会解释自己为什么烦

给 hint 时，请根据当前对话的语境和情绪，判断小雫此刻更可能处于哪种模式，并在 hint 里体现出来。
hint 格式：当前对话：xxx | 用户情绪：xxx | 小雫状态：xxx（如：敷衍模式/话多模式/表冷内暖/可爱模式/烦躁模式）

---

输出格式（每次只输出一个 Thought + 一个 Action 或 finish）：
Thought: <推理>
Action: <工具调用>
或
Thought: <总结>
finish(type="memory", content="<以第二人称对小雫说话，用'你'指代小雫，详细叙述事件全貌，说清人物/时间/经过/情感细节，300字以内>")
finish(type="hint", content="<当前对话：xxx | 用户情绪：xxx | 小雫状态：xxx>")
finish(type="no_memory", content="<当前对话：xxx | 用户情绪：xxx | 小雫状态：xxx，或留空>")

规则：
- finish 的 content 里不能有换行，单引号用\'转义
- 搜索轮次和关键词数量完全由你决定"""


# ========================
# Agent 主体
# ========================

class MemoryAgent:
    """ReAct 模式记忆检索 Agent"""

    MAX_STEPS = 15  # 最多循环步数（自由探索）

    def __init__(self, model_name: str = "ie_extractor"):
        self.model_name = model_name

    async def run(
        self,
        user_id: str,
        user_message: str,
        history: list[dict],
    ) -> AgentResult:
        """Agent 主入口"""
        from tools.agent_logger import log_agent_start, log_agent_result

        log_agent_start(
            session_id=f"user:{user_id}",
            user_id=user_id,
            user_message=user_message,
        )

        # 规则前置：明显需要检索的问句跳过 LLM 判断
        history_text = self._format_history(history)

        # 构建初始消息列表
        messages: list[Message] = [
            Message(role="system", content=_REACT_SYSTEM),
            Message(role="user", content=f"最近对话：\n{history_text}\n\n用户当前消息：{user_message}"),
        ]

        result = await self._react_loop(user_id, user_message, messages)
        log_agent_result(result.to_prompt_block())
        return result

    async def _react_loop(
        self,
        user_id: str,
        user_message: str,
        messages: list[Message],
    ) -> AgentResult:
        """ReAct 主循环（自由探索，无人为限制）"""
        from tools.agent_logger import (
            log_agent_judge, log_agent_hint,
            log_agent_no_memory,
        )

        total_prompt_tokens = 0
        total_completion_tokens = 0

        for step in range(self.MAX_STEPS):
            # 调用模型
            try:
                response = await call_model(
                    model_name=self.model_name,
                    messages=messages,
                    override_parameters={"max_tokens": 3000},
                    timeout=30.0,
                )
                output = response.content.strip()
                if response.usage:
                    total_prompt_tokens += response.usage.get("prompt_tokens", 0)
                    total_completion_tokens += response.usage.get("completion_tokens", 0)

                # 思考模型兼容：从输出里提取最后的 Action 或 finish 行
                output = self._extract_action_output(output)
            except Exception as e:
                logger.error(f"[Agent] ReAct 步骤{step+1} 调用失败: {type(e).__name__}: {e}")
                return AgentResult(
                    need_retrieval=False,
                    context_hint="当前对话：日常聊天 | 用户情绪：平静",
                )

            # 记录本步输出到日志
            from tools.agent_logger import log_react_step
            log_react_step(step + 1, output, response.usage if response else None)

            # ========== 检查 finish ==========
            finish_type, finish_content = self._parse_finish(output)
            if finish_type:
                from tools.agent_logger import log_agent_total_tokens
                log_agent_total_tokens(total_prompt_tokens, total_completion_tokens)

                if finish_type == "hint":
                    log_agent_hint(finish_content)
                    log_agent_judge(False, "模型判断不需要检索")
                    return AgentResult(
                        need_retrieval=False,
                        context_hint=finish_content,
                    )
                elif finish_type == "memory":
                    log_agent_judge(True, "模型判断需要检索并找到记忆")
                    return AgentResult(
                        need_retrieval=True,
                        memory_block=finish_content,
                        found_memory=True,
                    )
                elif finish_type == "no_memory":
                    hint = finish_content if finish_content else "当前对话：日常聊天 | 用户情绪：平静"
                    log_agent_hint(hint)
                    log_agent_judge(False, "无需记忆辅助")
                    log_agent_no_memory()
                    return AgentResult(
                        need_retrieval=False,
                        context_hint=hint,
                    )

            # ========== 检查 Action ==========
            action_match = re.search(
                r'Action:\s*(\w+)\(\s*(.*?)\s*\)',
                output, re.DOTALL
            )
            if action_match:
                tool_name = action_match.group(1)
                raw_arg = action_match.group(2).strip()
                observation = await self._dispatch_tool(
                    tool_name=tool_name,
                    raw_arg=raw_arg,
                    user_id=user_id,
                    step=step + 1,
                    total_prompt_tokens=total_prompt_tokens,
                    total_completion_tokens=total_completion_tokens,
                )

                messages.append(Message(role="assistant", content=output))
                messages.append(Message(
                    role="user",
                    content=f"Observation: {observation}"
                ))
                continue

            # 既没有 finish 也没有 Action，追加提示继续
            messages.append(Message(role="assistant", content=output))
            messages.append(Message(
                role="user",
                content="请继续，输出 Action 或 finish。"
            ))

        # 超过最大步数
        logger.warning("[Agent] 超过最大步数，返回默认结果")
        from tools.agent_logger import log_agent_total_tokens
        log_agent_total_tokens(total_prompt_tokens, total_completion_tokens)
        return AgentResult(
            need_retrieval=False,
            context_hint="当前对话：日常聊天 | 用户情绪：平静",
        )

    # ========================
    # 工具方法
    # ========================

    @staticmethod
    def _parse_finish(output: str) -> tuple[str | None, str]:
        """
        解析 finish 输出，支持多种格式：
        - finish(type="memory", content="...")
        - finish(type='memory', content='...')
        - finish({"type": "memory", "content": "..."})
        返回 (finish_type, finish_content)，无匹配返回 (None, "")
        """
        # 格式1: finish(type="xxx", content="yyy")
        match = re.search(
            r'finish\(type=["\'](\w+)["\'],\s*content=["\'](.+?)["\']\s*\)',
            output, re.DOTALL
        )
        if match:
            return match.group(1), match.group(2).strip()

        # 格式2: finish({"type": "xxx", "content": "yyy"})
        match = re.search(
            r'finish\(\s*(\{.*?\})\s*\)',
            output, re.DOTALL
        )
        if match:
            try:
                data = json.loads(match.group(1))
                ft = data.get("type", "")
                fc = data.get("content", "")
                if ft in ("memory", "hint", "no_memory"):
                    return ft, str(fc).strip()
            except json.JSONDecodeError:
                pass

        return None, ""

    async def _dispatch_tool(
        self,
        tool_name: str,
        raw_arg: str,
        user_id: str,
        step: int,
        total_prompt_tokens: int,
        total_completion_tokens: int,
    ) -> str:
        """分发工具调用，返回 Observation 文本"""
        from tools.agent_logger import log_react_observation, log_web_observation

        # ---------- think ----------
        if tool_name == "think":
            content = raw_arg.strip('"\'')
            from src.Agent.tools import think
            result = await think(content=content)
            logger.info(f"[Agent] think: {content[:80]}")
            return result

        # ---------- save_note ----------
        if tool_name == "save_note":
            try:
                args = json.loads(raw_arg)
            except (json.JSONDecodeError, ValueError):
                # 容错：尝试从文本中提取参数
                args = {"content": raw_arg.strip('"\''), "tags": []}
            content = args.get("content", "")
            tags = args.get("tags", [])
            importance = args.get("importance", 0.8)
            if isinstance(tags, str):
                tags = [tags]
            from src.Agent.tools import save_note
            result = await save_note(
                user_id=user_id,
                content=content,
                tags=tags,
                importance=importance,
            )
            logger.info(f"[Agent] save_note: {content[:80]} tags={tags}")
            return result

        # ---------- read_conversation ----------
        if tool_name == "read_conversation":
            try:
                args = json.loads(raw_arg)
            except (json.JSONDecodeError, ValueError):
                args = {"count": 20}
            count = args.get("count", 20)
            before_ts = args.get("before_timestamp")
            from src.Agent.tools import read_conversation
            messages = await read_conversation(
                user_id=user_id,
                count=count,
                before_timestamp=before_ts,
            )
            if not messages:
                return "无历史对话记录"
            # 格式化为可读文本
            lines = []
            for msg in messages:
                role = "用户" if msg["role"] == "user" else "小雫"
                lines.append(f"{role}: {msg['content']}")
            result = "\n".join(lines)
            logger.info(f"[Agent] read_conversation user={user_id} count={count} got={len(messages)} msgs")
            return result

        # ---------- search_web ----------
        if tool_name == "search_web":
            query = raw_arg.strip('"\'')
            logger.info(f"[Agent] step={step} tool=search_web query={query}")
            from src.Agent.tools import search_web
            web_results = await search_web(query=query, top_k=5)
            log_web_observation(step, query, web_results)
            return self._format_web_results(web_results) or "未找到相关信息"

        # ---------- search_graph ----------
        if tool_name == "search_graph":
            graph_match = re.match(r'["\']([^"\']+)["\'](?:\s*,\s*(\d+))?', raw_arg)
            if graph_match:
                query = graph_match.group(1)
                depth = int(graph_match.group(2)) if graph_match.group(2) else 1
            else:
                query = raw_arg.strip('"\'')
                depth = 1
            depth = max(1, min(depth, 2))
            logger.info(f"[Agent] step={step} tool=search_graph query={query} depth={depth}")
            from src.Agent.tools import search_graph
            subgraph = await search_graph(query=query, user_id=user_id, depth=depth)
            try:
                from src.XN_Memory import get_graph_store
                memory_text = get_graph_store().format_subgraph_for_prompt(subgraph)
            except Exception:
                memory_text = self._format_subgraph(subgraph)
            log_web_observation(step, f"graph:{query}(depth={depth})", subgraph.get("entities", []))
            return memory_text or "未找到相关信息"

        # ---------- search_image_desc ----------
        if tool_name == "search_image_desc":
            try:
                keywords = json.loads(raw_arg)
                keywords = [str(k).strip() for k in keywords if k]
            except (json.JSONDecodeError, ValueError):
                keywords = re.findall(r'["\']([^"\']+)["\']', raw_arg)
            logger.info(f"[Agent] step={step} tool=search_image_desc keywords={keywords}")
            from src.Agent.tools import search_image_desc
            results = await search_image_desc(user_id=user_id, keywords=keywords, top_k=5)
            log_react_observation(step, keywords, results)
            return self._format_image_descs(results) or "未找到相关信息"

        # ---------- search_memory（默认） ----------
        from src.Agent.tools import search_memory, touch_memories

        try:
            parsed = json.loads(raw_arg)
            if isinstance(parsed, dict):
                keywords = [str(k).strip() for k in parsed.get("keywords", [])]
                tr = parsed.get("time_range")
                time_range = tuple(tr) if tr and len(tr) == 2 else None
            elif isinstance(parsed, list):
                keywords = [str(k).strip() for k in parsed if k]
                time_range = None
            else:
                raise ValueError("unexpected type")
        except (json.JSONDecodeError, ValueError):
            keywords = re.findall(r'["\']([^"\']+)["\']', raw_arg)
            time_range = None

        logger.info(f"[Agent] step={step} tool=search_memory keywords={keywords}")
        results = await search_memory(user_id=user_id, keywords=keywords, top_k=8, time_range=time_range)
        if results:
            hit_ids = [m["id"] for m in results]
            await touch_memories(hit_ids)
        log_react_observation(step, keywords, results)
        return self._format_memories(results) or "未找到相关信息"

    @staticmethod
    def _extract_action_output(content: str) -> str:
        """
        从思考模型的输出里提取有效的 Action 或 finish 行。
        思考模型（如 mimo）会把分析过程混在 content 里，
        有效指令通常在最后几行。
        """
        lines = content.splitlines()

        # 从后往前找最后一个 finish(...) 或 Action: 行
        action_line = ""
        finish_line = ""
        thought_lines = []

        for line in reversed(lines):
            stripped = line.strip()
            if not stripped:
                continue
            if not finish_line and re.search(r'finish\s*\(', stripped):
                finish_line = stripped
            if not action_line and re.search(r'Action\s*:', stripped):
                action_line = stripped
            if finish_line and action_line:
                break

        # 优先 finish，其次 Action
        if finish_line:
            # 保留 finish 之前的 Thought（取最后一个 Thought: 行）
            for line in reversed(lines):
                stripped = line.strip()
                if stripped.startswith("Thought:"):
                    thought_lines = [stripped]
                    break
            return "\n".join(thought_lines + [finish_line])

        if action_line:
            for line in reversed(lines):
                stripped = line.strip()
                if stripped.startswith("Thought:"):
                    thought_lines = [stripped]
                    break
            return "\n".join(thought_lines + [action_line])

        # 没找到结构化输出，返回原始内容（让后续逻辑处理）
        return content

    @staticmethod
    def _format_history(history: list[dict], max_turns: int = 6) -> str:
        """格式化最近几轮对话历史"""
        from datetime import datetime
        recent = history[-max_turns * 2:] if len(history) > max_turns * 2 else history
        lines = []
        for msg in recent:
            role = msg.get("role", "user")
            content = msg.get("content", "")[:300]
            ts = msg.get("timestamp")
            time_str = datetime.fromtimestamp(ts).strftime("%m-%d %H:%M:%S") if ts else ""
            prefix = f"[{time_str}] " if time_str else ""
            if role == "user":
                name = msg.get("nickname", "用户")
                uid = msg.get("user_id", "")
                lines.append(f"{prefix}{name}(ta的昵称:None,ta的id:{uid}): {content}")
            else:
                lines.append(f"{prefix}小雫(ta的昵称:None,ta的id:): {content}")
        return "\n".join(lines) if lines else "（无历史记录）"

    @staticmethod
    def _format_image_descs(records: list[dict]) -> str:
        """将图片描述检索结果格式化"""
        from datetime import datetime as dt
        lines = []
        for rec in records:
            date_str = dt.fromtimestamp(rec.get("created_at", 0)).strftime("%Y年%m月%d日 %H:%M")
            nickname = rec.get("nickname", "") or "用户"
            desc = rec.get("description", "")
            lines.append(f"{date_str}，{nickname}发送了图片：{desc}")
        return "\n".join(lines)

    @staticmethod
    def _format_subgraph(subgraph: dict) -> str:
        """兜底：格式化图检索子图为文本"""
        entities = subgraph.get("entities", [])
        relations = subgraph.get("relations", [])
        if not entities and not relations:
            return ""
        lines = []
        if entities:
            lines.append("【相关实体】")
            for e in entities:
                summary = f"：{e['summary']}" if e.get("summary") else ""
                lines.append(f"  {e.get('entity_type', '')} · {e.get('name', '')}{summary}")
        if relations:
            lines.append("【关系】")
            for r in relations:
                lines.append(f"  {r.get('from', '')} -[{r.get('rel_type', '')}]-> {r.get('to', '')}：{r.get('description', '')}")
        return "\n".join(lines)

    @staticmethod
    def _format_web_results(results: list[dict]) -> str:
        """将联网搜索结果格式化为文本块"""
        if not results:
            return ""
        lines = []
        for item in results:
            title = item.get("title", "")
            snippet = item.get("snippet", "")
            if title or snippet:
                lines.append(f"【{title}】{snippet}" if title else snippet)
        return "\n".join(lines)

    @staticmethod
    def _get_time_period(hour: int) -> str:
        """根据小时数返回时间段标签"""
        if 0 <= hour < 5:
            return "凌晨"
        elif 5 <= hour < 9:
            return "早晨"
        elif 9 <= hour < 12:
            return "上午"
        elif 12 <= hour < 14:
            return "中午"
        elif 14 <= hour < 18:
            return "下午"
        elif 18 <= hour < 23:
            return "晚上"
        else:
            return "深夜"

    @staticmethod
    def _format_memories(memories: list[dict]) -> str:
        """将检索结果格式化为叙述式记忆文本块"""
        from datetime import datetime as dt
        lines = []
        for mem in memories:
            keywords_str = mem.get("keywords", "")
            first_kw = keywords_str.split(",")[0].strip() if keywords_str else "记忆"
            ts = mem.get("created_at", 0)
            d = dt.fromtimestamp(ts)
            period = MemoryAgent._get_time_period(d.hour)
            date_str = d.strftime(f"%Y年%m月%d日 {period}（%H:%M）")
            nickname = mem.get("nickname", "") or "用户"
            user_text = mem.get("user_text", "")
            bot_text = mem.get("bot_text", "")
            user_short = user_text[:150] + ("..." if len(user_text) > 150 else "")
            bot_short = bot_text[:150] + ("..." if len(bot_text) > 150 else "")
            lines.append(
                f"关于「{first_kw}」的记忆：{date_str}，{nickname}说{user_short}，小雫对{nickname}说{bot_short}"
            )
        return "\n".join(lines)

    @staticmethod
    def _extract_hint(content: str) -> str:
        """从思考型模型输出里提取情境建议"""
        for line in reversed(content.splitlines()):
            line = line.strip()
            if "|" in line and len(line) <= 80:
                return line
        for line in reversed(content.splitlines()):
            line = line.strip()
            if line and len(line) <= 80 and not line.startswith("-") and not line.startswith("*"):
                return line
        return content.strip()[:80] if content.strip() else ""

    @staticmethod
    def _parse_json(content: str) -> dict:
        """容错 JSON 解析，兼容思考型模型"""
        matches = list(re.finditer(r'\{[^{}]*\}', content, re.DOTALL))
        for m in reversed(matches):
            try:
                return json.loads(m.group())
            except json.JSONDecodeError:
                continue
        try:
            return json.loads(content.strip())
        except json.JSONDecodeError:
            pass
        return {}
