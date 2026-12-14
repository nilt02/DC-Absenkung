"""Địa tầng & tham số thấm (Paket 2/3/4) — thay thế giả định Stauer 20m / k=2e-4.

Thực hiện Giai đoạn D1 của ``docs/Datenerfassung_Plan.md``:

* Phân loại từng lớp địa tầng (``boden_schichten.parquet``) theo bảng
  ``config/petro_hydro_mapping.json`` thành ``Grundwasserleiter`` /
  ``Geringleiter`` / ``Stauer`` (không tự đoán mã lạ).
* Xác định ``Tiefe Stauer`` thật và nhận diện tầng phủ ít thấm (``Deckschicht``)
  làm đầu vào cho Paket 5 (kiểm tra ``gespannt``).
* Chọn hệ số thấm ``kf`` theo đúng thứ tự ưu tiên của repo:
  (1) thí nghiệm hiện trường / thí nghiệm thấm phòng TN ->
  (2) ``kf_korn`` ĐẠT ``kf.kf_mit_flag(strict=True)`` (chặn Beyer/Hazen ngoài dải) ->
  (3) giả định ``2,0·10⁻⁴ m/s`` kèm cờ cảnh báo rõ ràng.
  **Cấm trộn kf hiện trường và kf đường cong hạt vào cùng một thống kê.**
* Ghép hình học mặt cắt hào qua ``ProfilCode.canonical`` từ
  ``grabenprofil_katalog.json`` + ``grabenprofil_overrides.json`` (giữ chặt quy tắc
  hậu tố hai nghĩa: ``KP_*`` -> ``grabentiefe_m``, ``HDD_ANGL`` -> ``achsabstand_m``).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .constants import (
    ANNAHME_KF_MS,
    ANNAHME_TIEFE_STAUER_M,
    CONFIG_DIR,
)
from .kf import kf_mit_flag, warnsymbol
from .naming import parse_wh_profil


@dataclass
class BodenSchicht:
    """Một lớp địa tầng đã phân loại thuỷ địa chất."""

    ok_m_ugok: float
    uk_m_ugok: float
    petro: str = ""
    hauptanteil: str = ""
    hydro_einheit: str = "unbekannt"
    schichttyp: str = "unbekannt"
    kf_ms: float | None = None
    kf_quelle: str = ""
    kf_warnung: str = ""

    @property
    def maechtigkeit_m(self) -> float:
        return max(0.0, self.uk_m_ugok - self.ok_m_ugok)


@dataclass
class BaugrundModell:
    """Mô hình đất nền tổng hợp cho một đoạn tuyến."""

    station_ids: list[str] = field(default_factory=list)
    schichten: list[BodenSchicht] = field(default_factory=list)
    tiefe_stauer_m_ugok: float = ANNAHME_TIEFE_STAUER_M
    src_schichtung: str = "annahme_20m"
    deckschicht_vorhanden: bool = False
    deckschicht_maechtigkeit_m: float = 0.0
    aquifer_ok_m_ugok: float | None = None
    aquifer_uk_m_ugok: float | None = None
    kf_rechenwert_ms: float = ANNAHME_KF_MS
    kf_h_eq_ms: float | None = None
    kf_v_eq_ms: float | None = None
    src_kf: str = "annahme_2e-4"
    kf_methode: str = ""
    kf_warnungen: list[str] = field(default_factory=list)
    petro_unmapped: list[str] = field(default_factory=list)
    mapping_geprueft: bool = False


@dataclass
class GrabenGeometrie:
    """Hình học hào đã ghép từ catalog + overrides tạm thời."""

    wh_profil_raw: str
    canonical: str
    bauform: str
    n_systeme: int | None = None
    grabentiefe_m: float | None = None
    sohlbreite_m: float | None = None
    n_graeben: int = 1
    achsabstand_m: float | None = None
    boeschung_grad: float = 45.0
    lastfreier_streifen_m: float | None = None
    drainage_abstand_m: float = 0.70
    drainage_tiefe_m: float | None = None
    drainage_breite_m: float = 0.10
    entwaesserung: str = "Horizontaldrainage"
    geometrie_quelle: str = "katalog"
    geprueft: bool = False
    hinweise: list[str] = field(default_factory=list)

    @property
    def gesamtbreite_sohle_m(self) -> float | None:
        if self.sohlbreite_m is None:
            return None
        if self.n_graeben <= 1:
            return self.sohlbreite_m
        abstand = self.achsabstand_m or (self.sohlbreite_m + 0.70)
        return (self.n_graeben - 1) * abstand + self.sohlbreite_m

    @property
    def abstand_sickerschlitze_m(self) -> float | None:
        b_tot = self.gesamtbreite_sohle_m
        if b_tot is None:
            return None
        return b_tot + 2.0 * self.drainage_abstand_m

    @property
    def obere_grabenbreite_einzel_m(self) -> float | None:
        if self.sohlbreite_m is None or self.grabentiefe_m is None:
            return None
        if self.boeschung_grad >= 89.9:
            return self.sohlbreite_m
        cot_beta = 1.0 / math.tan(math.radians(self.boeschung_grad))
        return self.sohlbreite_m + 2.0 * self.grabentiefe_m * cot_beta


def load_petro_mapping(path: Path | None = None) -> dict[str, Any]:
    p = path or (CONFIG_DIR / "petro_hydro_mapping.json")
    return json.loads(p.read_text(encoding="utf-8"))


def load_grabenprofil_katalog(path: Path | None = None) -> dict[str, Any]:
    p = path or (CONFIG_DIR / "grabenprofil_katalog.json")
    return json.loads(p.read_text(encoding="utf-8"))


def load_grabenprofil_overrides(path: Path | None = None) -> dict[str, Any]:
    p = path or (CONFIG_DIR / "grabenprofil_overrides.json")
    if not p.exists():
        return {"overrides": {}}
    return json.loads(p.read_text(encoding="utf-8"))


def classify_layer(
    petro: str | None,
    hauptanteil: str | None,
    mapping: dict[str, Any],
) -> tuple[str, str, tuple[float, float] | None]:
    p_txt = str(petro or "").strip()
    h_txt = str(hauptanteil or "").strip()

    unit, typ, kf_rng = "unbekannt", "unbekannt", None

    if p_txt and p_txt.lower() not in ("nan", "none"):
        for rule in mapping.get("petro_prefix_regeln", []):
            if re.search(rule["pattern"], p_txt):
                unit = rule["hydro_einheit"]
                typ = rule["schichttyp"]
                rng = rule.get("kf_range_ms")
                kf_rng = (float(rng[0]), float(rng[1])) if rng else None
                break

    if unit == "unbekannt" and h_txt and h_txt.lower() not in ("nan", "none"):
        h_rules = mapping.get("hauptanteil_regeln", {})
        hit = h_rules.get(h_txt)
        if hit is None:
            for k, v in h_rules.items():
                if h_txt.lower().startswith(k.lower()):
                    hit = v
                    break
        if hit is not None:
            unit = hit["hydro_einheit"]
            typ = hit["schichttyp"]
            rng = hit.get("kf_range_ms")
            kf_rng = (float(rng[0]), float(rng[1])) if rng else None

    if unit == "Grundwasserleiter" and p_txt:
        ovr = mapping.get("nebenanteil_stauer_override", {})
        for pat in ovr.get("patterns", []):
            if re.search(pat, p_txt):
                unit = "Geringleiter"
                typ = "schwach_durchlaessig"
                kf_rng = (1e-7, 1e-5)
                break

    return unit, typ, kf_rng


def derive_stauer_and_deckschicht(
    schichten: list[BodenSchicht],
    *,
    min_stauer_maechtigkeit_m: float = 1.0,
    min_deckschicht_m: float = 0.5,
) -> tuple[float, str, bool, float, float | None, float | None]:
    if not schichten:
        return ANNAHME_TIEFE_STAUER_M, "annahme_20m", False, 0.0, None, None

    ordered = sorted(schichten, key=lambda s: (s.ok_m_ugok, s.uk_m_ugok))

    aquifer_idx: int | None = None
    deck_thick = 0.0
    for i, lay in enumerate(ordered):
        if lay.hydro_einheit == "Grundwasserleiter" and lay.maechtigkeit_m > 0:
            aquifer_idx = i
            break
        if lay.hydro_einheit in ("Stauer", "Geringleiter"):
            deck_thick += lay.maechtigkeit_m

    if aquifer_idx is None:
        first_stauer = next((l for l in ordered if l.hydro_einheit == "Stauer"), None)
        if first_stauer is not None:
            return (
                float(ordered[-1].uk_m_ugok),
                "bohrung",
                deck_thick >= min_deckschicht_m,
                deck_thick,
                None,
                None,
            )
        return ANNAHME_TIEFE_STAUER_M, "annahme_20m", False, 0.0, None, None

    aquifer_ok = float(ordered[aquifer_idx].ok_m_ugok)
    deck_present = deck_thick >= min_deckschicht_m and aquifer_ok >= min_deckschicht_m

    stauer_tiefe: float | None = None
    for j in range(aquifer_idx + 1, len(ordered)):
        lay = ordered[j]
        if lay.hydro_einheit == "Stauer":
            st_thick = lay.maechtigkeit_m
            k = j + 1
            while k < len(ordered) and ordered[k].hydro_einheit == "Stauer":
                st_thick += ordered[k].maechtigkeit_m
                k += 1
            if st_thick >= min_stauer_maechtigkeit_m or k == len(ordered):
                stauer_tiefe = float(lay.ok_m_ugok)
                break

    if stauer_tiefe is not None:
        return stauer_tiefe, "bohrung", deck_present, deck_thick, aquifer_ok, stauer_tiefe

    max_bohrtiefe = float(ordered[-1].uk_m_ugok)
    tiefe_st = max(ANNAHME_TIEFE_STAUER_M, max_bohrtiefe)
    return tiefe_st, "annahme_20m", deck_present, deck_thick, aquifer_ok, None


def equivalent_kf_multilayer(schichten: list[BodenSchicht]) -> tuple[float | None, float | None]:
    valid = [
        s for s in schichten
        if s.kf_ms is not None and s.kf_ms > 0 and s.maechtigkeit_m > 0
        and s.hydro_einheit != "Stauer"
    ]
    if not valid:
        return None, None
    d_tot = sum(s.maechtigkeit_m for s in valid)
    if d_tot <= 0:
        return None, None
    kh = sum(s.kf_ms * s.maechtigkeit_m for s in valid) / d_tot  # type: ignore[operator]
    kv = d_tot / sum(s.maechtigkeit_m / s.kf_ms for s in valid)  # type: ignore[operator]
    return float(kh), float(kv)


def select_kf_for_stations(
    stations: list[str],
    kf_korn_df: pd.DataFrame | None = None,
    *,
    feld_kf_ms: float | None = None,
    strict_korn: bool = True,
    conservative_quantile: float = 0.75,
) -> tuple[float, str, str, list[str]]:
    warnungen: list[str] = []

    if feld_kf_ms is not None and not pd.isna(feld_kf_ms) and float(feld_kf_ms) > 0:
        return float(feld_kf_ms), "feldversuch", "Feldversuch / Excel Kf-Wert", warnungen

    if kf_korn_df is not None and not kf_korn_df.empty and stations:
        sub = kf_korn_df[kf_korn_df["station_id"].isin(stations)]
        if not sub.empty:
            if "kf_durchlaessigkeitsversuch" in sub.columns:
                dv = sub["kf_durchlaessigkeitsversuch"].dropna()
                dv = dv[dv > 0]
                if not dv.empty:
                    val = float(np.quantile(dv.to_numpy(dtype=float), conservative_quantile))
                    return val, "feldversuch", "Durchlässigkeitsversuch (Labor)", warnungen

            for methode in ("beyer", "hazen"):
                col = f"kf_{methode}"
                if col not in sub.columns:
                    continue
                valid_vals: list[float] = []
                for _, row in sub.iterrows():
                    raw_kf = row.get(col)
                    if pd.isna(raw_kf) or float(raw_kf) <= 0:
                        continue
                    u_v = None if pd.isna(row.get("u")) else float(row["u"])
                    d10_v = None if pd.isna(row.get("d10_mm")) else float(row["d10_mm"])
                    try:
                        kf_val, gueltig, grund = kf_mit_flag(
                            methode, float(raw_kf), u_v, d10_v, strict=strict_korn
                        )
                    except ValueError as exc:
                        warnungen.append(
                            f"{row.get('station_id')}/{row.get('probename')}: {warnsymbol(False)} ({exc})"
                        )
                        continue
                    if gueltig is True and kf_val is not None:
                        valid_vals.append(float(kf_val))
                    elif not strict_korn and kf_val is not None:
                        warnungen.append(
                            f"{row.get('station_id')}/{row.get('probename')}: "
                            f"{warnsymbol(gueltig)} ({methode}: {grund})"
                        )
                        valid_vals.append(float(kf_val))
                if valid_vals:
                    val = float(np.quantile(np.array(valid_vals, dtype=float), conservative_quantile))
                    return val, "koernung", f"Körnung nach {methode.capitalize()} (Q{int(conservative_quantile*100)})", warnungen

    warnungen.append(
        f"Không có kf đo/hạt hợp lệ -> dùng giả định mặc định k = {ANNAHME_KF_MS:.1e} m/s"
    )
    return ANNAHME_KF_MS, "annahme_2e-4", "Annahme 2,0e-4 m/s", warnungen


def build_baugrund_modell(
    stations: list[str],
    schichten_df: pd.DataFrame | None,
    kf_korn_df: pd.DataFrame | None,
    mapping: dict[str, Any],
    *,
    feld_kf_ms: float | None = None,
    strict_korn: bool = True,
) -> BaugrundModell:
    layers: list[BodenSchicht] = []
    unmapped: list[str] = []

    if schichten_df is not None and not schichten_df.empty and stations:
        chosen_sid = None
        for sid in stations:
            if not schichten_df[schichten_df["station_id"] == sid].empty:
                chosen_sid = sid
                break
        if chosen_sid is not None:
            sub = schichten_df[schichten_df["station_id"] == chosen_sid].sort_values("ok_m_ugok")
            for _, row in sub.iterrows():
                ok = float(row["ok_m_ugok"]) if not pd.isna(row.get("ok_m_ugok")) else 0.0
                uk = float(row["uk_m_ugok"]) if not pd.isna(row.get("uk_m_ugok")) else ok
                petro = "" if pd.isna(row.get("petro")) else str(row["petro"])
                haupt = "" if pd.isna(row.get("hauptanteil")) else str(row["hauptanteil"])
                unit, typ, kf_rng = classify_layer(petro, haupt, mapping)
                if unit == "unbekannt" and (petro or haupt):
                    unmapped.append(f"{chosen_sid}: petro='{petro}', hauptanteil='{haupt}'")
                kf_est = math.sqrt(kf_rng[0] * kf_rng[1]) if kf_rng else None
                layers.append(
                    BodenSchicht(
                        ok_m_ugok=ok,
                        uk_m_ugok=uk,
                        petro=petro,
                        hauptanteil=haupt,
                        hydro_einheit=unit,
                        schichttyp=typ,
                        kf_ms=kf_est,
                        kf_quelle="petro_mapping_entwurf" if kf_est else "",
                    )
                )

    tiefe_st, src_sch, deck_flag, deck_m, aq_ok, aq_uk = derive_stauer_and_deckschicht(layers)
    kf_val, src_kf, kf_meth, warns = select_kf_for_stations(
        stations, kf_korn_df, feld_kf_ms=feld_kf_ms, strict_korn=strict_korn
    )
    kh_eq, kv_eq = equivalent_kf_multilayer(layers)

    if not mapping.get("_geprueft", False) and layers:
        warns.append("⚠ petro_hydro_mapping.json đang ở trạng thái CHƯA DUYỆT (_geprueft=false)")

    return BaugrundModell(
        station_ids=list(stations),
        schichten=layers,
        tiefe_stauer_m_ugok=tiefe_st,
        src_schichtung=src_sch,
        deckschicht_vorhanden=deck_flag,
        deckschicht_maechtigkeit_m=deck_m,
        aquifer_ok_m_ugok=aq_ok,
        aquifer_uk_m_ugok=aq_uk,
        kf_rechenwert_ms=kf_val,
        kf_h_eq_ms=kh_eq,
        kf_v_eq_ms=kv_eq,
        src_kf=src_kf,
        kf_methode=kf_meth,
        kf_warnungen=warns,
        petro_unmapped=unmapped,
        mapping_geprueft=bool(mapping.get("_geprueft", False)),
    )


def resolve_graben_geometrie(
    wh_profil_raw: str | None,
    katalog: dict[str, Any],
    overrides: dict[str, Any] | None = None,
) -> GrabenGeometrie:
    raw = str(wh_profil_raw or "").strip()
    p = parse_wh_profil(raw)
    canon = p.canonical
    prof_map = katalog.get("profile", {})
    ovr_map = (overrides or {}).get("overrides", {})

    cat_rec = prof_map.get(canon) or prof_map.get(raw) or {}
    ovr_rec = ovr_map.get(canon) or ovr_map.get(raw) or {}

    hinweise: list[str] = []
    if p.note:
        hinweise.append(p.note)

    grabentiefe = cat_rec.get("grabentiefe_m")
    if grabentiefe is None and p.suffix_means == "grabentiefe_m" and p.suffix_value is not None:
        grabentiefe = float(p.suffix_value)

    achsabstand = cat_rec.get("achsabstand_m")
    if achsabstand is None and p.suffix_means == "achsabstand_m" and p.suffix_value is not None:
        achsabstand = float(p.suffix_value)

    boeschung = float(cat_rec.get("boeschung_grad") or 45.0)
    lastfrei = cat_rec.get("lastfreier_streifen_m")
    entw = str(cat_rec.get("entwaesserung") or "Horizontaldrainage")
    sohlbreite = cat_rec.get("sohlbreite_m")
    n_graeben = cat_rec.get("n_graeben")
    drain_tiefe = cat_rec.get("drainage_tiefe_m")
    drain_abstand = 0.70
    drain_breite = 0.10

    quelle = "katalog" if cat_rec else "unvollstaendig"
    geprueft = False

    if ovr_rec:
        if grabentiefe is None and ovr_rec.get("grabentiefe_m") is not None:
            grabentiefe = float(ovr_rec["grabentiefe_m"])
        if sohlbreite is None and ovr_rec.get("sohlbreite_m") is not None:
            sohlbreite = float(ovr_rec["sohlbreite_m"])
        if n_graeben is None and ovr_rec.get("n_graeben") is not None:
            n_graeben = int(ovr_rec["n_graeben"])
        if achsabstand is None and ovr_rec.get("achsabstand_m") is not None:
            achsabstand = float(ovr_rec["achsabstand_m"])
        if ovr_rec.get("boeschung_grad") is not None:
            boeschung = float(ovr_rec["boeschung_grad"])
        if ovr_rec.get("drainage_abstand_m") is not None:
            drain_abstand = float(ovr_rec["drainage_abstand_m"])
        if drain_tiefe is None and ovr_rec.get("drainage_tiefe_m") is not None:
            drain_tiefe = float(ovr_rec["drainage_tiefe_m"])
        if ovr_rec.get("drainage_breite_m") is not None:
            drain_breite = float(ovr_rec["drainage_breite_m"])
        if ovr_rec.get("entwaesserung"):
            entw = str(ovr_rec["entwaesserung"])
        quelle = str(ovr_rec.get("quelle") or "manuell_ueberschrieben")
        geprueft = bool(ovr_rec.get("geprueft", False))
        if ovr_rec.get("hinweis"):
            hinweise.append(str(ovr_rec["hinweis"]))

    if n_graeben is None:
        n_graeben = 1
    if grabentiefe is None or sohlbreite is None:
        quelle = "unvollstaendig"
        hinweise.append("Thiếu grabentiefe_m hoặc sohlbreite_m -> bổ sung vào grabenprofil_overrides.json hoặc xuất từ .dwg")

    return GrabenGeometrie(
        wh_profil_raw=raw,
        canonical=canon,
        bauform=p.bauform,
        n_systeme=p.n_systeme,
        grabentiefe_m=float(grabentiefe) if grabentiefe is not None else None,
        sohlbreite_m=float(sohlbreite) if sohlbreite is not None else None,
        n_graeben=int(n_graeben),
        achsabstand_m=float(achsabstand) if achsabstand is not None else None,
        boeschung_grad=boeschung,
        lastfreier_streifen_m=float(lastfrei) if lastfrei is not None else None,
        drainage_abstand_m=drain_abstand,
        drainage_tiefe_m=float(drain_tiefe) if drain_tiefe is not None else None,
        drainage_breite_m=drain_breite,
        entwaesserung=entw,
        geometrie_quelle=quelle,
        geprueft=geprueft,
        hinweise=hinweise,
    )
