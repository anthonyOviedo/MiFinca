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

  const tileMaxNativeZoom = 19;  // Esri World Imagery tile cap
  const maxZoom = 24;             // user can zoom past tiles; aerial overlay stays sharp
  // Permitir zoomear hasta el tope para que polígonos pequeños llenen el viewport;
  // los tiles se estiran pero queda visualmente útil.
  const summaryMaxZoom = maxZoom;
  const defaultZoom = tileMaxNativeZoom;

  const map = window._farmMap = L.map(mapEl, {
    zoomControl: true,
    attributionControl: false,
    dragging: true,
    scrollWheelZoom: true,
    doubleClickZoom: true,
    boxZoom: false,
    keyboard: true,
    tap: true,
    touchZoom: true,
    maxZoom,
    zoomSnap: 0.5,
    zoomDelta: 0.5,
    wheelPxPerZoomLevel: 80,
  }).setView([lat, lon], defaultZoom);
  if (window.bindLeafletStickyClearance) {
    window.bindLeafletStickyClearance(map);
  }

  L.tileLayer(
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    {
      maxZoom,
      maxNativeZoom: tileMaxNativeZoom,
      attribution: "Tiles &copy; Esri",
    }
  ).addTo(map);

  function fitSummaryBounds(bounds, padding = [12, 12]) {
    if (!bounds || !bounds.isValid || !bounds.isValid()) {
      return;
    }
    map.fitBounds(bounds, {
      padding,
      maxZoom: summaryMaxZoom,
    });
  }

  function normalizeRotation(value) {
    const parsed = Number.parseFloat(`${value || 0}`);
    if (!Number.isFinite(parsed)) {
      return 0;
    }
    return ((parsed % 360) + 360) % 360;
  }

  function applyImageRotation(image, degrees) {
    if (!image) {
      return;
    }
    const baseTransform = (image.style.transform || "")
      .replace(/\s*rotate\([^)]+\)/g, "")
      .trim();
    image.style.transformOrigin = "center center";
    image.style.transform = `${baseTransform} rotate(${degrees}deg)`.trim();
  }

  function normalizeLatLngPair(value) {
    if (!Array.isArray(value) || value.length < 2) {
      return null;
    }
    const lat = Number.parseFloat(`${value[0]}`);
    const lng = Number.parseFloat(`${value[1]}`);
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
      return null;
    }
    return L.latLng(lat, lng);
  }

  function normalizeAnchorList(value) {
    if (!Array.isArray(value) || value.length !== 3) {
      return null;
    }
    const anchors = value.map(normalizeLatLngPair);
    return anchors.every(Boolean) ? anchors : null;
  }

  function anchorGeometry(anchors, opts) {
    if (!anchors || anchors.length !== 3) {
      return null;
    }
    const project = (opts && opts.toZoom !== undefined && opts.toCenter !== undefined)
      ? (latLng) => map._latLngToNewLayerPoint(latLng, opts.toZoom, opts.toCenter)
      : (latLng) => map.latLngToLayerPoint(latLng);
    const topLeft = project(anchors[0]);
    const topRight = project(anchors[1]);
    const bottomLeft = project(anchors[2]);
    const bottomRight = L.point(
      topRight.x + bottomLeft.x - topLeft.x,
      topRight.y + bottomLeft.y - topLeft.y
    );
    const points = [topLeft, topRight, bottomLeft, bottomRight];
    const minX = Math.min(...points.map((point) => point.x));
    const minY = Math.min(...points.map((point) => point.y));
    const maxX = Math.max(...points.map((point) => point.x));
    const maxY = Math.max(...points.map((point) => point.y));
    const width = Math.max(1, maxX - minX);
    const height = Math.max(1, maxY - minY);
    const northWest = map.layerPointToLatLng(L.point(minX, minY));
    const southEast = map.layerPointToLatLng(L.point(maxX, maxY));
    return {
      bounds: L.latLngBounds(southEast, northWest),
      translate: L.point(minX, minY),
      width,
      height,
      matrix: {
        a: (topRight.x - topLeft.x) / width,
        b: (topRight.y - topLeft.y) / width,
        c: (bottomLeft.x - topLeft.x) / height,
        d: (bottomLeft.y - topLeft.y) / height,
        e: topLeft.x - minX,
        f: topLeft.y - minY,
      },
    };
  }

  function applyAffineOverlay(overlay, anchors, opts) {
    const geometry = anchorGeometry(anchors, opts);
    if (!geometry || !overlay || !overlay.getElement) {
      return;
    }
    if (!opts) {
      overlay.setBounds(geometry.bounds);
    }
    const image = overlay.getElement();
    image.style.width = `${geometry.width}px`;
    image.style.height = `${geometry.height}px`;
    image.style.transformOrigin = "0 0";
    image.style.transform = [
      `translate3d(${geometry.translate.x}px, ${geometry.translate.y}px, 0px)`,
      `matrix(${geometry.matrix.a}, ${geometry.matrix.b}, ${geometry.matrix.c}, ${geometry.matrix.d}, ${geometry.matrix.e}, ${geometry.matrix.f})`,
    ].join(" ");
  }

  // Aerial overlay
  const aerialImage = mapEl.dataset.aerialImage || "";
  const aerialPlacementScript =
    document.getElementById("farm-aerial-placement") ||
    document.getElementById("farm-aerial-bounds");
  let aerialBoundsTarget = null;
  if (aerialImage && aerialPlacementScript) {
    try {
      const placement = JSON.parse(aerialPlacementScript.textContent);
      const aerialData = Array.isArray(placement)
        ? { image_url: aerialImage, bounds: placement }
        : { ...placement, image_url: placement.image_url || aerialImage };
      if (window.MiFincaUtils && window.MiFincaUtils.addAerialOverlay) {
        const aerial = window.MiFincaUtils.addAerialOverlay(map, aerialData, { opacity: 1 });
        if (aerial && aerial.bounds && aerial.bounds.isValid && aerial.bounds.isValid()) {
          aerialBoundsTarget = aerial.bounds;
        }
      }
    } catch (error) {
      // ignore malformed bounds
    }
  }

  // Farm polygon
  const polygonScript = document.getElementById("farm-area-polygon");
  let fitBoundsTarget = null;

  if (polygonScript) {
    let geometry = null;
    try {
      geometry = JSON.parse(polygonScript.textContent);
    } catch (error) {
      geometry = null;
    }
    if (geometry) {
      const layer = L.geoJSON(geometry, {
        style: {
          color: "#9ccc3c",
          weight: 2,
          fillColor: "#9ccc3c",
          fillOpacity: 0.2,
        },
      }).addTo(map);
      if (layer.getBounds) {
        fitBoundsTarget = layer.getBounds();
      }
    }
  }

  // Plant markers
  const plantsScript = document.getElementById("farm-plants-geo-data");
  if (plantsScript) {
    let plants = [];
    try {
      plants = JSON.parse(plantsScript.textContent);
    } catch (e) {
      plants = [];
    }

    const fallbackIcon = L.divIcon({
      className: "",
      html: '<div style="width:10px;height:10px;background:#4caf50;border:2px solid #fff;border-radius:50%;box-shadow:0 1px 4px rgba(0,0,0,.4);"></div>',
      iconSize: [10, 10],
      iconAnchor: [5, 5],
    });

    function smallDotIcon(color, estimated) {
      const c = color || "#4caf50";
      const opacity = estimated ? 0.55 : 1;
      const border = estimated ? "1px dashed #fff" : "2px solid #fff";
      return L.divIcon({
        className: "",
        html:
          '<div style="width:9px;height:9px;background:' +
          c +
          ";opacity:" +
          opacity +
          ";border:" +
          border +
          ';border-radius:50%;box-shadow:0 1px 3px rgba(0,0,0,.4);"></div>',
        iconSize: [9, 9],
        iconAnchor: [4.5, 4.5],
      });
    }

    plants.forEach((plant) => {
      // Área del cultivo (subcuadro tenue) por debajo de los puntos.
      if (plant.area_geojson) {
        try {
          L.geoJSON(plant.area_geojson, {
            style: {
              color: plant.area_color || "#4caf50",
              weight: 1,
              fillColor: plant.area_color || "#4caf50",
              fillOpacity: 0.12,
            },
          }).addTo(map);
        } catch (e) {
          /* ignore */
        }
      }
      // Puntos verdes pequeños = matas (solo cultivos con área; árbol/planta única no).
      if (plant.area_geojson && Array.isArray(plant.points)) {
        plant.points.forEach((pt) => {
          if (!Number.isFinite(pt.lat) || !Number.isFinite(pt.lon)) return;
          L.marker([pt.lat, pt.lon], {
            icon: smallDotIcon(plant.area_color, pt.is_estimated),
            interactive: false,
          }).addTo(map);
        });
      }
      if (!Number.isFinite(plant.lat) || !Number.isFinite(plant.lon)) return;
      const icon =
        (plant.photo_url && window.makePlantPhotoDivIcon
          ? window.makePlantPhotoDivIcon(plant.photo_url)
          : null) ||
        (window.makePlantMarkerDivIcon
          ? window.makePlantMarkerDivIcon(plant.marker_icon || "")
          : fallbackIcon);
      const marker = L.marker([plant.lat, plant.lon], { icon }).addTo(map);
      marker.bindTooltip(plant.name, { direction: "top", offset: [0, -16] });
      marker.on("click", function (e) {
        if (e && e.originalEvent) {
          const oe = e.originalEvent;
          if (oe.metaKey || oe.ctrlKey || oe.shiftKey) return;
        }
        const targetUrl = plant.modal_url || (plant.url + "?modal=1");
        if (typeof window.openPlantModal === "function") {
          window.openPlantModal(targetUrl, plant.name);
        } else {
          window.location.href = plant.url;
        }
      });
    });

    // Solo extender el fitBounds a plantas que caigan dentro (o muy cerca) del polígono
    // de la finca. Plantas con lat/lon erróneos lejos del polígono no deben arrastrar
    // el zoom hacia afuera.
    if (plants.length > 0 && fitBoundsTarget) {
      const polyExpanded = fitBoundsTarget.pad(0.5);
      const inPolyPoints = plants
        .filter((p) => Number.isFinite(p.lat) && Number.isFinite(p.lon))
        .map((p) => L.latLng(p.lat, p.lon))
        .filter((latlng) => polyExpanded.contains(latlng));
      if (inPolyPoints.length > 0) {
        fitBoundsTarget = fitBoundsTarget.extend(L.latLngBounds(inPolyPoints));
      }
    }
  }

  if (fitBoundsTarget && fitBoundsTarget.isValid && fitBoundsTarget.isValid()) {
    fitSummaryBounds(fitBoundsTarget);
    map.setMaxBounds(fitBoundsTarget.pad(2.0));
  } else if (aerialBoundsTarget) {
    fitSummaryBounds(aerialBoundsTarget);
    map.setMaxBounds(aerialBoundsTarget.pad(1.5));
  }

  // 3D scan markers
  const scansScript = document.getElementById("farm-scans-3d-data");
  if (scansScript && window.MiFincaScan3D) {
    try {
      const scans = JSON.parse(scansScript.textContent) || [];
      window.MiFincaScan3D.attachToMap(map, scans);
    } catch (e) {
      // ignore
    }
  }
}

document.addEventListener("DOMContentLoaded", initFarmDetailMap);
