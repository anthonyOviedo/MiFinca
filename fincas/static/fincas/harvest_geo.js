var toRadians = window.MiFincaUtils.toRadians;
var haversineDistance = window.MiFincaUtils.haversineDistance;
var parseNumber = window.MiFincaUtils.parseNumber;

function normalizeFarms(rawFarms) {
  if (!Array.isArray(rawFarms)) {
    return [];
  }
  return rawFarms.map((farm) => ({
    ...farm,
    id: String(farm.id || ""),
    latitude: parseNumber(farm.latitude),
    longitude: parseNumber(farm.longitude),
  }));
}

function initHarvestGeo() {
  const dataScript = document.getElementById("farms-geo-data");
  const farmSelect = document.getElementById("id_farm");
  const state = document.getElementById("harvest-form-state");
  const mapEl = document.getElementById("harvest-farm-map");
  const mapEmpty = document.getElementById("harvest-farm-map-empty");
  if (!dataScript || !farmSelect) {
    return;
  }

  let rawFarms = [];
  try {
    rawFarms = JSON.parse(dataScript.textContent || "[]");
  } catch (error) {
    rawFarms = [];
  }
  const farms = normalizeFarms(rawFarms);

  if (!farms.length) {
    return;
  }

  const farmsById = new Map(farms.map((farm) => [farm.id, farm]));
  const farmsWithCoords = farms.filter(
    (farm) => farm.latitude !== null && farm.longitude !== null
  );

  let map = null;
  let marker = null;
  let polygonLayer = null;
  const defaultLat = 9.7489;
  const defaultLon = -83.7534;
  const maxZoom = 19;
  const focusZoom = maxZoom - 1;

  function showEmpty(message) {
    if (!mapEmpty) {
      return;
    }
    if (message) {
      mapEmpty.hidden = false;
      mapEmpty.textContent = message;
      return;
    }
    mapEmpty.hidden = true;
  }

  if (mapEl && window.L) {
    map = L.map(mapEl, {
      zoomControl: false,
    }).setView([defaultLat, defaultLon], 7);
    if (window.bindLeafletStickyClearance) {
      window.bindLeafletStickyClearance(map);
    }
    L.control.zoom({ position: "bottomleft" }).addTo(map);
    L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      {
        maxZoom,
        attribution: "Tiles &copy; Esri",
      }
    ).addTo(map);
  }

  function clearShape() {
    if (!map) {
      return;
    }
    if (marker) {
      map.removeLayer(marker);
      marker = null;
    }
    if (polygonLayer) {
      map.removeLayer(polygonLayer);
      polygonLayer = null;
    }
  }

  function renderFarmOnMap(farm) {
    if (!map) {
      return;
    }
    clearShape();
    if (!farm || farm.latitude === null || farm.longitude === null) {
      map.setView([defaultLat, defaultLon], 7);
      showEmpty("Esta finca no tiene coordenadas para mostrar en el mapa.");
      return;
    }

    marker = L.marker([farm.latitude, farm.longitude]).addTo(map);
    marker.bindTooltip(farm.name || "Finca", { direction: "top" });

    const geometry = farm.area_polygon;
    if (geometry && geometry.type && geometry.coordinates) {
      polygonLayer = L.geoJSON(geometry, {
        style: {
          color: "#9ccc3c",
          weight: 2,
          fillColor: "#9ccc3c",
          fillOpacity: 0.2,
        },
      }).addTo(map);
      if (polygonLayer.getBounds) {
        const bounds = polygonLayer.getBounds();
        if (bounds.isValid()) {
          map.fitBounds(bounds, { padding: [20, 20], maxZoom: focusZoom });
          showEmpty("");
          return;
        }
      }
    }

    map.setView([farm.latitude, farm.longitude], focusZoom);
    showEmpty("");
  }

  function getSelectedFarm() {
    const selectedId = (farmSelect.value || "").trim();
    if (!selectedId) {
      return null;
    }
    return farmsById.get(selectedId) || null;
  }

  function syncMapWithSelection() {
    renderFarmOnMap(getSelectedFarm());
  }

  farmSelect.addEventListener("change", syncMapWithSelection);
  syncMapWithSelection();

  const keepSelection = state && state.dataset.keepSelection === "1";
  if (keepSelection || !navigator.geolocation || !farmsWithCoords.length) {
    return;
  }

  navigator.geolocation.getCurrentPosition(
    (position) => {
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
        return;
      }
      farmSelect.value = nearest.id;
      farmSelect.dispatchEvent(new Event("change", { bubbles: true }));
    },
    () => {},
    {
      enableHighAccuracy: true,
      timeout: 5000,
      maximumAge: 60000,
    }
  );
}

document.addEventListener("DOMContentLoaded", initHarvestGeo);
