(function () {
  "use strict";

  // ─── helpers ────────────────────────────────────────────────────────────────

  function csrfToken() {
    const el = document.querySelector("[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }

  function fmt(isoString) {
    if (!isoString) return "";
    const d = new Date(isoString);
    return d.toLocaleDateString("es-CR", { day: "2-digit", month: "short", year: "numeric" });
  }

  function statusLabel(status) {
    const map = { draft: "Borrador", applied: "Aplicado", partial: "Parcial", dismissed: "Descartado" };
    return map[status] || status;
  }

  function statusClass(status) {
    const map = { draft: "ai-status-draft", applied: "ai-status-applied", partial: "ai-status-partial", dismissed: "ai-status-dismissed" };
    return map[status] || "";
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function hasValue(value) {
    return String(value || "").trim() !== "";
  }

  function isMissingDisplay(value) {
    const normalized = String(value || "").trim().toLowerCase();
    return !normalized || normalized === "-" || normalized === "sin registro" || normalized.includes("pendiente");
  }

  function buildDefaultPrompt(btn) {
    const cropName = btn?.dataset.cropName || "planta";
    const species = btn?.dataset.species || "";
    const variety = btn?.dataset.variety || "";
    const stage = btn?.dataset.stage || "";
    const shade = btn?.dataset.shade || "";
    const health = btn?.dataset.health || "";
    const plantingDate = btn?.dataset.plantingDate || "";
    const quantity = btn?.dataset.quantity || "";
    const size = btn?.dataset.size || "";
    const location = btn?.dataset.location || "";
    const soilNotes = btn?.dataset.soilNotes || "";
    const lastPruning = btn?.dataset.lastPruning || "";
    const lastFertilization = btn?.dataset.lastFertilization || "";
    const hasPoint = btn?.dataset.hasPoint === "1";

    const knownParts = [`Tengo ${cropName}`];
    const missing = [];
    const addMissing = (label, hint) => missing.push(`${label}: ${hint}`);

    if (hasValue(species)) knownParts.push(`especie ${species}`);
    else addMissing("especie", "revisar vivero, factura, etiqueta de siembra o validar con un tecnico");

    if (hasValue(variety)) knownParts.push(`variedad ${variety}`);
    else addMissing("variedad", "comparar con registros de compra, mapa de siembra o catalogo varietal");

    if (!isMissingDisplay(stage)) knownParts.push(`en etapa de ${stage}`);
    else addMissing("etapa fenologica", "observar brotes, floracion, frutos o cosecha y actualizar el registro");

    if (!isMissingDisplay(health)) knownParts.push(`con sanidad ${health}`);
    else addMissing("estado sanitario", "hacer una inspeccion visual de hojas, frutos y tallos");

    if (!isMissingDisplay(shade)) knownParts.push(`con sombra ${shade}`);
    else addMissing("nivel de sombra", "estimar cobertura en campo o con una foto/mapa del lote");

    if (plantingDate) knownParts.push(`sembrada el ${plantingDate}`);
    if (location) knownParts.push(`ubicada en ${location}`);

    if (quantity && quantity !== "0") knownParts.push(`con ${quantity} planta(s) registradas`);
    else addMissing("cantidad de plantas", "contar por surco o estimar con una muestra representativa");

    if (!isMissingDisplay(size)) knownParts.push(`area ${size}`);
    else addMissing("tamano o area", "medir el lote con mapa, GPS o croquis");

    if (hasValue(soilNotes)) knownParts.push(`notas de suelo: ${soilNotes}`);
    else addMissing("notas de suelo", "registrar textura, drenaje, compactacion visible o analisis de suelo");

    if (lastPruning) knownParts.push(`ultima poda ${lastPruning}`);
    else addMissing("ultima poda", "confirmar con bitacoras o encargado de campo");

    if (lastFertilization) knownParts.push(`ultima fertilizacion ${lastFertilization}`);
    else addMissing("ultima fertilizacion", "revisar bitacoras, facturas o inventario de insumos");

    if (!hasPoint) addMissing("punto en mapa", "marcar la ubicacion para cruzarla con clima y recorridos");

    const lines = [
      `${knownParts.join(", ")}.`,
      "Que acciones debo priorizar esta semana?",
    ];
    if (missing.length) {
      lines.push(
        "",
        "Datos que no conocemos o estan incompletos:",
        ...missing.map((item) => `- ${item}`),
        "No inventes esos datos. Si hacen falta para decidir, recomienda como medirlos o confirmarlos antes de crear la tarea."
      );
    }
    return lines.join("\n");
  }

  async function fetchJson(url, options) {
    const res = await fetch(url, options);
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
    return body;
  }

  // ─── panel state (keyed by recordId) ────────────────────────────────────────

  const _state = {};

  function getState(recordId) {
    if (!_state[recordId]) {
      _state[recordId] = { loading: false, step: "idle", recommendationId: null };
    }
    return _state[recordId];
  }

  function setExpanded(recordId, expanded) {
    document
      .querySelectorAll(`[aria-controls="plant-ai-panel-${recordId}"]`)
      .forEach((control) => {
        control.setAttribute("aria-expanded", expanded ? "true" : "false");
      });
  }

  function updateHistoryControls(recordId, count) {
    const aiBtn = document.querySelector(`.ai-btn[data-record-id="${recordId}"]`);
    const logBtn = document.querySelector(`.ai-log-btn[data-record-id="${recordId}"]`);
    if (aiBtn) {
      if (count > 0) {
        aiBtn.dataset.count = count;
        aiBtn.classList.add("ai-btn-has-history");
      } else {
        delete aiBtn.dataset.count;
        aiBtn.classList.remove("ai-btn-has-history");
      }
    }
    if (logBtn) {
      logBtn.hidden = count <= 0;
      if (count > 0) {
        logBtn.dataset.count = count;
        logBtn.classList.add("ai-log-btn-has-history");
      } else {
        delete logBtn.dataset.count;
        logBtn.classList.remove("ai-log-btn-has-history");
      }
    }
  }

  function ensurePanelOpen(recordId) {
    const panelEl = document.getElementById(`plant-ai-panel-${recordId}`);
    if (!panelEl) return null;
    panelEl.classList.add("open");
    setExpanded(recordId, true);
    if (!panelEl.innerHTML.trim()) {
      panelEl.innerHTML = buildPanelHtml(recordId);
    }
    return panelEl;
  }

  // ─── rendering helpers ───────────────────────────────────────────────────────

  function renderLoading(panelEl) {
    panelEl.querySelector(".ai-panel-body").innerHTML =
      '<div class="ai-spinner"><span></span><span></span><span></span></div>';
  }

  function renderError(panelEl, msg) {
    panelEl.querySelector(".ai-panel-body").innerHTML =
      `<p class="ai-error">${msg}</p>`;
  }

  function renderForm(panelEl, { prompt, hasHistory, canApply }) {
    const imageSection = hasHistory
      ? `<label class="ai-image-label">
           <span>Adjuntar foto (opcional)</span>
           <span class="ai-file-control">
             <span class="ai-file-button">Seleccionar foto</span>
             <span class="ai-file-name">Sin archivo</span>
             <input type="file" class="ai-image-input" accept="image/*">
           </span>
         </label>`
      : "";
    panelEl.querySelector(".ai-panel-body").innerHTML = `
      <div class="ai-form-area">
        <textarea class="ai-prompt" rows="3">${escapeHtml(prompt)}</textarea>
        ${imageSection}
        <div class="ai-form-actions">
          <button class="btn small primary ai-submit-btn" type="button">Consultar IA</button>
          ${hasHistory ? '<button class="btn small ghost ai-bitacora-btn" type="button">Ver bitácora</button>' : ""}
        </div>
      </div>`;
  }

  function renderResult(panelEl, rec, canApply) {
    const items = (rec.recommendation_data || []);
    const checklistHtml = items.length
      ? `<ul class="ai-rec-list">
          ${items.map((item, idx) => `
            <li>
              <label>
                <input type="checkbox" class="ai-rec-check" value="${idx}" checked>
                <strong>${escapeHtml(item.title || "Recomendacion")}</strong>
              </label>
              <p class="ai-rec-desc">${escapeHtml(item.description || "")}</p>
              ${item.scheduled_date ? `<span class="ai-rec-date">${escapeHtml(item.scheduled_date)}</span>` : ""}
            </li>`).join("")}
        </ul>`
      : "";

    const decisionButtons = canApply && items.length
      ? `<button class="btn small primary ai-apply-btn" type="button">Crear tareas aceptadas</button>
         <button class="btn small ghost ai-dismiss-btn" type="button">Cancelar propuesta</button>`
      : "";

    panelEl.querySelector(".ai-panel-body").innerHTML = `
      <div class="ai-result">
        <div class="ai-answer-text">${escapeHtml(rec.answer_text || "").replace(/\n/g, "<br>")}</div>
        ${checklistHtml}
        <div class="ai-result-actions">
          ${decisionButtons}
          <button class="btn small ghost ai-new-btn" type="button">Nueva consulta</button>
          <button class="btn small ghost ai-bitacora-btn" type="button">Bitácora</button>
        </div>
        <div class="ai-task-feedback"></div>
      </div>`;
  }

  function renderBitacora(panelEl, entries) {
    if (!entries.length) {
      panelEl.querySelector(".ai-panel-body").innerHTML =
        `<p class="ai-empty">Sin consultas previas.</p>
         <button class="btn small ghost ai-new-btn" type="button">Nueva consulta</button>`;
      return;
    }
    const rows = entries.map(e => `
      <li class="ai-bita-entry" role="button" tabindex="0" data-rec-id="${e.id}">
        <span class="ai-status-pill ${statusClass(e.status)}">${statusLabel(e.status)}</span>
        <span class="ai-bita-date">${fmt(e.created_at)}</span>
        <p class="ai-bita-prompt">${escapeHtml(e.prompt)}</p>
        <span class="ai-bita-meta">${e.recommendation_count} recs · ${e.tasks_created} tareas</span>
      </li>`).join("");
    panelEl.querySelector(".ai-panel-body").innerHTML = `
      <ul class="ai-bitacora-list">${rows}</ul>
      <button class="btn small ghost ai-new-btn" type="button">Nueva consulta</button>`;
  }

  function renderBitacoraDetail(panelEl, rec, canApply) {
    const items = rec.recommendations || rec.recommendation_data || [];
    const isDraft = rec.status === "draft";
    const checklistHtml = items.length
      ? `<ul class="ai-rec-list">
          ${items.map((item, idx) => `
            <li>
              <label>
                <input type="checkbox" class="ai-rec-check" value="${idx}" ${isDraft ? "checked" : "disabled"}>
                <strong>${escapeHtml(item.title || "Recomendación")}</strong>
              </label>
              <p class="ai-rec-desc">${escapeHtml(item.description || "")}</p>
              ${item.scheduled_date ? `<span class="ai-rec-date">${escapeHtml(item.scheduled_date)}</span>` : ""}
            </li>`).join("")}
        </ul>`
      : "";

    const decisionButtons = canApply && isDraft && items.length
      ? `<button class="btn small primary ai-apply-btn" type="button">Crear tareas aceptadas</button>
         <button class="btn small ghost ai-dismiss-btn" type="button">Cancelar propuesta</button>`
      : "";

    panelEl.querySelector(".ai-panel-body").innerHTML = `
      <div class="ai-bita-detail">
        <div class="ai-bita-detail-head">
          <button class="btn small ghost ai-back-btn" type="button">← Volver</button>
          <span class="ai-status-pill ${statusClass(rec.status)}">${statusLabel(rec.status)}</span>
          <span class="ai-bita-date">${fmt(rec.created_at)}</span>
        </div>
        <p class="ai-bita-detail-prompt">${escapeHtml(rec.prompt)}</p>
        <div class="ai-answer-text">${escapeHtml(rec.answer_text || "").replace(/\n/g, "<br>")}</div>
        ${checklistHtml}
        <div class="ai-result-actions">
          ${decisionButtons}
          <button class="btn small ghost ai-extend-btn" type="button">Extender con IA</button>
        </div>
        <div class="ai-task-feedback"></div>
      </div>`;
  }

  // ─── panel scaffold ──────────────────────────────────────────────────────────

  function buildPanelHtml(recordId) {
    return `<div class="ai-panel-inner">
      <div class="ai-panel-body"></div>
    </div>`;
  }

  // ─── core actions ────────────────────────────────────────────────────────────

  async function loadBitacoraAndBadge(recordId) {
    try {
      const data = await fetchJson(`/api/v1/plantas/${recordId}/bitacora/`);
      const count = (data.entries || []).length;
      updateHistoryControls(recordId, count);
      return data.entries || [];
    } catch (_) {
      updateHistoryControls(recordId, 0);
      return [];
    }
  }

  async function submitConsulta(panelEl, { recordId, farmId, prompt, imageFile, canApply }) {
    const state = getState(recordId);
    state.loading = true;
    renderLoading(panelEl);

    try {
      if (imageFile) {
        const fd = new FormData();
        fd.append("image", imageFile);
        fd.append("csrfmiddlewaretoken", csrfToken());
        await fetchJson(`/api/v1/plantas/${recordId}/imagen/`, { method: "POST", body: fd });
      }

      const body = await fetchJson("/api/v1/agronomo/recomendar/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken(),
        },
        body: JSON.stringify({ farm_id: farmId, crop_record_id: recordId, prompt }),
      });

      const rec = body.recommendation;
      state.recommendationId = rec.id;
      state.step = "result";
      renderResult(panelEl, rec, canApply);
      bindResultEvents(panelEl, { recordId, farmId, canApply });
      loadBitacoraAndBadge(recordId);
    } catch (err) {
      renderError(panelEl, `Error: ${err.message}`);
    } finally {
      state.loading = false;
    }
  }

  async function createTasks(panelEl, recommendationId) {
    const feedback = panelEl.querySelector(".ai-task-feedback");
    const checks = panelEl.querySelectorAll(".ai-rec-check:checked");
    const selected = Array.from(checks).map(c => parseInt(c.value, 10));
    if (!selected.length) {
      if (feedback) feedback.textContent = "Selecciona al menos una recomendación.";
      return;
    }
    if (feedback) feedback.textContent = "Creando tareas…";
    try {
      const body = await fetchJson(`/api/v1/agronomo/recomendaciones/${recommendationId}/confirmar/`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
        body: JSON.stringify({ selected_indexes: selected }),
      });
      const created = body.created_tasks || [];
      const skipped = body.skipped_titles || [];
      let msg = `${created.length} tarea(s) creada(s).`;
      if (skipped.length) msg += ` ${skipped.length} duplicada(s) omitida(s).`;
      if (feedback) {
        feedback.textContent = msg;
        feedback.classList.add("ai-feedback-ok");
      }
      panelEl.querySelector(".ai-apply-btn")?.remove();
      panelEl.querySelector(".ai-dismiss-btn")?.remove();
      panelEl.querySelectorAll(".ai-rec-check").forEach((check) => {
        check.disabled = true;
      });
    } catch (err) {
      if (feedback) feedback.textContent = `Error: ${err.message}`;
    }
  }

  async function dismissRecommendation(panelEl, recommendationId) {
    const feedback = panelEl.querySelector(".ai-task-feedback");
    if (feedback) feedback.textContent = "Cancelando propuesta...";
    try {
      await fetchJson(`/api/v1/agronomo/recomendaciones/${recommendationId}/confirmar/`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
        body: JSON.stringify({ action: "dismiss" }),
      });
      if (feedback) {
        feedback.textContent = "Propuesta cancelada. No se crearon tareas.";
        feedback.classList.add("ai-feedback-ok");
      }
      panelEl.querySelector(".ai-apply-btn")?.remove();
      panelEl.querySelector(".ai-dismiss-btn")?.remove();
      panelEl.querySelectorAll(".ai-rec-check").forEach((check) => {
        check.checked = false;
        check.disabled = true;
      });
    } catch (err) {
      if (feedback) feedback.textContent = `Error: ${err.message}`;
    }
  }

  // ─── event binding ────────────────────────────────────────────────────────────

  function bindFormEvents(panelEl, { recordId, farmId, hasHistory, defaultPrompt, canApply }) {
    const imageInput = panelEl.querySelector(".ai-image-input");
    imageInput?.addEventListener("change", () => {
      const fileName = panelEl.querySelector(".ai-file-name");
      if (fileName) fileName.textContent = imageInput.files[0]?.name || "Sin archivo";
    });
    panelEl.querySelector(".ai-submit-btn")?.addEventListener("click", () => {
      const prompt = panelEl.querySelector(".ai-prompt")?.value.trim() || defaultPrompt;
      const imageFile = panelEl.querySelector(".ai-image-input")?.files[0] || null;
      submitConsulta(panelEl, { recordId, farmId, prompt, imageFile, canApply });
    });
    panelEl.querySelector(".ai-bitacora-btn")?.addEventListener("click", () => {
      showBitacora(panelEl, recordId);
    });
  }

  function bindResultEvents(panelEl, { recordId, farmId, canApply }) {
    const state = getState(recordId);
    panelEl.querySelector(".ai-apply-btn")?.addEventListener("click", () => {
      createTasks(panelEl, state.recommendationId);
    });
    panelEl.querySelector(".ai-dismiss-btn")?.addEventListener("click", () => {
      dismissRecommendation(panelEl, state.recommendationId);
    });
    panelEl.querySelector(".ai-new-btn")?.addEventListener("click", () => {
      showForm(panelEl, { recordId, farmId, canApply });
    });
    panelEl.querySelector(".ai-bitacora-btn")?.addEventListener("click", () => {
      showBitacora(panelEl, recordId);
    });
  }

  async function showBitacoraDetail(panelEl, recId, recordId, canApply) {
    renderLoading(panelEl);
    try {
      const data = await fetchJson(`/api/v1/agronomo/recomendaciones/${recId}/`);
      const rec = data.recommendation;
      getState(recordId).recommendationId = rec.id;
      getState(recordId).step = "detail";
      renderBitacoraDetail(panelEl, rec, canApply);

      panelEl.querySelector(".ai-back-btn")?.addEventListener("click", () => {
        showBitacora(panelEl, recordId);
      });
      panelEl.querySelector(".ai-apply-btn")?.addEventListener("click", () => {
        createTasks(panelEl, rec.id);
      });
      panelEl.querySelector(".ai-dismiss-btn")?.addEventListener("click", () => {
        dismissRecommendation(panelEl, rec.id);
      });
      panelEl.querySelector(".ai-extend-btn")?.addEventListener("click", () => {
        const btn = document.querySelector(`.ai-btn[data-record-id="${recordId}"]`);
        showFormExtend(panelEl, {
          recordId,
          farmId: btn?.dataset.farmId,
          canApply,
          previousAnswer: rec.answer_text,
        });
      });
    } catch (err) {
      renderError(panelEl, `Error cargando entrada: ${err.message}`);
    }
  }

  async function showBitacora(panelEl, recordId) {
    renderLoading(panelEl);
    try {
      const data = await fetchJson(`/api/v1/plantas/${recordId}/bitacora/`);
      updateHistoryControls(recordId, (data.entries || []).length);
      getState(recordId).step = "bitacora";
      renderBitacora(panelEl, data.entries || []);

      const btn = document.querySelector(`.ai-btn[data-record-id="${recordId}"]`);
      const canApply = btn?.dataset.canApply === "1";

      panelEl.querySelector(".ai-new-btn")?.addEventListener("click", () => {
        showForm(panelEl, {
          recordId,
          farmId: btn?.dataset.farmId,
          canApply,
        });
      });
      panelEl.querySelectorAll(".ai-bita-entry[data-rec-id]").forEach(entry => {
        const handler = (e) => {
          if (e.type === "keydown" && e.key !== "Enter" && e.key !== " ") return;
          showBitacoraDetail(panelEl, entry.dataset.recId, recordId, canApply);
        };
        entry.addEventListener("click", handler);
        entry.addEventListener("keydown", handler);
      });
    } catch (err) {
      renderError(panelEl, `Error cargando bitácora: ${err.message}`);
    }
  }

  async function showFormExtend(panelEl, { recordId, farmId, canApply, previousAnswer }) {
    const btn = document.querySelector(`.ai-btn[data-record-id="${recordId}"]`);
    const defaultPrompt = buildDefaultPrompt(btn);
    const extendPrompt = `Continuación de la consulta anterior.\n\nResumen previo:\n${(previousAnswer || "").slice(0, 400)}\n\nNueva pregunta: `;

    renderForm(panelEl, { prompt: extendPrompt, hasHistory: true, canApply });
    getState(recordId).step = "form";
    bindFormEvents(panelEl, { recordId, farmId, hasHistory: true, defaultPrompt, canApply });
  }

  async function showForm(panelEl, { recordId, farmId, canApply }) {
    const btn = document.querySelector(`.ai-btn[data-record-id="${recordId}"]`);
    const defaultPrompt = buildDefaultPrompt(btn);

    let hasHistory = false;
    try {
      const data = await fetchJson(`/api/v1/plantas/${recordId}/bitacora/`);
      hasHistory = (data.entries || []).length > 0;
    } catch (_) {}

    renderForm(panelEl, { prompt: defaultPrompt, hasHistory, canApply });
    getState(recordId).step = "form";
    bindFormEvents(panelEl, { recordId, farmId, hasHistory, defaultPrompt, canApply });
  }

  // ─── toggle panel ─────────────────────────────────────────────────────────────

  async function togglePanel(btn) {
    const recordId = btn.dataset.recordId;
    const farmId = btn.dataset.farmId;
    const canApply = btn.dataset.canApply === "1";
    const panelEl = document.getElementById(`plant-ai-panel-${recordId}`);
    if (!panelEl) return;

    const isOpen = panelEl.classList.contains("open");
    if (isOpen) {
      panelEl.classList.remove("open");
      setExpanded(recordId, false);
      return;
    }

    ensurePanelOpen(recordId);

    const state = getState(recordId);
    if (state.step === "result") return; // already showing result

    await showForm(panelEl, { recordId, farmId, canApply });

    // badge update happens in parallel
    loadBitacoraAndBadge(recordId);
  }

  async function openBitacora(btn) {
    const recordId = btn.dataset.recordId;
    const panelEl = ensurePanelOpen(recordId);
    if (!panelEl) return;
    await showBitacora(panelEl, recordId);
  }

  // ─── init ────────────────────────────────────────────────────────────────────

  document.addEventListener("click", function (e) {
    const btn = e.target.closest(".ai-btn");
    if (btn) togglePanel(btn);
    const logBtn = e.target.closest(".ai-log-btn");
    if (logBtn) openBitacora(logBtn);
  });

  // pre-load badges for all visible plants
  document.querySelectorAll(".ai-btn[data-record-id]").forEach(btn => {
    loadBitacoraAndBadge(btn.dataset.recordId);
  });
})();
