"""Thư viện dùng chung cho repo DC-Absenkung (Bauwasserhaltung — Rhein-Main-Link).

Gồm tầng bóc tách/chuẩn hoá dữ liệu (Giai đoạn A–B2) và tầng tính toán địa tầng,
địa kỹ thuật DIN/EC7, thuỷ lực Herth/Arndts–Chapman + FDM 2D và xuất báo cáo QA
(Giai đoạn D–E).
"""

from __future__ import annotations

__version__ = "0.2.0"

from . import constants, geotechnik, hydraulik, kf, manifest, naming, reporting, stratigraphy  # noqa: F401

__all__ = [
    "constants",
    "geotechnik",
    "hydraulik",
    "kf",
    "manifest",
    "naming",
    "reporting",
    "stratigraphy",
]
