function getNumber(value) {
  if (!value) {
    return null;
  }
  const parsed = Number.parseFloat(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function updateInputs(latInput, lonInput, lat, lon) {
  if (latInput) {
    latInput.value = lat.toFixed(6);
    latInput.dispatchEvent(new Event("input", { bubbles: true }));
  }
  if (lonInput) {
    lonInput.value = lon.toFixed(6);
    lonInput.dispatchEvent(new Event("input", { bubbles: true }));
  }
}

function toRad(value) {
  return (value * Math.PI) / 180;
}

function fallbackArea(latlngs) {
  const radius = 6378137;
  let area = 0;
  const length = latlngs.length;
  if (length < 3) {
    return 0;
  }
  for (let i = 0; i < length; i += 1) {
    const p1 = latlngs[i];
    const p2 = latlngs[(i + 1) % length];
    area += toRad(p2.lng - p1.lng) * (2 + Math.sin(toRad(p1.lat)) + Math.sin(toRad(p2.lat)));
  }
  area = (area * radius * radius) / 2;
  return Math.abs(area);
}

function computeArea(latlngs) {
  if (window.L && L.GeometryUtil && L.GeometryUtil.geodesicArea) {
    return L.GeometryUtil.geodesicArea(latlngs);
  }
  return fallbackArea(latlngs);
}

function formatMeters(value) {
  if (!Number.isFinite(value)) {
    return "-";
  }
  const rounded = Math.round(value);
  return rounded.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

function initMapPicker() {
  const mapContainer = document.getElementById("farm-map");
  if (!mapContainer || !window.L) {
    return;
  }

  const latInput = document.getElementById("id_latitude");
  const lonInput = document.getElementById("id_longitude");
  const sizeInput = document.getElementById("id_size");
  const areaOutput = document.getElementById("map-area");
  const polygonInput = document.getElementById("id_polygon_json");
  const drawButton = document.getElementById("map-draw");
  const clearButton = document.getElementById("map-clear");

  const latValue = getNumber(latInput ? latInput.value : "");
  const lonValue = getNumber(lonInput ? lonInput.value : "");

  const hasCoords = latValue !== null && lonValue !== null;
  const startLat = hasCoords ? latValue : 9.7489;
  const startLon = hasCoords ? lonValue : -83.7534;
  const maxZoom = 19;
  const autoZoom = maxZoom - 1;
  const startZoom = hasCoords ? autoZoom : 7;

  const map = L.map(mapContainer, {
    zoomControl: false,
    maxZoom,
  }).setView([startLat, startLon], startZoom);
  if (window.bindLeafletStickyClearance) {
    window.bindLeafletStickyClearance(map);
  }
  const streetLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom,
    attribution: "&copy; OpenStreetMap contributors",
  });
  const satelliteLayer = L.tileLayer(
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    {
      maxZoom,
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

  let isDrawing = false;
  map.on("draw:drawstart", () => {
    isDrawing = true;
  });
  map.on("draw:drawstop", () => {
    isDrawing = false;
  });

  let marker = null;
  if (hasCoords) {
    marker = L.marker([startLat, startLon]).addTo(map);
  }

  function maybeAutoLocate() {
    if (hasCoords || !navigator.geolocation) {
      return;
    }
    if (polygonInput && polygonInput.value) {
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const currentLat = getNumber(latInput ? latInput.value : "");
        const currentLon = getNumber(lonInput ? lonInput.value : "");
        if (currentLat !== null || currentLon !== null) {
          return;
        }
        const lat = position.coords.latitude;
        const lon = position.coords.longitude;
        updateInputs(latInput, lonInput, lat, lon);
        setMarker(lat, lon, autoZoom);
      },
      () => {},
      {
        enableHighAccuracy: true,
        timeout: 5000,
        maximumAge: 60000,
      }
    );
  }

  function setMarker(lat, lon, zoom) {
    if (!marker) {
      marker = L.marker([lat, lon]).addTo(map);
    } else {
      marker.setLatLng([lat, lon]);
    }
    map.setView([lat, lon], zoom || map.getZoom());
  }

  map.on("click", (event) => {
    if (isDrawing) {
      return;
    }
    const lat = event.latlng.lat;
    const lon = event.latlng.lng;
    updateInputs(latInput, lonInput, lat, lon);
    setMarker(lat, lon, autoZoom);
  });

  function handleInputChange() {
    const lat = getNumber(latInput ? latInput.value : "");
    const lon = getNumber(lonInput ? lonInput.value : "");
    if (lat === null || lon === null) {
      return;
    }
    setMarker(lat, lon, autoZoom);
  }

  if (latInput) {
    latInput.addEventListener("input", handleInputChange);
  }
  if (lonInput) {
    lonInput.addEventListener("input", handleInputChange);
  }

  maybeAutoLocate();

  function updateAreaLabel(areaSqm) {
    if (!areaOutput) {
      return;
    }
    if (!areaSqm) {
      areaOutput.textContent = "Area calculada: -";
      return;
    }
    areaOutput.textContent = `Area calculada: ${formatMeters(areaSqm)} m2`;
  }

  function applyArea(areaSqm) {
    updateAreaLabel(areaSqm);
    if (!sizeInput) {
      return;
    }
    if (!areaSqm) {
      sizeInput.value = "";
      sizeInput.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    sizeInput.value = Math.round(areaSqm);
    sizeInput.dispatchEvent(new Event("input", { bubbles: true }));
  }

  const drawnItems = new L.FeatureGroup();
  map.addLayer(drawnItems);

  function getRing(latlngs) {
    return Array.isArray(latlngs[0]) ? latlngs[0] : latlngs;
  }

  function updateAreaFromLayer(layer) {
    if (!layer || !layer.getLatLngs) {
      return;
    }
    const latlngs = getRing(layer.getLatLngs());
    const areaSqm = computeArea(latlngs);
    applyArea(areaSqm);
    if (layer.getBounds) {
      map.fitBounds(layer.getBounds(), { padding: [20, 20], maxZoom: autoZoom });
    }
    if (polygonInput && layer.toGeoJSON) {
      polygonInput.value = JSON.stringify(layer.toGeoJSON().geometry);
    }
  }

  function clearPolygon() {
    drawnItems.clearLayers();
    applyArea(0);
    if (polygonInput) {
      polygonInput.value = "";
    }
  }

  if (L.Draw && L.Draw.Polygon) {
    const drawHandler = new L.Draw.Polygon(map, {
      allowIntersection: false,
      showArea: false,
      shapeOptions: { color: "#9ccc3c", fillColor: "#9ccc3c", fillOpacity: 0.25 },
    });

    if (drawButton) {
      drawButton.addEventListener("click", () => {
        clearPolygon();
        drawHandler.enable();
      });
    }
    if (clearButton) {
      clearButton.addEventListener("click", () => {
        clearPolygon();
      });
    }

    map.on("draw:created", (event) => {
      drawnItems.clearLayers();
      drawnItems.addLayer(event.layer);
      updateAreaFromLayer(event.layer);
    });

    if (polygonInput && polygonInput.value) {
      try {
        const geometry = JSON.parse(polygonInput.value);
        const layer = L.geoJSON(geometry, {
          style: { color: "#9ccc3c", fillColor: "#9ccc3c", fillOpacity: 0.25 },
        });
        layer.eachLayer((child) => {
          drawnItems.addLayer(child);
          updateAreaFromLayer(child);
        });
      } catch (error) {
        updateAreaLabel(0);
      }
    } else {
      updateAreaLabel(0);
    }
  } else {
    updateAreaLabel(0);
  }

  // Expose the map instance so other features (e.g. aerial_map.js) can attach
  // overlays without re-initialising Leaflet.
  window.miFincaFarmMap = map;
  document.dispatchEvent(new CustomEvent("mifinca:farm-map-ready", { detail: { map } }));
}

document.addEventListener("DOMContentLoaded", initMapPicker);
