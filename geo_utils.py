"""Geolocation parsing, EXIF extraction, Windows OCR fallback, OSM nearby landmarks, and map snapshots."""

from __future__ import annotations
import io
import json
import math
import os
import re
import subprocess
import tempfile
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ExifTags

USER_AGENT = "PatelValuerPrototype/1.0 (local-desktop-tool)"


# ---------------------------------------------------------------------------
# Coordinate Formatting & Parsing
# ---------------------------------------------------------------------------

def decimal_to_dms(lat: float, lon: float) -> str:
    def _fmt(val: float, pos_hemi: str, neg_hemi: str) -> str:
        hemi = pos_hemi if val >= 0 else neg_hemi
        aval = abs(val)
        deg = int(aval)
        rem = (aval - deg) * 60.0
        mins = int(rem)
        secs = (rem - mins) * 60.0
        # Handle 59.999 rounding to 60.0
        if round(secs, 1) >= 60.0:
            secs = 0.0
            mins += 1
        if mins >= 60:
            mins = 0
            deg += 1
        return f'{deg}°{mins:02d}\'{secs:04.1f}"{hemi}'

    return f"{_fmt(lat, 'N', 'S')} {_fmt(lon, 'E', 'W')}"


def parse_coordinates(raw: str) -> Optional[Dict[str, Any]]:
    """Parse Decimal, DMS, or Google Maps URL into {lat, lon, dms, decimal_str}."""
    if not raw:
        return None
    s = str(raw).strip()

    # 1. Google Maps URL with !3dLAT!4dLON
    m_pb = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", s)
    if m_pb:
        lat, lon = float(m_pb.group(1)), float(m_pb.group(2))
        return _pack_coords(lat, lon, "google_url")

    # 2. Google Maps URL with @LAT,LON or ?q=LAT,LON
    m_url = re.search(r"(?:@|[?&](?:q|query|ll)=)(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)", s)
    if m_url:
        lat, lon = float(m_url.group(1)), float(m_url.group(2))
        return _pack_coords(lat, lon, "google_url")

    # 3. DMS e.g. 23°42'34.9"N 72°32'08.4"E
    dms_pat = (
        r"(\d{1,3})\s*[°º]\s*(\d{1,2})\s*['’′]\s*(\d{1,2}(?:\.\d+)?)\s*[\"”″]?\s*([NSns])"
        r"[\s,;]+(\d{1,3})\s*[°º]\s*(\d{1,2})\s*['’′]\s*(\d{1,2}(?:\.\d+)?)\s*[\"”″]?\s*([EWew])"
    )
    m_dms = re.search(dms_pat, s)
    if m_dms:
        d1, m1, s1, h1, d2, m2, s2, h2 = m_dms.groups()
        lat = (int(d1) + int(m1) / 60.0 + float(s1) / 3600.0) * (-1 if h1.upper() == "S" else 1)
        lon = (int(d2) + int(m2) / 60.0 + float(s2) / 3600.0) * (-1 if h2.upper() == "W" else 1)
        return _pack_coords(lat, lon, "dms")

    # 4. Lat ... Long ... pattern
    m_ll = re.search(
        r"lat(?:itude)?\s*[:=]?\s*(-?\d{1,2}\.\d+)[°º0o]?\s*[,;/\s]*lon(?:g|gitude)?\s*[:=]?\s*(-?\d{1,3}\.\d+)[°º0o]?",
        s,
        re.IGNORECASE,
    )
    if m_ll:
        lat = _clean_ocr_degree_float(m_ll.group(1))
        lon = _clean_ocr_degree_float(m_ll.group(2))
        return _pack_coords(lat, lon, "lat_long_text")

    # 5. Plain decimal pair: "23.70954, 72.535625"
    m_dec = re.search(r"(-?\d{1,2}\.\d{3,})\s*[,\s;]+\s*(-?\d{1,3}\.\d{3,})", s)
    if m_dec:
        lat = float(m_dec.group(1))
        lon = float(m_dec.group(2))
        return _pack_coords(lat, lon, "decimal")

    return None


def _clean_ocr_degree_float(num_str: str) -> float:
    # OCR sometimes converts trailing degree symbol '°' into an extra '0' after 6 decimals
    if "." in num_str:
        whole, frac = num_str.split(".", 1)
        if len(frac) >= 7 and frac.endswith("0"):
            frac = frac[:-1]
        return float(f"{whole}.{frac}")
    return float(num_str)


