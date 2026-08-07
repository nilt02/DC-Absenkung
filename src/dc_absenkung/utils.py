"""Tiện ích nhỏ dùng chung."""

from __future__ import annotations

import sys


def use_utf8_stdout() -> None:
    """Ép stdout/stderr sang UTF-8.

    Console Windows mặc định cp1252, in tiếng Việt hoặc ký tự Đức (``ä``, ``⚠``)
    là ``UnicodeEncodeError`` giữa chừng — script chết sau khi đã chạy xong phần
    tính toán, mất trắng kết quả. Gọi ngay đầu mọi script CLI của repo này.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, OSError, ValueError):
            pass
