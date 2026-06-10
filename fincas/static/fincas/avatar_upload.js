function initAvatarUpload() {
  const input = document.getElementById("id_avatar");
  const clearBox = document.getElementById("id_avatar_clear");
  const preview = document.querySelector("[data-avatar-preview]");
  const filename = document.querySelector("[data-avatar-filename]");
  if (!input || !preview) {
    return;
  }

  const initialSrc = preview.dataset.initialSrc || "";

  preview.addEventListener("click", () => {
    input.click();
  });

  preview.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      input.click();
    }
  });

  function setPlaceholder() {
    preview.innerHTML = "<span class=\"avatar-placeholder\">Sin foto</span>";
  }

  function setImage(src) {
    preview.innerHTML = `<img src="${src}" alt="Avatar">`;
  }

  function updateFilename(text) {
    if (filename) {
      filename.textContent = text;
    }
  }

  if (!initialSrc) {
    setPlaceholder();
  }

  input.addEventListener("change", () => {
    const file = input.files && input.files[0];
    if (!file) {
      updateFilename("Ningun archivo seleccionado");
      if (initialSrc) {
        setImage(initialSrc);
      } else {
        setPlaceholder();
      }
      return;
    }
    if (clearBox) {
      clearBox.checked = false;
    }
    updateFilename(file.name);
    if (file.type && !file.type.startsWith("image/")) {
      setPlaceholder();
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setImage(reader.result);
      }
    };
    reader.readAsDataURL(file);
  });

  if (clearBox) {
    clearBox.addEventListener("change", () => {
      if (!clearBox.checked) {
        if (initialSrc) {
          setImage(initialSrc);
        } else {
          setPlaceholder();
        }
        return;
      }
      input.value = "";
      updateFilename("Ningun archivo seleccionado");
      setPlaceholder();
    });
  }

  // ── Camera capture ──────────────────────────────────────────────────────
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    return;
  }

  // Inject "Tomar foto" button next to existing upload button
  const actionsEl = document.querySelector(".avatar-actions");
  const cameraBtn = document.createElement("button");
  cameraBtn.type = "button";
  cameraBtn.className = "btn small ghost";
  cameraBtn.textContent = "Tomar foto";
  cameraBtn.setAttribute("aria-label", "Tomar foto con la cámara");
  if (actionsEl) {
    actionsEl.insertBefore(cameraBtn, actionsEl.firstChild);
  }

  // Build camera modal
  const modal = document.createElement("div");
  modal.innerHTML = `
    <div id="cam-backdrop" style="
      position:fixed;inset:0;z-index:9000;background:rgba(0,0,0,.75);
      display:none;align-items:center;justify-content:center;padding:1rem;">
      <div style="
        background:var(--surface,#fff);border-radius:12px;padding:1.25rem;
        display:flex;flex-direction:column;gap:1rem;max-width:420px;width:100%;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>Tomar foto de perfil</strong>
          <button id="cam-close" type="button" style="
            background:none;border:none;font-size:1.4rem;cursor:pointer;
            color:var(--text);line-height:1;" aria-label="Cerrar">&times;</button>
        </div>
        <video id="cam-video" autoplay playsinline muted
          style="width:100%;border-radius:8px;background:#000;aspect-ratio:1/1;object-fit:cover;"></video>
        <canvas id="cam-canvas" hidden></canvas>
        <div style="display:flex;gap:.6rem;flex-wrap:wrap;">
          <button id="cam-capture" type="button" class="btn primary" style="flex:1;">Capturar</button>
          <button id="cam-flip" type="button" class="btn small ghost">Voltear cámara</button>
        </div>
      </div>
    </div>`;
  document.body.appendChild(modal);

  const backdrop  = document.getElementById("cam-backdrop");
  const video     = document.getElementById("cam-video");
  const canvas    = document.getElementById("cam-canvas");
  const closeBtn  = document.getElementById("cam-close");
  const captureBtn = document.getElementById("cam-capture");
  const flipBtn   = document.getElementById("cam-flip");

  let stream = null;
  let facingMode = "user";

  async function startCamera() {
    if (stream) {
      stream.getTracks().forEach((t) => t.stop());
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode, width: { ideal: 512 }, height: { ideal: 512 } },
      });
      video.srcObject = stream;
    } catch (err) {
      alert("No se pudo acceder a la cámara: " + (err.message || err));
      closeCamera();
    }
  }

  function closeCamera() {
    backdrop.style.display = "none";
    if (stream) {
      stream.getTracks().forEach((t) => t.stop());
      stream = null;
    }
    video.srcObject = null;
  }

  cameraBtn.addEventListener("click", () => {
    backdrop.style.display = "flex";
    startCamera();
  });

  closeBtn.addEventListener("click", closeCamera);

  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) closeCamera();
  });

  flipBtn.addEventListener("click", () => {
    facingMode = facingMode === "user" ? "environment" : "user";
    startCamera();
  });

  captureBtn.addEventListener("click", () => {
    const size = 512;
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d");

    // Crop to square from centre of video
    const vw = video.videoWidth;
    const vh = video.videoHeight;
    const side = Math.min(vw, vh);
    const sx = (vw - side) / 2;
    const sy = (vh - side) / 2;
    ctx.drawImage(video, sx, sy, side, side, 0, 0, size, size);

    canvas.toBlob((blob) => {
      if (!blob) return;
      const file = new File([blob], "foto-perfil.jpg", { type: "image/jpeg" });
      try {
        const dt = new DataTransfer();
        dt.items.add(file);
        input.files = dt.files;
      } catch (e) {
        // DataTransfer not supported (rare) — skip assignment; preview still works
      }
      // Show preview immediately
      const url = URL.createObjectURL(blob);
      setImage(url);
      updateFilename(file.name);
      if (clearBox) clearBox.checked = false;
      input.dispatchEvent(new Event("change"));
      closeCamera();
    }, "image/jpeg", 0.92);
  });
}

document.addEventListener("DOMContentLoaded", initAvatarUpload);
