(function () {
  "use strict";

  const root = document.querySelector("[data-care-bars]");
  if (!root) return;

  const apiUrl = root.dataset.apiUrl;
  const recommendUrl = root.dataset.recommendUrl;
  const canManage = root.dataset.canManage === "1";

  const modal = document.getElementById("care-modal");
  const freqUrl = modal.dataset.freqUrl || "";
  const statusEl = modal.querySelector("[data-care-status]");
  const historyEl = modal.querySelector("[data-care-history]");
  const stateEl = modal.querySelector("[data-care-state]");
  const noteEl = modal.querySelector("[data-care-note]");
  const freqToggleBtn = modal.querySelector("[data-care-freq-toggle]");
  const freqConfirmEl = modal.querySelector("[data-care-freq-confirm]");
  const freqSaveBtn = modal.querySelector("[data-care-freq-save]");
  const freqCancelBtn = modal.querySelector("[data-care-freq-cancel]");
  let freqEditing = false;
  let freqConfirmOpen = false;

  let currentMetric = null;
  let lastSummary = null;

  function csrfToken() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    if (m) return m[1];
    const el = document.querySelector("[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }

  function tierFor(pct) {
    if (pct >= 60) return "ok";
    if (pct >= 30) return "med";
    return "low";
  }

  function tierForPruningAge(pct) {
    // Inverso: alto = urgente
    if (pct >= 80) return "low";
    if (pct >= 50) return "med";
    return "ok";
  }

  function paintBars(summary) {
    if (!summary) return;
    lastSummary = summary;
    const map = {
      water: summary.water,
      fertilizer: summary.fertilizer,
      pruning: summary.pruning,
    };
    document.querySelectorAll("[data-care-metric]").forEach(function (bar) {
      const metric = bar.dataset.careMetric;
      const data = map[metric];
      if (!data) return;
      let pct;
      let tier;
      if (metric === "pruning") {
        pct = Math.max(0, Math.min(100, data.age_pct != null ? data.age_pct : 0));
        tier = tierForPruningAge(pct);
      } else {
        pct = Math.max(0, Math.min(100, data.health || 0));
        tier = tierFor(pct);
      }
      bar.dataset.healthTier = tier;
      const fill = bar.querySelector(".care-bar__fill");
      const pctEl = bar.querySelector(".care-bar__pct");
      if (fill) fill.style.width = pct + "%";
      if (pctEl) {
        if (metric === "pruning") {
          const freq = data.frequency_days || 0;
          const since = data.days_since;
          if (since == null) {
            pctEl.textContent = "sin registro";
          } else {
            const remaining = freq - since;
            if (remaining > 0) {
              pctEl.textContent = remaining + " día" + (remaining === 1 ? "" : "s");
            } else if (remaining === 0) {
              pctEl.textContent = "hoy";
            } else {
              pctEl.textContent = "+" + Math.abs(remaining) + "d";
            }
          }
        } else {
          pctEl.textContent = pct + "%";
        }
      }
      // Sub-barra opcional para la luna cuando hay segundo metric
      const moonFill = bar.querySelector(".care-bar__moon-fill");
      const moonPctEl = bar.querySelector(".care-bar__pct--moon");
      if (metric === "pruning") {
        const moonPct = Math.max(0, Math.min(100, data.moon_quality_pct != null ? data.moon_quality_pct : 0));
        if (moonFill) moonFill.style.width = moonPct + "%";
        if (moonPctEl) moonPctEl.textContent = moonPct + "%";
      }
    });
  }

  function getFreqInput() {
    return modal.querySelector("[data-care-user-freq]");
  }

  function getFreqInputWrap() {
    return modal.querySelector("[data-care-freq-input-wrap]");
  }

  function getFreqDisplayValue() {
    return modal.querySelector("[data-care-freq-display-value]");
  }

  function frequencyRow(label, value) {
    const rawValue = value ? String(value) : "";
    const displayValue = rawValue ? "cada " + escapeHtml(rawValue) + " días" : "-";
    return `<p class="care-status__freq" data-care-frequency-row>
      <strong>${label}</strong>
      <span data-care-freq-display-value>${displayValue}</span>
      <label class="care-inline-field" data-care-freq-input-wrap hidden>
        <input type="number" min="1" max="365" value="${escapeHtml(rawValue)}" data-care-user-freq>
        <span>días</span>
      </label>
    </p>`;
  }

  function formatStatus(metric, summary) {
    if (!summary) return "";
    if (metric === "water") {
      const w = summary.water;
      const parts = [];
      const rainSuffix = w.rain_reset_date
        ? ` <span class="muted">· última lluvia ${w.rain_reset_date}</span>`
        : "";
      parts.push(`<p><strong>Vida:</strong> ${w.health}%${rainSuffix}</p>`);
      parts.push(`<p><strong>Última riega:</strong> ${w.last_date || "sin registro"}` +
                 (w.days_since != null ? ` (hace ${w.days_since} días)` : "") + `</p>`);
      parts.push(frequencyRow("Frecuencia:", w.frequency_days));
      return parts.join("");
    }
    if (metric === "fertilizer") {
      const f = summary.fertilizer;
      const parts = [];
      parts.push(`<p><strong>Vida:</strong> ${f.health}%</p>`);
      parts.push(`<p><strong>Última abonada:</strong> ${f.last_date || "sin registro"}` +
                 (f.days_since != null ? ` (hace ${f.days_since} días)` : "") + `</p>`);
      parts.push(frequencyRow("Frecuencia activa:", f.frequency_days));
      if (f.ai_recommended_days) {
        parts.push(`<p class="muted">IA sugiere cada ${f.ai_recommended_days} días</p>`);
      }
      if (f.ai_recommendation) {
        parts.push(`<p class="muted">${f.ai_recommendation}</p>`);
      }
      return parts.join("");
    }
    if (metric === "pruning") {
      const p = summary.pruning;
      const parts = [];
      const moonPct = p.moon_quality_pct != null ? p.moon_quality_pct : 0;
      const sincePoda = p.days_since == null
        ? "sin registro"
        : (p.days_since === 0 ? "hoy" : p.days_since + " día" + (p.days_since === 1 ? "" : "s"));
      parts.push(`<p><strong>Tiempo desde última poda:</strong> ${sincePoda}</p>`);
      parts.push(`<p><strong>Calidad lunar:</strong> ${moonPct}%</p>`);
      parts.push(`<p><strong>Última poda:</strong> ${p.last_date || "sin registro"}` +
                 (p.days_since != null ? ` (hace ${p.days_since} días)` : "") + `</p>`);
      parts.push(frequencyRow("Frecuencia:", p.frequency_days));
      parts.push(`<p><strong>Fase lunar actual:</strong> ${p.moon_phase}</p>`);
      if (p.ready_for_pruning) {
        parts.push(`<p style="color:#16a34a"><strong>La luna manda podar ahora.</strong></p>`);
      } else {
        parts.push(`<p class="muted">Próxima menguante en ~${p.days_to_waning} día(s)</p>`);
      }
      return parts.join("");
    }
    return "";
  }

  function currentFreqFor(metric, summary) {
    if (!summary) return "";
    if (metric === "water") return summary.water.frequency_days || "";
    if (metric === "fertilizer") return summary.fertilizer.user_frequency_days || summary.fertilizer.frequency_days || "";
    if (metric === "pruning") return summary.pruning.frequency_days || "";
    return "";
  }

  function setFreqEditing(on) {
    freqEditing = on;
    const freqDisplayValue = getFreqDisplayValue();
    const freqInputWrap = getFreqInputWrap();
    const userFreqInput = getFreqInput();
    if (freqDisplayValue) freqDisplayValue.hidden = on;
    if (freqInputWrap) freqInputWrap.hidden = !on;
    if (freqToggleBtn) {
      freqToggleBtn.textContent = on ? "Salir" : "Editar";
      freqToggleBtn.classList.toggle("primary", !on);
      freqToggleBtn.classList.toggle("ghost", on);
    }
    if (on && userFreqInput) {
      userFreqInput.value = currentFreqFor(currentMetric, lastSummary);
      setTimeout(function () {
        userFreqInput.focus();
        userFreqInput.select();
      }, 0);
    }
    if (!on) setFreqConfirmOpen(false);
  }

  function setFreqConfirmOpen(open) {
    freqConfirmOpen = open;
    if (freqConfirmEl) freqConfirmEl.hidden = !open;
    if (freqToggleBtn) freqToggleBtn.hidden = open;
  }

  function refreshFrequencyPanel(summary) {
    if (!currentMetric) return;
    const value = currentFreqFor(currentMetric, summary);
    const userFreqInput = getFreqInput();
    if (userFreqInput) userFreqInput.value = value;
    if (freqToggleBtn) freqToggleBtn.hidden = !canManage;
    setFreqEditing(false);
  }

  function renderHistory(events, metric) {
    if (!events || !events.length) {
      historyEl.innerHTML = '<li class="muted">Sin registros.</li>';
      return;
    }
    const filtered = metric === "fertilizer"
      ? events.filter(e => e.event_type === "abono")
      : metric === "water"
        ? events.filter(e => e.event_type === "riega")
        : metric === "pruning"
          ? events.filter(e => e.event_type === "poda")
          : events;
    if (!filtered.length) {
      historyEl.innerHTML = '<li class="muted">Sin registros para esta métrica.</li>';
      return;
    }
    historyEl.innerHTML = filtered.map(function (e) {
      const note = e.note ? `<span>${escapeHtml(e.note)}</span>` : "";
      const author = e.created_by ? ` · ${escapeHtml(e.created_by)}` : "";
      return `<li>
        <span class="care-history__head">
          <span class="care-history__type">${e.event_type}</span>
          <span class="muted">${e.event_date}${author}</span>
        </span>
        ${note}
      </li>`;
    }).join("");
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }

  function showState(msg, isError) {
    if (!msg) { stateEl.hidden = true; stateEl.textContent = ""; return; }
    stateEl.hidden = false;
    stateEl.textContent = msg;
    stateEl.style.color = isError ? "#b91c1c" : "";
  }

  async function loadCare() {
    showState("Cargando...");
    try {
      const res = await fetch(apiUrl, { credentials: "same-origin" });
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || "Error");
      paintBars(data.summary);
      statusEl.innerHTML = formatStatus(currentMetric, data.summary);
      renderHistory(data.events, currentMetric);
      refreshFrequencyPanel(data.summary);
      showState(null);
    } catch (err) {
      showState("Error: " + err.message, true);
    }
  }

  async function registerEvent(eventType) {
    showState("Guardando...");
    try {
      const res = await fetch(apiUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "content-type": "application/json",
          "x-csrftoken": csrfToken(),
        },
        body: JSON.stringify({ event_type: eventType, note: noteEl ? noteEl.value : "" }),
      });
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || "Error");
      if (noteEl) noteEl.value = "";
      showState("Registrado");
      setTimeout(() => showState(null), 1500);
      await loadCare();
    } catch (err) {
      showState("Error: " + err.message, true);
    }
  }

  async function saveFrequency() {
    const userFreqInput = getFreqInput();
    if (!freqUrl || !currentMetric || !userFreqInput) return;
    const raw = parseInt(userFreqInput.value, 10);
    if (!raw || raw < 1 || raw > 365) {
      showState("Frecuencia inválida (1-365)", true);
      return;
    }
    showState("Guardando frecuencia...");
    if (freqSaveBtn) freqSaveBtn.disabled = true;
    if (freqCancelBtn) freqCancelBtn.disabled = true;
    try {
      const res = await fetch(freqUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "content-type": "application/json",
          "x-csrftoken": csrfToken(),
        },
        body: JSON.stringify({ metric: currentMetric, days: raw }),
      });
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || "Error");
      paintBars(data.summary);
      statusEl.innerHTML = formatStatus(currentMetric, data.summary);
      refreshFrequencyPanel(data.summary);
      showState("Guardada");
      setTimeout(() => showState(null), 1500);
    } catch (err) {
      showState("Error: " + err.message, true);
    } finally {
      if (freqSaveBtn) freqSaveBtn.disabled = false;
      if (freqCancelBtn) freqCancelBtn.disabled = false;
    }
  }

  function openModal(metric) {
    currentMetric = metric;
    const titleMap = { water: "Agua", fertilizer: "Abono", pruning: "Poda" };
    modal.querySelector("#care-title").textContent = "Cuidados — " + (titleMap[metric] || "");
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    loadCare();
  }

  function closeModal() {
    modal.hidden = true;
    document.body.style.overflow = "";
    setFreqEditing(false);
  }

  document.querySelectorAll("[data-care-metric]").forEach(function (bar) {
    bar.addEventListener("click", function () { openModal(bar.dataset.careMetric); });
  });

  modal.querySelectorAll("[data-care-close]").forEach(function (el) {
    el.addEventListener("click", closeModal);
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !modal.hidden) closeModal();
  });

  if (canManage) {
    modal.querySelectorAll("[data-care-register]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        registerEvent(btn.dataset.careRegister);
      });
    });
    if (freqToggleBtn) {
      freqToggleBtn.addEventListener("click", function () {
        if (!freqEditing) {
          setFreqEditing(true);
        } else {
          setFreqConfirmOpen(!freqConfirmOpen);
        }
      });
    }
    if (freqCancelBtn) {
      freqCancelBtn.addEventListener("click", function () {
        const userFreqInput = getFreqInput();
        if (userFreqInput && lastSummary) {
          userFreqInput.value = currentFreqFor(currentMetric, lastSummary);
        }
        setFreqEditing(false);
        showState(null);
      });
    }
    if (freqSaveBtn) freqSaveBtn.addEventListener("click", saveFrequency);
  }

  // Initial paint
  function refreshBars() {
    return fetch(apiUrl, { credentials: "same-origin" })
      .then(r => r.json())
      .then(d => { if (d.ok) paintBars(d.summary); })
      .catch(() => {});
  }
  // Exponer para que care_metrics.js refresque tras registrar un evento built-in
  window.reloadCareBars = refreshBars;
  refreshBars();
})();
