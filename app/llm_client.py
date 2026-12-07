from __future__ import annotations

import random
import re
from datetime import datetime
from typing import Sequence

from openai import OpenAI

from app.config import LLMConfig
from app.logger import get_logger

logger = get_logger("douyin_fire.llm")

BANNED_PHRASES = (
    "作为ai",
    "作为一个ai",
    "ai助手",
    "语言模型",
    "人工智能",
    "您好",
    "祝您",
    "很高兴",
    "请问有什么",
    "抱歉",
    "无法生成",
    "traceback",
    "exception",
    "timeout",
)

MAX_REPLY_LENGTH = 15


def get_time_period(now: datetime | None = None) -> str:
    hour = (now or datetime.now()).hour
    if 0 <= hour < 6:
        return "凌晨"
    if 6 <= hour < 9:
        return "早上"
    if 9 <= hour < 12:
        return "上午"
    if 12 <= hour < 14:
        return "中午"
    if 14 <= hour < 18:
        return "下午"
    if 18 <= hour < 20:
        return "傍晚"
    if 20 <= hour < 23:
        return "晚上"
    return "深夜"


def sanitize_and_validate_reply(raw_text: str, max_length: int = MAX_REPLY_LENGTH) -> str | None:
    """Clean LLM output and enforce natural short-message constraints."""
    if not raw_text:
        return None

    # Take first non-empty line and strip wrapping quotes
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    if not lines:
        return None
    text = lines[0]
    text = text.strip(" \t\r\n\"'“”‘’`「」【】")
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return None

    # Collapse consecutive exclamation marks first
    text = re.sub(r"[!！]{2,}", "！", text)
    # Keep at most 1 exclamation mark in total
    excl_positions = [i for i, ch in enumerate(text) if ch in ("!", "！")]
    if len(excl_positions) > 1:
        first_idx = excl_positions[0]
        chars = []
        for i, ch in enumerate(text):
            if ch in ("!", "！") and i != first_idx:
                continue
            chars.append(ch)
        text = "".join(chars).strip()

    lowered = text.lower()
    for banned in BANNED_PHRASES:
        if banned in lowered:
            return None

    if len(text) > max_length:
        trimmed = text.rstrip("。，、,.!！?？~～")
        if len(trimmed) <= max_length and trimmed:
            text = trimmed
        else:
            return None

    if not text:
        return None
    return text


def pick_fallback_message(
    friend_fallbacks: Sequence[str],
    global_fallbacks: Sequence[str],
) -> str:
    pool = [m.strip() for m in friend_fallbacks if m and m.strip()]
    if not pool:
        pool = [m.strip() for m in global_fallbacks if m and m.strip()]
    if not pool:
        return "🔥"
    return random.choice(pool)


def build_prompt(
    friend_name: str,
    persona: str,
    context_lines: Sequence[str],
    now: datetime | None = None,
    max_length: int = MAX_REPLY_LENGTH,
    style_instruction: str = "",
) -> tuple[str, str]:
    period = get_time_period(now)
    now_str = (now or datetime.now()).strftime("%H:%M")

    extra_style = f"\n5. 额外风格偏好：{style_instruction.strip()}" if style_instruction.strip() else ""
    system_prompt = (
        "你正在帮用户给抖音好友发一条日常续火短消息，像真人平时微信/抖音随手发的一句话。\n"
        "硬性要求：\n"
        f"1. 严格控制在 {max_length} 个字以内（越自然简短越好，通常 3~12 字）。\n"
        "2. 完全口语化，去掉 AI 味、禁止客套话（如“您好”“祝您”）、禁止感叹号堆砌。\n"
        "3. 根据最近聊天上下文顺着聊，或结合时间段自然搭一句话；如果最近没啥可接的话题，就发自然随意的日常一句。\n"
        "4. 只输出最终要发送的消息正文，不要引号、不要解释、不要前缀。"
        f"{extra_style}"
    )

    context_block = "\n".join(context_lines) if context_lines else "（暂无最近聊天记录，可直接自然打个招呼或随口一问）"
    persona_text = persona.strip() or "普通熟人好友，说话自然随意"
    user_prompt = (
        f"当前时间：{period} {now_str}\n"
        f"好友昵称：{friend_name}\n"
        f"关系与语气提示：{persona_text}\n"
        f"最近聊天记录：\n{context_block}\n\n"
        f"请生成一条 {max_length} 字以内的真人风格短消息："
    )
    return system_prompt, user_prompt


