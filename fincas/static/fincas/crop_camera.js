(function () {
  "use strict";

  // Modo "Cámara" del alta de planta: el usuario toma/sube una foto, la IA
  // identifica la planta y prellena cultivo, especie, variedad, tipo, etapa y
  // estado. Todo queda editable antes de guardar.

  var intake = document.querySelector("[data-camera-intake]");
  if (!intake) return;

  var identifyUrl = intake.dataset.identifyUrl;
  var input = intake.querySelector("[data-camera-input]");
  var uploadInput = intake.querySelector("[data-camera-upload-input]");
  var triggerBtn = intake.querySelector("[data-camera-trigger]");
  var uploadBtn = intake.querySelector("[data-camera-upload]");
  var analyzeBtn = intake.querySelector("[data-camera-analyze]");
  var preview = intake.querySelector("[data-camera-preview]");
  var previewImg = intake.querySelector("[data-camera-preview-img]");
  var statusEl = intake.querySelector("[data-camera-status]");
  var resultEl = intake.querySelector("[data-camera-result]");
  var cameraStepper = document.getElementById("crop-camera-stepper");
  var cameraImageDataInput = document.getElementById("crop-camera-image-data");
  var cameraImageNameInput = document.getElementById("crop-camera-image-name");
  var cameraImageTypeInput = document.getElementById("crop-camera-image-type");

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }

  function showResult(s) {
    if (!resultEl) return;
    var name = ((s && (s.crop_name || s.species_name)) || "").trim();
    if (!name) { resultEl.hidden = true; resultEl.innerHTML = ""; return; }
    var sci = (s.species_name || "").trim();
    var extra = sci && sci.toLowerCase() !== name.toLowerCase()
      ? '<span class="crop-camera-result__sci">' + esc(sci) + "</span>" : "";
    resultEl.innerHTML =
      '<span class="crop-camera-result__label">Planta identificada</span>' +
      '<strong class="crop-camera-result__name">' + esc(name) + "</strong>" + extra;
    resultEl.hidden = false;
  }

  var imagesInput = document.getElementById("id_images");
  var categoryField = document.querySelector(".crop-category-field");
  var pickedFile = null;

  window.MiFincaCropCamera = window.MiFincaCropCamera || {};
  window.MiFincaCropCamera.getPickedFile = function () { return pickedFile; };

  function byId(id) { return document.getElementById(id); }

  function csrfToken() {
    var m = document.cookie.match(/csrftoken=([^;]+)/);
    if (m) return m[1];
    var el = document.querySelector("[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }

  function setStatus(msg, kind) {
    if (!statusEl) return;
    if (!msg) { statusEl.hidden = true; statusEl.textContent = ""; statusEl.style.color = ""; return; }
    statusEl.hidden = false;
    statusEl.textContent = msg;
    statusEl.style.color = kind === "error" ? "#b91c1c" : (kind === "ok" ? "#15803d" : "");
  }

  function selectedMode() {
    var checked = document.querySelector('input[name="record_mode"]:checked');
    return checked ? checked.value : "";
  }

  function emit(name, detail) {
    document.dispatchEvent(new CustomEvent(name, { detail: detail || {} }));
  }

  function syncVisibility() {
    var isCamera = selectedMode() === "camara";
    if (!cameraStepper) {
      intake.hidden = !isCamera;
    }
    // En modo cámara mostramos el tipo detectado para que el usuario lo vea/edite.
    if (categoryField) categoryField.hidden = !isCamera;
  }

  function setFieldValue(id, value) {
    var el = byId(id);
    if (!el || value == null || value === "") return;
    el.value = value;
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // Coloca el archivo capturado en el input de imágenes para que se guarde al enviar.
  function pushFileToImages(file) {
    if (!imagesInput || !file || typeof DataTransfer === "undefined") return;
    try {
      var dt = new DataTransfer();
      dt.items.add(file);
      imagesInput.files = dt.files;
    } catch (e) { /* algunos navegadores no permiten setear files; la foto seguirá visible en preview */ }
  }

  function setCameraImageBackup(file) {
    if (!file || !cameraImageDataInput) return;
    if (cameraImageNameInput) cameraImageNameInput.value = file.name || "foto-camara.jpg";
    if (cameraImageTypeInput) cameraImageTypeInput.value = file.type || "image/jpeg";
    if (typeof FileReader === "undefined") return;
    var reader = new FileReader();
    reader.onload = function () {
      cameraImageDataInput.value = typeof reader.result === "string" ? reader.result : "";
    };
    reader.onerror = function () {
      cameraImageDataInput.value = "";
    };
    reader.readAsDataURL(file);
  }

  function onFilePicked(file) {
    pickedFile = file;
    var objUrl = URL.createObjectURL(file);
    if (previewImg) previewImg.src = objUrl;
    if (preview) preview.hidden = false;
    if (resultEl) { resultEl.hidden = true; resultEl.innerHTML = ""; }
    pushFileToImages(file);
    setCameraImageBackup(file);
    emit("mifinca:camera-photo-picked", { fileName: file.name || "", photoUrl: objUrl });
    setStatus("Foto lista. Consultando al agente...", "ok");
    if (selectedMode() === "camara") {
      analyze();
    }
  }

  function applySuggestions(s) {
    if (!s) return;
    setFieldValue("id_crop_name", s.crop_name);
    setFieldValue("id_species_name", s.species_name);
    setFieldValue("id_variety_name", s.variety_name);
    setFieldValue("id_category", s.category);
    setFieldValue("id_phenological_stage", s.phenological_stage);
    setFieldValue("id_health_status", s.health_status);
    showResult(s);
    var bits = [];
    if (s.confidence) bits.push("Confianza: " + s.confidence);
    if (s.notes) bits.push(s.notes);
    setStatus(
      "Listo ✓ Revisa el nombre y toca “Adelante”." + (bits.length ? " " + bits.join(" · ") : ""),
      "ok"
    );
  }

  function analyze() {
    if (!pickedFile) { setStatus("Primero toma o sube una foto.", "error"); return; }
    if (!identifyUrl) {
      setStatus("La identificacion con IA no esta configurada. Puedes llenar los datos manualmente.", "error");
      emit("mifinca:camera-analysis-complete", { ok: false, error: "sin_url" });
      return;
    }
    if (analyzeBtn) analyzeBtn.disabled = true;
    setStatus("Analizando la foto con IA...");
    var fd = new FormData();
    fd.append("image", pickedFile);
    fetch(identifyUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "x-csrftoken": csrfToken() },
      body: fd,
    })
      .then(function (r) { return r.json().catch(function () { throw new Error("Respuesta inválida"); }); })
      .then(function (data) {
        if (!data.ok) throw new Error(data.error || "No se pudo identificar.");
        applySuggestions(data.suggestions);
        emit("mifinca:camera-analysis-complete", { ok: true, suggestions: data.suggestions || {} });
      })
      .catch(function (err) {
        setStatus("Error: " + err.message + " Puedes llenar los datos manualmente.", "error");
        emit("mifinca:camera-analysis-complete", { ok: false, error: err.message || "" });
      })
      .finally(function () {
        if (analyzeBtn) {
          analyzeBtn.disabled = false;
          // Solo aparece después del primer intento de identificación.
          analyzeBtn.hidden = false;
        }
      });
  }

  function openCameraInput() {
    if (input) {
      try { input.click(); } catch (e) { /* ignore */ }
    }
  }

  // El input de cámara se escucha siempre (ya no depende de un botón "Tomar foto").
  if (input) {
    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      if (file) onFilePicked(file);
    });
  }
  // Inputs/botones heredados (por si existieran): sin "capture" para elegir archivo.
  if (uploadInput) {
    uploadInput.addEventListener("change", function () {
      var file = uploadInput.files && uploadInput.files[0];
      if (file) onFilePicked(file);
    });
  }
  if (triggerBtn && input) {
    triggerBtn.addEventListener("click", openCameraInput);
  }
  if (uploadBtn && uploadInput) {
    uploadBtn.addEventListener("click", function () { uploadInput.click(); });
  }
  if (analyzeBtn) analyzeBtn.addEventListener("click", analyze);

  document.querySelectorAll('input[name="record_mode"]').forEach(function (radio) {
    radio.addEventListener("change", syncVisibility);
  });

  // Al elegir "Cámara" se abre la cámara de inmediato. Se usa "click" (no "change")
  // para que vuelva a abrir si el usuario cancela y toca la tarjeta otra vez.
  // El botón "Reintentar IA" solo aparece tras el primer intento de identificación.
  var cameraRadio = document.querySelector('input[name="record_mode"][value="camara"]');
  if (cameraRadio) {
    cameraRadio.addEventListener("click", function () {
      if (selectedMode() !== "camara") return;
      if (analyzeBtn && !pickedFile) analyzeBtn.hidden = true;
      openCameraInput();
    });
  }
  syncVisibility();
})();
