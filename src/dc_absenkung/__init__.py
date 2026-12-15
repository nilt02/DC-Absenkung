"""Thư viện dùng chung cho repo DC-Absenkung (Bauwasserhaltung — Rhein-Main-Link).

Máy kiểm tra trước/sau cho đội tính DC-Absenkung: tái lập Q của DC (``hydraulik``), mặt cắt số nhiều lớp
(``querschnitt``), phép tính một đoạn kèm đèn (``abschnitt``), đọc model ``.dba`` (``dba``) và bảng Planer
theo BMK (``planertabelle``), cùng tầng bóc tách dữ liệu và báo cáo tiếng Đức (``reporting``).
"""

from __future__ import annotations

__version__ = "0.3.0"

from . import (  # noqa: F401
    abschnitt,
    constants,
    dba,
    geotechnik,
    hydraulik,
    kf,
    manifest,
    naming,
    planertabelle,
    querschnitt,
    reporting,
    stratigraphy,
)

__all__ = [
    "abschnitt",
    "constants",
    "dba",
    "geotechnik",
    "hydraulik",
    "kf",
    "manifest",
    "naming",
    "planertabelle",
    "querschnitt",
    "reporting",
    "stratigraphy",
]
