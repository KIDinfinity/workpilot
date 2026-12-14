"""W12 Day44 Step1：记忆写入前的正则脱敏单测。"""

from app.security.redact import redact


def test_key_redacted():
    assert redact("我的 key 是 sk-abcdefghijklmnop1234") == "我的 key 是 [REDACTED_KEY]"


def test_secret_assignment_redacted():
    assert "abc123" not in redact("token=abc123")


def test_phone_redacted():
    assert redact("电话 13812345678") == "电话 [REDACTED_PHONE]"


def test_email_redacted():
    assert redact("邮箱 a.b@corp.com") == "邮箱 [REDACTED_EMAIL]"


def test_version_not_touched():
    assert redact("版本 1.2.3") == "版本 1.2.3"
