/**
 * Aerial map (drone video) flow.
 *
 * 1. Opens the instructions modal when the user clicks "Mapa aéreo".
 * 2. Uploads a video to the backend; polls for status while OpenCV stitches.
   * 3. When the mosaic is ready, draws it on the existing Leaflet map as an
   *    image overlay with three draggable control points. Those points define
   *    an affine transform that fits the image to the map.
 */
(function () {
  function ready(fn) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", fn);
    } else {
      fn();
    }
  }

  function getCsrfToken(form) {
    if (form) {
      const input = form.querySelector("input[name=csrfmiddlewaretoken]");
      if (input) {
        return input.value;
      }
    }
    const cookieMatch = document.cookie.match(/csrftoken=([^;]+)/);
    return cookieMatch ? cookieMatch[1] : "";
  }

  function whenMapReady(callback) {
    if (window.miFincaFarmMap) {
      callback(window.miFincaFarmMap);
      return;
    }
    document.addEventListener(
      "mifinca:farm-map-ready",
      (event) => callback(event.detail.map),
      { once: true }
    );
  }

  function toNumber(value) {
    const parsed = Number.parseFloat(`${value || ""}`);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function inputNumber(id) {
    const input = document.getElementById(id);
    return input ? toNumber(input.value) : null;
  }

  function defaultCenter(map) {
    const lat = inputNumber("id_latitude");
    const lng = inputNumber("id_longitude");
    if (lat !== null && lng !== null) {
      return L.latLng(lat, lng);
    }
    return map.getCenter();
  }

  function farmAreaSqm() {
    const area = inputNumber("id_size");
    return area !== null && area > 0 ? area : null;
  }

  function defaultOverlaySizeMeters(imageSize) {
    const area = farmAreaSqm();
    const aspect =
      imageSize && imageSize.width > 0 && imageSize.height > 0
        ? imageSize.width / imageSize.height
        : 1;

    if (area) {
      const paddedArea = area * 1.35;
      const height = Math.sqrt(paddedArea / aspect);
      const width = height * aspect;
      return {
        width: Math.max(25, Math.min(250, width)),
        height: Math.max(25, Math.min(250, height)),
      };
    }

    return { width: 120, height: 120 };
  }

  function loadImageSize(url) {
    return new Promise((resolve) => {
      const image = new Image();
      image.onload = () => {
        resolve({ width: image.naturalWidth || 0, height: image.naturalHeight || 0 });
      };
      image.onerror = () => {
        resolve(null);
      };
      image.src = url;
    });
  }

  function normalizeRotation(value) {
    const parsed = Number.parseFloat(`${value || 0}`);
    if (!Number.isFinite(parsed)) {
      return 0;
    }
    return ((parsed % 360) + 360) % 360;
  }

  function defaultBoundsAround(center, sizeMeters) {
    const earth = 6378137;
    const halfHeight = sizeMeters.height / 2;
    const halfWidth = sizeMeters.width / 2;
    const dLat = (halfHeight / earth) * (180 / Math.PI);
    const dLon =
      (halfWidth / (earth * Math.cos((center.lat * Math.PI) / 180))) * (180 / Math.PI);
    return [
      [center.lat - dLat, center.lng - dLon],
      [center.lat + dLat, center.lng + dLon],
    ];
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

  ready(() => {
    const modal = document.getElementById("aerial-modal");
    if (!modal) {
      return;
    }
    const openButton = document.getElementById("aerial-open");
    const helpOpenButton = document.getElementById("aerial-help-open");
    const helpModal = document.getElementById("aerial-help-modal");
    const form = document.getElementById("aerial-form");
    const submitBtn = document.getElementById("aerial-submit");
    const stateBox = document.getElementById("aerial-state");
    const stateSpinner = document.getElementById("aerial-state-spinner");
    const stateText = document.getElementById("aerial-state-text");
    const statePercent = document.getElementById("aerial-state-percent");
    const progressBox = document.getElementById("aerial-progress");
    const progressBar = document.getElementById("aerial-progress-bar");
    const progressMeta = document.getElementById("aerial-progress-meta");
    const logBox = document.getElementById("aerial-log");
    const logLines = document.getElementById("aerial-log-lines");
    const previewBox = document.getElementById("aerial-calibration");
    const saveBtn = document.getElementById("aerial-save");
    const savedMsg = document.getElementById("aerial-saved-msg");
    const recalibrateBtn = document.getElementById("aerial-recalibrate");
    const recalibrateTopBtn = document.getElementById("aerial-recalibrate-top");
    const currentCard = document.getElementById("aerial-current-card");

    const stepDirEl = document.getElementById("aerial-step-dir");
    const stepMapElWiz = document.getElementById("aerial-step-map");
    const stepImgEl = document.getElementById("aerial-step-img");
    const alignedEl = document.getElementById("aerial-aligned");
    const dirThumb = document.getElementById("aerial-dir-thumb");
    const dirConfirmBtn = document.getElementById("aerial-dir-confirm");
    const mapGCPList = document.getElementById("aerial-map-gcp-list");
    const stepMapNextBtn = document.getElementById("aerial-step-map-next");
    const stepMapBackBtn = document.getElementById("aerial-step-map-back");
    const imgPickerEl = document.getElementById("aerial-img-picker");
    const gcpImg = document.getElementById("aerial-gcp-img");
    const imgGCPList = document.getElementById("aerial-img-gcp-list");
    const stepImgBackBtn = document.getElementById("aerial-step-img-back");
    const alignBtn = document.getElementById("aerial-align-btn");
    const stepImgDescEl = document.getElementById("aerial-step-img-desc");
    const djiToggleBtn = document.getElementById("aerial-dji-toggle");
    const djiPanel = document.getElementById("aerial-dji-panel");
    const djiEstimateBtn = document.getElementById("aerial-dji-estimate");
    const djiResult = document.getElementById("aerial-dji-result");

    const uploadInitUrl = modal.dataset.uploadInitUrl;
    const uploadChunkUrl = modal.dataset.uploadChunkUrl;
    const uploadCompleteUrl = modal.dataset.uploadCompleteUrl;
    const statusUrl = modal.dataset.statusUrl;
    const positionUrl = modal.dataset.positionUrl;
    const maxBytes = Number.parseInt(modal.dataset.maxBytes || "0", 10) || 0;
    const chunkBytes = Number.parseInt(modal.dataset.chunkBytes || "0", 10) || 0;

    let pollingTimer = null;
    let overlay = null;
    let controlAnchors = null;
    let currentImageUrl = "";
    let activeUploadId = null;

    let wizardStep = 0;
    let selectedDirAngle = null;
    let gcpMapPoints = [];
    let gcpImgPoints = [];
    let naturalImageSize = null;
    let mapClickHandler = null;
    let gcpTempMarkers = [];

    function closeHelpModal() {
      if (helpModal) {
        helpModal.hidden = true;
      }
    }

    function openHelpModal() {
      if (helpModal) {
        helpModal.hidden = false;
      }
    }

    function clamp(value, min, max) {
      return Math.max(min, Math.min(max, value));
    }

    function maxZoomMinusOne(map) {
      if (!map || typeof map.getMaxZoom !== "function") {
        return undefined;
      }
      const zoom = map.getMaxZoom();
      return Number.isFinite(zoom) ? Math.max(map.getMinZoom(), zoom - 1) : undefined;
    }

    function djiInputNumber(id, fallback, min, max) {
      const input = document.getElementById(id);
      const parsed = input ? Number.parseFloat(input.value || "") : NaN;
      const value = Number.isFinite(parsed) ? parsed : fallback;
      return clamp(value, min, max);
    }

    function formatInteger(value) {
      try {
        return new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(value);
      } catch (err) {
        return String(Math.round(value));
      }
    }

    function formatDecimal(value, digits = 1) {
      try {
        return new Intl.NumberFormat(undefined, {
          maximumFractionDigits: digits,
          minimumFractionDigits: digits,
        }).format(value);
      } catch (err) {
        return value.toFixed(digits);
      }
    }

    function formatDuration(seconds) {
      const minutes = Math.max(1, Math.round(seconds / 60));
      return `${minutes} min`;
    }

    function mini4ProFootprint(altitudeMeters) {
      const diagonalFovRadians = (82.1 * Math.PI) / 180;
      const aspect = 8064 / 6048;
      const diagonal = 2 * altitudeMeters * Math.tan(diagonalFovRadians / 2);
      const ratio = Math.sqrt(aspect * aspect + 1);
      return {
        width: diagonal * (aspect / ratio),
        height: diagonal * (1 / ratio),
      };
    }

    function estimateDjiPlan() {
      const area = farmAreaSqm();
      if (!area) {
        return {
          error: "Definí el tamaño de la finca para estimar el plan DJI.",
        };
      }
      const altitude = djiInputNumber("aerial-dji-altitude", 80, 25, 120);
      const frontOverlap = djiInputNumber("aerial-dji-front-overlap", 80, 50, 90);
      const sideOverlap = djiInputNumber("aerial-dji-side-overlap", 70, 50, 90);
      const speed = djiInputNumber("aerial-dji-speed", 4, 1, 8);
      const margin = djiInputNumber("aerial-dji-margin", 8, 0, 40);
      const directionInput = document.getElementById("aerial-dji-direction");
      const direction = directionInput ? directionInput.value : "auto";
      const footprint = mini4ProFootprint(altitude);
      const coverageSide = Math.sqrt(area) + margin * 2;
      const lineSpacing = Math.max(3, footprint.width * (1 - sideOverlap / 100));
      const photoSpacing = Math.max(3, footprint.height * (1 - frontOverlap / 100));
      const passes = Math.max(2, Math.ceil(coverageSide / lineSpacing) + 1);
      const photosPerPass = Math.max(2, Math.ceil(coverageSide / photoSpacing) + 1);
      const photoCount = passes * photosPerPass;
      const distance = passes * coverageSide + Math.max(0, passes - 1) * lineSpacing;
      const duration = distance / speed + 60;
      return {
        area,
        altitude,
        frontOverlap,
        sideOverlap,
        speed,
        margin,
        direction,
        footprint,
        lineSpacing,
        photoSpacing,
        passes,
        photosPerPass,
        photoCount,
        distance,
        duration,
        batteryCount: Math.max(1, Math.ceil(duration / (18 * 60))),
      };
    }

    function renderDjiPlan() {
      if (!djiResult) {
        return;
      }
      const plan = estimateDjiPlan();
      djiResult.replaceChildren();
      djiResult.hidden = false;
      if (plan.error) {
        const error = document.createElement("p");
        error.textContent = plan.error;
        djiResult.appendChild(error);
        return;
      }

      const directionLabels = {
        auto: "Automática",
        "north-south": "Norte-Sur",
        "east-west": "Este-Oeste",
      };
      const title = document.createElement("strong");
      title.textContent = `Estimación para ${formatInteger(plan.area)} m²`;
      const list = document.createElement("ul");
      [
        `Altura ${formatInteger(plan.altitude)} m, velocidad ${formatDecimal(plan.speed)} m/s.`,
        `Huella aproximada por foto: ${formatInteger(plan.footprint.width)} x ${formatInteger(plan.footprint.height)} m.`,
        `Separación entre pasadas: ${formatDecimal(plan.lineSpacing)} m; distancia entre fotos: ${formatDecimal(plan.photoSpacing)} m.`,
        `${plan.passes} pasadas, ${plan.photosPerPass} fotos por pasada, ${formatInteger(plan.photoCount)} fotos estimadas.`,
        `Distancia ${formatInteger(plan.distance)} m, duración ${formatDuration(plan.duration)}, baterías seguras: ${plan.batteryCount}.`,
        `Dirección: ${directionLabels[plan.direction] || "Automática"}.`,
      ].forEach((text) => {
        const item = document.createElement("li");
        item.textContent = text;
        list.appendChild(item);
      });
      const note = document.createElement("p");
      note.textContent =
        "Siguiente paso: convertir este cálculo en una misión DJI/KMZ para importarla en DJI Fly.";
      djiResult.append(title, list, note);
    }

    function openModal() {
      modal.hidden = false;
      document.body.classList.add("aerial-open");
      // Refresh the latest known status as soon as the modal opens.
      fetchStatus();
    }
    function closeModal() {
      closeHelpModal();
      modal.hidden = true;
      modal.classList.remove("aerial-modal--compact");
      document.body.classList.remove("aerial-open");
    }

    if (openButton) {
      openButton.addEventListener("click", openModal);
    }
    if (helpOpenButton) {
      helpOpenButton.addEventListener("click", openHelpModal);
    }
    if (djiToggleBtn && djiPanel) {
      djiToggleBtn.addEventListener("click", () => {
        djiPanel.hidden = !djiPanel.hidden;
        djiToggleBtn.setAttribute("aria-expanded", String(!djiPanel.hidden));
        if (!djiPanel.hidden) {
          renderDjiPlan();
        }
      });
    }
    if (djiEstimateBtn) {
      djiEstimateBtn.addEventListener("click", renderDjiPlan);
    }
    modal.querySelectorAll("[data-aerial-close]").forEach((el) => {
      el.addEventListener("click", closeModal);
    });
    modal.querySelectorAll("[data-aerial-help-close]").forEach((el) => {
      el.addEventListener("click", closeHelpModal);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !modal.hidden) {
        if (helpModal && !helpModal.hidden) {
          closeHelpModal();
          return;
        }
        closeModal();
      }
    });

    function resetProgress() {
      if (progressBar) {
        progressBar.style.width = "0%";
      }
      if (progressBox) {
        progressBox.hidden = true;
        progressBox.setAttribute("aria-valuenow", "0");
      }
      if (progressMeta) {
        progressMeta.hidden = true;
        progressMeta.textContent = "";
      }
      if (statePercent) {
        statePercent.hidden = true;
        statePercent.textContent = "0%";
      }
    }

    function resetProcessingLog() {
      if (logLines) {
        logLines.textContent = "";
      }
      if (logBox) {
        logBox.hidden = true;
      }
    }

    function setUploadProgress(progress, detail) {
      const normalized = Math.max(0, Math.min(100, Math.round(progress || 0)));
      if (progressBox) {
        progressBox.hidden = false;
        progressBox.setAttribute("aria-valuenow", String(normalized));
      }
      if (progressBar) {
        progressBar.style.width = `${normalized}%`;
      }
      if (statePercent) {
        statePercent.hidden = false;
        statePercent.textContent = `${normalized}%`;
      }
      if (progressMeta) {
        progressMeta.hidden = !detail;
        progressMeta.textContent = detail || "";
      }
    }

    function setState(text, visible, options = {}) {
      stateBox.hidden = !visible;
      if (!visible) {
        if (stateSpinner) {
          stateSpinner.hidden = true;
        }
        resetProgress();
        resetProcessingLog();
        return;
      }
      stateText.textContent = text;
      if (stateSpinner) {
        stateSpinner.hidden = !options.showSpinner;
      }
      if (options.showProgress) {
        setUploadProgress(options.progress, options.detail);
        return;
      }
      resetProgress();
    }

    function formatMb(bytes) {
      return Math.max(1, Math.round(bytes / (1024 * 1024)));
    }

    function formatUploadAmount(bytes) {
      return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    }

    function formatStatusTimestamp(value) {
      if (!value) {
        return "";
      }
      const parsed = new Date(value);
      if (Number.isNaN(parsed.getTime())) {
        return "";
      }
      try {
        return new Intl.DateTimeFormat(undefined, {
          dateStyle: "short",
          timeStyle: "short",
        }).format(parsed);
      } catch (err) {
        return "";
      }
    }

    function formatLogTimestamp(value) {
      if (!value) {
        return "";
      }
      const parsed = new Date(value);
      if (Number.isNaN(parsed.getTime())) {
        return "";
      }
      try {
        return new Intl.DateTimeFormat(undefined, {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        }).format(parsed);
      } catch (err) {
        return "";
      }
    }

    function setProcessingLog(entries) {
      if (!logBox || !logLines) {
        return;
      }
      const normalized = Array.isArray(entries)
        ? entries
            .map((entry) => {
              if (!entry) {
                return "";
              }
              if (typeof entry === "string") {
                return entry.trim();
              }
              const message = `${entry.message || ""}`.trim();
              const stamp = formatLogTimestamp(entry.at);
              if (!message) {
                return "";
              }
              return stamp ? `[${stamp}] ${message}` : message;
            })
            .filter(Boolean)
        : [];
      if (!normalized.length) {
        resetProcessingLog();
        return;
      }
      logLines.replaceChildren();
      normalized.forEach((line) => {
        const row = document.createElement("div");
        row.className = "aerial-log-line";
        row.textContent = line;
        logLines.appendChild(row);
      });
      logBox.hidden = false;
      logBox.scrollTop = logBox.scrollHeight;
    }

    function processingMessageFor(data) {
      if (data && activeUploadId && data.id === activeUploadId) {
        return "Procesando video en el servidor…";
      }
      const startedAt = formatStatusTimestamp(data && data.created_at);
      if (startedAt) {
        return `Hay un video ya subido que sigue en procesamiento desde ${startedAt}.`;
      }
      return "Hay un video ya subido que sigue en procesamiento.";
    }

    function serverProgressFor(data) {
      const numeric = Number.parseInt(String((data && data.progress) || 0), 10);
      if (Number.isNaN(numeric)) {
        return 0;
      }
      return Math.max(0, Math.min(100, numeric));
    }

    function serverStageFor(data) {
      return (data && data.stage ? `${data.stage}` : "").trim();
    }

    function uploadErrorFromStatus(status) {
      if (status === 413) {
        if (chunkBytes) {
          return `El servidor rechazó una parte del video por tamaño. Probá con bloques menores a ${formatMb(chunkBytes)} MB.`;
        }
        return "El servidor rechazó una parte del video por tamaño.";
      }
      if (status >= 400) {
        return `Error al subir el video (${status}).`;
      }
      return "No se pudo interpretar la respuesta del servidor.";
    }

    function parseJsonText(text) {
      if (!text) {
        return null;
      }
      try {
        return JSON.parse(text);
      } catch (err) {
        return null;
      }
    }

    async function postJson(url, payload, fallbackError) {
      const res = await fetch(url, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "X-CSRFToken": getCsrfToken(form),
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });
      const text = await res.text();
      const data = parseJsonText(text);
      if (!res.ok) {
        return {
          ok: false,
          error:
            (data && data.error) || fallbackError || uploadErrorFromStatus(res.status),
        };
      }
      if (!data) {
        return {
          ok: false,
          error: "No se pudo interpretar la respuesta del servidor.",
        };
      }
      return { ok: true, data };
    }

    function readUploadErrorFromXhr(xhr) {
      const contentType = (xhr.getResponseHeader("content-type") || "").toLowerCase();
      if (contentType.includes("application/json")) {
        try {
          const payload = JSON.parse(xhr.responseText || "{}");
          if (payload && payload.error) {
            return payload.error;
          }
        } catch (err) {
          // Fall through to generic status handling below.
        }
      }
      return uploadErrorFromStatus(xhr.status);
    }

    function uploadChunk(uploadId, file, chunkIndex, totalChunks, uploadedBefore, bytesInChunk) {
      const start = chunkIndex * bytesInChunk;
      const end = Math.min(file.size, start + bytesInChunk);
      const chunkBlob = file.slice(start, end);
      const data = new FormData();
      data.append("upload_id", uploadId);
      data.append("chunk_index", String(chunkIndex));
      data.append("total_chunks", String(totalChunks));
      data.append("total_size", String(file.size));
      data.append("chunk", chunkBlob, `chunk-${String(chunkIndex).padStart(4, "0")}.part`);

      return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", uploadChunkUrl, true);
        xhr.responseType = "text";
        xhr.withCredentials = true;

        const csrfToken = getCsrfToken(form);
        if (csrfToken) {
          xhr.setRequestHeader("X-CSRFToken", csrfToken);
        }

        xhr.upload.addEventListener("loadstart", () => {
          setState(`Subiendo video… parte ${chunkIndex + 1} de ${totalChunks}.`, true, {
            showProgress: true,
            progress: file.size ? (uploadedBefore / file.size) * 100 : 0,
            detail: `${formatUploadAmount(uploadedBefore)} / ${formatUploadAmount(file.size)}`,
          });
        });

        xhr.upload.addEventListener("progress", (event) => {
          const total = event.lengthComputable ? event.total : chunkBlob.size;
          const loaded = Math.min(event.loaded, total);
          const overallLoaded = Math.min(file.size, uploadedBefore + loaded);
          const detail = `${formatUploadAmount(overallLoaded)} / ${formatUploadAmount(
            file.size
          )} · Parte ${chunkIndex + 1}/${totalChunks}`;
          setState(`Subiendo video… parte ${chunkIndex + 1} de ${totalChunks}.`, true, {
            showProgress: true,
            progress: file.size ? (overallLoaded / file.size) * 100 : 0,
            detail,
          });
        });

        xhr.addEventListener("load", () => {
          if (xhr.status < 200 || xhr.status >= 300) {
            resolve({ ok: false, error: readUploadErrorFromXhr(xhr) });
            return;
          }

          try {
            resolve({ ok: true, data: JSON.parse(xhr.responseText || "{}") });
          } catch (err) {
            resolve({
              ok: false,
              error: "No se pudo interpretar la respuesta del servidor.",
            });
          }
        });

        xhr.addEventListener("error", () => {
          reject(
            new Error(
              "No se pudo completar la subida del video. Probá de nuevo con un archivo más liviano."
            )
          );
        });

        xhr.addEventListener("abort", () => {
          reject(new Error("La subida del video fue cancelada."));
        });

        xhr.send(data);
      });
    }

    async function uploadVideo(file) {
      if (!file || !file.size) {
        return { ok: false, error: "Debes adjuntar un video válido." };
      }
      if (maxBytes && file.size > maxBytes) {
        return {
          ok: false,
          error: `El video pesa ${formatMb(file.size)} MB; el máximo total es ${formatMb(maxBytes)} MB.`,
        };
      }

      const initResult = await postJson(
        uploadInitUrl,
        {
          name: file.name || "video.mp4",
          size: file.size,
          content_type: file.type || "",
        },
        "No se pudo preparar la subida por partes."
      );
      if (!initResult.ok) {
        return initResult;
      }

      const uploadId = initResult.data.upload_id;
      const bytesPerChunk =
        Number.parseInt(String(initResult.data.chunk_size || chunkBytes || 0), 10) || file.size;
      const totalChunks = Math.max(1, Math.ceil(file.size / bytesPerChunk));

      const UPLOAD_CONCURRENCY = 3;
      let nextChunk = 0;
      let completedBytes = 0;
      let aborted = false;
      let firstError = null;

      async function runWorker() {
        while (!aborted) {
          const chunkIndex = nextChunk;
          if (chunkIndex >= totalChunks) return;
          nextChunk += 1;

          const uploadedBefore = completedBytes;
          let result;
          try {
            result = await uploadChunk(uploadId, file, chunkIndex, totalChunks, uploadedBefore, bytesPerChunk);
          } catch (err) {
            aborted = true;
            firstError = { ok: false, error: err.message };
            return;
          }
          if (!result.ok) { aborted = true; firstError = result; return; }

          const chunkSize = Math.min(bytesPerChunk, file.size - chunkIndex * bytesPerChunk);
          completedBytes = Math.min(file.size, completedBytes + chunkSize);
        }
      }

      const workerCount = Math.min(UPLOAD_CONCURRENCY, totalChunks);
      await Promise.all(Array.from({ length: workerCount }, runWorker));

      if (aborted) return firstError || { ok: false, error: "Error al subir el video." };

      setState("Video subido por partes. Uniendo el archivo en el servidor…", true, {
        showSpinner: true,
      });
      return postJson(
        uploadCompleteUrl,
        {
          upload_id: uploadId,
          total_chunks: totalChunks,
          total_size: file.size,
        },
        "No se pudo completar la subida del video."
      );
    }

    function startPolling() {
      stopPolling();
      pollingTimer = window.setInterval(() => {
        fetchStatus({ revealTransient: true });
      }, 3000);
    }
    function stopPolling() {
      if (pollingTimer) {
        window.clearInterval(pollingTimer);
        pollingTimer = null;
      }
    }

    async function fetchStatus(options = {}) {
      try {
        const res = await fetch(statusUrl, { credentials: "same-origin" });
        if (!res.ok) {
          return;
        }
        const data = await res.json();
        applyStatus(data, options);
      } catch (err) {
        // ignore transient errors during polling
      }
    }

    function shouldRevealTransientState(data, options = {}) {
      if (options.revealTransient) {
        return true;
      }
      return Boolean(data && activeUploadId && data.id === activeUploadId);
    }

    function applyStatus(data, options = {}) {
      const revealTransient = shouldRevealTransientState(data, options);
      // Top "Recalibrar" entry-point visibility: only when a ready aerial map exists.
      if (currentCard) {
        currentCard.hidden = !(data && data.exists && data.status === "ready" && data.image_url);
      }
      if (!data || !data.exists) {
        activeUploadId = null;
        stopPolling();
        setState("", false);
        previewBox.hidden = true;
        return;
      }
      if (data.status === "processing" || data.status === "pending") {
        if (!revealTransient) {
          stopPolling();
          setState("", false);
          previewBox.hidden = true;
          return;
        }
        setState(processingMessageFor(data), true, {
          showSpinner: true,
          showProgress: true,
          progress: serverProgressFor(data),
          detail: serverStageFor(data) || "Esperando la siguiente etapa del procesamiento…",
        });
        setProcessingLog(data.log);
        previewBox.hidden = true;
        startPolling();
        return;
      }
      if (data.status === "failed") {
        stopPolling();
        if (!revealTransient) {
          setState("", false);
          previewBox.hidden = true;
          return;
        }
        if (data.id === activeUploadId) {
          activeUploadId = null;
        }
        setState(
          "Falló el procesamiento: " + (data.error || "error desconocido"),
          true,
          {
            showProgress: true,
            progress: serverProgressFor(data),
            detail: serverStageFor(data) || "Procesamiento fallido",
          }
        );
        setProcessingLog(data.log);
        previewBox.hidden = true;
        return;
      }
      if (data.status === "ready") {
        if (data.id === activeUploadId) {
          activeUploadId = null;
        }
        stopPolling();
        setState("", false);
        previewBox.hidden = false;
        showOverlay(data);
      }
    }

    function showOverlay(data) {
      if (!data.image_url) {
        return;
      }
      currentImageUrl = data.image_url;
      const transparentPromise = (window.MiFincaUtils && window.MiFincaUtils.aerialTransparentUrl)
        ? window.MiFincaUtils.aerialTransparentUrl(data.image_url)
        : Promise.resolve(data.image_url);

      loadImageSize(data.image_url).then((imageSize) => {
        naturalImageSize = imageSize;
        const existingAnchors = normalizeAnchorList(data.anchors);
        if (existingAnchors) {
          whenMapReady((map) => {
            controlAnchors = existingAnchors;
            const bounds = boundsFromAnchors(map, controlAnchors) ||
              L.latLngBounds(defaultBoundsAround(defaultCenter(map), defaultOverlaySizeMeters(imageSize)));
            transparentPromise.then((overlayUrl) => {
              if (overlay) {
                overlay.setBounds(bounds);
                overlay.setUrl(overlayUrl);
              } else {
                overlay = L.imageOverlay(overlayUrl, bounds, {
                  opacity: 0.85,
                  interactive: false,
                }).addTo(map);
              }
              applyAffineOverlay(map);
              overlay.once("load", () => applyAffineOverlay(map));
              bindAffineRefresh(map);
              showAlignedState();
            });
          });
        } else {
          // Image is ready but no calibration anchors saved yet. Show the
          // aligned panel anyway so the user sees the "Recalibrar" entry
          // point instead of jumping straight into the wizard.
          showAlignedState();
        }
      });
    }

    function bindAffineRefresh(map) {
      if (map._mifincaAerialAffineBound) {
        return;
      }
      map._mifincaAerialAffineBound = true;
      // Pre-project to the destination zoom/center while Leaflet animates,
      // so the overlay travels with the rest of the map instead of jumping
      // at the end.
      map.on("zoomanim", (e) => {
        applyAffineOverlay(map, { toZoom: e.zoom, toCenter: e.center });
      });
      map.on("zoomend viewreset moveend", () => {
        applyAffineOverlay(map);
      });
    }

    function anchorsFromBounds(map, bounds, rotation) {
      const sw = bounds.getSouthWest();
      const ne = bounds.getNorthEast();
      const corners = [
        L.latLng(ne.lat, sw.lng),
        L.latLng(ne.lat, ne.lng),
        L.latLng(sw.lat, sw.lng),
      ];
      if (!rotation) {
        return corners;
      }
      const center = bounds.getCenter();
      const centerPoint = map.latLngToLayerPoint(center);
      const radians = (rotation * Math.PI) / 180;
      const cos = Math.cos(radians);
      const sin = Math.sin(radians);
      return corners.map((corner) => {
        const point = map.latLngToLayerPoint(corner);
        const x = point.x - centerPoint.x;
        const y = point.y - centerPoint.y;
        return map.layerPointToLatLng(
          L.point(centerPoint.x + x * cos - y * sin, centerPoint.y + x * sin + y * cos)
        );
      });
    }

    function anchorGeometry(map, anchors, opts) {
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

    function boundsFromAnchors(map, anchors) {
      const geometry = anchorGeometry(map, anchors);
      return geometry ? geometry.bounds : null;
    }

    function applyAffineOverlay(map, opts) {
      const geometry = anchorGeometry(map, controlAnchors, opts);
      if (!geometry || !overlay || !overlay.getElement) {
        return;
      }
      // Only call setBounds when not in a zoom-animation tick; setBounds
      // triggers Leaflet's internal repositioning that would fight our manual
      // transform during the animation.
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

    function currentBoundsArray() {
      if (!overlay) {
        return null;
      }
      const b = overlay.getBounds();
      return [
        [b.getSouth(), b.getWest()],
        [b.getNorth(), b.getEast()],
      ];
    }

    function currentAnchorArray() {
      if (!controlAnchors) {
        return null;
      }
      return controlAnchors.map((latLng) => [latLng.lat, latLng.lng]);
    }

    if (form) {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const fileInput = form.querySelector('input[name="video"]');
        if (!fileInput || !fileInput.files || !fileInput.files[0]) {
          return;
        }
        const file = fileInput.files[0];
        stopPolling();
        previewBox.hidden = true;
        savedMsg.hidden = true;
        resetProcessingLog();
        submitBtn.disabled = true;
        try {
          const result = await uploadVideo(file);
          if (!result.ok) {
            setState(result.error, true);
            return;
          }
          activeUploadId = result.data && result.data.id ? result.data.id : null;
          setState("Video subido. Iniciando procesamiento…", true, {
            showSpinner: true,
          });
          form.reset();
          applyStatus(result.data, { revealTransient: true });
        } catch (err) {
          setState(
            err && err.message
              ? err.message
              : "No se pudo completar la subida del video. Probá de nuevo con un archivo más liviano.",
            true
          );
        } finally {
          submitBtn.disabled = false;
        }
      });
    }

    if (saveBtn) {
      saveBtn.addEventListener("click", async () => {
        const bounds = currentBoundsArray();
        const anchors = currentAnchorArray();
        if (!bounds) {
          return;
        }
        const toast = window.MiFincaUtils && window.MiFincaUtils.showToast
          ? window.MiFincaUtils.showToast({ message: "Guardando posición...", spinner: true })
          : null;
        savedMsg.hidden = true;
        saveBtn.disabled = true;
        try {
          const res = await fetch(positionUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
              "X-CSRFToken": getCsrfToken(form),
              "Content-Type": "application/json",
            },
            body: JSON.stringify({ bounds, anchors, rotation: 0 }),
          });
          if (res.ok) {
            if (toast) toast.update({ message: "Posición guardada.", kind: "success", spinner: false, duration: 1600 });
            closeModal();
          } else {
            if (toast) toast.update({ message: "No se pudo guardar. Probá de nuevo.", kind: "error", spinner: false, duration: 3500 });
          }
        } catch (err) {
          if (toast) toast.update({ message: "Error: " + (err && err.message ? err.message : err), kind: "error", spinner: false, duration: 3500 });
        } finally {
          saveBtn.disabled = false;
        }
      });
    }

    // ---- Affine solver from 3 GCP pairs ----
    function solveAffine3(src, dst) {
      const [[u0, v0], [u1, v1], [u2, v2]] = src;
      const [[x0, y0], [x1, y1], [x2, y2]] = dst;
      const det = u0 * (v1 - v2) - v0 * (u1 - u2) + (u1 * v2 - u2 * v1);
      if (Math.abs(det) < 1e-10) {
        return null;
      }
      const a = (x0 * (v1 - v2) - v0 * (x1 - x2) + (x1 * v2 - x2 * v1)) / det;
      const b = (u0 * (x1 - x2) - x0 * (u1 - u2) + (u1 * x2 - u2 * x1)) / det;
      const c = (u0 * (v1 * x2 - v2 * x1) - v0 * (u1 * x2 - u2 * x1) + x0 * (u1 * v2 - u2 * v1)) / det;
      const d = (y0 * (v1 - v2) - v0 * (y1 - y2) + (y1 * v2 - y2 * v1)) / det;
      const e = (u0 * (y1 - y2) - y0 * (u1 - u2) + (u1 * y2 - u2 * y1)) / det;
      const f = (u0 * (v1 * y2 - v2 * y1) - v0 * (u1 * y2 - u2 * y1) + y0 * (u1 * v2 - u2 * v1)) / det;
      return { a, b, c, d, e, f };
    }

    function gcpToAnchors(map, affine, W, H) {
      const { a, b, c, d, e, f } = affine;
      return [
        map.layerPointToLatLng(L.point(c, f)),
        map.layerPointToLatLng(L.point(a * W + c, d * W + f)),
        map.layerPointToLatLng(L.point(b * H + c, e * H + f)),
      ];
    }

    // ---- Wizard helpers ----
    function showWizardStep(id) {
      [stepDirEl, stepMapElWiz, stepImgEl, alignedEl].forEach((el) => {
        if (el) {
          el.hidden = el.id !== id;
        }
      });
    }

    function renderGCPList(container, points, labels) {
      if (!container) {
        return;
      }
      container.replaceChildren();
      labels.forEach((label, i) => {
        const row = document.createElement("div");
        row.className = "aerial-gcp-row" + (i < points.length ? " aerial-gcp-row--done" : "");
        if (i < points.length) {
          const p = points[i];
          row.textContent = `${label}: ${Number(p[0]).toFixed(5)}, ${Number(p[1]).toFixed(5)} ✓`;
        } else {
          row.textContent = `${label}: pendiente`;
        }
        container.appendChild(row);
      });
    }

    function clearGcpTempMarkers() {
      gcpTempMarkers.forEach((m) => m.remove());
      gcpTempMarkers = [];
    }

    function removeMapClickListener() {
      if (mapClickHandler) {
        whenMapReady((map) => {
          map.off("click", mapClickHandler);
          map.getContainer().style.cursor = "";
        });
        mapClickHandler = null;
      }
    }

    // ---- Step 1: Direction ----
    function enterStep1() {
      wizardStep = 1;
      gcpMapPoints = [];
      gcpImgPoints = [];
      selectedDirAngle = null;
      clearGcpTempMarkers();
      removeMapClickListener();
      modal.classList.remove("aerial-modal--compact");
      showWizardStep("aerial-step-dir");

      if (dirThumb && currentImageUrl) {
        dirThumb.src = currentImageUrl;
        dirThumb.style.transform = "";
      }
      if (dirConfirmBtn) {
        dirConfirmBtn.disabled = true;
      }

      document.querySelectorAll(".aerial-dir-btn").forEach((btn) => {
        btn.classList.remove("selected");
        btn.onclick = () => {
          document.querySelectorAll(".aerial-dir-btn").forEach((b) => b.classList.remove("selected"));
          btn.classList.add("selected");
          selectedDirAngle = Number(btn.dataset.angle);
          if (dirThumb) {
            dirThumb.style.transform = `rotate(${-selectedDirAngle}deg)`;
          }
          if (dirConfirmBtn) {
            dirConfirmBtn.disabled = false;
          }
        };
      });

      if (dirConfirmBtn) {
        dirConfirmBtn.onclick = enterStep2;
      }
    }

    // ---- Step 2: Map points ----
    function enterStep2() {
      wizardStep = 2;
      gcpMapPoints = [];
      clearGcpTempMarkers();
      showWizardStep("aerial-step-map");
      renderGCPList(mapGCPList, [], ["Punto 1", "Punto 2", "Punto 3"]);
      if (stepMapNextBtn) {
        stepMapNextBtn.disabled = true;
      }
      modal.classList.add("aerial-modal--compact");

      whenMapReady((map) => {
        map.getContainer().style.cursor = "crosshair";
        const colors = ["#e74c3c", "#2ecc71", "#3498db"];
        mapClickHandler = (e) => {
          if (gcpMapPoints.length >= 3) {
            return;
          }
          gcpMapPoints.push([e.latlng.lat, e.latlng.lng]);
          const marker = L.circleMarker(e.latlng, {
            radius: 9,
            color: "#fff",
            weight: 2.5,
            fillColor: colors[gcpMapPoints.length - 1],
            fillOpacity: 1,
          })
            .bindTooltip(`Punto ${gcpMapPoints.length}`, { permanent: true, direction: "top" })
            .addTo(map);
          gcpTempMarkers.push(marker);
          renderGCPList(mapGCPList, gcpMapPoints, ["Punto 1", "Punto 2", "Punto 3"]);
          if (gcpMapPoints.length === 3) {
            map.off("click", mapClickHandler);
            map.getContainer().style.cursor = "";
            mapClickHandler = null;
            if (stepMapNextBtn) {
              stepMapNextBtn.disabled = false;
            }
          }
        };
        map.on("click", mapClickHandler);
      });
    }

    // ---- Step 3: Image points ----
    function enterStep3() {
      wizardStep = 3;
      gcpImgPoints = [];
      modal.classList.remove("aerial-modal--compact");
      showWizardStep("aerial-step-img");
      renderGCPList(imgGCPList, [], ["Punto 1", "Punto 2", "Punto 3"]);
      if (alignBtn) {
        alignBtn.disabled = true;
      }

      if (gcpImg && currentImageUrl) {
        gcpImg.src = currentImageUrl;
      }

      const dirLabels = {
        0: "Norte", 45: "Noreste", 90: "Este", 135: "Sureste",
        180: "Sur", 225: "Suroeste", 270: "Oeste", 315: "Noroeste",
      };
      if (stepImgDescEl && selectedDirAngle != null) {
        const dirName = dirLabels[selectedDirAngle] || `${selectedDirAngle}°`;
        stepImgDescEl.innerHTML = `Hacé clic en los <strong>mismos 3 puntos</strong> en la imagen. <em>(Borde superior de la imagen apunta al ${dirName})</em>`;
      }

      if (imgPickerEl) {
        imgPickerEl.onclick = null;
        imgPickerEl.style.cursor = "crosshair";
        imgPickerEl.onclick = (e) => {
          if (gcpImgPoints.length >= 3) {
            return;
          }
          const target = gcpImg || imgPickerEl;
          const rect = target.getBoundingClientRect();
          const cx = e.clientX - rect.left;
          const cy = e.clientY - rect.top;
          const W = naturalImageSize ? naturalImageSize.width : rect.width;
          const H = naturalImageSize ? naturalImageSize.height : rect.height;
          const u = (cx / rect.width) * W;
          const v = (cy / rect.height) * H;
          gcpImgPoints.push([u, v]);
          renderGCPList(
            imgGCPList,
            gcpImgPoints.map(([pu, pv]) => [Number(pu.toFixed(1)), Number(pv.toFixed(1))]),
            ["Punto 1", "Punto 2", "Punto 3"]
          );
          if (gcpImgPoints.length === 3) {
            if (alignBtn) {
              alignBtn.disabled = false;
            }
            imgPickerEl.style.cursor = "default";
          }
        };
      }
    }

    // ---- Compute alignment from GCPs ----
    function computeAlignment() {
      whenMapReady((map) => {
        const W = naturalImageSize ? naturalImageSize.width : 1;
        const H = naturalImageSize ? naturalImageSize.height : 1;
        const src = gcpImgPoints;
        const dst = gcpMapPoints.map(([lat, lng]) => {
          const pt = map.latLngToLayerPoint(L.latLng(lat, lng));
          return [pt.x, pt.y];
        });
        const affine = solveAffine3(src, dst);
        if (!affine) {
          window.alert("Los puntos son colineales o coincidentes. Elegí 3 puntos que formen un triángulo.");
          return;
        }
        controlAnchors = gcpToAnchors(map, affine, W, H);
        const bounds = boundsFromAnchors(map, controlAnchors);
        if (!bounds) {
          return;
        }
        if (overlay) {
          overlay.setBounds(bounds);
          overlay.setUrl(currentImageUrl);
        } else {
          overlay = L.imageOverlay(currentImageUrl, bounds, {
            opacity: 0.85,
            interactive: false,
          }).addTo(map);
        }
        applyAffineOverlay(map);
        overlay.once("load", () => applyAffineOverlay(map));
        bindAffineRefresh(map);
        map.fitBounds(overlay.getBounds(), { padding: [20, 20], maxZoom: maxZoomMinusOne(map) });
        clearGcpTempMarkers();
        if (imgPickerEl) {
          imgPickerEl.onclick = null;
          imgPickerEl.style.cursor = "";
        }
        showAlignedState();
      });
    }

    function showAlignedState() {
      modal.classList.remove("aerial-modal--compact");
      showWizardStep("aerial-aligned");
      wizardStep = 0;
      const hasAnchors = Array.isArray(controlAnchors) && controlAnchors.length === 3;
      if (saveBtn) {
        saveBtn.disabled = !hasAnchors;
      }
      if (savedMsg) {
        savedMsg.hidden = true;
        if (!hasAnchors) {
          savedMsg.hidden = false;
          savedMsg.textContent = "Este mapa no esta calibrado. Toca Recalibrar para alinearlo sobre el mapa.";
        } else {
          savedMsg.textContent = "Posición guardada.";
        }
      }
    }

    // ---- Wizard navigation handlers ----
    if (stepMapBackBtn) {
      stepMapBackBtn.addEventListener("click", () => {
        removeMapClickListener();
        clearGcpTempMarkers();
        enterStep1();
      });
    }

    if (stepMapNextBtn) {
      stepMapNextBtn.addEventListener("click", enterStep3);
    }

    if (stepImgBackBtn) {
      stepImgBackBtn.addEventListener("click", () => {
        gcpMapPoints = [];
        clearGcpTempMarkers();
        if (imgPickerEl) {
          imgPickerEl.onclick = null;
          imgPickerEl.style.cursor = "";
        }
        enterStep2();
      });
    }

    if (alignBtn) {
      alignBtn.addEventListener("click", computeAlignment);
    }

    function triggerRecalibrate() {
      if (savedMsg) savedMsg.hidden = true;
      openSplitRecalibrate();
    }

    if (recalibrateBtn) {
      recalibrateBtn.addEventListener("click", triggerRecalibrate);
    }
    if (recalibrateTopBtn) {
      recalibrateTopBtn.addEventListener("click", triggerRecalibrate);
    }

    // ====================================================================
    // Split-screen recalibration view (aerial image left, real map right)
    // ====================================================================
    const splitPanel = document.getElementById("aerial-split");
    const splitImg = document.getElementById("aerial-split-img");
    const splitImgWrap = document.getElementById("aerial-split-image-wrap");
    const splitMapEl = document.getElementById("aerial-split-map");
    const splitImgCounter = document.getElementById("aerial-split-img-counter");
    const splitMapCounter = document.getElementById("aerial-split-map-counter");
    const splitHint = document.getElementById("aerial-split-hint");
    const splitResetBtn = document.getElementById("aerial-split-reset");
    const splitSaveBtn = document.getElementById("aerial-split-save");
    const splitCloseBtn = document.getElementById("aerial-split-close");
    const splitRotInput = document.getElementById("aerial-split-rotation");
    const splitRotLabel = document.getElementById("aerial-split-rotation-label");
    const splitRotLeftBtn = document.getElementById("aerial-split-rot-left");
    const splitRotRightBtn = document.getElementById("aerial-split-rot-right");
    const splitRotFineLeftBtn = document.getElementById("aerial-split-rot-fine-left");
    const splitRotFineRightBtn = document.getElementById("aerial-split-rot-fine-right");
    const splitRotResetBtn = document.getElementById("aerial-split-rot-reset");
    let splitImgRotation = 0; // degrees, clockwise
    let splitTransparentUrl = null; // PNG version with near-black pixels alpha=0

    // Replace near-black pixels with full transparency so the stitching's
    // black borders disappear (the saved file is JPEG, which has no alpha).
    function makeBlackTransparentPNG(srcUrl, threshold = 12) {
      return new Promise((resolve) => {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = () => {
          try {
            const canvas = document.createElement("canvas");
            canvas.width = img.naturalWidth;
            canvas.height = img.naturalHeight;
            const ctx = canvas.getContext("2d");
            ctx.drawImage(img, 0, 0);
            const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
            const px = imgData.data;
            for (let i = 0; i < px.length; i += 4) {
              if (px[i] <= threshold && px[i + 1] <= threshold && px[i + 2] <= threshold) {
                px[i + 3] = 0;
              }
            }
            ctx.putImageData(imgData, 0, 0);
            canvas.toBlob((blob) => {
              if (!blob) { resolve(srcUrl); return; }
              resolve(URL.createObjectURL(blob));
            }, "image/png");
          } catch (err) {
            // CORS or memory issue — fall back to original URL
            resolve(srcUrl);
          }
        };
        img.onerror = () => resolve(srcUrl);
        img.src = srcUrl;
      });
    }

    function revokeSplitTransparentUrl() {
      if (splitTransparentUrl && splitTransparentUrl.startsWith("blob:")) {
        URL.revokeObjectURL(splitTransparentUrl);
      }
      splitTransparentUrl = null;
    }

    let splitMap = null;
    let splitImgPoints = [];   // [[px, py], ...]
    let splitMapPoints = [];   // [[lat, lng], ...]
    let splitImgMarkers = [];
    let splitMapMarkers = [];
    let splitPreviewOverlay = null;
    let splitPreviewAnchors = null;
    let splitPreviewBounds = null;
    let splitAnchorMarkers = [];
    let splitOverlayAffineBound = false;
    let splitState = "picking"; // "picking" | "preview"
    const SPLIT_COLORS = [
      "#e74c3c", "#2ecc71", "#3498db", "#f1c40f",
      "#9b59b6", "#1abc9c", "#e67e22", "#34495e",
    ];

    function splitColorFor(idx) {
      return SPLIT_COLORS[(idx - 1) % SPLIT_COLORS.length];
    }

    // Solves a 3x3 linear system A x = b via Cramer's rule. Returns null if singular.
    function solve3x3(A, b) {
      const det = (m) =>
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) -
        m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) +
        m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
      const d = det(A);
      if (Math.abs(d) < 1e-12) return null;
      const Ax = [[b[0], A[0][1], A[0][2]], [b[1], A[1][1], A[1][2]], [b[2], A[2][1], A[2][2]]];
      const Ay = [[A[0][0], b[0], A[0][2]], [A[1][0], b[1], A[1][2]], [A[2][0], b[2], A[2][2]]];
      const Az = [[A[0][0], A[0][1], b[0]], [A[1][0], A[1][1], b[1]], [A[2][0], A[2][1], b[2]]];
      return [det(Ax) / d, det(Ay) / d, det(Az) / d];
    }

    // Least-squares affine fit. src[i] = (u, v), dst[i] = (x, y).
    // Returns {a, b, c, d, e, f} where x = a*u + b*v + c, y = d*u + e*v + f.
    function solveAffineLeastSquares(src, dst) {
      const n = src.length;
      if (n < 3 || dst.length !== n) return null;
      let suu = 0, suv = 0, su = 0, svv = 0, sv = 0;
      let sux = 0, svx = 0, sx = 0;
      let suy = 0, svy = 0, sy = 0;
      for (let i = 0; i < n; i++) {
        const [u, v] = src[i];
        const [x, y] = dst[i];
        suu += u * u; suv += u * v; su += u;
        svv += v * v; sv += v;
        sux += u * x; svx += v * x; sx += x;
        suy += u * y; svy += v * y; sy += y;
      }
      const M = [
        [suu, suv, su],
        [suv, svv, sv],
        [su,  sv,  n],
      ];
      const abc = solve3x3(M, [sux, svx, sx]);
      const def = solve3x3(M, [suy, svy, sy]);
      if (!abc || !def) return null;
      return {
        a: abc[0], b: abc[1], c: abc[2],
        d: def[0], e: def[1], f: def[2],
      };
    }

    function ensureSplitMap() {
      if (splitMap || !window.L || !splitMapEl) return splitMap;
      const lat = Number.parseFloat(splitPanel.dataset.lat || "");
      const lon = Number.parseFloat(splitPanel.dataset.lon || "");
      const farmMap = window.miFincaFarmMap;
      const fallbackCenter = Number.isFinite(lat) && Number.isFinite(lon) ? [lat, lon] : [10, -84];
      const initialCenter = farmMap ? farmMap.getCenter() : fallbackCenter;
      const initialZoom = farmMap ? farmMap.getZoom() : 17;
      splitMap = L.map(splitMapEl, { zoomControl: true, attributionControl: false }).setView(
        initialCenter,
        initialZoom
      );
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        { maxZoom: 21, attribution: "Tiles &copy; Esri" }
      ).addTo(splitMap);

      // Drop a marker on the farm location, if known.
      if (Number.isFinite(lat) && Number.isFinite(lon)) {
        L.marker([lat, lon]).addTo(splitMap);
      }

      // Draw the farm polygon (if any) so the user can see the same shape
      // they drew on the original map.
      const polygonInput = document.getElementById("id_polygon_json");
      if (polygonInput && polygonInput.value) {
        try {
          const geometry = JSON.parse(polygonInput.value);
          const layer = L.geoJSON(geometry, {
            style: {
              color: "#9ccc3c",
              weight: 2,
              fillColor: "#9ccc3c",
              fillOpacity: 0.18,
            },
          }).addTo(splitMap);
          if (!farmMap && layer.getBounds && layer.getBounds().isValid()) {
            splitMap.fitBounds(layer.getBounds(), { padding: [20, 20], maxZoom: maxZoomMinusOne(splitMap) });
          }
        } catch (err) {
          // ignore malformed polygon
        }
      }

      splitMap.on("click", (e) => {
        if (splitState !== "picking") return;
        splitMapPoints.push([e.latlng.lat, e.latlng.lng]);
        const idx = splitMapPoints.length;
        const marker = L.circleMarker(e.latlng, {
          radius: 10, color: "#fff", weight: 2.5,
          fillColor: splitColorFor(idx), fillOpacity: 1,
        }).bindTooltip(`${idx}`, { permanent: true, direction: "top" }).addTo(splitMap);
        splitMapMarkers.push(marker);
        refreshSplitState();
      });
      return splitMap;
    }

    function refreshSplitState() {
      if (splitImgCounter) splitImgCounter.textContent = `${splitImgPoints.length} puntos`;
      if (splitMapCounter) splitMapCounter.textContent = `${splitMapPoints.length} puntos`;
      if (splitState === "preview") {
        if (splitHint) splitHint.textContent = "Arrastrá las 3 esquinas para acomodar la imagen sobre el mapa. Cuando se vea bien, confirmá.";
        if (splitResetBtn) splitResetBtn.textContent = "Reajustar puntos";
        if (splitSaveBtn) {
          splitSaveBtn.textContent = "Confirmar y guardar";
          splitSaveBtn.disabled = false;
        }
        return;
      }
      const matched = splitImgPoints.length === splitMapPoints.length;
      const enough = splitImgPoints.length >= 3 && splitMapPoints.length >= 3;
      const ready = matched && enough;
      if (splitResetBtn) splitResetBtn.textContent = "Reiniciar puntos";
      if (splitSaveBtn) {
        splitSaveBtn.textContent = "Alinear y previsualizar";
        splitSaveBtn.disabled = !ready;
      }
      if (splitHint) {
        if (ready) {
          splitHint.textContent = `Tenes ${splitImgPoints.length} puntos en cada lado. Podés agregar mas para un ajuste mas fino o tocar Alinear.`;
        } else if (!matched) {
          splitHint.textContent = "El numero de puntos en la imagen y en el mapa debe coincidir. Emparejalos por orden.";
        } else {
          splitHint.textContent = "Hacé click en un punto reconocible de la imagen y luego en su ubicación exacta del mapa. Necesitas al menos 3 pares.";
        }
      }
    }

    function clearSplitPreviewOverlay() {
      if (splitPreviewOverlay && splitMap) {
        splitPreviewOverlay.remove();
      }
      splitPreviewOverlay = null;
      splitPreviewAnchors = null;
      splitPreviewBounds = null;
      clearSplitAnchorMarkers();
    }

    function clearSplitAnchorMarkers() {
      splitAnchorMarkers.forEach((m) => m.remove());
      splitAnchorMarkers = [];
    }

    // Compute the affine-transformed bounds + CSS matrix from 3 anchors on a
    // given map. Mirrors applyAffineOverlay() but parameterised so it can run
    // on the split map.
    function affineGeometryFor(map, anchors, opts) {
      if (!anchors || anchors.length !== 3) return null;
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
      const minX = Math.min(...points.map((p) => p.x));
      const minY = Math.min(...points.map((p) => p.y));
      const maxX = Math.max(...points.map((p) => p.x));
      const maxY = Math.max(...points.map((p) => p.y));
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

    function applySplitOverlay(opts) {
      if (!splitPreviewOverlay || !splitMap || !splitPreviewAnchors) return;
      const geom = affineGeometryFor(splitMap, splitPreviewAnchors, opts);
      if (!geom) return;
      // Avoid setBounds during zoom animation — it triggers internal repositioning.
      if (!opts) {
        splitPreviewOverlay.setBounds(geom.bounds);
      }
      const img = splitPreviewOverlay.getElement();
      if (!img) return;
      img.style.width = `${geom.width}px`;
      img.style.height = `${geom.height}px`;
      img.style.transformOrigin = "0 0";
      img.style.transform = [
        `translate3d(${geom.translate.x}px, ${geom.translate.y}px, 0px)`,
        `matrix(${geom.matrix.a}, ${geom.matrix.b}, ${geom.matrix.c}, ${geom.matrix.d}, ${geom.matrix.e}, ${geom.matrix.f})`,
      ].join(" ");
    }

    function recomputeSplitPreviewBoundsFromAnchors() {
      if (!splitPreviewAnchors) return;
      const lats = splitPreviewAnchors.map((p) => p.lat);
      const lngs = splitPreviewAnchors.map((p) => p.lng);
      splitPreviewBounds = [
        [Math.min(...lats), Math.min(...lngs)],
        [Math.max(...lats), Math.max(...lngs)],
      ];
    }

    function placeSplitAnchorMarkers() {
      if (!splitMap || !splitPreviewAnchors) return;
      clearSplitAnchorMarkers();
      const labels = ["sup-izq", "sup-der", "inf-izq"];
      splitPreviewAnchors.forEach((latLng, idx) => {
        const marker = L.marker(latLng, {
          draggable: true,
          title: `Esquina ${labels[idx]} — arrastrá para reposicionar`,
        }).addTo(splitMap);
        marker.bindTooltip(labels[idx], { permanent: true, direction: "top", offset: [0, -8] });
        marker.on("drag", () => {
          splitPreviewAnchors[idx] = marker.getLatLng();
          applySplitOverlay();
        });
        marker.on("dragend", () => {
          splitPreviewAnchors[idx] = marker.getLatLng();
          recomputeSplitPreviewBoundsFromAnchors();
          applySplitOverlay();
        });
        splitAnchorMarkers.push(marker);
      });
    }

    function resetSplitPoints() {
      splitImgPoints = [];
      splitMapPoints = [];
      splitImgMarkers.forEach((el) => el.remove());
      splitImgMarkers = [];
      if (splitMap) {
        splitMapMarkers.forEach((m) => m.remove());
      }
      splitMapMarkers = [];
      clearSplitPreviewOverlay();
      splitState = "picking";
      refreshSplitState();
    }

    function exitPreviewKeepingPoints() {
      clearSplitPreviewOverlay();
      splitState = "picking";
      // Restore the click markers (they were dimmed/hidden in preview).
      splitImgMarkers.forEach((el) => (el.style.display = ""));
      splitMapMarkers.forEach((m) => m.setStyle && m.setStyle({ opacity: 1, fillOpacity: 1 }));
      refreshSplitState();
    }

    // Use the layout (unrotated) size of the image plus its visual center to
    // map between display coordinates (where the user clicks) and natural
    // pixel coordinates of the image. With CSS rotate(), the layout box stays
    // the same — only the visual is rotated around its center.
    function splitImgGeometry() {
      const rect = splitImg.getBoundingClientRect();
      // For a transform: rotate(θ) around center, the AABB center matches the
      // image's layout center, so we can derive it from getBoundingClientRect.
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      const lw = splitImg.offsetWidth || 1;
      const lh = splitImg.offsetHeight || 1;
      const W = splitImg.naturalWidth || 1;
      const H = splitImg.naturalHeight || 1;
      const theta = (splitImgRotation * Math.PI) / 180;
      return { cx, cy, lw, lh, W, H, theta };
    }

    function naturalPixelFromClient(clientX, clientY) {
      const g = splitImgGeometry();
      const dx = clientX - g.cx;
      const dy = clientY - g.cy;
      // Inverse rotation: bring click into the unrotated layout space.
      const ux = dx * Math.cos(-g.theta) - dy * Math.sin(-g.theta);
      const uy = dx * Math.sin(-g.theta) + dy * Math.cos(-g.theta);
      // Convert layout px → natural px.
      const px = (ux / g.lw) * g.W + g.W / 2;
      const py = (uy / g.lh) * g.H + g.H / 2;
      if (px < 0 || py < 0 || px > g.W || py > g.H) return null;
      return [px, py];
    }

    function clientFromNaturalPixel(px, py) {
      const g = splitImgGeometry();
      // Natural px → centered layout px.
      const ux = (px / g.W - 0.5) * g.lw;
      const uy = (py / g.H - 0.5) * g.lh;
      // Forward rotation.
      const dx = ux * Math.cos(g.theta) - uy * Math.sin(g.theta);
      const dy = ux * Math.sin(g.theta) + uy * Math.cos(g.theta);
      return { x: g.cx + dx, y: g.cy + dy };
    }

    function placeSplitImgMarker(px, py, idx) {
      if (!splitImg || !splitImgWrap) return;
      const wrapRect = splitImgWrap.getBoundingClientRect();
      const client = clientFromNaturalPixel(px, py);
      const left = client.x - wrapRect.left + splitImgWrap.scrollLeft;
      const top = client.y - wrapRect.top + splitImgWrap.scrollTop;
      const node = document.createElement("span");
      node.className = "aerial-split__image-marker";
      node.textContent = String(idx);
      node.style.left = `${left}px`;
      node.style.top = `${top}px`;
      node.style.background = splitColorFor(idx);
      splitImgWrap.appendChild(node);
      splitImgMarkers.push(node);
    }

    function refreshAllImgMarkers() {
      splitImgMarkers.forEach((el) => el.remove());
      splitImgMarkers = [];
      splitImgPoints.forEach(([px, py], i) => {
        placeSplitImgMarker(px, py, i + 1);
      });
    }

    function handleSplitImgClick(event) {
      if (splitState !== "picking") return;
      if (!splitImg.naturalWidth || !splitImg.naturalHeight) return;
      const natural = naturalPixelFromClient(event.clientX, event.clientY);
      if (!natural) return;
      splitImgPoints.push(natural);
      placeSplitImgMarker(natural[0], natural[1], splitImgPoints.length);
      refreshSplitState();
    }

    function applySplitImgRotation() {
      if (!splitImg) return;
      splitImg.style.transformOrigin = "center center";
      splitImg.style.transform = `rotate(${splitImgRotation}deg)`;
      if (splitRotInput) splitRotInput.value = String(splitImgRotation);
      if (splitRotLabel) splitRotLabel.textContent = `${splitImgRotation}°`;
      // Reposition existing markers to follow the rotated image.
      refreshAllImgMarkers();
    }

    function setSplitImgRotation(deg) {
      let normalized = deg;
      while (normalized > 180) normalized -= 360;
      while (normalized < -180) normalized += 360;
      splitImgRotation = Math.round(normalized);
      applySplitImgRotation();
    }

    function openSplitRecalibrate() {
      if (!splitPanel || !currentImageUrl) {
        if (!currentImageUrl) {
          window.alert("Falta la imagen aérea. Subí un video primero.");
        }
        return;
      }
      closeModal();
      // Show the raw image first so the UI is not blank while we process it,
      // then swap to the transparent PNG version once ready.
      splitImg.src = currentImageUrl;
      revokeSplitTransparentUrl();
      makeBlackTransparentPNG(currentImageUrl).then((processedUrl) => {
        splitTransparentUrl = processedUrl;
        if (splitTransparentUrl !== currentImageUrl) {
          splitImg.src = splitTransparentUrl;
        }
      });
      splitPanel.hidden = false;
      document.body.classList.add("aerial-open");
      setSplitImgRotation(0);
      resetSplitPoints();
      ensureSplitMap();
      // Sync the split map with the current view of the original farm map
      // (the user may have panned/zoomed to the area they want to calibrate).
      requestAnimationFrame(() => {
        if (!splitMap) return;
        splitMap.invalidateSize();
        const farmMap = window.miFincaFarmMap;
        if (farmMap) {
          splitMap.setView(farmMap.getCenter(), farmMap.getZoom());
        } else {
          const polygonInput = document.getElementById("id_polygon_json");
          if (polygonInput && polygonInput.value) {
            try {
              const geometry = JSON.parse(polygonInput.value);
              const layer = L.geoJSON(geometry);
              if (layer.getBounds().isValid()) {
                splitMap.fitBounds(layer.getBounds(), { padding: [20, 20], maxZoom: maxZoomMinusOne(splitMap) });
              }
            } catch (err) {
              // ignore
            }
          }
        }
      });
      splitImg.removeEventListener("click", handleSplitImgClick);
      splitImg.addEventListener("click", handleSplitImgClick);
    }

    function closeSplitRecalibrate() {
      if (!splitPanel) return;
      splitPanel.hidden = true;
      document.body.classList.remove("aerial-open");
      splitImg.removeEventListener("click", handleSplitImgClick);
      revokeSplitTransparentUrl();
    }

    function buildSplitAlignment() {
      if (!splitMap) return null;
      const matched = splitImgPoints.length === splitMapPoints.length;
      const enough = splitImgPoints.length >= 3;
      if (!matched || !enough) return null;
      const W = splitImg.naturalWidth || 1;
      const H = splitImg.naturalHeight || 1;
      const dst = splitMapPoints.map(([lat, lng]) => {
        const pt = splitMap.latLngToLayerPoint(L.latLng(lat, lng));
        return [pt.x, pt.y];
      });
      const affine = solveAffineLeastSquares(splitImgPoints, dst);
      if (!affine) return null;
      const anchorsLatLng = gcpToAnchors(splitMap, affine, W, H);
      const lats = anchorsLatLng.map((p) => p.lat);
      const lngs = anchorsLatLng.map((p) => p.lng);
      const bounds = [
        [Math.min(...lats), Math.min(...lngs)],
        [Math.max(...lats), Math.max(...lngs)],
      ];
      return { anchorsLatLng, bounds };
    }

    function enterPreviewState() {
      const result = buildSplitAlignment();
      if (!result) {
        window.alert("No pude calcular la sobreposición con esos puntos. Asegurate de que no sean colineales y reintentá.");
        return;
      }
      splitState = "preview";
      splitPreviewAnchors = result.anchorsLatLng;
      splitPreviewBounds = result.bounds;
      // Hide the click markers — anchors take over the UI.
      splitImgMarkers.forEach((el) => (el.style.display = "none"));
      splitMapMarkers.forEach((m) => m.setStyle && m.setStyle({ opacity: 0.3, fillOpacity: 0.3 }));

      // Initial overlay bounds are just a hint; applySplitOverlay then warps
      // the image element via CSS matrix using the 3 anchors.
      const initialBounds = L.latLngBounds(
        L.latLng(result.bounds[0][0], result.bounds[0][1]),
        L.latLng(result.bounds[1][0], result.bounds[1][1])
      );
      const overlayUrl = splitTransparentUrl || currentImageUrl;
      splitPreviewOverlay = L.imageOverlay(overlayUrl, initialBounds, {
        opacity: 0.85,
        interactive: false,
      }).addTo(splitMap);
      applySplitOverlay();
      splitPreviewOverlay.once("load", applySplitOverlay);
      if (!splitOverlayAffineBound) {
        splitMap.on("zoomanim", (e) => {
          applySplitOverlay({ toZoom: e.zoom, toCenter: e.center });
        });
        splitMap.on("zoomend viewreset moveend", () => applySplitOverlay());
        splitOverlayAffineBound = true;
      }
      placeSplitAnchorMarkers();
      splitMap.fitBounds(initialBounds, { padding: [40, 40], maxZoom: maxZoomMinusOne(splitMap) });
      refreshSplitState();
    }

    async function commitSplitAlignment() {
      if (!splitPreviewAnchors || !splitPreviewBounds) return;
      const anchors = splitPreviewAnchors.map((latLng) => [latLng.lat, latLng.lng]);
      const toast = window.MiFincaUtils && window.MiFincaUtils.showToast
        ? window.MiFincaUtils.showToast({ message: "Guardando calibración...", spinner: true })
        : null;
      splitSaveBtn.disabled = true;
      try {
        const res = await fetch(positionUrl, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "X-CSRFToken": getCsrfToken(form),
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ bounds: splitPreviewBounds, anchors, rotation: 0 }),
        });
        if (!res.ok) {
          if (toast) toast.update({ message: "No se pudo guardar la calibración. Probá de nuevo.", kind: "error", spinner: false, duration: 3500 });
          splitSaveBtn.disabled = false;
          return;
        }
        controlAnchors = splitPreviewAnchors;
        if (toast) toast.update({ message: "Calibración guardada correctamente.", kind: "success", spinner: false, duration: 1800 });
        closeSplitRecalibrate();
        await fetchStatus({ revealTransient: true });
      } catch (err) {
        if (toast) toast.update({ message: "Error al guardar: " + (err && err.message ? err.message : err), kind: "error", spinner: false, duration: 3500 });
        splitSaveBtn.disabled = false;
      }
    }

    function handleSplitSaveClick() {
      if (splitState === "preview") {
        commitSplitAlignment();
      } else {
        enterPreviewState();
      }
    }

    function handleSplitResetClick() {
      if (splitState === "preview") {
        exitPreviewKeepingPoints();
      } else {
        resetSplitPoints();
      }
    }

    if (splitResetBtn) splitResetBtn.addEventListener("click", handleSplitResetClick);
    if (splitCloseBtn) splitCloseBtn.addEventListener("click", closeSplitRecalibrate);
    if (splitSaveBtn) splitSaveBtn.addEventListener("click", handleSplitSaveClick);

    if (splitRotInput) {
      splitRotInput.addEventListener("input", (e) => {
        setSplitImgRotation(Number(e.target.value) || 0);
      });
    }
    if (splitRotLeftBtn) splitRotLeftBtn.addEventListener("click", () => setSplitImgRotation(splitImgRotation - 90));
    if (splitRotRightBtn) splitRotRightBtn.addEventListener("click", () => setSplitImgRotation(splitImgRotation + 90));
    if (splitRotFineLeftBtn) splitRotFineLeftBtn.addEventListener("click", () => setSplitImgRotation(splitImgRotation - 5));
    if (splitRotFineRightBtn) splitRotFineRightBtn.addEventListener("click", () => setSplitImgRotation(splitImgRotation + 5));
    if (splitRotResetBtn) splitRotResetBtn.addEventListener("click", () => setSplitImgRotation(0));

    // Initial silent fetch so a previously generated map is restored even
    // before the user opens the modal.
    fetchStatus();
  });
})();
