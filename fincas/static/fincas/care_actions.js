(function () {
  "use strict";

  // Acciones sobre el ÍCONO de una barra de cuidado:
  //  - Riego, Poda y métricas personalizadas: el click reinicia la métrica (la
  //    marca como hecha hoy). Hay un diálogo Aceptar/Cancelar con un check
  //    "No volver a mostrar" (se recuerda en este navegador, vía localStorage).
  //  - Abono: abre un diálogo más completo para registrar tipo (NPK / Orgánico /
  //    General), composición N-P-K y el objetivo, que queda en la bitácora.

  const root = document.querySelector("[data-care-bars]");
  if (!root) return;

  const resetModal = document.getElementById("care-reset-modal");
  const abonoModal = document.getElementById("abono-modal");
  if (!resetModal || !abonoModal) return;

  const apiUrl = resetModal.dataset.careApiUrl;
  const SKIP_KEY = "mifinca:careResetSkip";

  const OBJECTIVES = [
    "Uso general",
    "Enraizamiento",
    "Frutal",
    "Crecimiento",
    "Fortalecimiento",
    "Floración",
  ];

  function csrfToken() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    if (m) return m[1];
    const el = document.querySelector("[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }

  function postJson(url, payload) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "content-type": "application/json", "x-csrftoken": csrfToken() },
      body: JSON.stringify(payload || {}),
    }).then(function (r) {
      return r.text().then(function (t) {
        let d;
        try { d = JSON.parse(t); } catch (e) { throw new Error("Respuesta inválida (" + r.status + ")"); }
        if (!r.ok || d.ok === false) throw new Error(d.error || ("Error " + r.status));
        return d;
      });
    });
  }

  function skipEnabled() {
    try { return localStorage.getItem(SKIP_KEY) === "1"; } catch (e) { return false; }
  }
  function setSkip(on) {
    try { localStorage.setItem(SKIP_KEY, on ? "1" : "0"); } catch (e) { /* ignore */ }
  }

  // ── Repintado tras reiniciar ──────────────────────────────────────────────
  function tierForAge(pct) {
    if (pct >= 80) return "low";
    if (pct >= 50) return "med";
    return "ok";
  }
  function repaintCustom(bar, metric) {
    if (!metric) return;
    const fill = bar.querySelector(".care-bar__fill");
    if (fill) fill.style.width = (metric.age_pct || 0) + "%";
    bar.dataset.healthTier = tierForAge(metric.age_pct || 0);
    const pctEl = bar.querySelector("[data-custom-pct]");
    if (pctEl) {
      const dr = metric.days_remaining;
      pctEl.textContent = dr == null ? "—"
        : dr > 0 ? dr + " día" + (dr === 1 ? "" : "s")
        : dr === 0 ? "hoy" : "+" + Math.abs(dr) + "d";
    }
  }

  // ── Determinar la acción de una barra ─────────────────────────────────────
  function actionForBar(bar) {
    const kind = bar.dataset.barKind;
    const labelEl = bar.querySelector(".care-bar__label");
    const name = labelEl ? labelEl.textContent.trim() : kind;
    if (kind === "water") {
      return { kind: "reset", name: "Riego", verb: "Marcar como regado hoy",
               run: function () { return postJson(apiUrl, { event_type: "riega" }); } };
    }
    if (kind === "pruning") {
      return { kind: "reset", name: "Poda", verb: "Marcar como podado hoy",
               run: function () { return postJson(apiUrl, { event_type: "poda" }); } };
    }
    if (kind === "fertilizer") {
      return { kind: "abono", name: "Abono" };
    }
    if (kind === "custom") {
      const url = bar.dataset.eventUrl;
      if (!url) return null;
      return {
        kind: "reset", name: name, verb: "Marcar como hecho hoy",
        run: function () {
          return postJson(url, {}).then(function (d) { repaintCustom(bar, d.metric || {}); return d; });
        },
      };
    }
    return null;
  }

  // ── Modal de confirmación de reinicio ─────────────────────────────────────
  const resetTextEl = resetModal.querySelector("[data-reset-text]");
  const resetSkipCb = resetModal.querySelector("[data-reset-skip]");
  const resetStateEl = resetModal.querySelector("[data-reset-state]");
  const resetAcceptBtn = resetModal.querySelector("[data-reset-accept]");
  let pendingReset = null;

  function setResetState(msg, isError) {
    if (!msg) { resetStateEl.hidden = true; resetStateEl.textContent = ""; resetStateEl.style.color = ""; return; }
    resetStateEl.hidden = false;
    resetStateEl.textContent = msg;
    resetStateEl.style.color = isError ? "#b91c1c" : "";
  }
  function openReset(action) {
    pendingReset = action;
    resetModal.querySelector("#care-reset-title").textContent = "Reiniciar " + action.name;
    resetTextEl.textContent = "¿" + action.verb + "? Esto reinicia la métrica.";
    if (resetSkipCb) resetSkipCb.checked = false;
    setResetState(null);
    resetModal.hidden = false;
    document.body.style.overflow = "hidden";
  }
  function closeReset() {
    resetModal.hidden = true;
    document.body.style.overflow = "";
    pendingReset = null;
  }
  async function runReset(action) {
    try {
      await action.run();
      if (window.reloadCareBars) window.reloadCareBars();
      return true;
    } catch (err) {
      return err;
    }
  }
  async function acceptReset() {
    if (!pendingReset) return;
    if (resetSkipCb && resetSkipCb.checked) setSkip(true);
    resetAcceptBtn.disabled = true;
    setResetState("Guardando...");
    const action = pendingReset;
    const result = await runReset(action);
    resetAcceptBtn.disabled = false;
    if (result === true) {
      closeReset();
    } else {
      setResetState("Error: " + (result && result.message ? result.message : "no se pudo"), true);
    }
  }

  // ── Modal de abono ────────────────────────────────────────────────────────
  const abonoSuggestUrl = abonoModal.dataset.abonoSuggestUrl;
  const abonoStateEl = abonoModal.querySelector("[data-abono-state]");
  const abonoNpkWrap = abonoModal.querySelector("[data-abono-npk]");
  const abonoObjField = abonoModal.querySelector("[data-abono-objective-field]");
  const abonoObjWrap = abonoModal.querySelector("[data-abono-objectives]");
  const abonoOtherInput = abonoModal.querySelector("[data-abono-other]");
  const abonoSuggestionEl = abonoModal.querySelector("[data-abono-suggestion]");
  const abonoSaveBtn = abonoModal.querySelector("[data-abono-save]");
  let abonoType = "";
  let abonoObjective = "";

  function setAbonoState(msg, isError) {
    if (!msg) { abonoStateEl.hidden = true; abonoStateEl.textContent = ""; abonoStateEl.style.color = ""; return; }
    abonoStateEl.hidden = false;
    abonoStateEl.textContent = msg;
    abonoStateEl.style.color = isError ? "#b91c1c" : "";
  }

  function buildObjectives() {
    if (abonoObjWrap.dataset.built === "1") return;
    OBJECTIVES.forEach(function (obj) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn small ghost abono-chip";
      btn.dataset.abonoObjective = obj;
      btn.textContent = obj;
      abonoObjWrap.appendChild(btn);
    });
    const other = document.createElement("button");
    other.type = "button";
    other.className = "btn small ghost abono-chip";
    other.dataset.abonoObjective = "__other__";
    other.textContent = "Otro";
    abonoObjWrap.appendChild(other);
    abonoObjWrap.dataset.built = "1";
  }

  function selectType(type) {
    abonoType = type;
    abonoModal.querySelectorAll("[data-abono-type]").forEach(function (btn) {
      const on = btn.dataset.abonoType === type;
      btn.classList.toggle("primary", on);
      btn.classList.toggle("ghost", !on);
    });
    abonoNpkWrap.hidden = type !== "npk";
    // Reiniciamos el objetivo al (re)elegir tipo.
    if (abonoObjField) abonoObjField.hidden = true;
    if (abonoSuggestionEl) abonoSuggestionEl.hidden = true;
    abonoObjective = "";
    lastSuggestKey = "";
    // NPK: la IA se dispara apenas estén los 3 valores (listener de inputs).
    // Otros tipos: se dispara de inmediato al elegir el tipo.
    if (type && type !== "npk") {
      triggerSuggestion();
    } else if (type === "npk") {
      maybeTriggerNpkSuggestion();
    }
  }

  function selectObjective(value) {
    abonoObjective = value;
    abonoObjWrap.querySelectorAll("[data-abono-objective]").forEach(function (btn) {
      const on = btn.dataset.abonoObjective === value;
      btn.classList.toggle("primary", on);
      btn.classList.toggle("ghost", !on);
    });
    const isOther = value === "__other__";
    abonoOtherInput.hidden = !isOther;
    if (isOther) setTimeout(function () { abonoOtherInput.focus(); }, 0);
  }

  function openAbono() {
    buildObjectives();
    selectType("");
    abonoModal.querySelectorAll("[data-abono-type]").forEach(function (b) { b.classList.remove("primary"); b.classList.add("ghost"); });
    abonoNpkWrap.hidden = true;
    abonoObjective = "";
    abonoObjWrap.querySelectorAll("[data-abono-objective]").forEach(function (b) { b.classList.remove("primary"); b.classList.add("ghost"); });
    abonoOtherInput.hidden = true;
    abonoOtherInput.value = "";
    if (abonoObjField) abonoObjField.hidden = true;
    if (abonoSuggestionEl) { abonoSuggestionEl.hidden = true; abonoSuggestionEl.textContent = ""; }
    if (abonoSaveBtn) abonoSaveBtn.hidden = false;
    lastSuggestKey = "";
    ["[data-abono-n]", "[data-abono-p]", "[data-abono-k]"].forEach(function (sel) {
      const el = abonoModal.querySelector(sel); if (el) el.value = "";
    });
    setAbonoState(null);
    abonoModal.hidden = false;
    document.body.style.overflow = "hidden";
  }
  function closeAbono() {
    abonoModal.hidden = true;
    document.body.style.overflow = "";
  }

  function numVal(sel) {
    const el = abonoModal.querySelector(sel);
    if (!el || el.value === "") return null;
    const n = parseInt(el.value, 10);
    return Number.isFinite(n) ? n : null;
  }

  // ¿Están los 3 valores N-P-K presentes?
  function npkComplete() {
    return numVal("[data-abono-n]") !== null
      && numVal("[data-abono-p]") !== null
      && numVal("[data-abono-k]") !== null;
  }

  let lastSuggestKey = "";
  let suggestTimer = null;

  // Dispara la sugerencia de la IA apenas se tienen los 3 datos del NPK
  // (con un pequeño debounce para no llamar en cada tecla).
  function maybeTriggerNpkSuggestion() {
    if (abonoType !== "npk" || !npkComplete()) return;
    const key = [numVal("[data-abono-n]"), numVal("[data-abono-p]"), numVal("[data-abono-k]")].join(",");
    if (key === lastSuggestKey) return;
    lastSuggestKey = key;
    clearTimeout(suggestTimer);
    suggestTimer = setTimeout(triggerSuggestion, 400);
  }

  // La IA razona el objetivo a partir del tipo/NPK y lo sugiere (editable).
  async function triggerSuggestion() {
    if (!abonoType) return;
    const payload = { fertilizer_type: abonoType };
    if (abonoType === "npk") {
      payload.npk_n = numVal("[data-abono-n]");
      payload.npk_p = numVal("[data-abono-p]");
      payload.npk_k = numVal("[data-abono-k]");
    }
    setAbonoState("La IA está razonando el objetivo…");
    let suggestion = null;
    try {
      suggestion = await postJson(abonoSuggestUrl, payload);
    } catch (err) {
      suggestion = null;
    }
    setAbonoState(null);

    if (abonoObjField) abonoObjField.hidden = false;

    if (suggestion && suggestion.objective) {
      selectObjective(suggestion.objective);
      if (abonoSuggestionEl) {
        const tag = suggestion.source === "ia" ? "IA sugiere" : "Sugerencia";
        abonoSuggestionEl.textContent = "💡 " + tag + ": " + suggestion.objective
          + (suggestion.reason ? " — " + suggestion.reason : "") + " (puedes cambiarlo)";
        abonoSuggestionEl.hidden = false;
      }
    }
  }

  async function saveAbono() {
    if (!abonoType) { setAbonoState("Elige el tipo de abono.", true); return; }
    let objective = abonoObjective === "__other__"
      ? (abonoOtherInput.value || "").trim()
      : abonoObjective;
    const payload = { event_type: "abono", fertilizer_type: abonoType, objective: objective };
    if (abonoType === "npk") {
      payload.npk_n = numVal("[data-abono-n]");
      payload.npk_p = numVal("[data-abono-p]");
      payload.npk_k = numVal("[data-abono-k]");
    }
    abonoSaveBtn.disabled = true;
    setAbonoState("Guardando...");
    try {
      await postJson(apiUrl, payload);
      if (window.reloadCareBars) window.reloadCareBars();
      setAbonoState("Registrado ✓");
      setTimeout(closeAbono, 700);
    } catch (err) {
      setAbonoState("Error: " + err.message, true);
    } finally {
      abonoSaveBtn.disabled = false;
    }
  }

  // ── Disparador desde el ícono ─────────────────────────────────────────────
  const ICON_TIP = "Registrar: marca este cuidado como hecho";
  root.querySelectorAll(".care-bar__icon").forEach(function (icon) {
    icon.classList.add("care-bar__icon--clickable");
    icon.setAttribute("title", ICON_TIP);
    icon.setAttribute("role", "button");
    icon.setAttribute("aria-label", ICON_TIP);
    if (!icon.hasAttribute("tabindex")) icon.setAttribute("tabindex", "0");
  });

  function triggerFromIcon(icon) {
    const bar = icon.closest(".care-bar");
    if (!bar) return;
    const action = actionForBar(bar);
    if (!action) return;
    if (action.kind === "abono") {
      openAbono();
    } else if (skipEnabled()) {
      runReset(action);
    } else {
      openReset(action);
    }
  }

  root.addEventListener("click", function (e) {
    const icon = e.target.closest(".care-bar__icon");
    if (!icon || !root.contains(icon)) return;
    e.stopPropagation();
    triggerFromIcon(icon);
  }, true);
  root.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" && e.key !== " ") return;
    const icon = e.target.closest(".care-bar__icon");
    if (!icon || !root.contains(icon)) return;
    e.preventDefault();
    e.stopPropagation();
    triggerFromIcon(icon);
  }, true);

  // ── Wiring de los modales ─────────────────────────────────────────────────
  resetModal.querySelectorAll("[data-reset-close]").forEach(function (el) {
    el.addEventListener("click", closeReset);
  });
  if (resetAcceptBtn) resetAcceptBtn.addEventListener("click", acceptReset);

  abonoModal.querySelectorAll("[data-abono-close]").forEach(function (el) {
    el.addEventListener("click", closeAbono);
  });
  abonoModal.querySelectorAll("[data-abono-type]").forEach(function (btn) {
    btn.addEventListener("click", function () { selectType(btn.dataset.abonoType); });
  });
  abonoObjWrap.addEventListener("click", function (e) {
    const btn = e.target.closest("[data-abono-objective]");
    if (!btn) return;
    selectObjective(btn.dataset.abonoObjective);
  });
  ["[data-abono-n]", "[data-abono-p]", "[data-abono-k]"].forEach(function (sel) {
    const el = abonoModal.querySelector(sel);
    if (el) el.addEventListener("input", maybeTriggerNpkSuggestion);
  });
  if (abonoSaveBtn) abonoSaveBtn.addEventListener("click", saveAbono);

  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    if (!resetModal.hidden) closeReset();
    if (!abonoModal.hidden) closeAbono();
  });
})();
