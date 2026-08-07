"""Thư viện dùng chung cho repo DC-Absenkung.

Trạng thái: THU THẬP DỮ LIỆU. Chưa có module tính toán thuỷ lực — xem
``docs/Datenerfassung_Plan.md`` §5, việc đó quyết sau giai đoạn E.
"""

from __future__ import annotations

__version__ = "0.1.0"

from . import constants, kf, manifest, naming  # noqa: F401

__all__ = ["constants", "kf", "manifest", "naming"]
