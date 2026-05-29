"""
文本处理工具
"""


def truncate_text(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """
    截断文本
    
    Args:
        text: 原始文本
        max_length: 最大长度
        suffix: 截断后缀
    
    Returns:
        截断后的文本
    """
    if len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix


def clean_text(text: str) -> str:
    """
    清洗文本（去除多余空白）
    
    Args:
        text: 原始文本
    
    Returns:
        清洗后的文本
    """
    # 去除首尾空白
    text = text.strip()
    # 合并连续空行
    lines = text.split("\n")
    cleaned_lines = []
    prev_empty = False
    
    for line in lines:
        line = line.rstrip()
        is_empty = not line
        
        if is_empty and prev_empty:
            continue
        
        cleaned_lines.append(line)
        prev_empty = is_empty
    
    return "\n".join(cleaned_lines)


def extract_reply_content(text: str) -> str:
    """
    提取回复内容（去除可能的角色名前缀）
    
    Args:
        text: AI 返回的原始文本
    
    Returns:
        处理后的回复内容
    """
    # 去除常见的角色名前缀格式
    prefixes = ["小雫：", "小雫:", "【小雫】", "[小雫]"]
    
    for prefix in prefixes:
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    
    return text.strip()
