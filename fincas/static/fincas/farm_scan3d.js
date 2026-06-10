(function () {
  "use strict";

  const mapEl = document.getElementById("farm-map-preview");
  if (!mapEl) return;
  const canManage = mapEl.dataset.canManage === "1";
  const uploadUrl = mapEl.dataset.scansUploadUrl;

  // ---------- helpers ----------
  function csrfToken(formEl) {
    if (formEl) {
      const i = formEl.querySelector("[name=csrfmiddlewaretoken]");
      if (i) return i.value;
    }
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : "";
  }

  function deleteUrlFor(scanId) {
    return uploadUrl.replace(/\/$/, "") + "/" + scanId + "/eliminar/";
  }

  // ---------- viewer modal ----------
  const viewerModal = document.getElementById("scan3d-modal");
  const viewer = document.getElementById("scan3d-viewer");
  const viewerTitle = document.getElementById("scan3d-title");
  const viewerDesc = document.getElementById("scan3d-desc");
  const viewerDownload = document.getElementById("scan3d-download");
  const viewerDeleteBtn = document.getElementById("scan3d-delete");
  let currentScan = null;

  function openViewer(scan) {
    currentScan = scan;
    viewerTitle.textContent = scan.name;
    viewerDesc.textContent = scan.description || "";
    viewer.setAttribute("src", scan.model_url);
    if (scan.poster_url) viewer.setAttribute("poster", scan.poster_url);
    else viewer.removeAttribute("poster");
    viewerDownload.href = scan.model_url;
    viewerDownload.download = scan.name.replace(/\s+/g, "_") + ".glb";
    viewerModal.hidden = false;
  }

  function closeViewer() {
    viewerModal.hidden = true;
    viewer.removeAttribute("src");
    currentScan = null;
  }

  if (viewerModal) {
    viewerModal.querySelectorAll("[data-scan3d-close]").forEach((el) => {
      el.addEventListener("click", closeViewer);
    });
  }

  if (viewerDeleteBtn) {
    viewerDeleteBtn.addEventListener("click", async function () {
      if (!currentScan) return;
      if (!confirm(`¿Eliminar escaneo "${currentScan.name}"?`)) return;
      try {
        const resp = await fetch(deleteUrlFor(currentScan.id), {
          method: "POST",
          credentials: "same-origin",
          headers: { "x-csrftoken": csrfToken(), "x-requested-with": "XMLHttpRequest" },
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) throw new Error(data.error || "Error");
        // remove marker
        if (window._scan3dMarkers && window._scan3dMarkers[currentScan.id]) {
          window._scan3dMarkers[currentScan.id].remove();
          delete window._scan3dMarkers[currentScan.id];
        }
        closeViewer();
      } catch (err) {
        alert("Error: " + err.message);
      }
    });
  }

  // ---------- upload modal ----------
  const uploadBtn = document.getElementById("scan-3d-upload-btn");
  const uploadModal = document.getElementById("scan3d-upload-modal");
  const uploadForm = document.getElementById("scan3d-upload-form");
  const latInput = document.getElementById("scan3d-lat");
  const lonInput = document.getElementById("scan3d-lon");
  const posHint = document.getElementById("scan3d-pos-hint");
  const progressEl = document.getElementById("scan3d-progress");
  const progressFill = document.getElementById("scan3d-progress-fill");
  const progressLabel = document.getElementById("scan3d-progress-label");
  const stateEl = document.getElementById("scan3d-upload-state");
  const submitBtn = document.getElementById("scan3d-upload-submit");
  let pickingMode = false;

  function openUpload() {
    if (!uploadModal) return;
    uploadModal.hidden = false;
    progressEl.hidden = true;
    stateEl.hidden = true;
  }

  function closeUpload() {
    if (!uploadModal) return;
    uploadModal.hidden = true;
    pickingMode = false;
  }

  if (uploadBtn) {
    uploadBtn.addEventListener("click", openUpload);
  }
  if (uploadModal) {
    uploadModal.querySelectorAll("[data-scan3d-upload-close]").forEach((el) => {
      el.addEventListener("click", closeUpload);
    });
  }

  // Click on map (when upload modal open and no precise position chosen): set lat/lon
  function enablePicking(map) {
    map.on("click", function (e) {
      if (!uploadModal || uploadModal.hidden) return;
      latInput.value = e.latlng.lat.toFixed(6);
      lonInput.value = e.latlng.lng.toFixed(6);
      if (posHint) {
        posHint.textContent = `Posición fijada: ${latInput.value}, ${lonInput.value}`;
        posHint.style.color = "#16a34a";
      }
    });
  }

  if (uploadForm) {
    uploadForm.addEventListener("submit", async function (e) {
      e.preventDefault();
      const fd = new FormData(uploadForm);
      submitBtn.disabled = true;
      progressEl.hidden = false;
      stateEl.hidden = true;

      const xhr = new XMLHttpRequest();
      xhr.open("POST", uploadUrl);
      xhr.setRequestHeader("X-CSRFToken", csrfToken(uploadForm));
      xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
      xhr.upload.onprogress = function (ev) {
        if (!ev.lengthComputable) return;
        const pct = Math.round((ev.loaded / ev.total) * 100);
        progressFill.style.width = pct + "%";
        progressLabel.textContent = pct + "%";
      };
      xhr.onload = function () {
        submitBtn.disabled = false;
        let body = {};
        try { body = JSON.parse(xhr.responseText); } catch (_) {}
        if (xhr.status >= 200 && xhr.status < 300 && body.ok) {
          stateEl.hidden = false;
          stateEl.className = "scan3d-state";
          stateEl.textContent = "✓ Escaneo subido. Recargando marcadores...";
          // Add marker live
          if (window.MiFincaScan3D && window._farmMap) {
            window.MiFincaScan3D.addOne(window._farmMap, body.scan);
          }
          setTimeout(closeUpload, 1200);
          uploadForm.reset();
          progressEl.hidden = true;
          progressFill.style.width = "0%";
        } else {
          stateEl.hidden = false;
          stateEl.className = "scan3d-state error";
          stateEl.textContent = "Error: " + ((body && body.error) || "HTTP " + xhr.status);
        }
      };
      xhr.onerror = function () {
        submitBtn.disabled = false;
        stateEl.hidden = false;
        stateEl.className = "scan3d-state error";
        stateEl.textContent = "Error de red al subir.";
      };
      xhr.send(fd);
    });
  }

  // ---------- map markers ----------
  function makeScan3DIcon() {
    if (!window.L) return null;
    return L.divIcon({
      className: "",
      html: '<div class="scan3d-marker"><span class="scan3d-marker__inner">3D</span></div>',
      iconSize: [28, 28],
      iconAnchor: [14, 14],
    });
  }

  window._scan3dMarkers = {};

  window.MiFincaScan3D = {
    attachToMap: function (map, scans) {
      if (!window.L) return;
      const icon = makeScan3DIcon();
      (scans || []).forEach((scan) => {
        if (!Number.isFinite(scan.lat) || !Number.isFinite(scan.lon)) return;
        const marker = L.marker([scan.lat, scan.lon], { icon }).addTo(map);
        marker.on("click", () => openViewer(scan));
        marker.bindTooltip(scan.name, { direction: "top", offset: [0, -10] });
        window._scan3dMarkers[scan.id] = marker;
      });
      if (canManage) {
        enablePicking(map);
      }
    },
    addOne: function (map, scan) {
      if (!window.L) return;
      const icon = makeScan3DIcon();
      const marker = L.marker([scan.lat, scan.lon], { icon }).addTo(map);
      marker.on("click", () => openViewer(scan));
      marker.bindTooltip(scan.name, { direction: "top", offset: [0, -10] });
      window._scan3dMarkers[scan.id] = marker;
    },
  };
})();
