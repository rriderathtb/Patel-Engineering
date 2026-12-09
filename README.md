# PatelValuer — Bank Valuation Report Automator

Built specifically from your Patel Engineering valuation report template (`Plot No.12 Tirupati Bunglows ...`).

## Quick Start
Double-click **`Start_Valuation_Software.bat`** (or run `python app.py` inside `d:\Patel eng\PatelValuer`).
It opens the web app locally at `http://127.0.0.1:8765/`.

## What Is Automated
1. **Reusable Presets (Zero Repetitive Typing)**:
   - **Valuer Profile** (`Dilip A Patel`, `CAT-I/543`, `Vijapur`) — fills header & Annexures.
   - **Bank & Branch Presets** — updates Cover Page, Page 2, and Annexure-III Restriction Bank together.
   - **Locality / Society Presets** — 1 click fills Village, Taluka, District, Pincode, Panchayat/Nagarpalika, NA Order, Construction Permission, Jantri Base/Multiplier/Building Rate, and Nearby Advantages. Save any new society with **+ Save**.
   - **Building Type Templates** — auto-fills the 26-row Floor-wise Specifications table and Building Life (`Load Bearing`, `RCC Bungalow`, `Commercial Shop`, `Open NA Plot`).
2. **All Conversions, Math & Indian Formatting**:
   - `sq.mt` / `sq.ft` / `sq.yd` conversion, `Mt` → `ft` road width (`Below 20 ft` / `More than 20 ft`), floor-wise plinth area sum, building age & future life, Jantri breakdown + depreciation, Part A–F totals, FMV rounding, Realizable (90%), Distress (75%), and Indian Rupees in Words.
3. **Geolocation + Photo GPS Auto-Read + Nearby Famous Landmarks (with Fallbacks)**:
   - Upload photos → automatically extracts **EXIF GPS** OR reads **GPS Map Camera watermark text** via Windows OCR to detect Lat/Lon, inspection date, and pincode.
   - Paste Google Maps URL / Decimal / DMS coordinates or click on the map → **Fetch Nearby Famous Places & Address** via OpenStreetMap.
   - **Auto-Generate Map Snapshot** (or upload your own Google Maps screenshot manually if offline).
4. **Pending / "To Be Confirmed" Checker**:
   - Lists any remaining `To be confirmed`, `to be filled`, `___`, or missing media before export, with optional yellow highlight toggle in `.docx`.
