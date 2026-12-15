"""Địa tầng & tham số thấm (Paket 2/3/4) — thay thế giả định Stauer 20m / k=2e-4.

Thực hiện Giai đoạn D1 của ``docs/Datenerfassung_Plan.md``:

* Phân loại từng lớp địa tầng (``boden_schichten.parquet``) theo bảng
  ``config/petro_hydro_mapping.json`` thành ``Grundwasserleiter`` /
  ``Geringleiter`` / ``Stauer`` (không tự đoán mã lạ).
* Xác định ``Tiefe Stauer`` thật và nhận diện tầng phủ ít thấm (``Deckschicht``)
  làm đầu vào cho Paket 5 (kiểm tra ``gespannt``).
* Chọn hệ số thấm ``kf`` theo đúng thứ tự ưu tiên của repo:
  (1) thí nghiệm hiện trường ->
  (2) ``kf_korn`` ĐẠT ``kf.kf_mit_flag(strict=True)`` (chặn Beyer/Hazen ngoài dải) ->
  (3) giả định ``2,0·10⁻⁴ m/s`` kèm cờ cảnh báo rõ ràng.
  **Cấm trộn kf hiện trường và kf đường cong hạt vào cùng một thống kê.** Thí nghiệm thấm trong
  phòng (``kf_durchlaessigkeitsversuch``) làm trên mẫu sét/bụi nguyên dạng (36 mẫu, trung vị
  2,5·10⁻¹⁰ m/s) ⇒ không bao giờ là kf của tầng chứa.
* Hình học mặt cắt hào: người quyết (``grabenprofil_overrides.json``) > model DC-Absenkung thật
  (``grabenprofil_modelle.json``) > suy theo họ profil > bản vẽ (``grabenprofil_katalog.json``).
  Giữ chặt quy tắc hậu tố hai nghĩa: ``KP_*`` -> ``grabentiefe_m``, ``HDD_ANGL`` -> ``achsabstand_m``.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, fields
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .constants import (
    ANNAHME_KF_MS,
    ANNAHME_TIEFE_STAUER_M,
    CONFIG_DIR,
)
from .kf import kf_mit_flag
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
    """Hình học một profil thoát nước. Bề rộng đáy và bề rộng miệng là hai trường riêng."""

    wh_profil_raw: str
    canonical: str
    bauform: str
    n_systeme: int | None = None
    art: str | None = None  # rinne | brunnen
    grabentiefe_m: float | None = None
    sohlbreite_m: float | None = None
    boeschung_grad: float = 45.0
    n_graeben: int = 1
    achsabstand_m: float | None = None
    lastfreier_streifen_m: float | None = None
    rinnenanordnung: str | None = None  # einzel | doppel
    rinnenabstand_m: float | None = None
    randabstand_m: float = 0.0
    rinnentiefe_m: float | None = None
    brunnenreihen_abstand_m: float | None = None
    brunnenabstand_m: float | None = None
    geometrie_quelle: str = "unvollstaendig"  # manuell | modell | familie | katalog | unvollstaendig
    hinweise: list[str] = field(default_factory=list)

    @property
    def breite_oben_m(self) -> float | None:
        if self.sohlbreite_m is None or self.grabentiefe_m is None:
            return None
        return self.sohlbreite_m + 2.0 * self.grabentiefe_m / math.tan(math.radians(self.boeschung_grad))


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


@lru_cache(maxsize=4)
def load_grabenprofil_modelle(path: Path | None = None) -> dict[str, Any]:
    """Hình học đọc từ các model DC-Absenkung (``scripts/extract_dc_modelle.py``)."""
    p = path or (CONFIG_DIR / "grabenprofil_modelle.json")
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
        # Hố không gặp tầng chứa: đáy hố khoan KHÔNG phải Stauer đã chứng minh.
        bohrtiefe = float(ordered[-1].uk_m_ugok)
        return max(ANNAHME_TIEFE_STAUER_M, bohrtiefe), "annahme_20m", deck_thick >= min_deckschicht_m, deck_thick, None, None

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


def _groesste_luecke(schichten: list[BodenSchicht]) -> float:
    """Khoảng trống lớn nhất tính từ mặt đất [m]; bảng mẫu phòng TN không phải cột địa tầng liền."""
    ende, luecke = 0.0, 0.0
    for s in sorted(schichten, key=lambda x: x.ok_m_ugok):
        luecke = max(luecke, s.ok_m_ugok - ende)
        ende = max(ende, s.uk_m_ugok)
    return luecke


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
                n_lab = int((sub["kf_durchlaessigkeitsversuch"] > 0).sum())
                if n_lab:
                    warnungen.append(
                        f"{n_lab} Laborversuch(e) an bindigen Proben nicht als kf des Grundwasserleiters verwendet."
                    )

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
                    except ValueError:
                        warnungen.append(
                            f"{row.get('station_id')}/{row.get('probename')}: kf nach {methode.capitalize()} außerhalb "
                            f"des Gültigkeitsbereichs (U = {u_v}, d10 = {d10_v} mm), nicht verwendet."
                        )
                        continue
                    if gueltig is True and kf_val is not None:
                        valid_vals.append(float(kf_val))
                    elif not strict_korn and kf_val is not None:
                        warnungen.append(
                            f"{row.get('station_id')}/{row.get('probename')}: kf nach {methode.capitalize()} "
                            f"außerhalb des Gültigkeitsbereichs ({grund}), trotzdem verwendet."
                        )
                        valid_vals.append(float(kf_val))
                if valid_vals:
                    val = float(np.quantile(np.array(valid_vals, dtype=float), conservative_quantile))
                    return val, "koernung", f"Körnung nach {methode.capitalize()} (Q{int(conservative_quantile*100)})", warnungen

    warnungen.append(
        f"Kein gültiger kf-Wert, Annahme kf = {ANNAHME_KF_MS:.1e} m/s."
    )
    return ANNAHME_KF_MS, "annahme_2e-4", "Annahme", warnungen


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

    luecke = _groesste_luecke(layers)
    if src_sch == "bohrung" and luecke > 0.5:
        src_sch = "interpoliert"
        warns.append(f"Schichten stammen aus Laborproben, nicht aus dem Bohrprofil: Lücke bis {luecke:.1f} m.")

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


_GEOMETRIE_FELDER = {
    f.name for f in fields(GrabenGeometrie)
} - {"wh_profil_raw", "canonical", "bauform", "n_systeme", "geometrie_quelle", "hinweise"}


#: Tên khác của cùng mặt cắt. ``RGP`` = "Regelgrabenprofil oBw": 45 model ``Sch_*_RGP_*.dba`` có đúng
#: hào 5,80/2,20 m sâu 1,80 m, và sổ Planer ghi "Kabelgraben (RGP oBw)" cho ``WH_2S_RG_OBW``.
_PROFIL_ALIAS = {"RGP_2S": "WH_2S_RG_OBW", "RGP_1S": "WH_1S_RG_OBW"}


def _aus_familie(p: Any, modelle: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Profil chưa có model riêng: suy từ model cùng Bauform.

    Quy tắc đo được trên 958 model (không có ngoại lệ ngoài hai model gõ tay):
    HDD_ANGL: khoảng cách rãnh = (số hào − 1) · Achsabstand + 5,70 m, 3 hào mỗi hệ thống;
    KP_*: hai hàng giếng cách nhau thêm 1,0 m cho mỗi 0,5 m sâu thêm (mái 45°).
    """
    sysn = p.n_systeme if p.n_systeme in (1, 2) else 2
    familie = {k: v for k, v in modelle.items() if k.startswith(f"WH_{sysn}S_{p.bauform}") and "Schubgrube" not in k}
    if not familie:
        return {}, ""
    hinweis = ""
    if p.bauform == "HDD_ANGL":
        rec = dict(next(iter(familie.values())))
        if p.suffix_value:
            rec["achsabstand_m"] = p.suffix_value
            rec["rinnenabstand_m"] = round((rec["n_graeben"] - 1) * p.suffix_value + 5.70, 2)
        else:
            rec.pop("rinnenabstand_m", None)
    elif p.suffix_means == "grabentiefe_m" and p.suffix_value:
        rec = dict(min(familie.values(), key=lambda v: abs(v["aushubtiefe_m"] - p.suffix_value)))
        dt = p.suffix_value - rec["aushubtiefe_m"]
        rec["aushubtiefe_m"] = p.suffix_value
        rec["brunnenreihen_abstand_m"] = round(rec["brunnenreihen_abstand_m"] + 2.0 * dt, 2)
    else:
        rec = dict(next(iter(familie.values())))
    if p.n_systeme not in (1, 2):
        rec.pop("rinnenabstand_m", None)
        hinweis = f"{p.n_systeme or '?'} Systeme: kein Modell vorhanden, Querschnitt wie 2 Systeme angesetzt."
    return rec, hinweis


