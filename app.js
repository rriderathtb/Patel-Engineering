(() => {
  const SPEC_ROWS = [
    { key: "foundation", label: "1. Foundation" },
    { key: "basement", label: "2. Basement" },
    { key: "superstructure", label: "3. Superstructure" },
    { key: "joinery", label: "4. Joinery / Doors & Windows" },
    { key: "rcc_works", label: "5. RCC works" },
    { key: "plastering", label: "6. Plastering" },
    { key: "flooring", label: "7. Flooring, Skirting, dadoing" },
    { key: "special_finish", label: "8. Special finish (marble/granite/grills)" },
    { key: "roofing", label: "9. Roofing & weather proof course" },
    { key: "drainage", label: "10. Drainage" },
    { key: "compound_height", label: "11a. Compound Wall – Height", single: true },
    { key: "compound_length", label: "11b. Compound Wall – Length", single: true },
    { key: "compound_type", label: "11c. Compound Wall – Construction Type", single: true },
    { key: "wiring_type", label: "12a. Electrical – Type of wiring" },
    { key: "fittings_class", label: "12b. Electrical – Class of fittings" },
    { key: "light_points", label: "12c. Electrical – Number of light points" },
    { key: "fan_points", label: "12d. Electrical – Fan points" },
    { key: "plug_points", label: "12e. Electrical – Spare plug points" },
    { key: "elec_other", label: "12f. Electrical – Any other item" },
    { key: "plumbing_header", label: "13. Plumbing installation" },
    { key: "water_closets", label: "13a. No. of water closets & type", single: true },
    { key: "wash_basins", label: "13b. No. of wash basins" },
    { key: "urinals", label: "13c. No. of urinals" },
    { key: "bath_tubs", label: "13d. No. of bath tubs" },
    { key: "water_meter_taps", label: "13e. Water meter, taps, etc." },
    { key: "other_fixtures", label: "13f. Any other fixtures", single: true },
  ];

  const PARTS_DEF = [
    {
      partKey: "part_c",
      title: "Part C – Extra Items",
      items: [
        ["portico", "1. Portico"],
        ["ornamental_door", "2. Ornamental front door"],
        ["verandah_grills", "3. Sit out / Verandah with grills"],
        ["overhead_tank", "4. Overhead water tank"],
        ["gates_shed", "5. Extra steel gates / Open Shed"],
      ],
    },
    {
      partKey: "part_d",
      title: "Part D – Amenities",
      items: [
        ["wardrobes", "1. Wardrobes"],
        ["glazed_tiles", "2. Glazed tiles"],
        ["sinks_bathtub", "3. Extra sinks & bath tub"],
        ["marble_flooring", "4. Marble/ceramic tiles flooring"],
        ["interior_decor", "5. Interior decorations"],
        ["elevation_works", "6. Architectural elevation works"],
        ["paneling", "7. Paneling works"],
        ["aluminum_works", "8. Aluminum works"],
        ["handrails", "9. Aluminum handrails"],
        ["false_ceiling", "10. False ceiling"],
      ],
    },
    {
      partKey: "part_e",
      title: "Part E – Miscellaneous",
      items: [
        ["separate_toilet", "1. Separate toilet room"],
        ["lumber_room", "2. Separate lumber room"],
        ["water_tank_sump", "3. Separate water tank / sump"],
        ["trees_gardening", "4. Trees, gardening"],
      ],
    },
    {
      partKey: "part_f",
      title: "Part F – Services",
      items: [
        ["water_supply", "1. Water supply arrangements"],
        ["drainage", "2. Drainage arrangements"],
        ["compound_wall", "3. Compound & Compound Wall"],
        ["cb_deposits", "4. C.B. deposits, fittings etc."],
        ["pavement", "5. Pavement"],
        ["parking_shed", "6. Open / Parking Shed"],
      ],
    },
  ];

  let currentStep = 1;
  let presets = { valuers: [], banks: [], localities: [], building_templates: [] };
  let caseData = blankCaseTemplate();
  let lastCalc = null;
  let calcTimer = null;
  let mapObj = null;
  let mapMarker = null;

  function todayDDMMYYYY() {
    const d = new Date();
    const dd = String(d.getDate()).padStart(2, "0");
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    return `${dd}/${mm}/${d.getFullYear()}`;
  }

  function blankCaseTemplate() {
    const today = todayDDMMYYYY();
    const valuer = presets.valuers[0] || { name: "Dilip A Patel", reg_no: "CAT-I/543", place: "Vijapur" };
    const bank = presets.banks[0] || {
      addressee: "The Manager",
      bank_name: "Union Bank Of India",
      branch_name: "Visnagar Branch,",
      restriction_name: "Union Bank Of India",
    };
    const btpl = presets.building_templates[0] || {};
    return {
      case_id: "",
      title: "",
      meta: { purpose: "Find Out Fair Market Value", inspection_date: today, valuation_date: today },
      valuer: { name: valuer.name, reg_no: valuer.reg_no, place: valuer.place },
      bank: { ...bank },
      owner: { names: "", ownership_type: "Sole Ownership", phone: "to be filled", address: "" },
      property: {
        short_title: btpl.property?.short_title || "Residential House",
        brief_description: btpl.property?.brief_description || "Residential Building (GF+FF)",
        tenure: btpl.property?.tenure || "Free Hold (However please refer TSR)",
      },
      documents: {
        sale_deed: "Copy of Sale Deed (document No. & date to be filled)",
        na_order: "To be confirmed",
        construction_permission: "To be confirmed",
        bu_permission: "To be confirmed",
        other_docs: "NA Plan & Order, Sale Deed",
      },
      location: {
        plot_no: "", society_name: "", survey_no: "", nearby_landmark: "", road_name: "",
        door_no: "NA", village: "", taluka: "", district: "Mehsana (N.G.)", district_short: "Mehsana",
        pincode: "", city_town: "", plot_survey_label: "", full_address_override: "",
        is_residential: "Yes", is_commercial: "NA", is_industrial: "NA",
      },
      site: {
        area_unit: "sq.mt", deed_area: 0, actual_area: 0,
        coords_lat: "", coords_lon: "", coords_dms: "", coords_decimal: "",
        occupation: "Owner Occupied", class_income: "Middle", class_urban: "Semi Urban",
        local_body: "", govt_enactments: "No", agri_conversion: "No (NA Land)",
        boundaries_deed: { north: "", south: "", east: "", west: "" },
        boundaries_actual: { north: "", south: "", east: "", west: "" },
        locality_class: "Middle Class", surrounding_dev: "Developed Residential Area",
        flooding: "Nil", civic_amenities: "All Amenities Near By", topography: "Levelled",
        shape: "Rectangular", use_type: "Residential Building",
        usage_restriction: "No Use Except Residential Use", layout_approved: "NA Approved Layout",
        plot_position: "Intermittent Plot", road_facilities: "Yes", road_type: "To be confirmed",
        road_width: 0, road_width_unit: "mt", land_locked: "No", water_supply: "By Gram Panchayat",
        sewerage: "Private Sewer", power_supply: "Yes",
        advantage_1: "Residential House in developed residential area",
        advantage_2: "All civic amenities near by",
        special_remarks_yn: "No", remark_1: "No Threat Is Found", remark_2: "Not notified for acquisition",
      },
      part_a: {
        north_south_dim: "As Per Document",
        east_west_dim: "As Per Document",
        market_deals_note: "Market range and two latest deals to be filled",
      },
      building: {
        has_building: true,
        type_of_building: "Residential Building",
        construction_type: "Load Bearing Wall Structure",
        construction_year: 2010,
        total_life_years: 60,
        future_life_override: "",
        floors_short: "GF+FF",
        floors_height_desc: "GF + FF, approx. 3.00 Mt each floor",
        roof_height_mt: 3.0,
        plinth_unit: "sq.mt",
        gf_area: 0, ff_area: 0, sf_area: 0, other_area: 0,
        ext_condition: "Normal", int_condition: "Normal",
        plan_date_validity: "To be confirmed", plan_authority: "", plan_verified: "Yes", plan_comments: "No",
      },
      specs: JSON.parse(JSON.stringify(btpl.specs || {})),
      part_c: {},
      part_d: {},
      part_e: {},
      part_f: {},
      valuation: {
        adopted_land_rate: 0, jantri_land_base_rate: 0, jantri_land_multiplier: 2.0,
        jantri_bldg_rate: 14850, jantri_dep_per_year: 1.2, jantri_bldg_dep_pct_override: "",
        bldg_rate_mode: "depreciated_rate", bldg_depreciated_rate: 0, bldg_replacement_rate: 18000,
        bldg_dep_pct_override: "", realizable_pct: 90, distress_pct: 75,
        fmv_override: "", realizable_override: "", distress_override: "",
        narrative_notes: "", other_important_info: "",
      },
      annexure: {
        purpose: "Find Out Fair Market Value",
        conflict_of_interest: "No",
        info_sources: "Marketability Of Property, Market Survey",
        procedures: "As Per Documents and Site Visit, Market Inquiry",
        major_factors: "No",
        major_factors_2: "No",
        caveats_docs: "NA Plan, Sale Deed, NA Order, Construction Permission.",
      },
      options: { highlight_tbc: true, keep_template_media_if_empty: false },
      attachments: { map_image: null, property_photos: [], jantri_image: null },
    };
  }

  // Deep path helpers
  function getPath(obj, path) {
    return path.split(".").reduce((acc, k) => (acc && acc[k] !== undefined ? acc[k] : undefined), obj);
  }
  function setPath(obj, path, val) {
    const keys = path.split(".");
    let cur = obj;
    for (let i = 0; i < keys.length - 1; i++) {
      if (!cur[keys[i]] || typeof cur[keys[i]] !== "object") cur[keys[i]] = {};
      cur = cur[keys[i]];
    }
    cur[keys[keys.length - 1]] = val;
  }

  function showToast(msg) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(t._tm);
    t._tm = setTimeout(() => t.classList.add("hidden"), 3200);
  }

  function isTbcText(val) {
    const s = String(val || "").toLowerCase();
    return s.includes("to be confirmed") || s.includes("to be filled") || s.includes("___");
  }

  function buildDynamicForms() {
    // Specs table
    const tbody = document.getElementById("specsTbody");
    tbody.innerHTML = "";
    for (const row of SPEC_ROWS) {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${row.label}</td>
        <td><input type="text" data-spec="${row.key}" data-floor="gf" /></td>
        <td>${row.single ? '<span class="tiny-note">(Combined)</span>' : `<input type="text" data-spec="${row.key}" data-floor="ff" />`}</td>
      `;
      tbody.appendChild(tr);
    }

    // Parts C, D, E, F
    const wrap = document.getElementById("partsCDEF");
    wrap.innerHTML = "";
    for (const part of PARTS_DEF) {
      const box = document.createElement("div");
      box.className = "part-box";
      let html = `<h4><span>${part.title}</span><span id="total_${part.partKey}">Rs.0.00</span></h4>`;
      for (const [k, label] of part.items) {
        html += `
          <div class="part-item-row">
            <span>${label}</span>
            <input type="number" step="500" placeholder="Rs." data-part="${part.partKey}" data-item="${k}" data-sub="amount" />
            <input type="text" placeholder="Optional note" data-part="${part.partKey}" data-item="${k}" data-sub="note" />
          </div>
        `;
      }
      box.innerHTML = html;
      wrap.appendChild(box);
    }
  }

  function syncFormFromCase() {
    document.querySelectorAll("[data-path]").forEach((el) => {
      const val = getPath(caseData, el.dataset.path);
      if (el.type === "checkbox") {
        el.checked = Boolean(val);
      } else {
        el.value = val !== undefined && val !== null ? val : "";
      }
      if (el.tagName === "INPUT" && el.type === "text") {
        el.classList.toggle("is-tbc", isTbcText(el.value));
      }
    });

    document.querySelectorAll("[data-spec]").forEach((el) => {
      const k = el.dataset.spec;
      const fl = el.dataset.floor;
      const entry = caseData.specs?.[k];
      el.value = entry ? (entry[fl] ?? "") : "";
      el.classList.toggle("is-tbc", isTbcText(el.value));
    });

    document.querySelectorAll("[data-part]").forEach((el) => {
      const p = el.dataset.part;
      const k = el.dataset.item;
      const sub = el.dataset.sub;
      const entry = caseData[p]?.[k];
      if (sub === "amount") {
        const num = typeof entry === "object" && entry !== null ? entry.amount : entry;
        el.value = num ? num : "";
      } else {
        el.value = typeof entry === "object" && entry !== null ? (entry.note || "") : "";
      }
    });

    toggleBuildingSections();
    toggleBldgRateFields();
    renderAttachments();
    updateAddressPreviewPlaceholder();
    updateLeafletPinFromInputs();
    scheduleCalculate();
  }

  function updateAddressPreviewPlaceholder() {
    const loc = caseData.location || {};
    const parts = [];
    if (loc.plot_no) parts.push(loc.plot_no);
    if (loc.society_name) parts.push(loc.society_name);
    if (loc.survey_no) parts.push(loc.survey_no.toLowerCase().includes("survey") ? loc.survey_no : `Revenue Survey No. ${loc.survey_no}`);
    if (loc.nearby_landmark) parts.push(loc.nearby_landmark);
    if (loc.road_name) parts.push(loc.road_name);
    if (loc.village) parts.push(`At: ${loc.village}`);
    if (loc.taluka) parts.push(`Taluka: ${loc.taluka}`);
    if (loc.district) parts.push(`District: ${loc.district}`);
    if (loc.pincode) parts.push(`Pincode: ${loc.pincode}`);
    const autoAddr = parts.filter(Boolean).join(", ");
    document.getElementById("fullAddressPreview").placeholder = autoAddr || "Auto-built from fields above";
  }

  function toggleBuildingSections() {
    const hasBldg = Boolean(caseData.building?.has_building);
    document.getElementById("buildingDetailsWrap").style.opacity = hasBldg ? "1" : "0.45";
    document.getElementById("specsCard").style.opacity = hasBldg ? "1" : "0.45";
  }

  function toggleBldgRateFields() {
    const mode = caseData.valuation?.bldg_rate_mode || "depreciated_rate";
    document.getElementById("fieldDepRate").classList.toggle("hidden", mode !== "depreciated_rate");
    document.getElementById("fieldRepRate").classList.toggle("hidden", mode === "depreciated_rate");
    document.getElementById("fieldRepDep").classList.toggle("hidden", mode === "depreciated_rate");
  }

  function attachInputListeners() {
    document.addEventListener("input", (e) => {
      const el = e.target;
      if (el.dataset.path) {
        const val = el.type === "checkbox" ? el.checked : (el.type === "number" ? (el.value === "" ? "" : Number(el.value)) : el.value);
        setPath(caseData, el.dataset.path, val);
        if (el.type === "text") el.classList.toggle("is-tbc", isTbcText(el.value));
        if (el.dataset.path === "bank.bank_name") {
          const restInput = document.querySelector('[data-path="bank.restriction_name"]');
          if (restInput && (!caseData.bank.restriction_name || caseData.bank.restriction_name === caseData._lastBankName)) {
            caseData.bank.restriction_name = el.value;
            restInput.value = el.value;
          }
          caseData._lastBankName = el.value;
        }
        if (el.dataset.path.startsWith("location.")) updateAddressPreviewPlaceholder();
        if (el.dataset.path === "building.has_building") toggleBuildingSections();
        if (el.dataset.path === "valuation.bldg_rate_mode") toggleBldgRateFields();
        if (el.dataset.path === "site.coords_lat" || el.dataset.path === "site.coords_lon") updateLeafletPinFromInputs();
        scheduleCalculate();
      } else if (el.dataset.spec) {
        const k = el.dataset.spec;
        const fl = el.dataset.floor;
        if (!caseData.specs) caseData.specs = {};
        if (!caseData.specs[k]) caseData.specs[k] = { gf: "", ff: "" };
        caseData.specs[k][fl] = el.value;
        el.classList.toggle("is-tbc", isTbcText(el.value));
        runAudit();
      } else if (el.dataset.part) {
        const p = el.dataset.part;
        const k = el.dataset.item;
        const sub = el.dataset.sub;
        if (!caseData[p]) caseData[p] = {};
        if (!caseData[p][k] || typeof caseData[p][k] !== "object") caseData[p][k] = { amount: 0, note: "" };
        caseData[p][k][sub] = sub === "amount" ? Number(el.value || 0) : el.value;
        scheduleCalculate();
      }
    });
  }

  function scheduleCalculate() {
    clearTimeout(calcTimer);
    calcTimer = setTimeout(runCalculate, 160);
  }

  async function runCalculate() {
    try {
      const resp = await fetch("/api/calculate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(caseData),
      });
      const data = await resp.json();
      if (!data.ok) return;
      lastCalc = data.calc;
      const f = lastCalc.formatted;

      document.getElementById("sumFmv").textContent = f.fmv_pad;
      document.getElementById("sumFmvWords").textContent = f.fmv_words;
      document.getElementById("sumRealizable").textContent = f.realizable_pad;
      document.getElementById("sumDistress").textContent = f.distress_pad;
      document.getElementById("sumJantri").textContent = f.jantri_pad;
      document.getElementById("sumSiteArea").textContent = `${lastCalc.site_area.sqmt_str} sq.mt`;

      document.getElementById("sumPartA").textContent = f.part_a;
      document.getElementById("sumPartB").textContent = f.part_b;
      document.getElementById("sumPartC").textContent = f.part_c;
      document.getElementById("sumPartD").textContent = f.part_d;
      document.getElementById("sumPartE").textContent = f.part_e;
      document.getElementById("sumPartF").textContent = f.part_f;
      document.getElementById("sumExact").textContent = f.grand_total;

      document.getElementById("total_part_c").textContent = f.part_c;
      document.getElementById("total_part_d").textContent = f.part_d;
      document.getElementById("total_part_e").textContent = f.part_e;
      document.getElementById("total_part_f").textContent = f.part_f;

      document.getElementById("siteAreaReadout").textContent =
        `Considered Site Area (Sec I.14/15): ${lastCalc.site_area.full_str}  |  Road: ${lastCalc.road_info.text}`;
      document.getElementById("buildingPlinthReadout").textContent = lastCalc.has_building
        ? `Total Plinth: ${lastCalc.total_plinth.mt_ft_str}  |  Age: ${lastCalc.age_years} Years  |  Future Life: ${lastCalc.future_life_years} Years  |  Jantri Dep: ${lastCalc.jantri.dep_pct}%`
        : "Open Plot (No Building)";

      runAudit();
    } catch (e) {
      console.error(e);
    }
  }

  function runAudit() {
    const issues = [];
    const checks = [
      { path: "owner.names", label: "Owner Name(s)", step: 1 },
      { path: "owner.phone", label: "Owner Phone", step: 1 },
      { path: "documents.sale_deed", label: "Sale Deed No. & Date", step: 1 },
      { path: "documents.bu_permission", label: "BU Permission", step: 1 },
      { path: "location.plot_no", label: "Plot / Flat No.", step: 2 },
      { path: "location.village", label: "Village / Town", step: 2 },
      { path: "site.coords_dms", label: "Property Latitude & Longitude", step: 2 },
      { path: "site.road_type", label: "Road Type", step: 3 },
      { path: "part_a.market_deals_note", label: "Market Range & 2 Comparable Deals", step: 5 },
    ];
    for (const c of checks) {
      const v = String(getPath(caseData, c.path) || "").trim();
      if (!v || isTbcText(v)) {
        issues.push({ label: `${c.label}: ${v || "(empty)"}`, step: c.step });
      }
    }
    if (caseData.building?.has_building) {
      for (const sr of SPEC_ROWS) {
        const entry = caseData.specs?.[sr.key] || {};
        if (isTbcText(entry.gf) || (!sr.single && isTbcText(entry.ff))) {
          issues.push({ label: `Spec "${sr.label}" has pending/blank entry`, step: 4 });
        }
      }
    }
    if (!caseData.options?.keep_template_media_if_empty) {
      if (!caseData.attachments?.map_image) issues.push({ label: "Google Location Map Image not attached", step: 6 });
      if (!caseData.attachments?.property_photos?.length) issues.push({ label: "Property Photographs not attached", step: 6 });
      if (!caseData.attachments?.jantri_image) issues.push({ label: "Jantri Copy Scan not attached", step: 6 });
    }

    document.getElementById("pendingCountBadge").textContent = String(issues.length);
    const list = document.getElementById("auditList");
    if (!issues.length) {
      list.innerHTML = '<div class="audit-ok">All key fields and media attachments are complete! Ready to generate final report.</div>';
      return;
    }
    list.innerHTML = "";
    for (const iss of issues) {
      const div = document.createElement("div");
      div.className = "audit-item";
      div.innerHTML = `<span>${iss.label}</span><button class="btn btn-xs">Go to Step ${iss.step}</button>`;
      div.querySelector("button").addEventListener("click", () => goToStep(iss.step));
      list.appendChild(div);
    }
  }

  function goToStep(stepNum) {
    currentStep = Number(stepNum);
    document.querySelectorAll(".step-tab").forEach((b) => b.classList.toggle("active", Number(b.dataset.step) === currentStep));
    document.querySelectorAll(".step-panel").forEach((p) => p.classList.toggle("active", Number(p.dataset.step) === currentStep));
    document.getElementById("btnPrevStep").disabled = currentStep === 1;
    document.getElementById("btnNextStep").disabled = currentStep === 7;
    if (currentStep === 2 && mapObj) {
      setTimeout(() => mapObj.invalidateSize(), 120);
    }
  }

  // Presets & Cases
  async function loadPresets() {
    const resp = await fetch("/api/presets");
    presets = await resp.json();

    const fillSel = (id, list, placeholder) => {
      const sel = document.getElementById(id);
      sel.innerHTML = `<option value="">${placeholder}</option>`;
      for (const item of list || []) {
        const opt = document.createElement("option");
        opt.value = item.id;
        opt.textContent = item.label || item.name;
        sel.appendChild(opt);
      }
    };
    fillSel("presetValuer", presets.valuers, "-- Select Valuer --");
    fillSel("presetBank", presets.banks, "-- Apply Bank Preset --");
    fillSel("presetLocality", presets.localities, "-- Apply Locality / Society Preset --");
    fillSel("presetBuilding", presets.building_templates, "-- Apply Building Spec Template --");
  }

  async function loadCasesList() {
    const resp = await fetch("/api/cases");
    const data = await resp.json();
    const sel = document.getElementById("caseSelect");
    const prev = caseData.case_id || "";
    sel.innerHTML = '<option value="">-- Open Saved Case --</option>';
    for (const c of data.cases || []) {
      const opt = document.createElement("option");
      opt.value = c.case_id;
      opt.textContent = `${c.title} (${c.fmv})`;
      sel.appendChild(opt);
    }
    if (prev) sel.value = prev;
    return data.cases || [];
  }

  async function loadCaseById(cid) {
    if (!cid) return;
    const resp = await fetch(`/api/cases/${encodeURIComponent(cid)}`);
    const data = await resp.json();
    if (data.case) {
      caseData = data.case;
      syncFormFromCase();
      document.getElementById("caseSelect").value = cid;
      showToast(`Loaded: ${caseData.title || cid}`);
    }
  }

  async function saveCaseDraft(silent = false) {
    const resp = await fetch("/api/cases", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case: caseData }),
    });
    const data = await resp.json();
    if (data.ok) {
      caseData.case_id = data.case_id;
      await loadCasesList();
      if (!silent) showToast("Draft saved!");
    }
    return data;
  }

  // Leaflet Interactive Map (graceful if offline)
  function initLeafletMap() {
    const box = document.getElementById("leafletMap");
    if (!window.L) {
      box.innerHTML = '<div class="map-placeholder">Interactive online map unavailable (offline mode). Enter Lat/Lon or paste coordinates on the left — report generation still works 100%!</div>';
      return;
    }
    try {
      box.innerHTML = "";
      mapObj = L.map("leafletMap").setView([23.7097, 72.5356], 15);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "© OpenStreetMap",
      }).addTo(mapObj);

      mapObj.on("click", async (ev) => {
        const lat = Number(ev.latlng.lat.toFixed(6));
        const lon = Number(ev.latlng.lng.toFixed(6));
        await applyParsedCoordinates(`${lat}, ${lon}`);
      });
    } catch {
      box.innerHTML = '<div class="map-placeholder">Map tile preview unavailable offline — enter coordinates manually.</div>';
    }
  }

  function updateLeafletPinFromInputs() {
    const lat = parseFloat(caseData.site?.coords_lat);
    const lon = parseFloat(caseData.site?.coords_lon);
    if (!mapObj || isNaN(lat) || isNaN(lon)) return;
    if (mapMarker) {
      mapMarker.setLatLng([lat, lon]);
    } else {
      mapMarker = L.marker([lat, lon]).addTo(mapObj);
    }
    mapObj.setView([lat, lon], Math.max(mapObj.getZoom(), 16));
  }

  async function applyParsedCoordinates(raw) {
    const resp = await fetch("/api/parse-coords", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ raw }),
    });
    const data = await resp.json();
    if (!data.ok) {
      showToast(data.error);
      return false;
    }
    caseData.site.coords_lat = data.lat;
    caseData.site.coords_lon = data.lon;
    caseData.site.coords_dms = data.dms;
    caseData.site.coords_decimal = data.decimal_str;
    syncFormFromCase();
    showToast(`Coordinates set: ${data.dms}`);
    return true;
  }

  // Nearby Famous Landmarks Fetcher
  async function fetchNearbyLandmarks() {
    const lat = parseFloat(caseData.site?.coords_lat);
    const lon = parseFloat(caseData.site?.coords_lon);
    const banner = document.getElementById("nearbyStatus");
    const box = document.getElementById("nearbyResults");
    if (isNaN(lat) || isNaN(lon)) {
      banner.className = "status-banner warn";
      banner.textContent = "Please enter or extract Latitude/Longitude first (or upload a GPS photo in Step 6).";
      banner.classList.remove("hidden");
      return;
    }
    banner.className = "status-banner warn";
    banner.textContent = "Fetching address & nearby famous landmarks from OpenStreetMap...";
    banner.classList.remove("hidden");
    box.innerHTML = "";

    try {
      const resp = await fetch("/api/nearby-landmarks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lat, lon }),
      });
      const data = await resp.json();
      if (!data.ok) {
        banner.className = "status-banner warn";
        banner.textContent = data.fallback_message || "Could not auto-fetch nearby landmarks. Please type them manually in 'Nearby Famous Landmark' above.";
        return;
      }

      const addr = data.address || {};
      banner.className = "status-banner ok";
      banner.innerHTML = `Found ${data.landmarks.length} nearby landmarks! Click any landmark chip below to set as <strong>Nearby Landmark</strong> or add to <strong>Advantages</strong>. <button class="btn btn-xs" id="btnApplyOsmAddr">Auto-fill Road / Village / Pincode</button>`;
      document.getElementById("btnApplyOsmAddr").addEventListener("click", () => {
        if (addr.road && !caseData.location.road_name) caseData.location.road_name = addr.road;
        if (addr.village && !caseData.location.village) caseData.location.village = addr.village;
        if (addr.postcode && !caseData.location.pincode) caseData.location.pincode = addr.postcode;
        if (data.suggested_near_text && !caseData.location.nearby_landmark) {
          caseData.location.nearby_landmark = data.suggested_near_text;
        }
        if (data.suggested_advantage) caseData.site.advantage_2 = data.suggested_advantage;
        syncFormFromCase();
        showToast("Address & advantages updated from OSM!");
      });

      for (const lm of data.landmarks) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "lm-chip";
        chip.innerHTML = `<span>${lm.name}</span> <small>${lm.category} • ${lm.distance_text}</small>`;
        chip.title = "Click to set as Nearby Landmark (Shift+Click to append to Advantage 2)";
        chip.addEventListener("click", (ev) => {
          if (ev.shiftKey) {
            const cur = caseData.site.advantage_2 || "";
            caseData.site.advantage_2 = cur ? `${cur}; ${lm.name} (${lm.distance_text})` : `Near ${lm.name} (${lm.distance_text})`;
          } else {
            caseData.location.nearby_landmark = `Nr. ${lm.name}`;
          }
          syncFormFromCase();
          showToast(`Added: ${lm.name}`);
        });
        box.appendChild(chip);
      }
    } catch (e) {
      banner.className = "status-banner warn";
      banner.textContent = "Network error fetching nearby landmarks — please type your famous nearby landmark manually in the Address fields above.";
    }
  }

  // Image Uploads & Geo Extraction
  function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(fr.result);
      fr.onerror = reject;
      fr.readAsDataURL(file);
    });
  }

  async function uploadImageFile(file, kind, extractGeo = false) {
    const dataUrl = await readFileAsDataUrl(file);
    const resp = await fetch("/api/upload-image", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        case_id: caseData.case_id || "draft",
        kind,
        filename: file.name,
        data_url: dataUrl,
        extract_geo: extractGeo,
      }),
    });
    return resp.json();
  }

  async function handlePropertyPhotos(files) {
    if (!files || !files.length) return;
    const banner = document.getElementById("photoGeoBanner");
    banner.className = "status-banner warn";
    banner.textContent = `Processing ${files.length} photo(s) & checking EXIF / GPS Map Camera overlay...`;
    banner.classList.remove("hidden");

    let firstGeoFound = null;
    for (const file of files) {
      const res = await uploadImageFile(file, "photo", true);
      if (res.ok) {
        if (!caseData.attachments) caseData.attachments = { map_image: null, property_photos: [], jantri_image: null };
        caseData.attachments.property_photos.push({
          stored_path: res.stored_path,
          url: res.url,
          caption: "",
          geo: res.geo,
        });
        if (!firstGeoFound && res.geo?.ok) firstGeoFound = res.geo;
      }
    }
    renderAttachments();
    runAudit();

    if (firstGeoFound) {
      banner.className = "status-banner ok";
      banner.innerHTML = `Auto-detected GPS from photo (${firstGeoFound.method.toUpperCase()}): <strong>${firstGeoFound.dms}</strong>${firstGeoFound.date ? ` • Date: ${firstGeoFound.date}` : ""}. <button class="btn btn-xs" id="btnApplyPhotoGeo">Apply GPS &amp; Date to Report</button>`;
      document.getElementById("btnApplyPhotoGeo").addEventListener("click", () => {
        caseData.site.coords_lat = firstGeoFound.lat;
        caseData.site.coords_lon = firstGeoFound.lon;
        caseData.site.coords_dms = firstGeoFound.dms;
        caseData.site.coords_decimal = firstGeoFound.decimal_str;
        if (firstGeoFound.date) caseData.meta.inspection_date = firstGeoFound.date;
        if (firstGeoFound.pincode && !caseData.location.pincode) caseData.location.pincode = firstGeoFound.pincode;
        syncFormFromCase();
        showToast("GPS coordinates & inspection date applied!");
      });
    } else {
      banner.className = "status-banner warn";
      banner.textContent = "Photos attached, but no EXIF GPS or GPS Map Camera overlay was detected. You can enter coordinates manually in Step 2.";
    }
  }

  function renderAttachments() {
    const att = caseData.attachments || {};
    const grid = document.getElementById("photoGrid");
    grid.innerHTML = "";
    (att.property_photos || []).forEach((ph, idx) => {
      const card = document.createElement("div");
      card.className = "photo-card";
      const hasGeo = ph.geo && ph.geo.ok;
      card.innerHTML = `
        <img src="${ph.url || `/uploads/${encodeURIComponent(ph.stored_path)}`}" alt="Property photo" />
        <div class="photo-card-body">
          <span class="photo-badge ${hasGeo ? "geo" : "nogeo"}">
            ${hasGeo ? `GPS: ${ph.geo.lat}, ${ph.geo.lon}` : "No GPS on photo"}
          </span>
          <input type="text" placeholder="Optional caption (e.g. Front View)" value="${ph.caption || ""}" />
          <div class="photo-card-actions">
            <button class="btn btn-xs" data-act="left">←</button>
            <button class="btn btn-xs" data-act="right">→</button>
            <button class="btn btn-xs" data-act="del">Remove</button>
          </div>
        </div>
      `;
      card.querySelector("input").addEventListener("input", (e) => { ph.caption = e.target.value; });
      card.querySelector('[data-act="left"]').addEventListener("click", () => {
        if (idx > 0) {
          [att.property_photos[idx - 1], att.property_photos[idx]] = [att.property_photos[idx], att.property_photos[idx - 1]];
          renderAttachments();
        }
      });
      card.querySelector('[data-act="right"]').addEventListener("click", () => {
        if (idx < att.property_photos.length - 1) {
          [att.property_photos[idx + 1], att.property_photos[idx]] = [att.property_photos[idx], att.property_photos[idx + 1]];
          renderAttachments();
        }
      });
      card.querySelector('[data-act="del"]').addEventListener("click", () => {
        att.property_photos.splice(idx, 1);
        renderAttachments();
        runAudit();
      });
      grid.appendChild(card);
    });

    const mapBox = document.getElementById("mapPreviewBox");
    if (att.map_image?.stored_path) {
      const url = att.map_image.url || `/uploads/${encodeURIComponent(att.map_image.stored_path)}`;
      mapBox.innerHTML = `<img src="${url}" alt="Map Preview" />`;
    } else {
      mapBox.innerHTML = '<span class="tiny-note">No custom map attached yet</span>';
    }

    const janBox = document.getElementById("jantriPreviewBox");
    if (att.jantri_image?.stored_path) {
      const url = att.jantri_image.url || `/uploads/${encodeURIComponent(att.jantri_image.stored_path)}`;
      janBox.innerHTML = `<img src="${url}" alt="Jantri Preview" />`;
    } else {
      janBox.innerHTML = '<span class="tiny-note">No Jantri scan attached yet</span>';
    }
  }

  function setupDropzone(dzId, inputId, handler) {
    const dz = document.getElementById(dzId);
    const inp = document.getElementById(inputId);
    dz.addEventListener("click", () => inp.click());
    inp.addEventListener("change", () => { if (inp.files.length) handler(inp.files); inp.value = ""; });
    dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault(); dz.classList.remove("dragover");
      if (e.dataTransfer.files.length) handler(e.dataTransfer.files);
    });
  }

  async function generateAutoMap(style) {
    const lat = parseFloat(caseData.site?.coords_lat);
    const lon = parseFloat(caseData.site?.coords_lon);
    const banner = document.getElementById("mapStatusBanner");
    if (isNaN(lat) || isNaN(lon)) {
      banner.className = "status-banner warn";
      banner.textContent = "Enter coordinates in Step 2 (or upload a GPS photo) first!";
      banner.classList.remove("hidden");
      return;
    }
    banner.className = "status-banner warn";
    banner.textContent = "Generating map snapshot from satellite/street tiles...";
    banner.classList.remove("hidden");
    const resp = await fetch("/api/generate-map", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lat, lon, style, case_id: caseData.case_id || "draft" }),
    });
    const data = await resp.json();
    if (!data.ok) {
      banner.className = "status-banner err";
      banner.textContent = data.error || "Auto map failed — please upload a Google Maps screenshot manually.";
      return;
    }
    if (!caseData.attachments) caseData.attachments = {};
    caseData.attachments.map_image = { stored_path: data.stored_path, url: data.url };
    renderAttachments();
    runAudit();
    banner.className = "status-banner ok";
    banner.textContent = `Map snapshot generated (${data.dms})!`;
  }

  async function generateReport(kind = "docx") {
    showToast(kind === "pdf" ? "Generating DOCX and exporting PDF via MS Word..." : "Generating Word (.docx) report...");
    const endpoint = kind === "pdf" ? "/api/generate-pdf" : "/api/generate-docx";
    const resp = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case: caseData }),
    });
    const data = await resp.json();
    await loadCasesList();

    const box = document.getElementById("exportResult");
    box.classList.remove("hidden");
    if (data.ok) {
      box.className = "export-result";
      box.innerHTML = `
        <strong>Report Generated Successfully!</strong><br/>
        <span>Saved at: <code>${data.output_path}</code></span><br/><br/>
        <div class="btn-row">
          <a class="btn btn-primary" href="${data.download_url}" download>Download ${data.filename}</a>
          ${data.docx_url ? `<a class="btn btn-secondary" href="${data.docx_url}" download>Also Download .DOCX</a>` : ""}
        </div>
      `;
      goToStep(7);
      // Trigger automatic browser download
      const a = document.createElement("a");
      a.href = data.download_url;
      a.download = data.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      showToast("Report ready & downloaded!");
    } else {
      box.className = "status-banner warn";
      box.innerHTML = `${data.error}${data.docx_url ? ` — <a href="${data.docx_url}" download>Download .DOCX instead</a>` : ""}`;
      goToStep(7);
    }
  }

  function wirePresetsAndButtons() {
    document.getElementById("stepTabs").addEventListener("click", (e) => {
      const btn = e.target.closest(".step-tab");
      if (btn) goToStep(btn.dataset.step);
    });
    document.getElementById("btnPrevStep").addEventListener("click", () => goToStep(Math.max(1, currentStep - 1)));
    document.getElementById("btnNextStep").addEventListener("click", () => goToStep(Math.min(7, currentStep + 1)));

    document.getElementById("caseSelect").addEventListener("change", (e) => loadCaseById(e.target.value));
    document.getElementById("btnNewCase").addEventListener("click", () => {
      caseData = blankCaseTemplate();
      syncFormFromCase();
      document.getElementById("caseSelect").value = "";
      showToast("Started blank new valuation report");
    });
    document.getElementById("btnCloneCase").addEventListener("click", () => {
      caseData.case_id = "";
      caseData.title = "";
      caseData.owner = { names: "", ownership_type: "Sole Ownership", phone: "to be filled", address: "" };
      caseData.location.plot_no = "";
      caseData.location.plot_survey_label = "";
      caseData.attachments = { map_image: null, property_photos: [], jantri_image: null };
      syncFormFromCase();
      goToStep(1);
      showToast("Cloned locality & rates into a new customer report!");
    });
    document.getElementById("btnSaveCase").addEventListener("click", () => saveCaseDraft(false));
    document.getElementById("btnTopGenerate").addEventListener("click", () => generateReport("docx"));
    document.getElementById("btnSideGenerate").addEventListener("click", () => generateReport("docx"));
    document.getElementById("btnGenDocx").addEventListener("click", () => generateReport("docx"));
    document.getElementById("btnGenPdf").addEventListener("click", () => generateReport("pdf"));

    document.getElementById("btnTodayDates").addEventListener("click", () => {
      const t = todayDDMMYYYY();
      caseData.meta.valuation_date = t;
      caseData.meta.inspection_date = t;
      syncFormFromCase();
      showToast(`Dates set to ${t}`);
    });

    document.getElementById("btnParseCoords").addEventListener("click", () => {
      applyParsedCoordinates(document.getElementById("coordPasteInput").value);
    });
    document.getElementById("btnFetchNearby").addEventListener("click", fetchNearbyLandmarks);

    document.getElementById("btnCopyBoundaries").addEventListener("click", () => {
      caseData.site.boundaries_actual = { ...caseData.site.boundaries_deed };
      syncFormFromCase();
      showToast("Copied Deed boundaries to Actuals");
    });

    document.getElementById("btnFillStandardSpecs").addEventListener("click", () => {
      for (const sr of SPEC_ROWS) {
        if (!caseData.specs[sr.key]) caseData.specs[sr.key] = { gf: "", ff: "" };
        for (const fl of ["gf", "ff"]) {
          if (isTbcText(caseData.specs[sr.key][fl])) {
            caseData.specs[sr.key][fl] = sr.key.startsWith("compound") ? "As Per Site" : "Adequate";
          }
        }
      }
      syncFormFromCase();
      showToast("Filled standard descriptions for blank items");
    });

    document.getElementById("btnAutoNarrative").addEventListener("click", async () => {
      const resp = await fetch("/api/calculate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(caseData),
      });
      const data = await resp.json();
      if (data.suggested_narrative) {
        caseData.valuation.narrative_notes = data.suggested_narrative;
        syncFormFromCase();
        showToast("Auto-drafted valuation approach & salability notes!");
      }
    });

    // Presets application
    document.getElementById("presetValuer").addEventListener("change", (e) => {
      const p = presets.valuers.find((x) => x.id === e.target.value);
      if (p) { caseData.valuer = { name: p.name, reg_no: p.reg_no, place: p.place }; syncFormFromCase(); }
    });
    document.getElementById("presetBank").addEventListener("change", (e) => {
      const p = presets.banks.find((x) => x.id === e.target.value);
      if (p) {
        caseData.bank = {
          addressee: p.addressee, bank_name: p.bank_name,
          branch_name: p.branch_name, restriction_name: p.restriction_name || p.bank_name,
        };
        syncFormFromCase();
        showToast(`Applied bank: ${p.bank_name}`);
      }
    });
    document.getElementById("presetLocality").addEventListener("change", (e) => {
      const p = presets.localities.find((x) => x.id === e.target.value);
      if (p) {
        Object.assign(caseData.location, p.location || {});
        if (p.documents) Object.assign(caseData.documents, p.documents);
        if (p.building_plan) Object.assign(caseData.building, p.building_plan);
        if (p.site) Object.assign(caseData.site, p.site);
        if (p.valuation) Object.assign(caseData.valuation, p.valuation);
        syncFormFromCase();
        showToast(`Applied locality preset: ${p.label}`);
      }
    });
    document.getElementById("presetBuilding").addEventListener("change", (e) => {
      const p = presets.building_templates.find((x) => x.id === e.target.value);
      if (p) {
        Object.assign(caseData.property, p.property || {});
        Object.assign(caseData.location, p.location_flags || {});
        Object.assign(caseData.site, p.site_defaults || {});
        Object.assign(caseData.building, p.building || {});
        caseData.specs = JSON.parse(JSON.stringify(p.specs || {}));
        syncFormFromCase();
        showToast(`Applied building template: ${p.label}`);
      }
    });

    // Save custom Bank / Locality presets
    document.getElementById("btnSaveBankPreset").addEventListener("click", async () => {
      const label = `${caseData.bank.bank_name} – ${caseData.bank.branch_name}`.replace(/,$/, "");
      const resp = await fetch("/api/presets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ category: "banks", item: { label, ...caseData.bank } }),
      });
      if ((await resp.json()).ok) { await loadPresets(); showToast(`Saved Bank preset: ${label}`); }
    });
    document.getElementById("btnSaveLocalityPreset").addEventListener("click", async () => {
      const label = prompt("Name for this Locality / Society preset:", `${caseData.location.village} – ${caseData.location.society_name || caseData.location.taluka}`);
      if (!label) return;
      const item = {
        label,
        location: {
          society_name: caseData.location.society_name, survey_no: caseData.location.survey_no,
          nearby_landmark: caseData.location.nearby_landmark, road_name: caseData.location.road_name,
          village: caseData.location.village, taluka: caseData.location.taluka,
          district: caseData.location.district, district_short: caseData.location.district_short,
          pincode: caseData.location.pincode, city_town: caseData.location.city_town,
        },
        documents: {
          na_order: caseData.documents.na_order,
          construction_permission: caseData.documents.construction_permission,
        },
        building_plan: {
          plan_date_validity: caseData.building.plan_date_validity,
          plan_authority: caseData.building.plan_authority,
        },
        site: {
          class_income: caseData.site.class_income, class_urban: caseData.site.class_urban,
          local_body: caseData.site.local_body, locality_class: caseData.site.locality_class,
          surrounding_dev: caseData.site.surrounding_dev, water_supply: caseData.site.water_supply,
          sewerage: caseData.site.sewerage, advantage_1: caseData.site.advantage_1, advantage_2: caseData.site.advantage_2,
        },
        valuation: {
          jantri_land_base_rate: caseData.valuation.jantri_land_base_rate,
          jantri_land_multiplier: caseData.valuation.jantri_land_multiplier,
          jantri_bldg_rate: caseData.valuation.jantri_bldg_rate,
          adopted_land_rate: caseData.valuation.adopted_land_rate,
        },
      };
      const resp = await fetch("/api/presets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ category: "localities", item }),
      });
      if ((await resp.json()).ok) { await loadPresets(); showToast(`Saved Locality preset: ${label}`); }
    });

    // Dropzones
    setupDropzone("photoDropzone", "photoFileInput", handlePropertyPhotos);
    setupDropzone("mapDropzone", "mapFileInput", async (files) => {
      const res = await uploadImageFile(files[0], "map", false);
      if (res.ok) {
        caseData.attachments.map_image = { stored_path: res.stored_path, url: res.url };
        renderAttachments();
        runAudit();
        showToast("Google Location screenshot uploaded!");
      }
    });
    setupDropzone("jantriDropzone", "jantriFileInput", async (files) => {
      const res = await uploadImageFile(files[0], "jantri", false);
      if (res.ok) {
        caseData.attachments.jantri_image = { stored_path: res.stored_path, url: res.url };
        renderAttachments();
        runAudit();
        showToast("Jantri scan uploaded!");
      }
    });

    document.getElementById("btnAutoMapSatellite").addEventListener("click", () => generateAutoMap("hybrid"));
    document.getElementById("btnAutoMapStreet").addEventListener("click", () => generateAutoMap("street"));
  }

  async function init() {
    buildDynamicForms();
    attachInputListeners();
    wirePresetsAndButtons();
    initLeafletMap();
    await loadPresets();
    const cases = await loadCasesList();
    if (cases.length > 0) {
      await loadCaseById(cases[0].case_id);
    } else {
      caseData = blankCaseTemplate();
      syncFormFromCase();
    }
  }

  init();
})();
