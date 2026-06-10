var toRadians = window.MiFincaUtils.toRadians;
var haversineDistance = window.MiFincaUtils.haversineDistance;
var parseNumber = window.MiFincaUtils.parseNumber;

function normalizeFarm(rawFarm) {
  return {
    ...rawFarm,
    id: String(rawFarm.id || ""),
    location: typeof rawFarm.location === "string" ? rawFarm.location.trim() : "",
    latitude: parseNumber(rawFarm.latitude),
    longitude: parseNumber(rawFarm.longitude),
    aerial_map: rawFarm.aerial_map || null,
  };
}

function getTodayDateString() {
  const now = new Date();
  const localTime = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  return localTime.toISOString().slice(0, 10);
}

function uniqueOptions(options) {
  const seen = new Set();
  return options.filter((option) => {
    if (!option || !option.value || seen.has(option.value)) {
      return false;
    }
    seen.add(option.value);
    return true;
  });
}

function initCropRecordMap() {
  const dataScript = document.getElementById("crop-farms-geo-data");
  const state = document.getElementById("crop-record-form-state");
  const intakeEl = document.getElementById("crop-record-intake");
  const bodyEl = document.getElementById("crop-record-body");
  const bodySummary = document.getElementById("crop-record-summary");
  const cameraIntakeEl = document.querySelector("[data-camera-intake]");
  const cameraStepper = document.getElementById("crop-camera-stepper");
  const cameraStepButtons = cameraStepper
    ? Array.from(cameraStepper.querySelectorAll("[data-camera-step-target]"))
    : [];
  const cameraNav = document.getElementById("crop-camera-nav");
  const cameraNavPrev = cameraNav ? cameraNav.querySelector('[data-camera-nav="prev"]') : null;
  const cameraNavNext = cameraNav ? cameraNav.querySelector('[data-camera-nav="next"]') : null;
  const CAMERA_STEPS = ["photo", "location", "details"];
  let cameraPhotoTaken = false;
  const farmSelect = document.getElementById("id_farm");
  const categorySelect = document.getElementById("id_category");
  const quantityInput = document.getElementById("id_quantity");
  const quantityField = document.getElementById("crop-quantity-field");
  const sizeInput = document.getElementById("id_size");
  const sizeField = document.getElementById("crop-size-field");
  const dateInput = document.getElementById("id_planting_date");
  const locationInput = document.getElementById("id_location_detail");
  const locationSelect = document.getElementById("crop-location-select");
  const locationCustom = document.getElementById("crop-location-custom");
  const locationLabel = document.getElementById("crop-location-label");
  const locationHelp = document.getElementById("crop-location-help");
  const categoryHelp = document.getElementById("crop-category-help");
  const quantityHelp = document.getElementById("crop-quantity-help");
  const advancedSummary = document.getElementById("crop-advanced-summary");
  const cropNameLabel = document.getElementById("crop-name-label");
  const cropNameHelp = document.getElementById("crop-name-help");
  const areaColorRow = document.getElementById("crop-area-color-row");
  const detectAerialRow = document.getElementById("crop-detect-aerial-row");
  const detectAerialBtn = document.getElementById("crop-detect-aerial");
  const detectAerialState = document.getElementById("crop-detect-aerial-state");
  const modeInputs = Array.from(
    document.querySelectorAll('input[name="record_mode"]')
  );
  const mapEl = document.getElementById("crop-record-map");
  const latitudeInput = document.getElementById("id_latitude");
  const longitudeInput = document.getElementById("id_longitude");
  const pointOutput = document.getElementById("crop-record-point");
  const emptyOutput = document.getElementById("crop-record-map-empty");
  const useCurrentLocationButton = document.getElementById("crop-use-current-location");
  const startButton = document.getElementById("crop-record-start");
  const intakeStatus = document.getElementById("crop-record-intake-status");

  if (
    !dataScript ||
    !farmSelect ||
    !locationInput ||
    !locationSelect ||
    !locationCustom ||
    !modeInputs.length
  ) {
    return;
  }

  let rawFarms = [];
  try {
    rawFarms = JSON.parse(dataScript.textContent || "[]");
  } catch (error) {
    rawFarms = [];
  }

  const farms = Array.isArray(rawFarms) ? rawFarms.map(normalizeFarm) : [];
  const farmById = new Map(farms.map((farm) => [farm.id, farm]));
  const farmsWithCoords = farms.filter(
    (farm) => farm.latitude !== null && farm.longitude !== null
  );

  const keepSelection = state && state.dataset.keepSelection === "1";
  const autoDateOnReveal = state && state.dataset.autoDateOnReveal === "1";
  const forceExpanded = state && state.dataset.forceExpanded === "1";

  const defaultLat = 9.7489;
  const defaultLon = -83.7534;
  const tileMaxNativeZoom = 19;
  const maxZoom = 24;
  const fallbackFocusZoom = tileMaxNativeZoom - 1;
  const aerialFocusZoom = tileMaxNativeZoom - 1;
  // Zoom al máximo para el paso de ubicación del modo Cámara.
  const cameraLocationZoom = 20;
  let cameraLocated = false;
  let cameraPhotoUrl = "";
  const hasMap =
    Boolean(mapEl) &&
    Boolean(latitudeInput) &&
    Boolean(longitudeInput) &&
    Boolean(window.L);

  let map = null;
  let farmLayer = null;
  let farmAerial = null;
  let pointMarker = null;
  let selectedFarmId = String(farmSelect.value || "");
  let hasShownBody = !bodyEl || !bodyEl.hidden;
  let bodyUnlocked = forceExpanded;
  let cameraStep = forceExpanded ? "details" : "photo";

  if (hasMap) {
    map = L.map(mapEl, {
      zoomControl: false,
      maxZoom,
      zoomSnap: 0.5,
      zoomDelta: 0.5,
    }).setView([defaultLat, defaultLon], 7);
    if (window.bindLeafletStickyClearance) {
      window.bindLeafletStickyClearance(map);
    }

    const streetLayer = L.tileLayer(
      "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
      {
        maxZoom,
        maxNativeZoom: tileMaxNativeZoom,
        attribution: "&copy; OpenStreetMap contributors",
      }
    );
    const satelliteLayer = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      {
        maxZoom,
        maxNativeZoom: tileMaxNativeZoom,
        attribution: "Tiles &copy; Esri",
      }
    );
    satelliteLayer.addTo(map);
    L.control.zoom({ position: "bottomleft" }).addTo(map);
    L.control
      .layers(
        {
          Calles: streetLayer,
          Satelital: satelliteLayer,
        },
        {},
        { position: "bottomright" }
      )
      .addTo(map);
  }

  function getSelectedMode() {
    const selectedInput = modeInputs.find((input) => input.checked);
    return selectedInput ? selectedInput.value : "";
  }

  function isCameraMode(mode) {
    return mode === "camara";
  }

  function isIndividualMode(mode) {
    return mode === "planta_unica" || mode === "arbol_individual";
  }

  function getSelectedCategory() {
    const mode = getSelectedMode();
    if (mode === "planta_unica") {
      return "planta";
    }
    if (mode === "arbol_individual") {
      return "arbol";
    }
    if (mode === "plantacion") {
      return "cultivo";
    }
    return categorySelect ? String(categorySelect.value || (mode === "camara" ? "planta" : "")) : "";
  }

  function isIndividualContext(mode = getSelectedMode()) {
    if (isCameraMode(mode)) {
      const category = getSelectedCategory();
      return category === "planta" || category === "arbol";
    }
    return isIndividualMode(mode);
  }

  function updateCameraStepper() {
    if (cameraStepper) {
      const isCamera = isCameraMode(getSelectedMode());
      cameraStepper.hidden = !isCamera;
      cameraStepButtons.forEach((button) => {
        const active = button.dataset.cameraStepTarget === cameraStep;
        button.classList.toggle("is-active", active);
        if (active) {
          button.setAttribute("aria-current", "step");
        } else {
          button.removeAttribute("aria-current");
        }
      });
    }
    updateCameraNav();
  }

  function updateCameraNav() {
    if (!cameraNav) {
      return;
    }
    const isCamera = isCameraMode(getSelectedMode());
    cameraNav.hidden = !isCamera;
    if (cameraNavPrev) {
      cameraNavPrev.hidden = !isCamera || cameraStep === "photo";
    }
    if (cameraNavNext) {
      cameraNavNext.hidden = !isCamera || cameraStep === "details";
      // En el paso de foto hay que tener una foto antes de avanzar.
      cameraNavNext.disabled = cameraStep === "photo" && !cameraPhotoTaken;
    }
  }

  function moveCameraStep(delta) {
    const idx = CAMERA_STEPS.indexOf(cameraStep);
    const target = CAMERA_STEPS[Math.min(CAMERA_STEPS.length - 1, Math.max(0, idx + delta))];
    setCameraStep(target, true);
    if (target === "location" && !String(farmSelect.value || "").trim()) {
      setIntakeStatus("Selecciona la finca o usa tu ubicacion actual para continuar.");
    }
  }

  function setCameraStep(step, shouldScroll = false) {
    if (!isCameraMode(getSelectedMode())) {
      return;
    }
    cameraStep = ["photo", "location", "details"].includes(step) ? step : "photo";
    bodyUnlocked = cameraStep === "details";
    refreshVisibleState();

    if (cameraStep === "location") {
      prepCameraLocation();
    }

    if (!shouldScroll) {
      return;
    }
    const target =
      cameraStep === "photo" ? cameraIntakeEl : cameraStep === "location" ? intakeEl : bodyEl;
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  // Paso de ubicación del modo Cámara: solo el mapa, con la ubicación exacta del
  // dispositivo por defecto y zoom al máximo.
  function prepCameraLocation() {
    // Etiqueta de ubicación por defecto para que el formulario valide.
    if (locationInput) {
      locationInput.value = "Punto exacto marcado en mapa";
      locationInput.dataset.source = "preset";
    }
    if (locationSelect) {
      try { locationSelect.value = "Punto exacto marcado en mapa"; } catch (e) { /* sin esa opción aún */ }
    }
    updateBodySummary();
    if (cameraLocated || !navigator.geolocation || !map) {
      return;
    }
    setIntakeStatus("Ubicando tu dispositivo...");
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const lat = position.coords.latitude;
        const lon = position.coords.longitude;
        setPoint(lat, lon);
        map.setView([lat, lon], cameraLocationZoom);
        cameraLocated = true;
        setIntakeStatus("");
        updateBodySummary();
      },
      () => {
        setIntakeStatus("No pude leer tu ubicación; toca el mapa para marcar el punto.", true);
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 60000 }
    );
  }

  function getCategoryContext() {
    const category = getSelectedCategory();
    if (category === "arbol") {
      return {
        summaryLabel: "Arbol individual",
        label: "Arbol",
        summary: "Mas detalles agronomicos del arbol",
        help: "Por defecto usamos Cafe para el arbol, pero puedes ajustarlo segun la especie o cultivo.",
      };
    }
    if (category === "planta") {
      return {
        summaryLabel: "Planta unica",
        label: "Planta",
        summary: "Mas detalles agronomicos de la planta",
        help: "Por defecto usamos Cafe para la planta, pero puedes ajustarlo segun la especie o cultivo.",
      };
    }
    return {
      summaryLabel: "Plantacion",
      label: "Cultivo",
      summary: "Mas detalles agronomicos del cultivo",
      help: "Por defecto usamos Cafe, pero puedes ajustarlo cuando se abran otros cultivos.",
    };
  }

  function updateAgronomyContext() {
    const context = getCategoryContext();
    if (advancedSummary) {
      advancedSummary.textContent = context.summary;
    }
    if (cropNameLabel) {
      cropNameLabel.textContent = `${context.label}:`;
    }
    if (cropNameHelp) {
      cropNameHelp.textContent = context.help;
    }
  }

  function setIntakeStatus(message, isError = false) {
    if (!intakeStatus) {
      return;
    }
    intakeStatus.textContent = message || "";
    intakeStatus.dataset.state = isError ? "error" : "default";
  }

  function setBodyDisabled(isDisabled) {
    if (!bodyEl) {
      return;
    }
    bodyEl.querySelectorAll("input, select, textarea, button").forEach((field) => {
      if (field.type === "hidden") {
        field.disabled = isDisabled;
        return;
      }
      if (field.id === "plant-camera-input") {
        field.disabled = isDisabled;
        return;
      }
      field.disabled = isDisabled;
    });
  }

  function updateBodySummary() {
    if (!bodySummary) {
      return;
    }
    const farmOption = farmSelect.options[farmSelect.selectedIndex];
    const farmName = farmOption && farmOption.value ? farmOption.textContent.trim() : "";
    const locationName = String(locationInput.value || "").trim();
    const categoryContext = getCategoryContext();
    const categoryName = categoryContext.summaryLabel || "";
    if (!farmName && !locationName && !categoryName) {
      bodySummary.hidden = true;
      bodySummary.textContent = "";
      return;
    }
    const parts = [];
    if (categoryName) {
      parts.push(`Tipo: ${categoryName}`);
    }
    if (farmName) {
      parts.push(`Finca: ${farmName}`);
    }
    if (locationName) {
      parts.push(`Ubicacion: ${locationName}`);
    }
    bodySummary.hidden = false;
    bodySummary.textContent = parts.join(" · ");
  }

  function setEmptyMessage(message) {
    if (!emptyOutput) {
      return;
    }
    if (message) {
      emptyOutput.hidden = false;
      emptyOutput.textContent = message;
      return;
    }
    emptyOutput.hidden = true;
  }

  function setPointLabel(lat, lon) {
    if (!pointOutput) {
      return;
    }
    if (lat === null || lon === null) {
      pointOutput.textContent = "Punto seleccionado: -";
      return;
    }
    pointOutput.textContent = `Punto seleccionado: ${lat.toFixed(6)}, ${lon.toFixed(6)}`;
  }

  function clearPoint() {
    if (!map || !latitudeInput || !longitudeInput) {
      return;
    }
    if (pointMarker) {
      map.removeLayer(pointMarker);
      pointMarker = null;
    }
    latitudeInput.value = "";
    longitudeInput.value = "";
    setPointLabel(null, null);
  }

  function farmHasUsableAerial(farm) {
    const aerial = farm && farm.aerial_map;
    return Boolean(
      aerial &&
      aerial.image_url &&
      ((Array.isArray(aerial.bounds) && aerial.bounds.length === 2) ||
        (Array.isArray(aerial.anchors) && aerial.anchors.length === 3))
    );
  }

  function focusZoomForFarm(farm) {
    return farmHasUsableAerial(farm) ? aerialFocusZoom : fallbackFocusZoom;
  }

  // Marcador con la foto tomada (modo cámara) en vez del pin azul por defecto.
  function makePointPhotoIcon() {
    if (!cameraPhotoUrl || typeof L === "undefined") {
      return null;
    }
    const safe = String(cameraPhotoUrl).replace(/'/g, "%27");
    return L.divIcon({
      className: "plant-marker-icon plant-marker-icon--photo crop-point-photo",
      html: '<span class="plant-marker-photo" style="background-image:url(\'' + safe + '\')"></span>',
      iconSize: [46, 46],
      iconAnchor: [23, 23],
    });
  }

  function setPoint(lat, lon, shouldCenter = false) {
    if (!map || !latitudeInput || !longitudeInput) {
      return;
    }
    latitudeInput.value = lat.toFixed(6);
    longitudeInput.value = lon.toFixed(6);
    const photoIcon = makePointPhotoIcon();
    if (!pointMarker) {
      pointMarker = (photoIcon ? L.marker([lat, lon], { icon: photoIcon }) : L.marker([lat, lon])).addTo(map);
    } else {
      pointMarker.setLatLng([lat, lon]);
      if (photoIcon) pointMarker.setIcon(photoIcon);
    }
    setPointLabel(lat, lon);
    if (shouldCenter) {
      map.setView([lat, lon], focusZoomForFarm(getCurrentFarm()));
    }
  }

  function clearFarmLayer() {
    if (!map) {
      return;
    }
    if (farmLayer) {
      map.removeLayer(farmLayer);
      farmLayer = null;
    }
    if (farmAerial) {
      farmAerial.remove();
      farmAerial = null;
    }
  }

  function renderFarm(farm) {
    if (!map) {
      return;
    }

    clearFarmLayer();
    setEmptyMessage("");

    if (!farm) {
      map.setView([defaultLat, defaultLon], 7);
      setEmptyMessage("Selecciona una finca para mostrar su referencia en el mapa.");
      return;
    }

    let aerialBounds = null;
    if (farm.aerial_map && window.MiFincaUtils && window.MiFincaUtils.addAerialOverlay) {
      farmAerial = window.MiFincaUtils.addAerialOverlay(map, farm.aerial_map, { opacity: 1 });
      if (
        farmAerial &&
        farmAerial.bounds &&
        farmAerial.bounds.isValid &&
        farmAerial.bounds.isValid()
      ) {
        aerialBounds = farmAerial.bounds;
      }
    }

    const geometry = farm.area_polygon;
    if (geometry && geometry.type && geometry.coordinates) {
      farmLayer = L.geoJSON(geometry, {
        style: {
          color: "#9ccc3c",
          weight: 2,
          fillColor: "#9ccc3c",
          fillOpacity: 0.2,
        },
      }).addTo(map);
      if (farmLayer.getBounds) {
        const bounds = farmLayer.getBounds();
        if (bounds.isValid()) {
          map.fitBounds(bounds, { padding: [24, 24], maxZoom: focusZoomForFarm(farm) });
          return;
        }
      }
    }

    if (aerialBounds) {
      map.fitBounds(aerialBounds, { padding: [24, 24], maxZoom: focusZoomForFarm(farm) });
      return;
    }

    if (farm.latitude !== null && farm.longitude !== null) {
      map.setView([farm.latitude, farm.longitude], focusZoomForFarm(farm));
      return;
    }

    map.setView([defaultLat, defaultLon], 7);
    setEmptyMessage("Esta finca no tiene coordenadas para mostrar referencia.");
  }

  function getCurrentFarm() {
    const farmId = String(farmSelect.value || "").trim();
    if (!farmId) {
      return null;
    }
    return farmById.get(farmId) || null;
  }

  function getLocationOptions(mode, farm) {
    const farmLocation = farm && farm.location ? farm.location : "";
    if (isIndividualContext(mode)) {
      return uniqueOptions([
        { value: "Punto exacto marcado en mapa", label: "Punto exacto marcado en mapa" },
        farmLocation ? { value: farmLocation, label: farmLocation } : null,
        { value: "Entrada", label: "Entrada" },
        { value: "Camino principal", label: "Camino principal" },
        { value: "Borde de la finca", label: "Borde de la finca" },
        { value: "__custom__", label: "Otra ubicacion" },
      ]);
    }

    return uniqueOptions([
      farmLocation
        ? { value: farmLocation, label: farmLocation }
        : { value: "Area general de la finca", label: "Area general de la finca" },
      { value: "Lote principal", label: "Lote principal" },
      { value: "Bloque de siembra", label: "Bloque de siembra" },
      { value: "Sector norte", label: "Sector norte" },
      { value: "Sector sur", label: "Sector sur" },
      { value: "__custom__", label: "Otra ubicacion" },
    ]);
  }

  function updateLocationCopy(mode) {
    if (!locationLabel || !locationHelp) {
      return;
    }
    if (mode === "camara") {
      const category = getSelectedCategory();
      if (category === "arbol") {
        locationLabel.textContent = "Ubicacion del arbol";
        locationHelp.textContent =
          "Selecciona una referencia y usa el mapa para marcar el arbol exacto.";
        return;
      }
      if (category === "cultivo") {
        locationLabel.textContent = "Ubicacion de la plantacion";
        locationHelp.textContent =
          "Selecciona el lote o sector donde quedo registrada la plantacion.";
        return;
      }
      locationLabel.textContent = "Ubicacion de la planta";
      locationHelp.textContent =
        "Selecciona una referencia y usa el mapa para marcar la planta exacta.";
      return;
    }
    if (mode === "planta_unica") {
      locationLabel.textContent = "Ubicacion de la planta";
      locationHelp.textContent =
        "Selecciona una referencia y usa el mapa para marcar la planta exacta.";
      return;
    }
    if (mode === "arbol_individual") {
      locationLabel.textContent = "Ubicacion del arbol";
      locationHelp.textContent =
        "Selecciona una referencia y usa el mapa para marcar el arbol exacto.";
      return;
    }
    locationLabel.textContent = "Ubicacion de la plantacion";
    locationHelp.textContent =
      "Selecciona el lote o sector donde quedo registrada la plantacion.";
  }

  function syncLocationField(forceDefault = false) {
    const mode = getSelectedMode();
    if (!mode) {
      locationSelect.innerHTML = "";
      locationCustom.hidden = true;
      return;
    }

    updateLocationCopy(mode);

    const options = getLocationOptions(mode, getCurrentFarm());
    const currentValue = String(locationInput.value || "").trim();
    const currentSource = locationInput.dataset.source || "";
    const availableValues = new Set(options.map((option) => option.value));

    locationSelect.innerHTML = "";
    options.forEach((option) => {
      const optionEl = document.createElement("option");
      optionEl.value = option.value;
      optionEl.textContent = option.label;
      locationSelect.appendChild(optionEl);
    });

    let selectedValue = "";
    let customValue = "";

    if (!forceDefault && currentValue && availableValues.has(currentValue)) {
      selectedValue = currentValue;
      locationInput.dataset.source = "preset";
    } else if (!forceDefault && currentValue && currentSource === "custom") {
      selectedValue = "__custom__";
      customValue = currentValue;
      locationInput.dataset.source = "custom";
    } else if (!forceDefault && currentValue && !currentSource) {
      selectedValue = "__custom__";
      customValue = currentValue;
      locationInput.dataset.source = "custom";
    } else if (options.length) {
      selectedValue = options[0].value;
      locationInput.dataset.source = "preset";
    }

    locationSelect.value = selectedValue;

    if (selectedValue === "__custom__") {
      locationCustom.hidden = false;
      locationCustom.value = customValue;
      locationInput.value = customValue.trim();
      locationInput.dataset.source = "custom";
      return;
    }

    locationCustom.hidden = true;
    locationCustom.value = "";
    locationInput.value = selectedValue;
    locationInput.dataset.source = "preset";
  }

  function syncModeFields() {
    const mode = getSelectedMode();
    if (!mode) {
      if (categoryHelp) {
        categoryHelp.hidden = true;
      }
      if (quantityHelp) {
        quantityHelp.hidden = true;
      }
      updateAgronomyContext();
      return;
    }

    const individual = isIndividualContext(mode);
    if (categorySelect) {
      categorySelect.value = getSelectedCategory() || "planta";
    }

    if (quantityInput) {
      if (individual) {
        if (quantityInput.value && quantityInput.value !== "1") {
          quantityInput.dataset.previousValue = quantityInput.value;
        }
        quantityInput.value = "1";
        quantityInput.readOnly = true;
      } else {
        const previousQuantity = quantityInput.dataset.previousValue || "";
        if (quantityInput.value === "1" && previousQuantity) {
          quantityInput.value = previousQuantity;
        }
        quantityInput.readOnly = false;
      }
    }

    if (quantityField) {
      quantityField.hidden = false;
    }

    if (sizeInput && sizeField) {
      if (individual) {
        if (sizeInput.value) {
          sizeInput.dataset.previousValue = sizeInput.value;
        }
        sizeInput.value = "";
        sizeField.hidden = true;
      } else {
        const previousSize = sizeInput.dataset.previousValue || "";
        if (!sizeInput.value && previousSize) {
          sizeInput.value = previousSize;
        }
        sizeField.hidden = false;
      }
    }

    if (categoryHelp) {
      categoryHelp.hidden = true;
    }
    if (quantityHelp) {
      quantityHelp.hidden = !individual;
      if (individual) {
        quantityHelp.textContent =
          mode === "camara"
            ? "Para planta o arbol detectado la cantidad se fija en 1."
            : mode === "planta_unica"
            ? "Para planta unica la cantidad se fija en 1."
            : "Para arbol individual la cantidad se fija en 1.";
      }
    }
    updateAgronomyContext();
  }

  function refreshVisibleState() {
    const mode = getSelectedMode();
    const hasMode = Boolean(mode);
    const isCamera = isCameraMode(mode);
    if (isCamera && !["photo", "location", "details"].includes(cameraStep)) {
      cameraStep = "photo";
    }
    const canShowBody = hasMode && (isCamera ? cameraStep === "details" : bodyUnlocked);

    updateCameraStepper();

    if (cameraIntakeEl) {
      cameraIntakeEl.hidden = !(isCamera && cameraStep === "photo");
    }

    if (intakeEl) {
      intakeEl.hidden = !hasMode || (isCamera && cameraStep !== "location");
      // En modo cámara, la ubicación se reduce a solo el mapa.
      intakeEl.classList.toggle("crop-record-intake--camera", isCamera);
    }

    if (bodyEl) {
      bodyEl.hidden = !canShowBody;
    }
    setBodyDisabled(!canShowBody);

    if (!hasMode) {
      bodyUnlocked = forceExpanded;
      cameraStep = forceExpanded ? "details" : "photo";
      return;
    }

    if (autoDateOnReveal && canShowBody && !hasShownBody && dateInput) {
      dateInput.value = getTodayDateString();
    }
    if (canShowBody) {
      hasShownBody = true;
    }

    syncModeFields();
    syncLocationField(locationInput.dataset.source !== "custom");
    renderFarm(getCurrentFarm());
    updateBodySummary();
    updateAreaControls();

    if (map && hasMode && (!isCamera || cameraStep === "location")) {
      window.setTimeout(() => {
        map.invalidateSize();
      }, 0);
    }
  }

  locationSelect.addEventListener("change", () => {
    if (locationSelect.value === "__custom__") {
      locationCustom.hidden = false;
      locationCustom.focus();
      locationInput.value = locationCustom.value.trim();
      locationInput.dataset.source = "custom";
      updateBodySummary();
      return;
    }
    locationCustom.hidden = true;
    locationCustom.value = "";
    locationInput.value = locationSelect.value;
    locationInput.dataset.source = "preset";
    updateBodySummary();
  });

  locationCustom.addEventListener("input", () => {
    if (locationSelect.value !== "__custom__") {
      locationSelect.value = "__custom__";
    }
    locationInput.value = locationCustom.value.trim();
    locationInput.dataset.source = "custom";
    updateBodySummary();
  });

  if (categorySelect) {
    categorySelect.addEventListener("change", () => {
      if (getSelectedMode()) {
        categorySelect.value = getSelectedCategory();
        syncModeFields();
        syncLocationField(locationInput.dataset.source !== "custom");
        updateAgronomyContext();
        updateBodySummary();
        return;
      }
      categorySelect.dataset.previousValue = categorySelect.value;
      updateAgronomyContext();
      updateBodySummary();
    });
  }

  if (quantityInput) {
    quantityInput.addEventListener("input", () => {
      if (isIndividualContext(getSelectedMode())) {
        quantityInput.value = "1";
        return;
      }
      quantityInput.dataset.previousValue = quantityInput.value;
    });
  }

  modeInputs.forEach((input) => {
    input.addEventListener("change", () => {
      if (!forceExpanded) {
        bodyUnlocked = false;
      }
      if (input.checked && input.value === "camara") {
        cameraStep = "photo";
      }
      refreshVisibleState();
    });
  });

  cameraStepButtons.forEach((button) => {
    button.addEventListener("click", () => {
      const step = button.dataset.cameraStepTarget || "photo";
      setCameraStep(step, true);
      if (step === "location" && !String(farmSelect.value || "").trim()) {
        setIntakeStatus("Selecciona la finca o usa tu ubicacion actual para continuar.");
      }
      if (step === "details" && !String(farmSelect.value || "").trim()) {
        setIntakeStatus("Puedes revisar detalles, pero falta elegir la finca antes de guardar.", true);
      }
    });
  });

  if (cameraNavPrev) {
    cameraNavPrev.addEventListener("click", () => moveCameraStep(-1));
  }
  if (cameraNavNext) {
    cameraNavNext.addEventListener("click", () => moveCameraStep(1));
  }

  document.addEventListener("mifinca:camera-photo-picked", (event) => {
    cameraPhotoTaken = true;
    const url = event.detail && event.detail.photoUrl;
    if (url) {
      cameraPhotoUrl = url;
      // Si ya hay un punto marcado, cambia su pin por la foto.
      if (pointMarker) {
        const icon = makePointPhotoIcon();
        if (icon) pointMarker.setIcon(icon);
      }
    }
    updateCameraNav();
  });

  // Tras analizar NO avanzamos: el usuario ve el nombre en el paso de foto y
  // decide continuar con el botón "Adelante".
  document.addEventListener("mifinca:camera-analysis-complete", (event) => {
    if (!isCameraMode(getSelectedMode())) {
      return;
    }
    cameraPhotoTaken = true;
    updateCameraNav();
  });

  farmSelect.addEventListener("change", () => {
    const farmId = String(farmSelect.value || "").trim();
    const farmChanged = farmId !== selectedFarmId;
    selectedFarmId = farmId;
    renderFarm(getCurrentFarm());
    syncLocationField(locationInput.dataset.source !== "custom");
    updateBodySummary();
    if (farmChanged) {
      clearPoint();
      clearMatas();
      setDetectState("");
    }
    updateAreaControls();
  });

  // --- Editor de matas (puntos) para modo plantación --------------------
  const pointsInput = document.getElementById("id_points_json");
  const hiddenColorInput = document.getElementById("id_area_color");
  const colorInput = document.getElementById("crop-area-color");
  const AREA_PAD_DEG = 0.000009; // ~1 m
  let cropPoints = []; // [{lat, lon, marker}]
  let areaRect = null;

  function areaColor() {
    return (colorInput && colorInput.value) || (hiddenColorInput && hiddenColorInput.value) || "#4caf50";
  }

  function makeMataIcon() {
    return L.divIcon({
      className: "",
      html:
        '<div style="width:12px;height:12px;background:' +
        areaColor() +
        ';border:2px solid #fff;border-radius:50%;box-shadow:0 1px 4px rgba(0,0,0,.4);cursor:pointer;"></div>',
      iconSize: [12, 12],
      iconAnchor: [6, 6],
    });
  }

  function syncPointsInput() {
    if (pointsInput) {
      pointsInput.value = JSON.stringify(
        cropPoints.map((p) => ({ lat: p.lat, lon: p.lon }))
      );
    }
  }

  function updateAreaRect() {
    if (!map) return;
    if (areaRect) {
      map.removeLayer(areaRect);
      areaRect = null;
    }
    if (cropPoints.length === 0) {
      if (latitudeInput) latitudeInput.value = "";
      if (longitudeInput) longitudeInput.value = "";
      setPointLabel(null, null);
      return;
    }
    const lats = cropPoints.map((p) => p.lat);
    const lons = cropPoints.map((p) => p.lon);
    const pad = AREA_PAD_DEG;
    const bounds = [
      [Math.min.apply(null, lats) - pad, Math.min.apply(null, lons) - pad],
      [Math.max.apply(null, lats) + pad, Math.max.apply(null, lons) + pad],
    ];
    areaRect = L.rectangle(bounds, {
      color: areaColor(),
      weight: 2,
      fillColor: areaColor(),
      fillOpacity: 0.2,
    }).addTo(map);
    const cLat = lats.reduce((a, b) => a + b, 0) / lats.length;
    const cLon = lons.reduce((a, b) => a + b, 0) / lons.length;
    if (latitudeInput) latitudeInput.value = cLat.toFixed(6);
    if (longitudeInput) longitudeInput.value = cLon.toFixed(6);
    setPointLabel(cLat, cLon);
  }

  function addMata(lat, lon) {
    if (!map) return;
    const marker = L.marker([lat, lon], { icon: makeMataIcon() }).addTo(map);
    const entry = { lat: Number(lat), lon: Number(lon), marker };
    marker.on("click", (e) => {
      if (e && e.originalEvent && L.DomEvent) {
        L.DomEvent.stopPropagation(e.originalEvent);
      }
      removeMata(entry);
    });
    cropPoints.push(entry);
    syncPointsInput();
    updateAreaRect();
  }

  function removeMata(entry) {
    const idx = cropPoints.indexOf(entry);
    if (idx === -1) return;
    map.removeLayer(entry.marker);
    cropPoints.splice(idx, 1);
    syncPointsInput();
    updateAreaRect();
  }

  function clearMatas() {
    cropPoints.forEach((p) => map.removeLayer(p.marker));
    cropPoints = [];
    syncPointsInput();
    updateAreaRect();
  }

  function isPlantacionMode(mode) {
    return mode === "plantacion";
  }

  // Muestra el color del área y el botón de detección aérea SOLO en plantación.
  function updateAreaControls() {
    const isPlantacion = isPlantacionMode(getSelectedMode());
    if (areaColorRow) areaColorRow.hidden = !isPlantacion;
    const farm = getCurrentFarm();
    const canDetect = isPlantacion && farmHasUsableAerial(farm);
    if (detectAerialRow) detectAerialRow.hidden = !canDetect;
  }

  function detectCsrf() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : "";
  }

  let detectRunId = null;
  let detectPollTimer = null;

  function setDetectState(msg) {
    if (detectAerialState) detectAerialState.textContent = msg || "";
  }

  function pollDetection(baseUrl) {
    fetch(baseUrl + detectRunId + "/", { headers: { "X-CSRFToken": detectCsrf() } })
      .then((r) => r.json())
      .then((data) => {
        if (!data || !data.ok) {
          setDetectState("Error consultando la detección.");
          if (detectAerialBtn) detectAerialBtn.disabled = false;
          return;
        }
        if (data.status === "ready") {
          const res = data.result || {};
          const pts = (res.detected_points || []).concat(res.predicted_points || []);
          clearMatas();
          pts.forEach((p) => {
            const lat = Number(p.lat);
            const lon = Number(p.lon);
            if (Number.isFinite(lat) && Number.isFinite(lon)) addMata(lat, lon);
          });
          if (res.ai && res.ai.crop_name) {
            const nameInput = document.getElementById("id_crop_name");
            if (nameInput && (!nameInput.value || nameInput.value === "Cafe")) {
              nameInput.value = res.ai.crop_name;
            }
          }
          let note = pts.length + " matas detectadas. ¿Está bien? Ajustá y continuá con detalles.";
          if (!res.has_projection) {
            note = "Ortomosaico sin georreferencia: marcá las matas a mano.";
          } else if (!pts.length) {
            note = "No se detectaron matas. Marcalas a mano en el mapa.";
          }
          setDetectState(note);
          if (detectAerialBtn) detectAerialBtn.disabled = false;
          return;
        }
        if (data.status === "failed") {
          setDetectState("Falló: " + (data.error || "error"));
          if (detectAerialBtn) detectAerialBtn.disabled = false;
          return;
        }
        setDetectState("Analizando ortomosaico…");
        detectPollTimer = setTimeout(() => pollDetection(baseUrl), 1800);
      })
      .catch(() => {
        setDetectState("Error de red.");
        if (detectAerialBtn) detectAerialBtn.disabled = false;
      });
  }

  if (detectAerialBtn) {
    detectAerialBtn.addEventListener("click", () => {
      const farm = getCurrentFarm();
      if (!farm || !farm.id) {
        setDetectState("Elegí una finca primero.");
        return;
      }
      const baseUrl = "/api/v1/fincas/" + farm.id + "/detectar-cultivos/";
      detectAerialBtn.disabled = true;
      setDetectState("Iniciando…");
      fetch(baseUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": detectCsrf() },
      })
        .then((r) => r.json())
        .then((data) => {
          if (!data || !data.ok) {
            setDetectState((data && data.error) || "No se pudo iniciar.");
            detectAerialBtn.disabled = false;
            return;
          }
          detectRunId = data.run_id;
          setDetectState("Analizando ortomosaico…");
          pollDetection(baseUrl);
        })
        .catch(() => {
          setDetectState("Error de red.");
          detectAerialBtn.disabled = false;
        });
    });
  }

  // Sincroniza el color visible con el oculto y recolorea matas/área.
  if (colorInput) {
    if (hiddenColorInput && hiddenColorInput.value) {
      colorInput.value = hiddenColorInput.value;
    }
    colorInput.addEventListener("input", () => {
      if (hiddenColorInput) hiddenColorInput.value = colorInput.value;
      cropPoints.forEach((p) => p.marker.setIcon(makeMataIcon()));
      updateAreaRect();
    });
    if (hiddenColorInput && !hiddenColorInput.value) {
      hiddenColorInput.value = colorInput.value;
    }
  }

  // Cargar matas existentes al editar.
  if (map && pointsInput && pointsInput.value) {
    try {
      const arr = JSON.parse(pointsInput.value);
      if (Array.isArray(arr)) {
        arr.forEach((p) => {
          const lat = Number(p.lat);
          const lon = Number(p.lon);
          if (Number.isFinite(lat) && Number.isFinite(lon)) addMata(lat, lon);
        });
      }
    } catch (e) {
      /* ignore */
    }
  }

  if (map) {
    map.on("click", (event) => {
      const mode = getSelectedMode();
      if (!mode) {
        return;
      }
      const lat = event.latlng.lat;
      const lon = event.latlng.lng;
      if (isPlantacionMode(mode)) {
        addMata(lat, lon);
        locationSelect.value = "Área marcada en mapa";
        locationCustom.hidden = true;
        locationCustom.value = "";
        locationInput.value = "Área marcada en mapa";
        locationInput.dataset.source = "preset";
        updateBodySummary();
        return;
      }
      setPoint(lat, lon);
      if (isIndividualContext(getSelectedMode())) {
        locationSelect.value = "Punto exacto marcado en mapa";
        locationCustom.hidden = true;
        locationCustom.value = "";
        locationInput.value = "Punto exacto marcado en mapa";
        locationInput.dataset.source = "preset";
      }
      updateBodySummary();
    });
  }

  function resolveNearestFarmFromPosition(position) {
    const lat = position.coords.latitude;
    const lon = position.coords.longitude;
    let nearest = null;
    let nearestDistance = Infinity;

    farmsWithCoords.forEach((farm) => {
      const distance = haversineDistance(lat, lon, farm.latitude, farm.longitude);
      if (distance < nearestDistance) {
        nearestDistance = distance;
        nearest = farm;
      }
    });

    if (!nearest) {
      setIntakeStatus("No pude sugerir una finca cercana con esa ubicacion.", true);
      return;
    }

    farmSelect.value = nearest.id;
    farmSelect.dispatchEvent(new Event("change", { bubbles: true }));
    setPoint(lat, lon, true);
    setIntakeStatus(`Ubicacion detectada. Sugerimos la finca ${nearest.name}.`);
  }

  if (useCurrentLocationButton) {
    useCurrentLocationButton.addEventListener("click", () => {
      if (!navigator.geolocation || !farmsWithCoords.length) {
        setIntakeStatus("Este dispositivo no permite geolocalizacion o no hay fincas con coordenadas.", true);
        return;
      }

      setIntakeStatus("Buscando tu ubicacion...");
      navigator.geolocation.getCurrentPosition(
        (position) => {
          resolveNearestFarmFromPosition(position);
        },
        () => {
          setIntakeStatus("No pude leer tu ubicacion. Puedes elegir la finca manualmente.", true);
        },
        {
          enableHighAccuracy: true,
          timeout: 5000,
          maximumAge: 60000,
        }
      );
    });
  }

  const mapWrap = document.getElementById("crop-record-map-wrap");
  const expandButton = document.getElementById("crop-record-map-expand");
  const fullscreenButton = document.getElementById("crop-record-map-fullscreen");

  function applyMapSize(size) {
    if (!mapWrap) {
      return;
    }
    mapWrap.dataset.size = size;
    if (expandButton) {
      const isLarge = size === "large";
      expandButton.setAttribute("aria-pressed", isLarge ? "true" : "false");
      expandButton.textContent = isLarge ? "Reducir" : "Expandir";
    }
    if (fullscreenButton) {
      const isFull = size === "fullscreen";
      fullscreenButton.setAttribute("aria-pressed", isFull ? "true" : "false");
      fullscreenButton.textContent = isFull ? "Salir pantalla completa" : "Pantalla completa";
    }
    if (map) {
      window.setTimeout(() => map.invalidateSize(), 260);
    }
  }

  if (mapWrap && map) {
    if (expandButton) {
      expandButton.addEventListener("click", () => {
        const next = mapWrap.dataset.size === "large" ? "default" : "large";
        applyMapSize(next);
      });
    }
    if (fullscreenButton) {
      fullscreenButton.addEventListener("click", () => {
        const next = mapWrap.dataset.size === "fullscreen" ? "default" : "fullscreen";
        applyMapSize(next);
      });
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && mapWrap.dataset.size === "fullscreen") {
        applyMapSize("default");
      }
    });
  }

  if (startButton) {
    startButton.addEventListener("click", () => {
      const mode = getSelectedMode();
      if (!mode) {
        setIntakeStatus("Primero elige si es planta unica, plantacion o arbol.", true);
        return;
      }
      if (!String(farmSelect.value || "").trim()) {
        setIntakeStatus("Selecciona una finca o usa tu ubicacion actual antes de continuar.", true);
        farmSelect.focus();
        return;
      }
      bodyUnlocked = true;
      setIntakeStatus("Perfecto. Ya puedes completar solo los detalles necesarios.");
      if (isCameraMode(mode)) {
        cameraStep = "details";
      }
      refreshVisibleState();
      if (bodyEl) {
        bodyEl.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  }

  refreshVisibleState();

  const savedLat = parseNumber(latitudeInput ? latitudeInput.value : null);
  const savedLon = parseNumber(longitudeInput ? longitudeInput.value : null);
  if (savedLat !== null && savedLon !== null) {
    setPoint(savedLat, savedLon, true);
  } else {
    clearPoint();
  }

  farmSelect.addEventListener("change", () => {
    if (String(farmSelect.value || "").trim() && !bodyUnlocked) {
      setIntakeStatus("Finca lista. Cuando quieras, abre los detalles.");
    }
  });

  if (!farmSelect.value && !bodyUnlocked) {
    setIntakeStatus("Selecciona la finca o usa tu ubicacion actual para empezar.");
  } else if (String(farmSelect.value || "").trim() && !bodyUnlocked) {
    setIntakeStatus("Finca lista. Cuando quieras, abre los detalles.");
  }
  updateBodySummary();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initCropRecordMap);
} else {
  initCropRecordMap();
}