def _pack_coords(lat: float, lon: float, source: str) -> Optional[Dict[str, Any]]:
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    lat_r = round(lat, 6)
    lon_r = round(lon, 6)
    return {
        "lat": lat_r,
        "lon": lon_r,
        "dms": decimal_to_dms(lat_r, lon_r),
        "decimal_str": f"{lat_r:.6f}, {lon_r:.6f}",
        "source": source,
    }


# ---------------------------------------------------------------------------
# EXIF & Windows OCR Photo Geo Extraction
# ---------------------------------------------------------------------------

def _ratio_to_float(val: Any) -> float:
    if isinstance(val, tuple) and len(val) == 2 and val[1]:
        return float(val[0]) / float(val[1])
    return float(val)


def _gps_tuple_to_deg(dms_tuple: Any, ref: str) -> Optional[float]:
    try:
        d = _ratio_to_float(dms_tuple[0])
        m = _ratio_to_float(dms_tuple[1])
        s = _ratio_to_float(dms_tuple[2])
        deg = d + m / 60.0 + s / 3600.0
        if str(ref).upper() in ("S", "W"):
            deg = -deg
        return deg
    except Exception:
        return None


def extract_exif_from_image(image_bytes: bytes) -> Dict[str, Any]:
    """Extract GPS coordinates and DateTimeOriginal from JPEG EXIF if present."""
    out: Dict[str, Any] = {"has_gps": False, "lat": None, "lon": None, "date": None}
    try:
        img = Image.open(io.BytesIO(image_bytes))
        exif = img.getexif()
        if not exif:
            return out

        # Map tag names
        tag_map = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()}
        dt_str = tag_map.get("DateTimeOriginal") or tag_map.get("DateTime")
        if dt_str:
            m_dt = re.match(r"(\d{4}):(\d{2}):(\d{2})", str(dt_str))
            if m_dt:
                out["date"] = f"{m_dt.group(3)}/{m_dt.group(2)}/{m_dt.group(1)}"

        # GPS IFD (34853)
        gps_ifd = None
        if hasattr(exif, "get_ifd"):
            try:
                gps_ifd = exif.get_ifd(0x8825)
            except Exception:
                gps_ifd = None
        if not gps_ifd and isinstance(tag_map.get("GPSInfo"), dict):
            gps_ifd = tag_map["GPSInfo"]

        if gps_ifd:
            gps = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_ifd.items()}
            lat_tup = gps.get("GPSLatitude")
            lat_ref = gps.get("GPSLatitudeRef", "N")
            lon_tup = gps.get("GPSLongitude")
            lon_ref = gps.get("GPSLongitudeRef", "E")
            if lat_tup and lon_tup:
                lat = _gps_tuple_to_deg(lat_tup, lat_ref)
                lon = _gps_tuple_to_deg(lon_tup, lon_ref)
                if lat is not None and lon is not None:
                    packed = _pack_coords(lat, lon, "exif")
                    if packed:
                        out.update(packed)
                        out["has_gps"] = True
    except Exception:
        pass
    return out


_PS_OCR_SCRIPT = r"""
param([string]$ImagePath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataWriter,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null

$bytes = [System.IO.File]::ReadAllBytes($ImagePath)
$mem = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
$writer = New-Object Windows.Storage.Streams.DataWriter($mem)
$writer.WriteBytes($bytes)
$op = $writer.StoreAsync()
while ($op.Status -eq 'Started') { Start-Sleep -Milliseconds 10 }
$mem.Seek(0)
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($mem)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { exit 0 }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
Write-Output $result.Text
"""


