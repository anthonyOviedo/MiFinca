function initFarmDetailMap() {
  const mapEl = document.getElementById("farm-map-preview");
  if (!mapEl || !window.L) {
    return;
  }

  const lat = Number.parseFloat(mapEl.dataset.lat || "");
  const lon = Number.parseFloat(mapEl.dataset.lon || "");
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
    return;
  }

  const maxZoom = 19;
  const autoZoom = maxZoom - 2;

  const map = L.map(mapEl, {
    zoomControl: false,
    attributionControl: false,
    dragging: false,
    scrollWheelZoom: false,
    doubleClickZoom: false,
    boxZoom: false,
    keyboard: false,
    tap: false,
    touchZoom: false,
  }).setView([lat, lon], autoZoom);

  L.tileLayer(
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    {
      maxZoom,
      attribution: "Tiles &copy; Esri",
    }
  ).addTo(map);

  const polygonScript = document.getElementById("farm-area-polygon");
  if (!polygonScript) {
    return;
  }

  let geometry = null;
  try {
    geometry = JSON.parse(polygonScript.textContent);
  } catch (error) {
    geometry = null;
  }

  if (geometry) {
    const layer = L.geoJSON(geometry, {
      style: {
        color: "#d27a4f",
        weight: 2,
        fillColor: "#d27a4f",
        fillOpacity: 0.2,
      },
    }).addTo(map);
    if (layer.getBounds) {
      map.fitBounds(layer.getBounds(), { padding: [12, 12], maxZoom: autoZoom });
    }
  }
}

document.addEventListener("DOMContentLoaded", initFarmDetailMap);
