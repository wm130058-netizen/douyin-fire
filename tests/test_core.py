from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.llm_client import pick_fallback_message, sanitize_and_validate_reply
from app.time_parser import parse_douyin_time


def test_time_parser() -> None:
    now = datetime(2026, 12, 7, 21, 30, 0)
    assert parse_douyin_time("刚刚", now=now).is_today is True
    assert parse_douyin_time("5分钟前", now=now).is_today is True
    assert parse_douyin_time("2小时前", now=now).is_today is True
    assert parse_douyin_time("25小时前", now=now).is_today is False
    assert parse_douyin_time("今天 14:20", now=now).is_today is True
    assert parse_douyin_time("18:05", now=now).is_today is True
    assert parse_douyin_time("昨天 23:10", now=now).is_today is False
    assert parse_douyin_time("前天", now=now).is_today is False
    assert parse_douyin_time("星期日 20:00", now=now).is_today is False
    assert parse_douyin_time("12月7日 09:00", now=now).is_today is True
    assert parse_douyin_time("12月6日 09:00", now=now).is_today is False
    assert parse_douyin_time("2026-12-07 10:00", now=now).is_today is True
    assert parse_douyin_time("无法识别的格式", now=now).is_today is False
    assert parse_douyin_time("无法识别的格式", now=now).uncertain is False

    # Near midnight edge cases
    after_midnight = datetime(2026, 12, 8, 0, 10, 0)
    r1 = parse_douyin_time("23:55", now=after_midnight)
    assert r1.is_today is False and r1.uncertain is True

    r2 = parse_douyin_time("00:05", now=after_midnight)
    assert r2.is_today is True and r2.uncertain is False

    just_midnight = datetime(2026, 12, 8, 0, 1, 0)
    r3 = parse_douyin_time("刚刚", now=just_midnight)
    assert r3.uncertain is True


def test_llm_sanitizer() -> None:
    assert sanitize_and_validate_reply("“晚上吃啥呢”") == "晚上吃啥呢"
    assert sanitize_and_validate_reply("哈哈哈哈！！！太逗了！！") == "哈哈哈哈！太逗了"
    assert sanitize_and_validate_reply("作为AI语言模型，我建议你早点睡") is None
    assert sanitize_and_validate_reply("您好，祝您生活愉快！") is None
    assert sanitize_and_validate_reply("这是一段明显超过十五个字的废话回复绝对不行") is None
    assert sanitize_and_validate_reply("你好呀今天怎么样", max_length=6) is None
    assert sanitize_and_validate_reply("你好呀今天怎么样", max_length=10) == "你好呀今天怎么样"
    assert sanitize_and_validate_reply("   ") is None
    assert sanitize_and_validate_reply("刚下班吗？\n顺便问问") == "刚下班吗？"
    assert pick_fallback_message([], ["今天忙啥"]) == "今天忙啥"
    assert pick_fallback_message(["开黑不"], ["今天忙啥"]) == "开黑不"


if __name__ == "__main__":
    test_time_parser()
    test_llm_sanitizer()
    print("ALL_TESTS_PASSED")