def _run_windows_ocr(image_bytes: bytes) -> str:
    """Crop bottom 38% overlay of GPS photo, upscale 2x for crisp text, and run Windows OCR."""
    if os.name != "nt":
        return ""
    tmp_img_path = None
    tmp_ps_path = None
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        w, h = img.size
        crop = img.crop((0, int(h * 0.62), w, h))
        crop = crop.resize((crop.width * 2, crop.height * 2), Image.Resampling.LANCZOS)
        crop = crop.filter(ImageFilter.SHARPEN)

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            crop.save(tf, format="PNG")
            tmp_img_path = tf.name

        with tempfile.NamedTemporaryFile(suffix=".ps1", mode="w", encoding="utf-8", delete=False) as psf:
            psf.write(_PS_OCR_SCRIPT)
            tmp_ps_path = psf.name

        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", tmp_ps_path, "-ImagePath", tmp_img_path],
            capture_output=True,
            text=True,
            timeout=12,
        )
        return (proc.stdout or "").strip()
    except Exception:
        return ""
    finally:
        for p in (tmp_img_path, tmp_ps_path):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def extract_geo_from_photo(image_bytes: bytes) -> Dict[str, Any]:
    """Try EXIF first; if missing, try Windows OCR on GPS Map Camera overlay; otherwise report fallback."""
    exif_res = extract_exif_from_image(image_bytes)
    if exif_res.get("has_gps"):
        return {
            "ok": True,
            "method": "exif",
            "lat": exif_res["lat"],
            "lon": exif_res["lon"],
            "dms": exif_res["dms"],
            "decimal_str": exif_res["decimal_str"],
            "date": exif_res.get("date"),
            "pincode": None,
            "ocr_text": "",
            "message": f"Extracted exact EXIF GPS: {exif_res['dms']}",
        }

    ocr_text = _run_windows_ocr(image_bytes)
    if ocr_text:
        coords = parse_coordinates(ocr_text)
        m_date = re.search(r"(\d{2}/\d{2}/20\d{2})", ocr_text)
        date_val = m_date.group(1) if m_date else exif_res.get("date")
        m_pin = re.search(r"\b([1-8]\d{5})\b", ocr_text)
        pin_val = m_pin.group(1) if m_pin else None
        if coords:
            return {
                "ok": True,
                "method": "ocr",
                "lat": coords["lat"],
                "lon": coords["lon"],
                "dms": coords["dms"],
                "decimal_str": coords["decimal_str"],
                "date": date_val,
                "pincode": pin_val,
                "ocr_text": ocr_text,
                "message": f"Read GPS from photo overlay (OCR): {coords['dms']}",
            }

    return {
        "ok": False,
        "method": "manual_needed",
        "lat": None,
        "lon": None,
        "dms": "",
        "decimal_str": "",
        "date": exif_res.get("date"),
        "pincode": None,
        "ocr_text": ocr_text,
        "message": "No EXIF GPS or readable GPS overlay found — please enter coordinates, paste a Google Maps link, or click on the map.",
    }


# ---------------------------------------------------------------------------
# Distance & OpenStreetMap Reverse Geocode + Nearby Famous Landmarks
# ---------------------------------------------------------------------------

def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _fmt_dist(meters: float) -> str:
    if meters < 1000:
        return f"{int(round(meters / 10.0) * 10)} m"
    return f"{meters / 1000.0:.2f} km"


def _classify_osm_tags(tags: Dict[str, str]) -> Optional[str]:
    if tags.get("amenity") in ("school", "college", "university", "kindergarten"):
        return "School / College"
    if tags.get("amenity") in ("hospital", "clinic", "pharmacy", "doctors"):
        return "Hospital / Medical"
    if tags.get("amenity") == "place_of_worship":
        return "Temple / Worship"
    if tags.get("amenity") in ("bank", "atm"):
        return "Bank"
    if tags.get("highway") in ("bus_stop",) or tags.get("amenity") == "bus_station" or tags.get("railway") == "station":
        return "Transit / Bus Stop"
    if tags.get("shop") in ("mall", "supermarket", "department_store") or tags.get("amenity") == "marketplace":
        return "Market / Mall"
    if tags.get("tourism") in ("hotel", "attraction") or tags.get("amenity") in ("restaurant", "cafe"):
        return "Hotel / Landmark"
    if tags.get("highway") in ("primary", "secondary", "tertiary", "trunk", "residential") and tags.get("name"):
        return "Main Road"
    if tags.get("landuse") == "residential" or tags.get("place") in ("neighbourhood", "suburb", "quarter"):
        return "Society / Locality"
    return None


