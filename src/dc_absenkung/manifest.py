"""Data lineage — ghi nguồn nào, bản nào, đọc lúc nào.

Xem ``docs/Datenerfassung_Plan.md`` §4b.3. Mục đích: bên địa chất giao bản V3/Final
thì chỉ cần thay file nguồn và chạy lại — sha256 khác ⇒ bóc lại, giống ⇒ no-op.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .constants import CRS_PROJEKT, HOEHENBEZUG


def sha256_of(path: Path, *, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(chunk):
            h.update(block)
    return h.hexdigest()


def source_entry(
    path: Path,
    *,
    source_version: str,
    source_status: str,
    sheets_used: list[str] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Một mục nguồn trong manifest.

    ``source_status`` chỉ nhận ``"entwurf"`` hoặc ``"final"``. Báo cáo sinh ra từ
    nguồn ``entwurf`` PHẢI in cảnh báo ở đầu — đó là lý do trường này tồn tại.
    """
    if source_status not in ("entwurf", "final"):
        raise ValueError(f"source_status phải là 'entwurf' hoặc 'final', nhận: {source_status}")
    st = path.stat()
    return {
        "file": path.name,
        "path": str(path),
        "sha256": sha256_of(path),
        "size_bytes": st.st_size,
        "mtime": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
        "source_version": source_version,
        "source_status": source_status,
        "sheets_used": sheets_used or [],
        **extra,
    }


def build(
    sources: list[dict[str, Any]],
    *,
    parser_version: str,
    outputs: dict[str, int] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "parser_version": parser_version,
        "extracted_at": datetime.now(timezone.utc).isoformat(),
        "crs": CRS_PROJEKT,
        "hoehenbezug": HOEHENBEZUG,
        "sources": sources,
        "outputs": outputs or {},
        **extra,
    }


def unchanged(manifest_path: Path, sources: list[dict[str, Any]], parser_version: str) -> bool:
    """True khi nguồn VÀ parser đều không đổi ⇒ chạy lại là no-op."""
    if not manifest_path.exists():
        return False
    try:
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if old.get("parser_version") != parser_version:
        return False
    # Khoá theo ĐƯỜNG DẪN đầy đủ, không theo tên file: hai thư mục Grabenprofile
    # cùng chứa "RML_...RV_ANGL_Typ1.pdf". Khoá bằng basename thì chúng đè nhau,
    # số mục luôn nhỏ hơn số nguồn, và no-op KHÔNG BAO GIỜ kích hoạt.
    old_hashes = {s.get("path", s.get("file")): s.get("sha256") for s in old.get("sources", [])}
    if len(old_hashes) != len({s.get("path", s["file"]) for s in sources}):
        return False
    return all(old_hashes.get(s.get("path", s["file"])) == s["sha256"] for s in sources)


def write(manifest_path: Path, payload: dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
