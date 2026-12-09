"""PatelValuer – Local Valuation Report Automation Server."""

from __future__ import annotations
import argparse
import base64
import json
import mimetypes
import os
import re
import socket
import threading
import time
import urllib.parse
import uuid
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

from docx_engine import export_docx_to_pdf_via_word, generate_valuation_docx
from geo_utils import (
    decimal_to_dms,
    extract_geo_from_photo,
    fetch_nearby_landmarks,
    generate_map_snapshot,
    parse_coordinates,
)
from valuation_math import compute_valuation, fmt_inr

APP_DIR = Path(__file__).resolve().parent
TEMPLATE_PATH = APP_DIR / "template" / "base_report.docx"
STATIC_DIR = APP_DIR / "static"
DATA_DIR = APP_DIR / "data"
CASES_DIR = DATA_DIR / "cases"
UPLOADS_DIR = DATA_DIR / "uploads"
PRESETS_PATH = DATA_DIR / "presets.json"
OUTPUT_DIR = APP_DIR / "output"

for _d in (STATIC_DIR, CASES_DIR, UPLOADS_DIR, OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def _safe_filename(name: str, fallback: str = "Valuation_Report") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:120] or fallback


def _load_presets() -> Dict[str, Any]:
    if PRESETS_PATH.exists():
        return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
    return {"valuers": [], "banks": [], "localities": [], "building_templates": []}


def _save_presets(data: Dict[str, Any]) -> None:
    PRESETS_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _auto_draft_narrative(case: Dict[str, Any], calc: Dict[str, Any]) -> str:
    prop_title = case.get("property", {}).get("short_title", "Residential House")
    loc = case.get("location", {})
    site = case.get("site", {})
    bldg = case.get("building", {})
    village = loc.get("village", "")
    taluka = loc.get("taluka", "")
    district = loc.get("district_short") or loc.get("district", "")
    area_str = calc["site_area"]["mt_ft_str"]
    fmv_fmt = calc["formatted"]["fmv_pad"]

    parts = [
        f"The subject property is a {prop_title} situated at {loc.get('society_name') or loc.get('plot_no') or village}"
        f"{', ' + village if village else ''}{', Taluka ' + taluka if taluka else ''}{', Dist. ' + district if district else ''}, "
        f"admeasuring plot area {area_str}.",
    ]
    if calc["has_building"] and calc["total_plinth"]["sqmt"] > 0:
        parts.append(
            f"Construction comprises {bldg.get('construction_type', 'standard masonry/RCC')} with total plinth area "
            f"{calc['total_plinth']['mt_ft_str']}, aged about {calc['age_years']} years in {bldg.get('ext_condition', 'Normal')} condition "
            f"(estimated residual life {calc['future_life_years']} years)."
        )
    parts.append(
        f"Land & Building Method (Depreciated Replacement Cost + Prevailing Market Land Rate via local market inquiry) "
        f"has been adopted to arrive at Fair Market Value of {fmv_fmt}. "
        f"Salability: Good in the local {site.get('class_urban', 'Semi Urban')} market due to proximity to {loc.get('road_name') or 'main road'} and civic amenities. "
        f"Estimated future rental yield is approx. 3%–4% p.a. of market value as per prevailing local rates."
    )
    return " ".join(parts)


class PatelValuerHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Quiet concise console logging
        pass

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, data: bytes, content_type: str, download_name: str = "") -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path == "/" or path == "/index.html":
            idx = STATIC_DIR / "index.html"
            self._send_bytes(idx.read_bytes(), "text/html; charset=utf-8")
            return

        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            target = (STATIC_DIR / rel).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            ctype, _ = mimetypes.guess_type(str(target))
            self._send_bytes(target.read_bytes(), ctype or "application/octet-stream")
            return

        if path.startswith("/uploads/"):
            rel = path[len("/uploads/") :]
            target = (UPLOADS_DIR / rel).resolve()
            if not str(target).startswith(str(UPLOADS_DIR.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            ctype, _ = mimetypes.guess_type(str(target))
            self._send_bytes(target.read_bytes(), ctype or "application/octet-stream")
            return

        if path.startswith("/output/"):
            rel = path[len("/output/") :]
            target = (OUTPUT_DIR / rel).resolve()
            if not str(target).startswith(str(OUTPUT_DIR.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            ctype, _ = mimetypes.guess_type(str(target))
            self._send_bytes(target.read_bytes(), ctype or "application/octet-stream", download_name=target.name)
            return

        if path == "/api/presets":
            self._send_json(_load_presets())
            return

        if path == "/api/cases":
            items = []
            for p in sorted(CASES_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
                try:
                    c = json.loads(p.read_text(encoding="utf-8"))
                    calc = compute_valuation(c)
                    items.append({
                        "case_id": c.get("case_id", p.stem),
                        "title": c.get("title") or c.get("owner", {}).get("names") or p.stem,
                        "owner": c.get("owner", {}).get("names", ""),
                        "bank": c.get("bank", {}).get("bank_name", ""),
                        "village": c.get("location", {}).get("village", ""),
                        "fmv": calc["formatted"]["fmv_pad"],
                        "updated_at": c.get("updated_at", ""),
                    })
                except Exception:
                    continue
            self._send_json({"cases": items})
            return

        if path.startswith("/api/cases/"):
            cid = _safe_filename(path[len("/api/cases/") :], "")
            target = CASES_DIR / f"{cid}.json"
            if not target.is_file():
                self._send_json({"error": "Case not found"}, status=404)
                return
            c = json.loads(target.read_text(encoding="utf-8"))
            self._send_json({"case": c, "calc": compute_valuation(c)})
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        if path.startswith("/api/cases/"):
            cid = _safe_filename(path[len("/api/cases/") :], "")
            target = CASES_DIR / f"{cid}.json"
            if target.is_file():
                target.unlink()
            self._send_json({"ok": True})
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        try:
            body = self._read_json()
        except Exception as exc:
            self._send_json({"ok": False, "error": f"Invalid JSON: {exc}"}, status=400)
            return

        if path == "/api/calculate":
            calc = compute_valuation(body)
            self._send_json({"ok": True, "calc": calc, "suggested_narrative": _auto_draft_narrative(body, calc)})
            return

        if path == "/api/parse-coords":
            res = parse_coordinates(body.get("raw", ""))
            if res:
                self._send_json({"ok": True, **res})
            else:
                self._send_json({"ok": False, "error": "Could not recognize coordinate format. Try '23.70954, 72.535625', DMS, or a Google Maps URL."})
            return

        if path == "/api/nearby-landmarks":
            lat = body.get("lat")
            lon = body.get("lon")
            if lat is None or lon is None:
                self._send_json({"ok": False, "error": "Latitude and longitude are required."})
                return
            res = fetch_nearby_landmarks(float(lat), float(lon), int(body.get("radius_m", 1200)))
            self._send_json(res)
            return

        if path == "/api/generate-map":
            lat = body.get("lat")
            lon = body.get("lon")
            case_id = _safe_filename(body.get("case_id", "default"), "default")
            style = body.get("style", "hybrid")
            if lat is None or lon is None:
                self._send_json({"ok": False, "error": "Enter or extract coordinates before generating map snapshot."})
                return
            res = generate_map_snapshot(float(lat), float(lon), style=style)
            if not res.get("ok"):
                self._send_json(res)
                return
            case_up = UPLOADS_DIR / case_id
            case_up.mkdir(parents=True, exist_ok=True)
            fname = f"auto_map_{int(time.time())}.jpg"
            fpath = case_up / fname
            fpath.write_bytes(res["jpeg_bytes"])
            rel = f"{case_id}/{fname}"
            self._send_json({
                "ok": True,
                "stored_path": rel,
                "url": f"/uploads/{urllib.parse.quote(rel)}",
                "dms": res["dms"],
            })
            return

        if path == "/api/upload-image":
            case_id = _safe_filename(body.get("case_id", "default"), "default")
            kind = body.get("kind", "photo")
            filename = _safe_filename(body.get("filename", "image.jpg"), "image")
            data_url = body.get("data_url", "")
            if "," in data_url:
                _, b64 = data_url.split(",", 1)
            else:
                b64 = data_url
            raw_bytes = base64.b64decode(b64)

            ext = Path(body.get("filename", "img.jpg")).suffix.lower()
            if ext not in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
                ext = ".jpg"

            case_up = UPLOADS_DIR / case_id
            case_up.mkdir(parents=True, exist_ok=True)
            out_name = f"{kind}_{uuid.uuid4().hex[:8]}{ext}"
            out_path = case_up / out_name
            out_path.write_bytes(raw_bytes)
            rel = f"{case_id}/{out_name}"

            geo = None
            if body.get("extract_geo", False):
                geo = extract_geo_from_photo(raw_bytes)

            self._send_json({
                "ok": True,
                "stored_path": rel,
                "url": f"/uploads/{urllib.parse.quote(rel)}",
                "filename": body.get("filename", out_name),
                "geo": geo,
            })
            return

        if path == "/api/cases":
            case = body.get("case") or body
            cid = _safe_filename(case.get("case_id") or "", "")
            if not cid:
                cid = f"case_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"
                case["case_id"] = cid
            case["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            if not case.get("title"):
                plot = case.get("location", {}).get("plot_no", "").strip()
                soc = case.get("location", {}).get("society_name", "").strip()
                own = case.get("owner", {}).get("names", "").strip()
                case["title"] = " – ".join(p for p in [plot, soc, own] if p) or cid
            (CASES_DIR / f"{cid}.json").write_text(json.dumps(case, indent=2, ensure_ascii=False), encoding="utf-8")
            self._send_json({"ok": True, "case_id": cid, "case": case})
            return

        if path == "/api/presets":
            presets = _load_presets()
            category = body.get("category")
            item = body.get("item")
            if category in ("valuers", "banks", "localities", "building_templates") and isinstance(item, dict):
                if not item.get("id"):
                    item["id"] = f"custom_{uuid.uuid4().hex[:6]}"
                lst = presets.setdefault(category, [])
                existing_idx = next((i for i, x in enumerate(lst) if x.get("id") == item["id"]), None)
                if existing_idx is not None:
                    lst[existing_idx] = item
                else:
                    lst.append(item)
                _save_presets(presets)
                self._send_json({"ok": True, "presets": presets, "item": item})
                return
            self._send_json({"ok": False, "error": "Invalid preset payload"}, status=400)
            return

        if path in ("/api/generate-docx", "/api/generate-pdf"):
            case = body.get("case") or body
            cid = _safe_filename(case.get("case_id") or "", "") or f"case_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            case["case_id"] = cid
            case["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            (CASES_DIR / f"{cid}.json").write_text(json.dumps(case, indent=2, ensure_ascii=False), encoding="utf-8")

            loc = case.get("location", {})
            own = case.get("owner", {}).get("names", "")
            bank = case.get("bank", {}).get("bank_name", "")
            base_name = _safe_filename(
                f"{loc.get('plot_no', '')} {loc.get('society_name', '')} {loc.get('village', '')} {own} {bank}",
                fallback=f"Valuation_Report_{cid}",
            )
            docx_path = OUTPUT_DIR / f"{base_name}.docx"
            res = generate_valuation_docx(case, TEMPLATE_PATH, docx_path, uploads_dir=UPLOADS_DIR)

            if path == "/api/generate-pdf":
                pdf_path = OUTPUT_DIR / f"{base_name}.pdf"
                pdf_res = export_docx_to_pdf_via_word(docx_path, pdf_path)
                if not pdf_res.get("ok"):
                    self._send_json({
                        "ok": False,
                        "docx_url": f"/output/{urllib.parse.quote(docx_path.name)}",
                        "error": f"DOCX generated, but Word PDF export failed: {pdf_res.get('error')}",
                    })
                    return
                self._send_json({
                    "ok": True,
                    "filename": pdf_path.name,
                    "download_url": f"/output/{urllib.parse.quote(pdf_path.name)}",
                    "docx_url": f"/output/{urllib.parse.quote(docx_path.name)}",
                    "output_path": str(pdf_path),
                    "calc": res["calc"],
                })
                return

            self._send_json({
                "ok": True,
                "filename": docx_path.name,
                "download_url": f"/output/{urllib.parse.quote(docx_path.name)}",
                "output_path": str(docx_path),
                "calc": res["calc"],
                "photo_count": res["photo_count"],
                "has_map": res["has_map"],
                "has_jantri": res["has_jantri"],
            })
            return

        self.send_error(HTTPStatus.NOT_FOUND)


def find_free_port(preferred: int = 8765) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="PatelValuer Valuation Report Automation Software")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    port = find_free_port(args.port)
    server = ThreadingHTTPServer(("127.0.0.1", port), PatelValuerHandler)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"PatelValuer running at {url}")
    print("Press Ctrl+C to stop.")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