def fetch_nearby_landmarks(lat: float, lon: float, radius_m: int = 1200) -> Dict[str, Any]:
    """Fetch reverse geocoded address + nearby famous landmarks via OSM Nominatim & Overpass."""
    address_parts: Dict[str, str] = {}
    landmarks: List[Dict[str, Any]] = []
    errors: List[str] = []

    # 1. Reverse Geocoding (Nominatim)
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"format": "jsonv2", "lat": lat, "lon": lon, "zoom": 18, "addressdetails": 1},
            headers={"User-Agent": USER_AGENT},
            timeout=8,
        )
        if resp.ok:
            j = resp.json()
            addr = j.get("address", {})
            address_parts = {
                "road": addr.get("road", ""),
                "neighbourhood": addr.get("neighbourhood") or addr.get("residential") or addr.get("suburb") or "",
                "village": addr.get("village") or addr.get("town") or addr.get("city") or "",
                "taluka": addr.get("county") or addr.get("state_district") or "",
                "district": addr.get("state_district") or addr.get("county") or "",
                "state": addr.get("state", ""),
                "postcode": addr.get("postcode", ""),
                "display_name": j.get("display_name", ""),
            }
        else:
            errors.append(f"Nominatim HTTP {resp.status_code}")
    except Exception as exc:
        errors.append(f"Address lookup failed: {exc}")

    # 2. Nearby Famous Landmarks (Overpass)
    overpass_query = f"""
    [out:json][timeout:10];
    (
      node(around:{radius_m},{lat},{lon})["name"]["amenity"];
      way(around:{radius_m},{lat},{lon})["name"]["amenity"];
      node(around:{radius_m},{lat},{lon})["name"]["shop"];
      way(around:{radius_m},{lat},{lon})["name"]["shop"];
      node(around:{radius_m},{lat},{lon})["name"]["tourism"];
      way(around:{radius_m},{lat},{lon})["name"]["landuse"="residential"];
      node(around:{radius_m},{lat},{lon})["name"]["place"~"neighbourhood|suburb|quarter"];
      way(around:{min(radius_m, 700)},{lat},{lon})["name"]["highway"~"primary|secondary|tertiary|trunk|residential"];
      node(around:{radius_m},{lat},{lon})["name"]["highway"="bus_stop"];
      node(around:{radius_m},{lat},{lon})["name"]["railway"="station"];
    );
    out center 60;
    """
    try:
        ov_resp = requests.post(
            "https://overpass-api.de/api/interpreter",
            data={"data": overpass_query},
            headers={"User-Agent": USER_AGENT},
            timeout=12,
        )
        if ov_resp.ok:
            elements = ov_resp.json().get("elements", [])
            seen = set()
            for el in elements:
                tags = el.get("tags", {})
                name = (tags.get("name") or "").strip()
                if not name:
                    continue
                cat = _classify_osm_tags(tags)
                if not cat:
                    continue
                el_lat = el.get("lat") or (el.get("center") or {}).get("lat")
                el_lon = el.get("lon") or (el.get("center") or {}).get("lon")
                if el_lat is None or el_lon is None:
                    continue
                key = (name.lower(), cat)
                if key in seen:
                    continue
                seen.add(key)
                dist = haversine_m(lat, lon, float(el_lat), float(el_lon))
                landmarks.append({
                    "name": name,
                    "category": cat,
                    "distance_m": round(dist, 1),
                    "distance_text": _fmt_dist(dist),
                })
            landmarks.sort(key=lambda x: x["distance_m"])
        else:
            errors.append(f"Overpass HTTP {ov_resp.status_code}")
    except Exception as exc:
        errors.append(f"Nearby landmark fetch failed: {exc}")

    # Build convenient summary strings
    non_road = [lm for lm in landmarks if lm["category"] != "Main Road"]
    roads = [lm for lm in landmarks if lm["category"] == "Main Road"]
    near_parts = []
    if non_road:
        near_parts.append(f"Nr. {non_road[0]['name']}")
    if roads:
        near_parts.append(roads[0]["name"])
    elif address_parts.get("road"):
        near_parts.append(address_parts["road"])

    top_famous = [f"{lm['name']} ({lm['distance_text']})" for lm in landmarks[:5]]
    suggested_adv = ""
    if top_famous:
        suggested_adv = f"Near {', '.join(top_famous[:4])}; all civic amenities nearby"

    ok = bool(address_parts or landmarks)
    return {
        "ok": ok,
        "address": address_parts,
        "landmarks": landmarks[:20],
        "suggested_near_text": ", ".join(near_parts),
        "suggested_advantage": suggested_adv,
        "errors": errors,
        "fallback_message": (
            ""
            if ok
            else "Could not auto-fetch nearby landmarks (offline or API unavailable). Please type famous nearby landmarks manually below."
        ),
    }


# ---------------------------------------------------------------------------
# Map Snapshot Tile Builder (Satellite / Street + Red Pin)
# ---------------------------------------------------------------------------

