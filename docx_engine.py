"""XML-preserving DOCX report generator built on base_report.docx."""

from __future__ import annotations
import copy
import io
import os
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import lxml.etree as ET
from PIL import Image, ImageOps

from valuation_math import compute_valuation, fmt_indian_number, fmt_inr, safe_float

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
REL_NS = "http://schemas.openxmlformats.org/package/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

EMU_PER_INCH = 914400

TBC_PATTERNS = (
    "to be confirmed",
    "to be filled",
    "___",
    "to be attached",
)


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _is_tbc(text: str) -> bool:
    s = (text or "").strip().lower()
    if not s:
        return False
    return any(p in s for p in TBC_PATTERNS)


def _make_rPr(template_rPr: Optional[ET._Element], bold: Optional[bool] = None, highlight: bool = False) -> ET._Element:
    if template_rPr is not None:
        rPr = copy.deepcopy(template_rPr)
    else:
        rPr = ET.Element(_w("rPr"))

    # Remove existing highlight first
    for old_hl in rPr.findall(_w("highlight")):
        rPr.remove(old_hl)

    if bold is True and rPr.find(_w("b")) is None:
        rPr.insert(0, ET.Element(_w("b")))
    elif bold is False:
        for b in rPr.findall(_w("b")):
            rPr.remove(b)

    if highlight:
        hl = ET.Element(_w("highlight"))
        hl.set(_w("val"), "yellow")
        rPr.append(hl)

    return rPr


def _set_paragraph_text(
    p: ET._Element,
    text: str,
    bold: Optional[bool] = None,
    highlight_if_tbc: bool = False,
    force_highlight: bool = False,
) -> None:
    """Replace runs inside paragraph <w:p> while preserving <w:pPr> and base <w:rPr> styling."""
    first_r = p.find(_w("r"))
    template_rPr = first_r.find(_w("rPr")) if first_r is not None else None

    for ch in list(p):
        if ch.tag != _w("pPr"):
            p.remove(ch)

    r = ET.SubElement(p, _w("r"))
    hl = force_highlight or (highlight_if_tbc and _is_tbc(text))
    r.append(_make_rPr(template_rPr, bold=bold, highlight=hl))
    t = ET.SubElement(r, _w("t"))
    t.set(XML_SPACE, "preserve")
    t.text = text


def _set_paragraph_runs(p: ET._Element, runs_spec: List[Tuple[str, Optional[bool], bool]]) -> None:
    """Replace runs inside <w:p> with explicit [(text, bold, highlight), ...]."""
    first_r = p.find(_w("r"))
    template_rPr = first_r.find(_w("rPr")) if first_r is not None else None
    for ch in list(p):
        if ch.tag != _w("pPr"):
            p.remove(ch)
    for txt, b, hl in runs_spec:
        r = ET.SubElement(p, _w("r"))
        r.append(_make_rPr(template_rPr, bold=b, highlight=hl))
        t = ET.SubElement(r, _w("t"))
        t.set(XML_SPACE, "preserve")
        t.text = txt


def _set_cell_lines(
    tc: ET._Element,
    lines: List[Dict[str, Any]],
    highlight_tbc: bool = False,
) -> None:
    """
    Set one or more paragraphs in a table cell <w:tc>, preserving cell properties and paragraph style.
    Each line dict: {"text": str, "bold": Optional[bool], "highlight": bool, "runs": optional list}
    """
    paras = tc.findall(_w("p"))
    base_p = copy.deepcopy(paras[0]) if paras else ET.Element(_w("p"))
    # Capture first run formatting from existing paragraphs if available
    base_rPr = None
    for p in paras:
        r = p.find(_w("r"))
        if r is not None and r.find(_w("rPr")) is not None:
            base_rPr = copy.deepcopy(r.find(_w("rPr")))
            break

    for p in paras:
        tc.remove(p)

    if not lines:
        lines = [{"text": ""}]

    for idx, line in enumerate(lines):
        if idx < len(paras):
            p = copy.deepcopy(paras[idx])
        else:
            p = copy.deepcopy(base_p)
        # Ensure base_rPr exists if this paragraph lacked one
        if p.find(_w("r")) is None and base_rPr is not None:
            r_tmp = ET.SubElement(p, _w("r"))
            r_tmp.append(copy.deepcopy(base_rPr))

        if "runs" in line and line["runs"]:
            _set_paragraph_runs(p, line["runs"])
        else:
            txt = str(line.get("text", ""))
            _set_paragraph_text(
                p,
                txt,
                bold=line.get("bold"),
                highlight_if_tbc=highlight_tbc,
                force_highlight=bool(line.get("highlight", False)),
            )
        tc.append(p)


def _cell(tbl: ET._Element, row_idx: int, col_idx: int) -> ET._Element:
    tr = tbl.findall(_w("tr"))[row_idx]
    return tr.findall(_w("tc"))[col_idx]


def _set_cell_text(
    tbl: ET._Element,
    row_idx: int,
    col_idx: int,
    text: str,
    bold: Optional[bool] = None,
    highlight_tbc: bool = False,
) -> None:
    tc = _cell(tbl, row_idx, col_idx)
    _set_cell_lines(tc, [{"text": text, "bold": bold}], highlight_tbc=highlight_tbc)


