function initFarmListMap() {
  const mapEl = document.getElementById("farms-map");
  const dataScript = document.getElementById("farms-map-data");
  const plugin = document.getElementById("farm-map-summary");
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
  const autoZoom = maxZoom - 2;
  const pointFocusZoom = maxZoom;
  const map = L.map(mapEl, {
    zoomControl: false,
  }).setView([9.7489, -83.7534], 7);
  if (window.bindLeafletStickyClearance) {
    window.bindLeafletStickyClearance(map);
  }
  const banner = document.createElement("div");
  banner.className = "map-banner";
  banner.textContent = "Todas las fincas";
  map.getContainer().appendChild(banner);

  const CATEGORY_LABEL = { cultivo: "Cultivo", arbol: "Árbol", planta: "Planta" };

  function escapeHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }

  function fmtDate(iso) {
    if (!iso) return "sin fecha";
    try {
      const d = new Date(iso + "T00:00:00");
      return d.toLocaleDateString("es-CR", { day: "2-digit", month: "short" });
    } catch (e) { return iso; }
  }

  function focusMaxZoomForBounds(targetBounds, padding) {
    if (!targetBounds || !targetBounds.isValid || !targetBounds.isValid()) {
      return pointFocusZoom;
    }
    const pad = padding || [60, 60];
    const sizeBasedZoom = map.getBoundsZoom(targetBounds, false, L.point(pad[0], pad[1]));
    if (!Number.isFinite(sizeBasedZoom)) {
      return pointFocusZoom;
    }
    return Math.min(pointFocusZoom, sizeBasedZoom);
  }

  function renderPlugin(farm) {
    if (!plugin) {
      return;
    }
    if (!farm) { plugin.hidden = true; return; }
    const plantsCount = farm.plants_count || 0;
    const breakdown = farm.plants_by_category || {};
    const plantsChips = Object.keys(breakdown).map((k) => {
      const label = CATEGORY_LABEL[k] || k;
      return `<span class="farm-map-plugin__chip">${escapeHtml(label)}: ${breakdown[k]}</span>`;
    }).join("");
    const tasks = farm.pending_tasks || [];
    const tasksHtml = tasks.length
      ? `<ul class="farm-map-plugin__tasks">${tasks.map((t) => `
          <li>
            <div class="farm-map-plugin__task-title">${escapeHtml(t.title)}</div>
            <div class="farm-map-plugin__task-meta">
              <span>${escapeHtml(fmtDate(t.due_date))}</span>
              ${t.assigned_to ? `<span>· ${escapeHtml(t.assigned_to)}</span>` : ""}
              ${t.status ? `<span>· ${escapeHtml(t.status)}</span>` : ""}
            </div>
          </li>`).join("")}</ul>`
      : `<p class="farm-map-plugin__empty">Sin tareas pendientes.</p>`;

    plugin.innerHTML = `
      <div class="farm-map-plugin__head">
        <a class="farm-map-plugin__title" href="${escapeHtml(farm.detail_url || ('/fincas/' + farm.id + '/'))}">${escapeHtml(farm.name || "Finca")}</a>
        <span class="muted" style="font-size:.72rem">${farm.pending_tasks_count || 0} pend.</span>
      </div>
      <div class="farm-map-plugin__section">
        <span class="farm-map-plugin__label">Plantas (${plantsCount})</span>
        ${plantsCount ? `<div class="farm-map-plugin__chips">${plantsChips}</div>` : `<p class="farm-map-plugin__empty">Sin plantas registradas.</p>`}
      </div>
      <div class="farm-map-plugin__section">
        <span class="farm-map-plugin__label">Tareas pendientes</span>
        ${tasksHtml}
      </div>
    `;
    plugin.hidden = false;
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
          color: "#9ccc3c",
          weight: 2,
          fillColor: "#9ccc3c",
          fillOpacity: 0.25,
        },
        onEachFeature: (feat, sublayer) => {
          sublayer.bindTooltip(feat.properties.name, { direction: "top" });
          sublayer.on("click", () => {
            focusTarget({ bounds: sublayer.getBounds(), name, farm });
            pauseRotation();
          });
        },
      });
      layer.addTo(group);
      if (layer.getBounds) {
        const layerBounds = layer.getBounds();
        bounds.extend(layerBounds);
        focusTargets.push({ bounds: layerBounds, name, farm });
        hasFocusTarget = true;
      }
    }

    // Subcuadros de color = áreas de cultivo (solo en la vista general).
    if (Array.isArray(farm.crop_areas)) {
      farm.crop_areas.forEach((area) => {
        if (!area || !area.geojson) return;
        try {
          const color = area.color || "#4caf50";
          const cropLayer = L.geoJSON(area.geojson, {
            style: {
              color: color,
              weight: 1.5,
              fillColor: color,
              fillOpacity: 0.4,
            },
          });
          cropLayer.bindTooltip(area.name || "Cultivo", { direction: "top" });
          cropLayer.on("click", () => {
            window.location.href = area.detail_url || ("/cultivos/" + area.id + "/");
          });
          cropLayer.addTo(group);
        } catch (e) {
          /* ignore malformed area */
        }
      });
    }

    const lat = Number.parseFloat(farm.latitude);
    const lon = Number.parseFloat(farm.longitude);
    if (Number.isFinite(lat) && Number.isFinite(lon)) {
      const marker = L.marker([lat, lon]).addTo(group);
      marker.bindTooltip(name, {
        direction: "top",
        offset: [0, -12],
        className: "map-label",
      });
      marker.on("click", () => {
        focusTarget({ latlng: L.latLng(lat, lon), name, farm });
        pauseRotation();
      });
      bounds.extend([lat, lon]);
      if (!hasFocusTarget) {
        focusTargets.push({ latlng: L.latLng(lat, lon), name, farm });
      }
    }
  });

  if (bounds.isValid()) {
    map.fitBounds(bounds, { padding: [20, 20], maxZoom });
  }

  function focusTarget(target) {
    if (!target) {
      return;
    }
    banner.textContent = `Finca: ${target.name || "Finca"}`;
    renderPlugin(target.farm || null);
    if (target.bounds) {
      const padding = [70, 70];
      map.flyToBounds(target.bounds, {
        padding,
        maxZoom: focusMaxZoomForBounds(target.bounds, padding),
        duration: 1.8,
      });
      return;
    }
    if (target.latlng) {
      map.flyTo(target.latlng, pointFocusZoom, { duration: 1.8 });
    }
  }

  let rotateInterval = null;
  function pauseRotation() {
    if (rotateInterval) {
      clearInterval(rotateInterval);
      rotateInterval = null;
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
        rotateInterval = setInterval(rotate, 15000);
      }
    }, 800);
    window.addEventListener("pagehide", () => {
      if (rotateInterval) clearInterval(rotateInterval);
    });
  }

  requestAnimationFrame(() => {
    map.invalidateSize();
  });
}

document.addEventListener("DOMContentLoaded", initFarmListMap);