def _deg2num_float(lat: float, lon: float, zoom: int) -> Tuple[float, float]:
    lat_rad = math.radians(lat)
    n = 2.0 ** zoom
    xtile = (lon + 180.0) / 360.0 * n
    ytile = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return xtile, ytile


def generate_map_snapshot(lat: float, lon: float, style: str = "satellite", zoom: int = 17) -> Dict[str, Any]:
    """Render a crisp 960x560 map image with a red pin marker from public map tiles."""
    try:
        xf, yf = _deg2num_float(lat, lon, zoom)
        cx_tile, cy_tile = int(math.floor(xf)), int(math.floor(yf))
        px_in_tile = (xf - cx_tile) * 256.0
        py_in_tile = (yf - cy_tile) * 256.0

        # Stitch a 5x3 grid of 256x256 tiles (1280x768), then crop 960x560 centered on exact pin
        tiles_x = range(cx_tile - 2, cx_tile + 3)
        tiles_y = range(cy_tile - 1, cy_tile + 2)
        canvas = Image.new("RGB", (5 * 256, 3 * 256), (230, 235, 240))

        fetched = 0
        for ix, tx in enumerate(tiles_x):
            for iy, ty in enumerate(tiles_y):
                if style == "street":
                    url = f"https://tile.openstreetmap.org/{zoom}/{tx}/{ty}.png"
                else:
                    # Esri World Imagery satellite tiles
                    url = f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{zoom}/{ty}/{tx}"
                r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=6)
                if r.ok:
                    t_img = Image.open(io.BytesIO(r.content)).convert("RGB")
                    canvas.paste(t_img, (ix * 256, iy * 256))
                    fetched += 1

                    # Overlay transparent street/landmark labels on satellite
                    if style == "hybrid":
                        lbl_url = f"https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{zoom}/{ty}/{tx}"
                        rl = requests.get(lbl_url, headers={"User-Agent": USER_AGENT}, timeout=4)
                        if rl.ok:
                            l_img = Image.open(io.BytesIO(rl.content)).convert("RGBA")
                            base_rgba = canvas.crop((ix * 256, iy * 256, (ix + 1) * 256, (iy + 1) * 256)).convert("RGBA")
                            comp = Image.alpha_composite(base_rgba, l_img).convert("RGB")
                            canvas.paste(comp, (ix * 256, iy * 256))

        if fetched == 0:
            return {"ok": False, "error": "Unable to download map tiles (offline or blocked). Upload a Google Maps screenshot manually."}

        pin_x_full = 2 * 256 + px_in_tile
        pin_y_full = 1 * 256 + py_in_tile

        out_w, out_h = 960, 560
        left = int(round(pin_x_full - out_w / 2))
        top = int(round(pin_y_full - out_h / 2))
        left = max(0, min(canvas.width - out_w, left))
        top = max(0, min(canvas.height - out_h, top))
        cropped = canvas.crop((left, top, left + out_w, top + out_h))

        px = int(round(pin_x_full - left))
        py = int(round(pin_y_full - top))

        draw = ImageDraw.Draw(cropped, "RGBA")
        # Drop shadow
        draw.ellipse((px - 10, py - 4, px + 10, py + 4), fill=(0, 0, 0, 100))
        # Red Google-style Teardrop Pin
        draw.polygon([(px, py), (px - 13, py - 24), (px + 13, py - 24)], fill=(225, 45, 38, 255))
        draw.ellipse((px - 15, py - 42, px + 15, py - 12), fill=(225, 45, 38, 255), outline=(255, 255, 255, 255), width=2)
        draw.ellipse((px - 5, py - 32, px + 5, py - 22), fill=(130, 18, 15, 255))

        # Coordinate footer bar
        dms = decimal_to_dms(lat, lon)
        badge_txt = f"Location: {dms}  ({lat:.6f}, {lon:.6f})"
        draw.rectangle((0, out_h - 28, out_w, out_h), fill=(15, 23, 42, 195))
        try:
            font = ImageFont.truetype("arial.ttf", 14)
        except Exception:
            font = ImageFont.load_default()
        draw.text((12, out_h - 22), badge_txt, fill=(255, 255, 255, 255), font=font)

        buf = io.BytesIO()
        cropped.save(buf, format="JPEG", quality=92)
        return {"ok": True, "jpeg_bytes": buf.getvalue(), "dms": dms}
    except Exception as exc:
        return {"ok": False, "error": f"Map generation failed: {exc}. Upload a Google Maps screenshot manually."}