def _set_tab_split_paragraph(p: ET._Element, left_text: str, right_text: str) -> None:
    """Preserve <w:tab/> layout like 'TO,\\t...\\tDATE: 04/12/2026' or 'Date: ...\\t...\\tSignature'."""
    runs = p.findall(_w("r"))
    tab_count = sum(1 for r in runs for _ in r.findall(_w("tab")))
    first_rPr = runs[0].find(_w("rPr")) if runs else None
    last_rPr = runs[-1].find(_w("rPr")) if runs else first_rPr

    for ch in list(p):
        if ch.tag != _w("pPr"):
            p.remove(ch)

    r_left = ET.SubElement(p, _w("r"))
    if first_rPr is not None:
        r_left.append(_make_rPr(first_rPr, bold=None, highlight=False))
    t_l = ET.SubElement(r_left, _w("t"))
    t_l.set(XML_SPACE, "preserve")
    t_l.text = left_text

    for _ in range(max(1, tab_count)):
        r_tab = ET.SubElement(p, _w("r"))
        ET.SubElement(r_tab, _w("tab"))

    r_right = ET.SubElement(p, _w("r"))
    if last_rPr is not None:
        r_right.append(_make_rPr(last_rPr, bold=None, highlight=False))
    t_r = ET.SubElement(r_right, _w("t"))
    t_r.set(XML_SPACE, "preserve")
    t_r.text = right_text


def _normalize_image_to_jpeg(raw_bytes: bytes, max_px: int = 1600) -> Tuple[bytes, int, int]:
    """Fix EXIF orientation, convert to RGB JPEG, resize large images cleanly."""
    img = Image.open(io.BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img).convert("RGB")
    if max(img.size) > max_px:
        img.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue(), img.width, img.height


def _fit_emu(px_w: int, px_h: int, max_in_w: float, max_in_h: float) -> Tuple[int, int]:
    max_w = max_in_w * EMU_PER_INCH
    max_h = max_in_h * EMU_PER_INCH
    scale = min(max_w / max(1, px_w), max_h / max(1, px_h))
    return int(round(px_w * scale)), int(round(px_h * scale))


def _build_inline_drawing(rid: str, cx: int, cy: int, doc_id: int, name: str, border: bool = False) -> ET._Element:
    drawing = ET.Element(_w("drawing"))
    inline = ET.SubElement(drawing, f"{{{WP_NS}}}inline", distT="0", distB="0", distL="0", distR="0")
    ET.SubElement(inline, f"{{{WP_NS}}}extent", cx=str(cx), cy=str(cy))
    ET.SubElement(inline, f"{{{WP_NS}}}effectExtent", l="0", t="0", r="0", b="0")
    ET.SubElement(inline, f"{{{WP_NS}}}docPr", id=str(doc_id), name=name)
    cNv = ET.SubElement(inline, f"{{{WP_NS}}}cNvGraphicFramePr")
    ET.SubElement(cNv, f"{{{A_NS}}}graphicFrameLocks", noChangeAspect="1")

    graphic = ET.SubElement(inline, f"{{{A_NS}}}graphic")
    gdata = ET.SubElement(graphic, f"{{{A_NS}}}graphicData", uri=PIC_NS)
    pic = ET.SubElement(gdata, f"{{{PIC_NS}}}pic")

    nvPicPr = ET.SubElement(pic, f"{{{PIC_NS}}}nvPicPr")
    ET.SubElement(nvPicPr, f"{{{PIC_NS}}}cNvPr", id=str(doc_id), name=name)
    ET.SubElement(nvPicPr, f"{{{PIC_NS}}}cNvPicPr")

    blipFill = ET.SubElement(pic, f"{{{PIC_NS}}}blipFill")
    ET.SubElement(blipFill, f"{{{A_NS}}}blip", {f"{{{R_NS}}}embed": rid})
    stretch = ET.SubElement(blipFill, f"{{{A_NS}}}stretch")
    ET.SubElement(stretch, f"{{{A_NS}}}fillRect")

    spPr = ET.SubElement(pic, f"{{{PIC_NS}}}spPr")
    xfrm = ET.SubElement(spPr, f"{{{A_NS}}}xfrm")
    ET.SubElement(xfrm, f"{{{A_NS}}}off", x="0", y="0")
    ET.SubElement(xfrm, f"{{{A_NS}}}ext", cx=str(cx), cy=str(cy))
    prstGeom = ET.SubElement(spPr, f"{{{A_NS}}}prstGeom", prst="rect")
    ET.SubElement(prstGeom, f"{{{A_NS}}}avLst")

    if border:
        ln = ET.SubElement(spPr, f"{{{A_NS}}}ln", w="12700")
        sf = ET.SubElement(ln, f"{{{A_NS}}}solidFill")
        ET.SubElement(sf, f"{{{A_NS}}}srgbClr", val="CBD5E1")

    return drawing


def _make_centered_image_run(rid: str, cx: int, cy: int, doc_id: int, name: str, border: bool = False) -> ET._Element:
    r = ET.Element(_w("r"))
    rPr = ET.SubElement(r, _w("rPr"))
    ET.SubElement(rPr, _w("noProof"))
    r.append(_build_inline_drawing(rid, cx, cy, doc_id, name, border=border))
    return r


def _build_address_string(case: Dict[str, Any]) -> str:
    loc = case.get("location", {})
    if loc.get("full_address_override"):
        return str(loc["full_address_override"]).strip()
    parts = []
    if loc.get("plot_no"):
        parts.append(loc["plot_no"].strip())
    if loc.get("society_name"):
        parts.append(loc["society_name"].strip())
    if loc.get("survey_no"):
        sv = loc["survey_no"].strip()
        if "survey" not in sv.lower() and "r.s." not in sv.lower():
            sv = f"Revenue Survey No. {sv}"
        parts.append(sv)
    if loc.get("nearby_landmark"):
        parts.append(loc["nearby_landmark"].strip())
    if loc.get("road_name"):
        parts.append(loc["road_name"].strip())
    if loc.get("village"):
        parts.append(f"At: {loc['village'].strip()}")
    if loc.get("taluka"):
        parts.append(f"Taluka: {loc['taluka'].strip()}")
    if loc.get("district"):
        parts.append(f"District: {loc['district'].strip()}")
    if loc.get("pincode"):
        parts.append(f"Pincode: {loc['pincode'].strip()}")
    return ", ".join(p for p in parts if p)