def resolve_graben_geometrie(
    wh_profil_raw: str | None,
    katalog: dict[str, Any],
    overrides: dict[str, Any] | None = None,
    modelle: dict[str, Any] | None = None,
    *,
    stand: str = "FT2",
) -> GrabenGeometrie:
    """Hình học của một ``wh_profil``.

    Args:
        stand: ``FT2`` = hai rãnh ngoài cùng (Genehmigungsplanung); ``AP`` = Ausführungsplanung,
            một rãnh ở tim MỖI hào cáp, kết quả tính cho một hào.
    """
    raw = str(wh_profil_raw or "").strip()
    p = parse_wh_profil(_PROFIL_ALIAS.get(raw, raw))
    modelle = modelle if modelle is not None else load_grabenprofil_modelle()
    profile = modelle.get("profile", {})
    kat = katalog.get("profile", {}).get(p.canonical) or {}
    ovr = (overrides or {}).get("overrides", {})
    ovr = ovr.get(p.canonical) or ovr.get(raw) or {}

    hinweise = ["Profilname nicht eindeutig, bitte prüfen."] if p.note else []
    quelle, rec = "unvollstaendig", {}
    if p.is_schubgrube or p.is_sonderbau or not p.bauform:
        hinweise.append("Sonderbauwerk: Geometrie einzeln festlegen.")
    elif p.canonical in profile:
        quelle, rec = "modell", dict(profile[p.canonical])
    else:
        rec, h = _aus_familie(p, profile)
        if rec:
            quelle = "familie"
            hinweise.append(h or "Kein eigenes Modell: Geometrie aus Modellen derselben Bauform abgeleitet.")

    g = GrabenGeometrie(raw, p.canonical, p.bauform, p.n_systeme)
    if "aushubtiefe_m" in rec:
        rec["grabentiefe_m"] = rec["aushubtiefe_m"]
    if not rec and kat.get("grabentiefe_m") is not None:
        quelle, rec = "katalog", {"grabentiefe_m": kat["grabentiefe_m"]}
    if p.suffix_means == "achsabstand_m":
        rec.setdefault("achsabstand_m", p.suffix_value)
    if kat.get("lastfreier_streifen_m") is not None:
        rec["lastfreier_streifen_m"] = float(kat["lastfreier_streifen_m"])
    if stand == "AP" and rec.get("art") == "rinne":
        ap = modelle.get("ausfuehrungsplanung", {})
        rec.update(
            rinnenanordnung="einzel", rinnenabstand_m=None, n_graeben=1,
            randabstand_m=0.5 * rec["sohlbreite_m"], rinnentiefe_m=ap.get("rinnentiefe_m"),
        )
    if ovr:
        rec.update({k: v for k, v in ovr.items() if v is not None})
        quelle = "manuell"
        if ovr.get("hinweis"):
            hinweise.append(str(ovr["hinweis"]))
    for k, v in rec.items():
        if k in _GEOMETRIE_FELDER and v is not None:
            setattr(g, k, v)
    if g.grabentiefe_m is None or g.sohlbreite_m is None or g.art is None:
        if quelle != "unvollstaendig":
            hinweise.append("Querschnitt unvollständig: nur die Aushubtiefe ist bekannt.")
        quelle = "unvollstaendig"
    g.geometrie_quelle, g.hinweise = quelle, hinweise
    return g