def _is_local_endpoint(base_url: str) -> bool:
    low = (base_url or "").strip().lower()
    return "127.0.0.1" in low or "localhost" in low


def _effective_api_key(llm_cfg: LLMConfig) -> str:
    key = llm_cfg.api_key.strip()
    if key:
        return key
    if _is_local_endpoint(llm_cfg.base_url):
        return "ollama"
    return ""


def _build_openai_client(llm_cfg: LLMConfig) -> OpenAI:
    return OpenAI(
        api_key=_effective_api_key(llm_cfg),
        base_url=llm_cfg.base_url.strip() or "https://api.openai.com/v1",
        timeout=float(llm_cfg.timeout_seconds),
    )


def generate_ai_reply(
    llm_cfg: LLMConfig,
    friend_name: str,
    persona: str,
    context_lines: Sequence[str],
    now: datetime | None = None,
) -> tuple[str | None, str]:
    """Call OpenAI-compatible endpoint and return (validated_text, status_reason)."""
    if not _effective_api_key(llm_cfg):
        return None, "missing_api_key"
    if not llm_cfg.model.strip():
        return None, "missing_model"

    system_prompt, user_prompt = build_prompt(
        friend_name,
        persona,
        context_lines,
        now=now,
        max_length=llm_cfg.max_reply_length,
        style_instruction=llm_cfg.style_instruction,
    )
    try:
        client = _build_openai_client(llm_cfg)
        response = client.chat.completions.create(
            model=llm_cfg.model.strip(),
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=float(llm_cfg.temperature),
            max_tokens=max(48, llm_cfg.max_reply_length * 3),
        )
        raw = (response.choices[0].message.content or "").strip()
        cleaned = sanitize_and_validate_reply(raw, max_length=llm_cfg.max_reply_length)
        if cleaned is None:
            logger.warning("LLM 返回内容未通过校验 (raw=%r)，将使用兜底文案", raw)
            return None, f"validation_failed:{raw[:30]}"
        return cleaned, "ok"
    except Exception as exc:
        logger.warning("LLM 调用异常 (%s)，将使用兜底文案", exc)
        return None, f"api_error:{exc}"


def test_llm_connection(llm_cfg: LLMConfig) -> tuple[bool, str]:
    if not _effective_api_key(llm_cfg):
        return False, "请先填写 API 密钥"
    try:
        client = _build_openai_client(llm_cfg)
        resp = client.chat.completions.create(
            model=llm_cfg.model.strip(),
            messages=[{"role": "user", "content": "回复“OK”即可"}],
            max_tokens=10,
            temperature=0,
        )
        content = (resp.choices[0].message.content or "").strip()
        return True, f"连通成功，模型返回：{content}"
    except Exception as exc:
        return False, f"连通失败：{exc}"


def list_models(llm_cfg: LLMConfig) -> tuple[bool, list[str], str]:
    if not _effective_api_key(llm_cfg):
        return False, [], "请先填写 API 密钥"
    try:
        client = _build_openai_client(llm_cfg)
        resp = client.models.list()
        ids = sorted({m.id for m in getattr(resp, "data", []) if getattr(m, "id", None)})
        if not ids:
            return True, [], "接口未返回可用模型列表"
        return True, ids, f"已获取 {len(ids)} 个模型"
    except Exception as exc:
        return False, [], f"获取模型列表失败：{exc}"