def _extract_existing_media_if_needed(
    base_zip: zipfile.ZipFile,
    rels_root: ET._Element,
    media_id: str,
) -> Optional[bytes]:
    for rel in rels_root:
        if rel.attrib.get("Id") == media_id:
            target = rel.attrib.get("Target", "")
            path = f"word/{target}" if not target.startswith("word/") else target
            if path in base_zip.namelist():
                return base_zip.read(path)
    return None


def generate_valuation_docx(
    case: Dict[str, Any],
    template_path: Path,
    output_path: Path,
    uploads_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Generate a populated .docx report preserving the exact layout of base_report.docx."""
    calc = compute_valuation(case)
    fmt = calc["formatted"]

    meta = case.get("meta", {})
    valuer = case.get("valuer", {})
    bank = case.get("bank", {})
    owner = case.get("owner", {})
    prop = case.get("property", {})
    docs = case.get("documents", {})
    loc = case.get("location", {})
    site = case.get("site", {})
    bldg = case.get("building", {})
    part_a = case.get("part_a", {})
    specs = case.get("specs", {})
    annex = case.get("annexure", {})
    options = case.get("options", {})
    highlight_tbc = bool(options.get("highlight_tbc", True))

    full_address = _build_address_string(case)
    owner_names = owner.get("names", "").strip() or "To be filled"
    ownership_type = owner.get("ownership_type", "Sole Ownership").strip()
    owner_phone = owner.get("phone", "").strip() or "to be filled"
    owner_address = owner.get("address", "").strip() or full_address

    bank_name = bank.get("bank_name", "Union Bank Of India").strip()
    branch_name = bank.get("branch_name", "Visnagar Branch,").strip()
    addressee = bank.get("addressee", "The Manager").strip()
    val_date = meta.get("valuation_date", "").strip()
    insp_date = meta.get("inspection_date", "").strip()
    purpose = meta.get("purpose", "Find Out Fair Market Value").strip()

    with zipfile.ZipFile(template_path, "r") as zin:
        doc_xml = ET.fromstring(zin.read("word/document.xml"))
        hdr_xml = ET.fromstring(zin.read("word/header1.xml"))
        rels_xml = ET.fromstring(zin.read("word/_rels/document.xml.rels"))
        ct_xml = ET.fromstring(zin.read("[Content_Types].xml"))

        # Keep non-image rels, rebuild image rels cleanly
        existing_media_map: Dict[str, bytes] = {}
        for rel in list(rels_xml):
            if rel.attrib.get("Type", "").endswith("/image"):
                rid = rel.attrib["Id"]
                target = rel.attrib["Target"]
                zpath = f"word/{target}"
                if zpath in zin.namelist():
                    existing_media_map[rid] = zin.read(zpath)
                rels_xml.remove(rel)

        # ---- 1. Header ----
        hdr_paras = hdr_xml.findall(_w("p"))
        if len(hdr_paras) >= 2:
            _set_tab_split_paragraph(
                hdr_paras[0],
                "Name of Valuer:",
                f"Reg No : {valuer.get('reg_no', 'CAT-I/543')}",
            )
            _set_paragraph_text(hdr_paras[1], valuer.get("name", "Dilip A Patel"), bold=True)

        body = doc_xml.find(_w("body"))

        # ---- 2. Cover Block & Letterhead ----
        _set_tab_split_paragraph(body[3], "TO,", f"DATE: {val_date}")
        _set_paragraph_text(body[4], addressee)
        _set_paragraph_text(body[5], bank_name)
        _set_paragraph_text(body[6], branch_name)

        tbl_cover = body[9]
        _set_cell_text(tbl_cover, 0, 1, owner_names, bold=True, highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_cover, 1, 1, prop.get("short_title", "Residential House"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_cover, 2, 1, full_address, highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_cover, 3, 1, fmt["fmv_pad"], bold=True)
        _set_cell_text(tbl_cover, 4, 1, fmt["realizable_pad"], bold=True)
        _set_cell_text(tbl_cover, 5, 1, fmt["distress_pad"], bold=True)
        _set_cell_text(tbl_cover, 6, 1, fmt["jantri_pad"], bold=True)

        _set_paragraph_text(body[12], f"NAME OF THE BANK : {bank_name}", bold=True)
        _set_paragraph_text(body[13], branch_name, bold=True)

        # ---- 3. Section I: General (BODY[16]) ----
        tbl_sec1 = body[16]
        _set_cell_text(tbl_sec1, 1, 3, purpose, highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 2, 4, insp_date, highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 3, 4, val_date, highlight_tbc=highlight_tbc)

        sale_deed_txt = docs.get("sale_deed", "Copy of Sale Deed (document No. & date to be filled), Banakhat Copy")
        if highlight_tbc and _is_tbc(sale_deed_txt) and "Copy of Sale Deed " in sale_deed_txt:
            # Highlight only the pending bracketed phrase nicely if formatted that way
            m_br = re.search(r"(\([^)]*to be filled[^)]*\))", sale_deed_txt, re.IGNORECASE)
            if m_br:
                pre = sale_deed_txt[: m_br.start()]
                mid = m_br.group(1)
                post = sale_deed_txt[m_br.end() :]
                runs = []
                if pre:
                    runs.append((pre, None, False))
                runs.append((mid, None, True))
                if post:
                    runs.append((post, None, False))
                _set_cell_lines(_cell(tbl_sec1, 5, 3), [{"runs": runs}])
            else:
                _set_cell_text(tbl_sec1, 5, 3, sale_deed_txt, highlight_tbc=highlight_tbc)
        else:
            _set_cell_text(tbl_sec1, 5, 3, sale_deed_txt, highlight_tbc=highlight_tbc)

        _set_cell_text(tbl_sec1, 6, 3, docs.get("na_order", "NA"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 7, 3, docs.get("construction_permission", "NA"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 8, 3, docs.get("bu_permission", "To be confirmed"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 9, 3, docs.get("other_docs", "NA"), highlight_tbc=highlight_tbc)

        phone_hl = highlight_tbc and _is_tbc(owner_phone)
        _set_cell_lines(
            _cell(tbl_sec1, 10, 3),
            [
                {"text": owner_names, "bold": True},
                {"text": f"({ownership_type})", "bold": False},
                {"runs": [("Phone: ", False, False), (owner_phone, False, phone_hl)]},
            ],
            highlight_tbc=highlight_tbc,
        )
        _set_cell_text(tbl_sec1, 11, 3, owner_address, highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 12, 3, prop.get("brief_description", "Residential Building"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 13, 3, prop.get("tenure", "Free Hold (However please refer TSR)"), highlight_tbc=highlight_tbc)

        plot_survey = loc.get("plot_survey_label", "").strip()
        if not plot_survey:
            ps_parts = []
            if loc.get("plot_no"):
                ps_parts.append(loc["plot_no"].strip())
            if loc.get("survey_no"):
                sv = loc["survey_no"].strip()
                ps_parts.append(sv if "survey" in sv.lower() else f"Revenue Survey No. {sv}")
            plot_survey = ", ".join(ps_parts) or "To be confirmed"

        _set_cell_text(tbl_sec1, 15, 4, plot_survey, highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 16, 4, loc.get("door_no", "NA"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 17, 4, loc.get("village", ""), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 18, 4, loc.get("taluka", ""), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 19, 4, loc.get("district_short", loc.get("district", "").replace(" (N.G.)", "")), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 20, 3, full_address, highlight_tbc=highlight_tbc)

        city_town = loc.get("city_town", "").strip() or ", ".join(p for p in [loc.get("village", ""), loc.get("taluka", "")] if p)
        _set_cell_text(tbl_sec1, 21, 3, city_town, highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 22, 3, loc.get("is_residential", "Yes"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 23, 3, loc.get("is_commercial", "NA"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 24, 3, loc.get("is_industrial", "NA"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 26, 4, site.get("class_income", "Middle"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 27, 4, site.get("class_urban", "Semi Urban"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 28, 3, site.get("local_body", ""), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 29, 3, site.get("govt_enactments", "No"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec1, 30, 3, site.get("agri_conversion", "No (NA Land)"), highlight_tbc=highlight_tbc)

        # ---- 4. Boundaries (BODY[18]) ----
        tbl_bnd = body[18]
        b_deed = site.get("boundaries_deed", {})
        b_act = site.get("boundaries_actual", {})
        for r_i, direction in [(1, "north"), (2, "south"), (3, "east"), (4, "west")]:
            deed_val = b_deed.get(direction, "")
            act_val = b_act.get(direction, "") or deed_val
            _set_cell_text(tbl_bnd, r_i, 3, deed_val, highlight_tbc=highlight_tbc)
            _set_cell_text(tbl_bnd, r_i, 4, act_val, highlight_tbc=highlight_tbc)

        # ---- 5. Section I (13.2–16) & Section II (BODY[20]) ----
        tbl_sec2 = body[20]
        coords_text = site.get("coords_dms") or site.get("coords_decimal") or "To be confirmed"
        _set_cell_text(tbl_sec2, 0, 3, coords_text, highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 1, 3, calc["actual_area"]["full_str"], bold=True)
        _set_cell_text(tbl_sec2, 2, 3, calc["site_area"]["full_str"], bold=True)
        _set_cell_text(tbl_sec2, 3, 3, site.get("occupation", "Owner Occupied"), highlight_tbc=highlight_tbc)

        _set_cell_text(tbl_sec2, 5, 3, site.get("locality_class", "Middle Class"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 6, 3, site.get("surrounding_dev", "Developed Residential Area"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 7, 3, site.get("flooding", "Nil"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 8, 3, site.get("civic_amenities", "All Amenities Near By"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 9, 3, site.get("topography", "Levelled"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 10, 3, site.get("shape", "Rectangular"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 11, 3, site.get("use_type", "Residential Building"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 12, 3, site.get("usage_restriction", "No Use Except Residential Use"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 13, 3, site.get("layout_approved", "NA Approved Layout"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 14, 3, site.get("plot_position", "Intermittent Plot"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 15, 3, site.get("road_facilities", "Yes"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 16, 3, site.get("road_type", "To be confirmed"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 17, 3, calc["road_info"]["text"], highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 18, 3, site.get("land_locked", "No"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 19, 3, site.get("water_supply", "By Gram Panchayat"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 20, 3, site.get("sewerage", "Private Sewer"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 21, 3, site.get("power_supply", "Yes"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 23, 3, site.get("advantage_1", ""), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 24, 3, site.get("advantage_2", ""), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 25, 3, site.get("special_remarks_yn", "No"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 26, 3, site.get("remark_1", "No Threat Is Found"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_sec2, 27, 3, site.get("remark_2", "Not notified for acquisition"), highlight_tbc=highlight_tbc)

        # ---- 6. Part-A Land Valuation (BODY[23]) ----
        tbl_pa = body[23]
        _set_cell_text(tbl_pa, 0, 3, calc["site_area"]["mt_ft_str"], bold=True)
        _set_cell_text(tbl_pa, 1, 3, part_a.get("north_south_dim", "As Per Document"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_pa, 2, 3, part_a.get("east_west_dim", "As Per Document"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_pa, 3, 3, calc["site_area"]["mt_ft_str"], bold=True)

        deals_note = part_a.get("market_deals_note", "Market range and two latest deals to be filled")
        adopted_rate = safe_float(case.get("valuation", {}).get("adopted_land_rate", 0))
        _set_cell_lines(
            _cell(tbl_pa, 4, 3),
            [
                {"text": deals_note, "highlight": highlight_tbc and _is_tbc(deals_note)},
                {"text": f"Adopted: {fmt_indian_number(adopted_rate)} Rs/sq.mt"},
            ],
            highlight_tbc=highlight_tbc,
        )

        j = calc["jantri"]
        _set_cell_text(
            tbl_pa,
            5,
            1,
            (
                "Guideline rate obtained from the Registrar's Office (an evidence thereof to be enclosed) "
                f"{j['land_base_rate']:.2f} Per Sq.mt x {j['land_multiplier']:.2f} = {j['land_eff_rate']:.2f} Per Sq.mt"
            ),
        )
        _set_cell_text(tbl_pa, 5, 3, f"{j['land_eff_rate']:.2f} Rs/sq.mt")

        j_label_lines = [{"text": "Land And Building Jantri Calculation"}]
        if calc["has_building"] and calc["total_plinth"]["sqmt"] > 0:
            j_label_lines.append({"text": f"Building Depreciation = {j['bldg_rate']:.2f} – {j['dep_pct']:.2f}%"})
        _set_cell_lines(_cell(tbl_pa, 6, 1), j_label_lines)

        j_calc_lines = [
            {"text": f"{calc['site_area']['sqmt']:.2f} Sq.mt x {j['land_eff_rate']:.2f} = {fmt_indian_number(j['land_val'])}"}
        ]
        if calc["has_building"] and calc["total_plinth"]["sqmt"] > 0:
            j_calc_lines.extend([
                {"text": f"{calc['total_plinth']['sqmt']:.2f} Sq.mt x {j['bldg_rate']:.2f} = {fmt_indian_number(j['bldg_gross'])}"},
                {"text": f"Less Depreciation {j['dep_pct']:.2f}% = {fmt_indian_number(j['bldg_dep_amt'])}"},
                {"text": f"Building = {fmt_indian_number(j['bldg_net'])}"},
            ])
        j_calc_lines.append({"text": f"TOTAL = {fmt_indian_number(j['total_exact'])}"})
        j_calc_lines.append({"text": f"Say {j['say_fmt']}", "bold": True})
        _set_cell_lines(_cell(tbl_pa, 6, 3), j_calc_lines)

        _set_cell_text(tbl_pa, 7, 3, f"{calc['site_area']['sqmt']:.2f} Sq.mt x {fmt_indian_number(adopted_rate)} Rs/sq.mt")
        _set_cell_lines(
            _cell(tbl_pa, 8, 3),
            [
                {"text": fmt["part_a"]},
                {"text": f"Say {fmt['part_a']}", "bold": True},
            ],
        )

        # ---- 7. Part-B Building Details (BODY[26]) ----
        tbl_pb = body[26]
        has_bldg = calc["has_building"]
        _set_cell_text(tbl_pb, 1, 4, bldg.get("type_of_building", "Residential Building") if has_bldg else "NA (Open Plot)", highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_pb, 2, 4, bldg.get("construction_type", "Load Bearing Wall Structure") if has_bldg else "NA", highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_pb, 3, 4, str(bldg.get("construction_year", "")) if has_bldg else "NA", highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_pb, 4, 4, f"{calc['future_life_years']} Years" if has_bldg else "NA")
        _set_cell_text(tbl_pb, 5, 4, bldg.get("floors_height_desc", "GF + FF, approx. 3.00 Mt each floor") if has_bldg else "NA", highlight_tbc=highlight_tbc)

        if has_bldg and calc["total_plinth"]["sqmt"] > 0:
            plinth_lines = []
            if calc["gf_area"]["sqmt"] > 0:
                plinth_lines.append({"text": f"Ground Floor: {calc['gf_area']['mt_ft_str']}"})
            if calc["ff_area"]["sqmt"] > 0:
                plinth_lines.append({"text": f"First Floor: {calc['ff_area']['mt_ft_str']}"})
            if calc["sf_area"]["sqmt"] > 0:
                plinth_lines.append({"text": f"Second Floor: {calc['sf_area']['mt_ft_str']}"})
            if calc["other_area"]["sqmt"] > 0:
                plinth_lines.append({"text": f"Other / Terrace Room: {calc['other_area']['mt_ft_str']}"})
            plinth_lines.append({"text": f"Total: {calc['total_plinth']['mt_ft_str']}", "bold": True})
            _set_cell_lines(_cell(tbl_pb, 6, 4), plinth_lines)
        else:
            _set_cell_text(tbl_pb, 6, 4, "Nil (Open Plot)")

        _set_cell_text(tbl_pb, 8, 4, bldg.get("ext_condition", "Normal") if has_bldg else "NA")
        _set_cell_text(tbl_pb, 9, 4, bldg.get("int_condition", "Normal") if has_bldg else "NA")
        _set_cell_text(tbl_pb, 10, 4, bldg.get("plan_date_validity", "NA"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_pb, 11, 4, bldg.get("plan_authority", "NA"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_pb, 12, 4, bldg.get("plan_verified", "Yes"), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_pb, 13, 4, bldg.get("plan_comments", "No"), highlight_tbc=highlight_tbc)

        # ---- 8. Specifications Floor-Wise (BODY[29]) ----
        tbl_spec = body[29]
        spec_row_map = {
            1: "foundation",
            2: "basement",
            3: "superstructure",
            4: "joinery",
            5: "rcc_works",
            6: "plastering",
            7: "flooring",
            8: "special_finish",
            9: "roofing",
            10: "drainage",
            12: "compound_height",
            13: "compound_length",
            14: "compound_type",
            16: "wiring_type",
            17: "fittings_class",
            18: "light_points",
            19: "fan_points",
            20: "plug_points",
            21: "elec_other",
            22: "plumbing_header",
            23: "water_closets",      # colspan=2 (cell index 2 only)
            24: "wash_basins",
            25: "urinals",
            26: "bath_tubs",
            27: "water_meter_taps",
            28: "other_fixtures",     # colspan=2 (cell index 2 only)
        }
        for r_i, key in spec_row_map.items():
            entry = specs.get(key, {})
            row_cells = tbl_spec.findall(_w("tr"))[r_i].findall(_w("tc"))
            if not has_bldg:
                gf_v = "NA"
                ff_v = "NA"
            elif isinstance(entry, dict):
                gf_v = str(entry.get("gf", ""))
                ff_v = str(entry.get("ff", ""))
            else:
                gf_v = str(entry)
                ff_v = str(entry)
            if len(row_cells) == 3:
                _set_cell_text(tbl_spec, r_i, 2, gf_v, highlight_tbc=highlight_tbc)
            else:
                _set_cell_text(tbl_spec, r_i, 2, gf_v, highlight_tbc=highlight_tbc)
                if r_i not in (12, 13, 14):  # compound wall only fills col 2
                    _set_cell_text(tbl_spec, r_i, 3, ff_v, highlight_tbc=highlight_tbc)

        # ---- 9. Details of Valuation (BODY[32]) ----
        tbl_det = body[32]
        pb = calc["part_b_building"]
        if has_bldg and calc["total_plinth"]["sqmt"] > 0:
            floors_short = bldg.get("floors_short", "GF+FF").strip()
            part_label = f"{prop.get('short_title', 'Residential House')} ({floors_short})" if floors_short else prop.get("short_title", "Residential House")
            _set_cell_text(tbl_det, 1, 0, part_label)
            _set_cell_text(tbl_det, 1, 1, f"{calc['total_plinth']['sqmt']:.2f} Sq.mt")
            _set_cell_text(tbl_det, 1, 2, f"{safe_float(bldg.get('roof_height_mt', 3.0), 3.0):.2f} Mt")
            _set_cell_text(tbl_det, 1, 3, f"{calc['age_years']} Years")
            if pb["rate_mode"] == "replacement_minus_dep":
                _set_cell_text(tbl_det, 1, 4, f"{fmt_indian_number(pb['replacement_rate'])} Rs/Sq.mt")
                _set_cell_text(tbl_det, 1, 5, fmt_indian_number(pb["replacement_cost"]))
                _set_cell_text(tbl_det, 1, 6, f"{fmt_indian_number(pb['dep_amt'])} ({pb['dep_pct']:.1f}%)")
            else:
                _set_cell_text(tbl_det, 1, 4, f"{fmt_indian_number(pb['effective_rate'])} Rs/Sq.mt (depreciated rate)")
                _set_cell_text(tbl_det, 1, 5, fmt_indian_number(pb["net_val"]))
                _set_cell_text(tbl_det, 1, 6, "Included in rate")
            _set_cell_text(tbl_det, 1, 7, fmt_indian_number(pb["net_val"]))
            _set_cell_text(tbl_det, 2, 1, fmt_indian_number(pb["net_val"]), bold=True)
        else:
            _set_cell_text(tbl_det, 1, 0, "Nil (Open Plot)")
            for c in range(1, 8):
                _set_cell_text(tbl_det, 1, c, "-")
            _set_cell_text(tbl_det, 2, 1, "0.00", bold=True)

        # ---- 10. Parts C, D, E, F ----
        part_tables = [
            (body[35], "part_c", ["portico", "ornamental_door", "verandah_grills", "overhead_tank", "gates_shed"], calc["part_c_total"]),
            (body[38], "part_d", ["wardrobes", "glazed_tiles", "sinks_bathtub", "marble_flooring", "interior_decor", "elevation_works", "paneling", "aluminum_works", "handrails", "false_ceiling"], calc["part_d_total"]),
            (body[41], "part_e", ["separate_toilet", "lumber_room", "water_tank_sump", "trees_gardening"], calc["part_e_total"]),
            (body[44], "part_f", ["water_supply", "drainage", "compound_wall", "cb_deposits", "pavement", "parking_shed"], calc["part_f_total"]),
        ]
        for tbl_p, p_key, item_keys, p_total in part_tables:
            pdata = case.get(p_key, {}) or {}
            for r_i, k in enumerate(item_keys):
                raw = pdata.get(k, 0)
                note = ""
                if isinstance(raw, dict):
                    amt = safe_float(raw.get("amount", 0))
                    note = str(raw.get("note", "")).strip()
                else:
                    amt = safe_float(raw)
                if amt > 0:
                    txt = f"{fmt_inr(amt)} ({note})" if note else fmt_inr(amt)
                else:
                    txt = "-"
                _set_cell_text(tbl_p, r_i, 3, txt)
            total_txt = fmt_inr(p_total) if p_total > 0 else "-"
            _set_cell_text(tbl_p, len(item_keys), 3, total_txt, bold=True)

        # ---- 11. Total Abstract & Summary (BODY[47], BODY[49]) ----
        tbl_abs = body[47]
        _set_cell_text(tbl_abs, 0, 3, fmt["part_a"])
        _set_cell_text(tbl_abs, 1, 3, fmt["part_b"])
        _set_cell_text(tbl_abs, 2, 3, fmt["part_c"])
        _set_cell_text(tbl_abs, 3, 3, fmt["part_d"])
        _set_cell_text(tbl_abs, 4, 3, fmt["part_e"])
        _set_cell_text(tbl_abs, 5, 3, fmt["part_f"])
        _set_cell_text(tbl_abs, 6, 3, fmt["grand_total"], bold=True)
        _set_cell_text(tbl_abs, 7, 3, fmt["fmv_pad"], bold=True)

        tbl_sum = body[49]
        _set_cell_text(tbl_sum, 0, 1, fmt["fmv_pad"], bold=True)
        _set_cell_text(tbl_sum, 1, 1, fmt["realizable_pad"], bold=True)
        _set_cell_text(tbl_sum, 2, 1, fmt["distress_pad"], bold=True)
        _set_cell_text(tbl_sum, 3, 1, fmt["jantri_pad"], bold=True)

        # ---- 12. Narrative, Opinion, Signature, Annexure-III ----
        custom_narrative = (case.get("valuation", {}).get("narrative_notes") or "").strip()
        if custom_narrative:
            _set_paragraph_text(body[51], custom_narrative)

        extra_info = (case.get("valuation", {}).get("other_important_info") or "").strip()
        if extra_info:
            _set_paragraph_text(body[54], extra_info)

        opinion_text = (
            "As a result of my appraisal and analysis, it is my considered opinion that the present fair market value "
            f"of the above property in the prevailing condition with aforesaid specifications is {fmt['fmv_pad']} "
            f"({fmt['fmv_words']}). The Realizable value of the above property as of is {fmt['realizable_pad']} "
            f"({fmt['realizable_words']}) and the distress value is {fmt['distress_pad']} ({fmt['distress_words']})."
        )
        _set_paragraph_text(body[55], opinion_text)
        _set_paragraph_text(body[56], f"Place: {valuer.get('place', 'Vijapur')}")
        _set_tab_split_paragraph(body[57], f"Date: {val_date}", "Signature")

        _set_paragraph_text(
            body[75],
            f"The information furnished in my Valuation Report dated {val_date} is true and correct to the best of my knowledge and belief and I have made an impartial and true valuation of the property.",
        )
        _set_paragraph_text(
            body[77],
            f"I have personally inspected the property on {insp_date}. The work is not sub-contracted to any other valuer and carried out by myself.",
        )

        tbl_annex = body[86]
        _set_cell_text(tbl_annex, 1, 2, full_address, highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_annex, 2, 2, annex.get("purpose", purpose), highlight_tbc=highlight_tbc)
        _set_cell_text(tbl_annex, 3, 2, valuer.get("name", "Dilip A Patel"))
        _set_cell_text(tbl_annex, 4, 2, annex.get("conflict_of_interest", "No"))
        _set_cell_text(tbl_annex, 5, 2, val_date)
        _set_cell_text(tbl_annex, 6, 2, f"Yes ({insp_date})")
        _set_cell_text(tbl_annex, 7, 2, annex.get("info_sources", "Marketability Of Property, Market Survey"))
        _set_cell_text(tbl_annex, 8, 2, annex.get("procedures", "As Per Documents and Site Visit, Market Inquiry"))
        restriction_bank = (bank.get("restriction_name") or bank_name).strip()
        _set_cell_text(tbl_annex, 9, 2, f"For {restriction_bank} Only")
        _set_cell_text(tbl_annex, 10, 2, annex.get("major_factors", "No"))
        _set_cell_text(tbl_annex, 11, 2, annex.get("major_factors_2", annex.get("major_factors", "No")))
        _set_cell_text(tbl_annex, 12, 2, annex.get("caveats_docs", "NA Plan, Sale Deed, NA Order, Banakhat Copy, Construction Permission."))

        _set_paragraph_text(body[130], f"Place: {valuer.get('place', 'Vijapur')}")
        _set_paragraph_text(body[131], f"Date: {val_date}")

        # ---- 13. Media Attachments (Map, Property Photos, Jantri Copy) ----
        media_files_to_write: Dict[str, bytes] = {}
        next_rid_num = 100
        next_doc_id = 500
        img_counter = 1

        def add_media(raw_bytes: bytes) -> Tuple[str, int, int]:
            nonlocal next_rid_num, img_counter
            jpeg_bytes, px_w, px_h = _normalize_image_to_jpeg(raw_bytes)
            filename = f"media/val_img_{img_counter}.jpeg"
            img_counter += 1
            rid = f"rId{next_rid_num}"
            next_rid_num += 1
            rel = ET.SubElement(rels_xml, f"{{{REL_NS}}}Relationship")
            rel.set("Id", rid)
            rel.set("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image")
            rel.set("Target", filename)
            media_files_to_write[f"word/{filename}"] = jpeg_bytes
            return rid, px_w, px_h

        def resolve_attachment_bytes(att: Any, fallback_rid: Optional[str] = None) -> Optional[bytes]:
            if isinstance(att, dict):
                fpath = att.get("stored_path") or att.get("path")
                if fpath:
                    p = Path(fpath)
                    if not p.is_absolute() and uploads_dir is not None:
                        p = uploads_dir / p
                    if p.exists():
                        return p.read_bytes()
            elif isinstance(att, str) and att:
                p = Path(att)
                if not p.is_absolute() and uploads_dir is not None:
                    p = uploads_dir / p
                if p.exists():
                    return p.read_bytes()
            if fallback_rid and fallback_rid in existing_media_map and options.get("keep_template_media_if_empty", False):
                return existing_media_map[fallback_rid]
            return None

        attachments = case.get("attachments", {})

        # A. Google Location Image (BODY[135])
        map_bytes = resolve_attachment_bytes(attachments.get("map_image"), fallback_rid="rId8")
        p_map = body[135]
        for ch in list(p_map):
            if ch.tag != _w("pPr"):
                p_map.remove(ch)
        if map_bytes:
            rid, pw, ph = add_media(map_bytes)
            cx, cy = _fit_emu(pw, ph, max_in_w=6.4, max_in_h=6.8)
            next_doc_id += 1
            p_map.append(_make_centered_image_run(rid, cx, cy, next_doc_id, "GoogleLocation", border=True))
        else:
            _set_paragraph_text(p_map, f"[Google Location Screenshot to be attached — Coordinates: {coords_text}]", highlight_if_tbc=False, force_highlight=highlight_tbc)

        # B. Photographs of Property (BODY[137]) — clean 2-column grid with inline photos
        photo_items = attachments.get("property_photos") or []
        resolved_photos: List[Tuple[bytes, str]] = []
        if photo_items:
            for idx_ph, item in enumerate(photo_items):
                b = resolve_attachment_bytes(item)
                if b:
                    cap = item.get("caption", "") if isinstance(item, dict) else ""
                    resolved_photos.append((b, cap))
        elif options.get("keep_template_media_if_empty", False):
            for idx_rid in range(9, 17):
                rid_k = f"rId{idx_rid}"
                if rid_k in existing_media_map:
                    resolved_photos.append((existing_media_map[rid_k], ""))

        tbl_photos = body[137]
        # Keep tblPr & tblGrid, rebuild rows cleanly
        for tr in list(tbl_photos.findall(_w("tr"))):
            tbl_photos.remove(tr)

        if resolved_photos:
            for i in range(0, len(resolved_photos), 2):
                pair = resolved_photos[i : i + 2]
                tr = ET.SubElement(tbl_photos, _w("tr"))
                trPr = ET.SubElement(tr, _w("trPr"))
                ET.SubElement(trPr, _w("jc"), {_w("val"): "center"})
                ET.SubElement(trPr, _w("cantSplit"))
                for col_i in range(2):
                    tc = ET.SubElement(tr, _w("tc"))
                    tcPr = ET.SubElement(tc, _w("tcPr"))
                    ET.SubElement(tcPr, _w("tcW"), {_w("w"): "4933", _w("type"): "dxa"})
                    tcMar = ET.SubElement(tcPr, _w("tcMar"))
                    for side, val in [("top", "80"), ("bottom", "80"), ("left", "80"), ("right", "80")]:
                        ET.SubElement(tcMar, _w(side), {_w("w"): val, _w("type"): "dxa"})
                    p_img = ET.SubElement(tc, _w("p"))
                    pPr = ET.SubElement(p_img, _w("pPr"))
                    ET.SubElement(pPr, _w("jc"), {_w("val"): "center"})
                    if col_i < len(pair):
                        b_bytes, cap = pair[col_i]
                        rid, pw, ph = add_media(b_bytes)
                        cx, cy = _fit_emu(pw, ph, max_in_w=3.0, max_in_h=2.15)
                        next_doc_id += 1
                        p_img.append(_make_centered_image_run(rid, cx, cy, next_doc_id, f"Photo_{i+col_i+1}", border=True))
                        if cap:
                            p_cap = ET.SubElement(tc, _w("p"))
                            p_cap_pr = ET.SubElement(p_cap, _w("pPr"))
                            ET.SubElement(p_cap_pr, _w("jc"), {_w("val"): "center"})
                            r_cap = ET.SubElement(p_cap, _w("r"))
                            rPr_c = ET.SubElement(r_cap, _w("rPr"))
                            ET.SubElement(rPr_c, _w("sz"), {_w("val"): "18"})
                            t_c = ET.SubElement(r_cap, _w("t"))
                            t_c.text = cap
        else:
            tr = ET.SubElement(tbl_photos, _w("tr"))
            tc = ET.SubElement(tr, _w("tc"))
            tcPr = ET.SubElement(tc, _w("tcPr"))
            ET.SubElement(tcPr, _w("gridSpan"), {_w("val"): "2"})
            p_empty = ET.SubElement(tc, _w("p"))
            _set_paragraph_text(p_empty, "[Property Photographs to be attached]", force_highlight=highlight_tbc)

        # C. Jantri Title & Scan (BODY[138], BODY[139])
        sv_clean = loc.get("survey_no", "").strip() or "To be confirmed"
        _set_paragraph_text(
            body[138],
            f"Jantri (Guideline Rate) Copy – Village: {loc.get('village', '')}, Taluka: {loc.get('taluka', '')}, Survey No. {sv_clean}",
            bold=True,
        )
        jantri_bytes = resolve_attachment_bytes(attachments.get("jantri_image"), fallback_rid="rId17")
        p_jan = body[139]
        for ch in list(p_jan):
            if ch.tag != _w("pPr"):
                p_jan.remove(ch)
        if jantri_bytes:
            rid, pw, ph = add_media(jantri_bytes)
            cx, cy = _fit_emu(pw, ph, max_in_w=6.0, max_in_h=8.6)
            next_doc_id += 1
            p_jan.append(_make_centered_image_run(rid, cx, cy, next_doc_id, "JantriCopy", border=False))
        else:
            _set_paragraph_text(p_jan, "[Jantri Guideline Rate Copy to be attached]", force_highlight=highlight_tbc)

        # Ensure [Content_Types].xml supports jpeg/jpg
        existing_exts = {el.attrib.get("Extension", "").lower() for el in ct_xml if el.tag.endswith("Default")}
        for ext, ctype in [("jpeg", "image/jpeg"), ("jpg", "image/jpeg"), ("png", "image/png")]:
            if ext not in existing_exts:
                d_el = ET.SubElement(ct_xml, f"{{{CT_NS}}}Default")
                d_el.set("Extension", ext)
                d_el.set("ContentType", ctype)

        # Write final output .docx
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                fn = item.filename
                if fn.startswith("word/media/"):
                    continue  # skip old unused media
                if fn == "word/document.xml":
                    zout.writestr(fn, ET.tostring(doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"))
                elif fn == "word/header1.xml":
                    zout.writestr(fn, ET.tostring(hdr_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"))
                elif fn == "word/_rels/document.xml.rels":
                    zout.writestr(fn, ET.tostring(rels_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"))
                elif fn == "[Content_Types].xml":
                    zout.writestr(fn, ET.tostring(ct_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"))
                else:
                    zout.writestr(fn, zin.read(fn))

            for m_path, m_bytes in media_files_to_write.items():
                zout.writestr(m_path, m_bytes)

    return {
        "output_path": str(output_path),
        "calc": calc,
        "photo_count": len(resolved_photos),
        "has_map": map_bytes is not None,
        "has_jantri": jantri_bytes is not None,
    }


def export_docx_to_pdf_via_word(docx_path: Path, pdf_path: Path) -> Dict[str, Any]:
    """Optional MS Word COM PDF conversion on Windows."""
    if os.name != "nt":
        return {"ok": False, "error": "PDF export via Word requires Windows + Microsoft Word."}
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        try:
            doc = word.Documents.Open(str(docx_path.resolve()), ReadOnly=True)
            doc.SaveAs(str(pdf_path.resolve()), FileFormat=17)  # wdFormatPDF = 17
            doc.Close(False)
        finally:
            word.Quit()
        return {"ok": True, "pdf_path": str(pdf_path)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
