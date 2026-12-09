"""Valuation math, unit conversions, Indian currency formatting, and number-to-words."""

from __future__ import annotations
import math
import re
from datetime import datetime
from typing import Any, Dict, Optional

SQFT_PER_SQMT = 10.763910416709722
SQYD_PER_SQMT = 1.1959900463010802
FT_PER_MT = 3.280839895013123


def safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(val) else default
    cleaned = re.sub(r"[^\d.\-]", "", str(val).replace(",", ""))
    try:
        v = float(cleaned)
        return v if math.isfinite(v) else default
    except ValueError:
        return default


def safe_int(val: Any, default: int = 0) -> int:
    return int(round(safe_float(val, float(default))))


def to_sqmt(value: Any, unit: str = "sq.mt") -> float:
    v = safe_float(value, 0.0)
    u = (unit or "sq.mt").lower().replace(" ", "")
    if u in ("sq.ft", "sqft", "ft2"):
        return round(v / SQFT_PER_SQMT, 2)
    if u in ("sq.yd", "sqyd", "yd2", "var", "vaar"):
        return round(v / SQYD_PER_SQMT, 2)
    return round(v, 2)


def area_conversions(sqmt: float) -> Dict[str, Any]:
    sqmt = round(safe_float(sqmt, 0.0), 2)
    sqft = round(sqmt * SQFT_PER_SQMT, 2)
    sqyd = round(sqmt * SQYD_PER_SQMT, 2)
    return {
        "sqmt": sqmt,
        "sqft": sqft,
        "sqyd": sqyd,
        "sqmt_str": fmt_indian_number(sqmt, 2),
        "sqft_str": fmt_indian_number(sqft, 2),
        "sqyd_str": fmt_indian_number(sqyd, 2),
        "full_str": f"{fmt_indian_number(sqmt, 2)} sq.mt ({fmt_indian_number(sqft, 2)} sq.ft / {fmt_indian_number(sqyd, 2)} sq.yd)",
        "mt_ft_str": f"{fmt_indian_number(sqmt, 2)} sq.mt ({fmt_indian_number(sqft, 2)} sq.ft)",
    }


def road_width_summary(value: Any, unit: str = "mt") -> Dict[str, Any]:
    v = safe_float(value, 0.0)
    u = (unit or "mt").lower().strip()
    if u in ("ft", "feet"):
        ft = round(v, 2)
        mt = round(v / FT_PER_MT, 2)
    else:
        mt = round(v, 2)
        ft = round(v * FT_PER_MT, 2)
    if mt <= 0:
        return {"mt": 0.0, "ft": 0.0, "category": "To be confirmed", "text": "To be confirmed"}
    cat = "Below 20 ft" if ft < 20.0 else "More than 20 ft"
    return {
        "mt": mt,
        "ft": ft,
        "category": cat,
        "text": f"{mt:.2f} Mt ({ft:.2f} ft) – {cat}",
    }


