function initFarmListMap() {
  const mapEl = document.getElementById("farms-map");
  const dataScript = document.getElementById("farms-map-data");
  if (!mapEl || !window.L) {
    return;
  }

  let farms = [];
  if (dataScript) {
    try {
      farms = JSON.parse(dataScript.textContent || "[]");
    } catch (error) {
      farms = [];
    }
  }

  if (mapEl.offsetHeight === 0) {
    mapEl.style.height = "360px";
  }

  const maxZoom = 19;
  const autoZoom = maxZoom - 1;
  const focusZoom = maxZoom - 1;
  const map = L.map(mapEl).setView([9.7489, -83.7534], 7);
  const banner = document.createElement("div");
  banner.className = "map-banner";
  banner.textContent = "Todas las fincas";
  map.getContainer().appendChild(banner);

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
  L.control
    .layers(
      {
        Calles: streetLayer,
        Satelital: satelliteLayer,
      },
      {}
    )
    .addTo(map);

  const bounds = L.latLngBounds([]);
  const group = L.featureGroup().addTo(map);
  const focusTargets = [];

  farms.forEach((farm) => {
    const name = farm.name || "Finca";
    let hasFocusTarget = false;
    if (farm.polygon && farm.polygon.type && farm.polygon.coordinates) {
      const feature = {
        type: "Feature",
        geometry: farm.polygon,
        properties: { name },
      };
      const layer = L.geoJSON(feature, {
        style: {
          color: "#d27a4f",
          weight: 2,
          fillColor: "#d27a4f",
          fillOpacity: 0.25,
        },
        onEachFeature: (feat, sublayer) => {
          sublayer.bindTooltip(feat.properties.name, { direction: "top" });
        },
      });
      layer.addTo(group);
      if (layer.getBounds) {
        const layerBounds = layer.getBounds();
        bounds.extend(layerBounds);
        focusTargets.push({ bounds: layerBounds, name });
        hasFocusTarget = true;
      }
    }

    const lat = Number.parseFloat(farm.latitude);
    const lon = Number.parseFloat(farm.longitude);
    if (Number.isFinite(lat) && Number.isFinite(lon)) {
      const marker = L.marker([lat, lon]).addTo(group);
      marker.bindTooltip(name, {
        direction: "top",
        permanent: true,
        offset: [0, -12],
        className: "map-label",
      });
      bounds.extend([lat, lon]);
      if (!hasFocusTarget) {
        focusTargets.push({ latlng: L.latLng(lat, lon), name });
      }
    }
  });

  if (bounds.isValid()) {
    map.fitBounds(bounds, { padding: [20, 20], maxZoom: autoZoom });
  }

  function focusTarget(target) {
    if (!target) {
      return;
    }
    banner.textContent = `Finca: ${target.name || "Finca"}`;
    if (target.bounds) {
      map.flyToBounds(target.bounds, {
        padding: [60, 60],
        maxZoom: focusZoom,
        duration: 1.8,
      });
      return;
    }
    if (target.latlng) {
      map.flyTo(target.latlng, focusZoom, { duration: 1.8 });
    }
  }

  if (focusTargets.length) {
    let focusIndex = 0;
    const rotate = () => {
      focusTarget(focusTargets[focusIndex]);
      focusIndex = (focusIndex + 1) % focusTargets.length;
    };
    setTimeout(() => {
      rotate();
      if (focusTargets.length > 1) {
        setInterval(rotate, 15000);
      }
    }, 800);
  }

  setTimeout(() => {
    map.invalidateSize();
  }, 0);
}

document.addEventListener("DOMContentLoaded", initFarmListMap);
