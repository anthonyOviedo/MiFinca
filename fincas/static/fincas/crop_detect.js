// Detección de cultivos desde el ortomosaico (revisión sobre el mapa de detalle).
// Lanza la corrida, hace polling, dibuja matas propuestas (detectadas + estimadas)
// editables y materializa un CropRecord al confirmar.
(function () {
  function csrf() {
    var m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : "";
  }

  function ready() {
    var root = document.querySelector("[data-crop-detect]");
    if (!root || !window.L) return;

    var startUrl = root.dataset.startUrl; // .../detectar-cultivos/
    var startBtn = root.querySelector("[data-crop-detect-start]");
    var stateEl = root.querySelector("[data-crop-detect-state]");
    var review = root.querySelector("[data-crop-detect-review]");
    var colorInput = root.querySelector("[data-crop-detect-color]");
    var nameInput = root.querySelector("[data-crop-detect-name]");
    var confirmBtn = root.querySelector("[data-crop-detect-confirm]");
    var cancelBtn = root.querySelector("[data-crop-detect-cancel]");

    var map = null;
    var layer = null;
    var points = []; // [{lat, lon, is_estimated, marker}]
    var canopyLayer = null;
    var runId = null;
    var pollTimer = null;
    var clickHandler = null;

    function setState(msg) {
      if (stateEl) stateEl.textContent = msg || "";
    }

    function ensureMap() {
      if (map) return map;
      map = window._farmMap || null;
      if (map && !layer) layer = L.layerGroup().addTo(map);
      return map;
    }

    function color() {
      return (colorInput && colorInput.value) || "#4caf50";
    }

    function dotIcon(estimated) {
      var c = color();
      var border = estimated ? "1px dashed #fff" : "2px solid #fff";
      var op = estimated ? 0.6 : 1;
      return L.divIcon({
        className: "",
        html:
          '<div style="width:12px;height:12px;background:' +
          c +
          ";opacity:" +
          op +
          ";border:" +
          border +
          ';border-radius:50%;box-shadow:0 1px 4px rgba(0,0,0,.45);cursor:pointer;"></div>',
        iconSize: [12, 12],
        iconAnchor: [6, 6],
      });
    }

    function addPoint(lat, lon, estimated) {
      if (!ensureMap()) return;
      var marker = L.marker([lat, lon], { icon: dotIcon(estimated) }).addTo(layer);
      var entry = { lat: lat, lon: lon, is_estimated: !!estimated, marker: marker };
      marker.on("click", function (e) {
        if (e && e.originalEvent && L.DomEvent) L.DomEvent.stopPropagation(e.originalEvent);
        removePoint(entry);
      });
      points.push(entry);
    }

    function removePoint(entry) {
      var idx = points.indexOf(entry);
      if (idx === -1) return;
      layer.removeLayer(entry.marker);
      points.splice(idx, 1);
      setState(points.length + " matas");
    }

    function recolorAll() {
      points.forEach(function (p) {
        p.marker.setIcon(dotIcon(p.is_estimated));
      });
    }

    function clearAll() {
      if (layer) layer.clearLayers();
      points = [];
      if (canopyLayer && map) {
        map.removeLayer(canopyLayer);
        canopyLayer = null;
      }
      if (map && clickHandler) {
        map.off("click", clickHandler);
        clickHandler = null;
      }
    }

    function enterReviewMode(result) {
      if (!ensureMap()) {
        setState("El mapa no está listo.");
        return;
      }
      (result.detected_points || []).forEach(function (p) {
        addPoint(p.lat, p.lon, false);
      });
      (result.predicted_points || []).forEach(function (p) {
        addPoint(p.lat, p.lon, true);
      });
      // Polígonos de copa (referencia tenue).
      if ((result.canopy_polygons || []).length) {
        canopyLayer = L.layerGroup().addTo(map);
        result.canopy_polygons.forEach(function (ring) {
          try {
            L.polygon(ring, {
              color: "#f59e0b",
              weight: 1,
              fillColor: "#f59e0b",
              fillOpacity: 0.08,
              dashArray: "4 4",
            }).addTo(canopyLayer);
          } catch (e) {}
        });
      }
      // Click en el mapa agrega matas.
      clickHandler = function (e) {
        addPoint(e.latlng.lat, e.latlng.lng, false);
        setState(points.length + " matas");
      };
      map.on("click", clickHandler);

      var ai = result.ai || {};
      if (ai.crop_name && nameInput) nameInput.value = ai.crop_name;
      var detected = (result.detected_points || []).length;
      var estimated = (result.predicted_points || []).length;
      var note = detected + " detectadas";
      if (estimated) note += " + " + estimated + " estimadas (bajo copa)";
      if (!result.has_projection) {
        note += " · sin georreferencia del ortomosaico: ajusta las matas manualmente";
      }
      setState(note);
      if (review) review.hidden = false;
      if (startBtn) startBtn.hidden = true;
    }

    function poll() {
      fetch(startUrl + runId + "/", { headers: { "X-CSRFToken": csrf() } })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          if (!data || !data.ok) {
            setState("Error consultando la detección.");
            return;
          }
          if (data.status === "ready") {
            enterReviewMode(data.result || {});
            return;
          }
          if (data.status === "failed") {
            setState("Falló: " + (data.error || "error desconocido"));
            if (startBtn) startBtn.disabled = false;
            return;
          }
          setState("Analizando ortomosaico…");
          pollTimer = setTimeout(poll, 1800);
        })
        .catch(function () {
          setState("Error de red.");
          if (startBtn) startBtn.disabled = false;
        });
    }

    if (colorInput) {
      colorInput.addEventListener("input", recolorAll);
    }

    if (startBtn) {
      startBtn.addEventListener("click", function () {
        startBtn.disabled = true;
        setState("Iniciando…");
        fetch(startUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
        })
          .then(function (r) { return r.json(); })
          .then(function (data) {
            if (!data || !data.ok) {
              setState((data && data.error) || "No se pudo iniciar.");
              startBtn.disabled = false;
              return;
            }
            runId = data.run_id;
            setState("Analizando ortomosaico…");
            poll();
          })
          .catch(function () {
            setState("Error de red.");
            startBtn.disabled = false;
          });
      });
    }

    if (cancelBtn) {
      cancelBtn.addEventListener("click", function () {
        if (pollTimer) clearTimeout(pollTimer);
        clearAll();
        if (review) review.hidden = true;
        if (startBtn) {
          startBtn.hidden = false;
          startBtn.disabled = false;
        }
        setState("");
      });
    }

    if (confirmBtn) {
      confirmBtn.addEventListener("click", function () {
        if (!points.length) {
          setState("No hay matas para confirmar.");
          return;
        }
        confirmBtn.disabled = true;
        setState("Guardando…");
        fetch(startUrl + runId + "/confirmar/", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
          body: JSON.stringify({
            crop_name: nameInput ? nameInput.value : "Cafe",
            color: color(),
            points: points.map(function (p) {
              return { lat: p.lat, lon: p.lon, is_estimated: p.is_estimated };
            }),
          }),
        })
          .then(function (r) { return r.json(); })
          .then(function (data) {
            if (data && data.ok && data.detail_url) {
              window.location.href = data.detail_url;
            } else {
              setState((data && data.error) || "No se pudo guardar.");
              confirmBtn.disabled = false;
            }
          })
          .catch(function () {
            setState("Error de red.");
            confirmBtn.disabled = false;
          });
      });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    // Espera breve a que farm_detail_map.js cree window._farmMap.
    setTimeout(ready, 400);
  });
})();