def fmt_indian_number(amount: Any, decimals: int = 2) -> str:
    val = round(safe_float(amount, 0.0), decimals)
    neg = val < 0
    val = abs(val)
    if decimals > 0:
        whole_str, dec_str = f"{val:.{decimals}f}".split(".")
    else:
        whole_str, dec_str = f"{int(round(val))}", ""

    if len(whole_str) > 3:
        last3 = whole_str[-3:]
        rest = whole_str[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        formatted_whole = ",".join(reversed(groups)) + "," + last3
    else:
        formatted_whole = whole_str

    res = f"{formatted_whole}.{dec_str}" if decimals > 0 else formatted_whole
    return f"-{res}" if neg else res


def fmt_inr(amount: Any, zero_pad_crore: bool = False, decimals: int = 2) -> str:
    val = round(safe_float(amount, 0.0), decimals)
    s = fmt_indian_number(val, decimals=decimals)
    if zero_pad_crore and 0 <= val < 10_000_000:
        # Format like Rs.00,41,54,000.00 to match cover & summary style
        whole_part, dec_part = s.split(".") if decimals > 0 else (s, "")
        digits_only = whole_part.replace(",", "")
        padded = digits_only.zfill(9)  # CC,LL,TT,HHH
        c = padded[0:2]
        l = padded[2:4]
        t = padded[4:6]
        h = padded[6:9]
        whole_part = f"{c},{l},{t},{h}"
        s = f"{whole_part}.{dec_part}" if decimals > 0 else whole_part
    return f"Rs.{s}"


_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
_TENS = [
    "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"
]


def _two_digits_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    t, o = divmod(n, 10)
    return f"{_TENS[t]}-{_ONES[o]}" if o else _TENS[t]


def _three_digits_words(n: int) -> str:
    h, rem = divmod(n, 100)
    parts = []
    if h:
        parts.append(f"{_ONES[h]} Hundred")
    if rem:
        parts.append(_two_digits_words(rem))
    return " ".join(parts)


def number_to_indian_words(amount: Any, prefix: str = "Rupees ", only_word: str = "Only") -> str:
    n = int(round(abs(safe_float(amount, 0.0))))
    if n == 0:
        return f"{prefix}Zero {only_word}".strip()

    parts = []
    crores, n = divmod(n, 10_000_000)
    if crores:
        # Handle >99 crore cleanly by recursive call
        crore_text = number_to_indian_words(crores, prefix="", only_word="").strip()
        parts.append(f"{crore_text} Crore")

    lakhs, n = divmod(n, 100_000)
    if lakhs:
        parts.append(f"{_two_digits_words(lakhs)} Lakh")

    thousands, n = divmod(n, 1_000)
    if thousands:
        parts.append(f"{_two_digits_words(thousands)} Thousand")

    if n:
        parts.append(_three_digits_words(n))

    body = " ".join(p for p in parts if p)
    return f"{prefix}{body} {only_word}".strip()


def round_nearest_1000(val: float) -> int:
    return int(math.floor((val + 500.0) / 1000.0) * 1000)


def floor_1000(val: float) -> int:
    return int(math.floor(val / 1000.0) * 1000)


def parse_year_from_date(date_str: str, fallback: Optional[int] = None) -> int:
    if fallback is None:
        fallback = datetime.now().year
    if not date_str:
        return fallback
    m = re.search(r"(19\d{2}|20\d{2})", str(date_str))
    return int(m.group(1)) if m else fallback


def compute_valuation(case: Dict[str, Any]) -> Dict[str, Any]:
    """Compute all derived areas, ages, Jantri, Part A-F, FMV, Realizable, Distress values."""
    site = case.get("site", {})
    bldg = case.get("building", {})
    val_cfg = case.get("valuation", {})
    meta = case.get("meta", {})

    # 1. Site Area (Deed vs Actual -> Least of 13A & 13B)
    area_unit = site.get("area_unit", "sq.mt")
    deed_raw = safe_float(site.get("deed_area", 0))
    actual_raw = safe_float(site.get("actual_area", 0))
    if actual_raw <= 0 and deed_raw > 0:
        actual_raw = deed_raw
    if deed_raw <= 0 and actual_raw > 0:
        deed_raw = actual_raw

    deed_sqmt = to_sqmt(deed_raw, area_unit)
    actual_sqmt = to_sqmt(actual_raw, area_unit)
    considered_sqmt = min(deed_sqmt, actual_sqmt) if (deed_sqmt > 0 and actual_sqmt > 0) else max(deed_sqmt, actual_sqmt)

    deed_area_info = area_conversions(deed_sqmt)
    actual_area_info = area_conversions(actual_sqmt)
    site_area_info = area_conversions(considered_sqmt)

    # 2. Road Width
    road_info = road_width_summary(site.get("road_width", 0), site.get("road_width_unit", "mt"))

    # 3. Building Floors & Plinth Area
    has_building = bool(bldg.get("has_building", True))
    plinth_unit = bldg.get("plinth_unit", "sq.mt")
    gf_sqmt = to_sqmt(bldg.get("gf_area", 0), plinth_unit) if has_building else 0.0
    ff_sqmt = to_sqmt(bldg.get("ff_area", 0), plinth_unit) if has_building else 0.0
    sf_sqmt = to_sqmt(bldg.get("sf_area", 0), plinth_unit) if has_building else 0.0
    other_sqmt = to_sqmt(bldg.get("other_area", 0), plinth_unit) if has_building else 0.0
    total_plinth_sqmt = round(gf_sqmt + ff_sqmt + sf_sqmt + other_sqmt, 2) if has_building else 0.0

    gf_info = area_conversions(gf_sqmt)
    ff_info = area_conversions(ff_sqmt)
    sf_info = area_conversions(sf_sqmt)
    other_info = area_conversions(other_sqmt)
    total_plinth_info = area_conversions(total_plinth_sqmt)

    # 4. Age & Future Life
    val_year = parse_year_from_date(meta.get("valuation_date", ""), datetime.now().year)
    const_year = safe_int(bldg.get("construction_year", 0), 0)
    total_life = safe_int(bldg.get("total_life_years", 60), 60)
    if has_building and const_year > 1800:
        age_years = max(0, val_year - const_year)
        if bldg.get("future_life_override") not in (None, ""):
            future_life_years = max(0, safe_int(bldg.get("future_life_override"), 0))
        else:
            future_life_years = max(0, total_life - age_years)
    else:
        age_years = 0
        future_life_years = 0

    # 5. Jantri (Circle Rate) Calculation
    jantri_land_base = safe_float(val_cfg.get("jantri_land_base_rate", 0))
    jantri_land_mult = safe_float(val_cfg.get("jantri_land_multiplier", 2.0), 2.0)
    jantri_land_eff_rate = round(jantri_land_base * jantri_land_mult, 2)
    jantri_land_val = round(considered_sqmt * jantri_land_eff_rate, 2)

    jantri_bldg_rate = safe_float(val_cfg.get("jantri_bldg_rate", 0)) if has_building else 0.0
    jantri_dep_per_year = safe_float(val_cfg.get("jantri_dep_per_year", 1.2), 1.2)
    if val_cfg.get("jantri_bldg_dep_pct_override") not in (None, ""):
        jantri_dep_pct = safe_float(val_cfg.get("jantri_bldg_dep_pct_override"), 0.0)
    else:
        jantri_dep_pct = min(70.0, round(age_years * jantri_dep_per_year, 2)) if has_building else 0.0

    jantri_bldg_gross = round(total_plinth_sqmt * jantri_bldg_rate, 2) if has_building else 0.0
    jantri_bldg_dep_amt = round(jantri_bldg_gross * (jantri_dep_pct / 100.0), 2) if has_building else 0.0
    jantri_bldg_net = round(jantri_bldg_gross - jantri_bldg_dep_amt, 2) if has_building else 0.0

    jantri_total_exact = round(jantri_land_val + jantri_bldg_net, 2)
    jantri_say = round_nearest_1000(jantri_total_exact) if jantri_total_exact > 0 else 0

    # 6. Part-A Land Market Valuation
    adopted_land_rate = safe_float(val_cfg.get("adopted_land_rate", 0))
    part_a_exact = round(considered_sqmt * adopted_land_rate, 2)

    # 7. Part-B Building Market Valuation
    bldg_rate_mode = val_cfg.get("bldg_rate_mode", "depreciated_rate")
    if not has_building or total_plinth_sqmt <= 0:
        bldg_replacement_rate = 0.0
        bldg_replacement_cost = 0.0
        bldg_dep_amt = 0.0
        bldg_dep_pct = 0.0
        bldg_net_val = 0.0
        bldg_effective_rate = 0.0
    elif bldg_rate_mode == "replacement_minus_dep":
        bldg_replacement_rate = safe_float(val_cfg.get("bldg_replacement_rate", 0))
        if val_cfg.get("bldg_dep_pct_override") not in (None, ""):
            bldg_dep_pct = safe_float(val_cfg.get("bldg_dep_pct_override"), 0.0)
        else:
            bldg_dep_pct = min(70.0, round(age_years * 1.2, 2))
        bldg_replacement_cost = round(total_plinth_sqmt * bldg_replacement_rate, 2)
        bldg_dep_amt = round(bldg_replacement_cost * (bldg_dep_pct / 100.0), 2)
        bldg_net_val = round(bldg_replacement_cost - bldg_dep_amt, 2)
        bldg_effective_rate = round(bldg_replacement_rate * (1.0 - bldg_dep_pct / 100.0), 2)
    else:
        bldg_effective_rate = safe_float(val_cfg.get("bldg_depreciated_rate", 0))
        bldg_replacement_rate = bldg_effective_rate
        bldg_dep_pct = 0.0
        bldg_replacement_cost = round(total_plinth_sqmt * bldg_effective_rate, 2)
        bldg_dep_amt = 0.0
        bldg_net_val = bldg_replacement_cost

    # 8. Parts C, D, E, F
    def sum_part(part_key: str) -> float:
        items = case.get(part_key, {}) or {}
        total = 0.0
        for item_val in items.values():
            if isinstance(item_val, dict):
                total += safe_float(item_val.get("amount", 0))
            else:
                total += safe_float(item_val)
        return round(total, 2)

    part_c_total = sum_part("part_c")
    part_d_total = sum_part("part_d")
    part_e_total = sum_part("part_e")
    part_f_total = sum_part("part_f")

    # 9. Grand Total & FMV / Realizable / Distress
    grand_total_exact = round(
        part_a_exact + bldg_net_val + part_c_total + part_d_total + part_e_total + part_f_total, 2
    )
    if val_cfg.get("fmv_override") not in (None, ""):
        fmv = safe_int(val_cfg.get("fmv_override"), 0)
    else:
        fmv = round_nearest_1000(grand_total_exact) if grand_total_exact > 0 else 0

    realizable_pct = safe_float(val_cfg.get("realizable_pct", 90.0), 90.0)
    distress_pct = safe_float(val_cfg.get("distress_pct", 75.0), 75.0)

    if val_cfg.get("realizable_override") not in (None, ""):
        realizable_val = safe_int(val_cfg.get("realizable_override"), 0)
    else:
        realizable_val = floor_1000(fmv * realizable_pct / 100.0) if fmv > 0 else 0

    if val_cfg.get("distress_override") not in (None, ""):
        distress_val = safe_int(val_cfg.get("distress_override"), 0)
    else:
        distress_val = floor_1000(fmv * distress_pct / 100.0) if fmv > 0 else 0

    return {
        "deed_area": deed_area_info,
        "actual_area": actual_area_info,
        "site_area": site_area_info,
        "road_info": road_info,
        "has_building": has_building,
        "gf_area": gf_info,
        "ff_area": ff_info,
        "sf_area": sf_info,
        "other_area": other_info,
        "total_plinth": total_plinth_info,
        "age_years": age_years,
        "future_life_years": future_life_years,
        "jantri": {
            "land_base_rate": jantri_land_base,
            "land_multiplier": jantri_land_mult,
            "land_eff_rate": jantri_land_eff_rate,
            "land_val": jantri_land_val,
            "bldg_rate": jantri_bldg_rate,
            "dep_pct": jantri_dep_pct,
            "bldg_gross": jantri_bldg_gross,
            "bldg_dep_amt": jantri_bldg_dep_amt,
            "bldg_net": jantri_bldg_net,
            "total_exact": jantri_total_exact,
            "say": jantri_say,
            "say_fmt_pad": fmt_inr(jantri_say, zero_pad_crore=True),
            "say_fmt": fmt_inr(jantri_say, zero_pad_crore=False),
        },
        "part_a_land": part_a_exact,
        "part_b_building": {
            "rate_mode": bldg_rate_mode,
            "effective_rate": bldg_effective_rate,
            "replacement_rate": bldg_replacement_rate,
            "replacement_cost": bldg_replacement_cost,
            "dep_pct": bldg_dep_pct,
            "dep_amt": bldg_dep_amt,
            "net_val": bldg_net_val,
        },
        "part_c_total": part_c_total,
        "part_d_total": part_d_total,
        "part_e_total": part_e_total,
        "part_f_total": part_f_total,
        "grand_total_exact": grand_total_exact,
        "fmv": fmv,
        "realizable_val": realizable_val,
        "distress_val": distress_val,
        "formatted": {
            "part_a": fmt_inr(part_a_exact),
            "part_b": fmt_inr(bldg_net_val),
            "part_c": fmt_inr(part_c_total),
            "part_d": fmt_inr(part_d_total),
            "part_e": fmt_inr(part_e_total),
            "part_f": fmt_inr(part_f_total),
            "grand_total": fmt_inr(grand_total_exact),
            "fmv_pad": fmt_inr(fmv, zero_pad_crore=True),
            "realizable_pad": fmt_inr(realizable_val, zero_pad_crore=True),
            "distress_pad": fmt_inr(distress_val, zero_pad_crore=True),
            "jantri_pad": fmt_inr(jantri_say, zero_pad_crore=True),
            "fmv_words": number_to_indian_words(fmv, prefix="Rupees ", only_word="Only"),
            "realizable_words": number_to_indian_words(realizable_val, prefix="Rupees ", only_word="only"),
            "distress_words": number_to_indian_words(distress_val, prefix="Rupees ", only_word="only"),
        },
    }
