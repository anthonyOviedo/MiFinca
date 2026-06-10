(function () {
  "use strict";

  const careBars = document.querySelector("[data-care-bars]");
  if (!careBars) return;
  const canManage = careBars.dataset.canManage === "1";
  const recordId = careBars.dataset.recordId;
  const visibilityUrl = careBars.dataset.visibilityUrl;
  const careApiUrl = careBars.dataset.apiUrl;

  function csrfToken() {
    var m = document.cookie.match(/csrftoken=([^;]+)/);
    if (m) return m[1];
    var el = document.querySelector("[name=csrfmiddlewaretoken]");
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
        var d;
        try { d = JSON.parse(t); } catch (e) { throw new Error("Respuesta inválida (status " + r.status + ")"); }
        if (!r.ok || !d.ok) throw new Error(d.error || ("Error " + r.status));
        return d;
      });
    });
  }

  function formatDaysRemaining(days) {
    if (days == null) return "—";
    if (days > 0) return days + " día" + (days === 1 ? "" : "s");
    if (days === 0) return "hoy";
    return "+" + Math.abs(days) + "d";
  }

  function tierForAge(pct) {
    if (pct >= 80) return "low";
    if (pct >= 50) return "med";
    return "ok";
  }

  function paintCustomBar(barEl, agePct, daysRemaining) {
    var fill = barEl.querySelector(".care-bar__fill");
    if (fill) fill.style.width = agePct + "%";
    barEl.dataset.healthTier = tierForAge(agePct);
    var pctEl = barEl.querySelector("[data-custom-pct]");
    if (pctEl) pctEl.textContent = formatDaysRemaining(daysRemaining);
  }

  // Recalcula el avance de una barra personalizada a partir de su última fecha
  // de evento y su frecuencia (tras cambiar la frecuencia, p.ej.).
  function recomputeCustomBar(barEl) {
    var freq = parseInt(barEl.dataset.frequencyDays, 10) || 0;
    var lastStr = barEl.dataset.lastEventDate || "";
    var agePct = 0;
    var daysRemaining = null;
    if (lastStr && freq > 0) {
      var last = new Date(lastStr + "T00:00:00");
      var today = new Date();
      today.setHours(0, 0, 0, 0);
      var daysSince = Math.floor((today - last) / 86400000);
      agePct = Math.max(0, Math.min(100, Math.round((daysSince / freq) * 100)));
      daysRemaining = freq - daysSince;
    } else if (freq > 0) {
      // Sin eventos aún: queda el periodo completo (igual que el modelo en backend).
      daysRemaining = freq;
    }
    paintCustomBar(barEl, agePct, daysRemaining);
  }

  // --- Edit-state: mostrar/ocultar acciones, card +, métricas ocultas ---
  let editing = false;

  function applyEditState(isEditing) {
    editing = isEditing;
    careBars.querySelectorAll(".care-bar__actions").forEach(function (a) {
      a.hidden = !isEditing;
    });
    // Al cambiar de modo, cerrar cualquier panel de configuración abierto.
    careBars.querySelectorAll("[data-custom-config-panel]").forEach(function (p) {
      p.hidden = true;
    });
    var addCard = careBars.querySelector("[data-care-add-card]");
    if (addCard) addCard.hidden = !isEditing;
    // Métricas quitadas del panel (visible=0): siempre ocultas; viven en el
    // selector "Agregar métrica" para volver a agregarlas.
    careBars.querySelectorAll('.care-bar[data-bar-visible="0"]').forEach(function (bar) {
      bar.hidden = true;
      bar.classList.remove("is-hidden-metric");
    });
    if (!isEditing) {
      var picker = document.querySelector("[data-care-metric-picker]");
      if (picker) picker.hidden = true;
    }
  }

  document.addEventListener("plant:edit-state", function (ev) {
    applyEditState(!!(ev.detail && ev.detail.editing));
  });

  function setBarVisible(bar, visible) {
    bar.dataset.barVisible = visible ? "1" : "0";
    bar.hidden = !visible;
    bar.classList.remove("is-hidden-metric");
  }

  // --- Built-in bars: quitar del panel (vuelve a "Agregar métrica") ---
  // Marcar como hecho hoy se hace haciendo click en el ÍCONO (ver care_actions.js).
  careBars.querySelectorAll('.care-bar[data-bar-kind]:not(.care-bar--custom)').forEach(function (bar) {
    var toggleBtn = bar.querySelector("[data-builtin-toggle]");
    if (toggleBtn) {
      toggleBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        var metric = toggleBtn.dataset.builtinToggle;
        toggleBtn.disabled = true;
        postJson(visibilityUrl, { metric: metric, visible: false })
          .then(function () {
            setBarVisible(bar, false);
            rebuildPickerIfOpen();
          })
          .catch(function (err) { alert("Error: " + err.message); })
          .finally(function () { toggleBtn.disabled = false; });
      });
    }
  });

  // --- Custom bars: event, toggle, delete ---
  function wireCustomBar(barEl) {
    var eventUrl = barEl.dataset.eventUrl;
    var deleteUrl = barEl.dataset.deleteUrl;
    var toggleUrl = barEl.dataset.toggleUrl;
    var updateUrl = barEl.dataset.updateUrl;
    var deleteBtn = barEl.querySelector("[data-custom-delete]");
    var configBtn = barEl.querySelector("[data-custom-config]");
    var configPanel = barEl.querySelector("[data-custom-config-panel]");
    var actionsEl = barEl.querySelector(".care-bar__actions");
    if (configBtn && configPanel) {
      var freqInput = configPanel.querySelector("[data-custom-freq-input]");
      var saveBtn = configPanel.querySelector("[data-custom-config-save]");
      var cancelBtn = configPanel.querySelector("[data-custom-config-cancel]");
      var openConfig = function () {
        if (freqInput) freqInput.value = barEl.dataset.frequencyDays || "";
        configPanel.hidden = false;
        if (actionsEl) actionsEl.hidden = true;
        if (freqInput) { freqInput.focus(); freqInput.select(); }
      };
      var closeConfig = function () {
        configPanel.hidden = true;
        if (actionsEl) actionsEl.hidden = false;
      };
      var commitConfig = function () {
        var raw = parseInt(freqInput.value, 10);
        if (!raw || raw < 1 || raw > 365) { alert("Frecuencia inválida (1-365)"); return; }
        saveBtn.disabled = true;
        postJson(updateUrl, { frequency_days: raw })
          .then(function (data) {
            barEl.dataset.frequencyDays = data.frequency_days;
            recomputeCustomBar(barEl);
            closeConfig();
          })
          .catch(function (err) { alert("Error: " + err.message); })
          .finally(function () { saveBtn.disabled = false; });
      };
      configBtn.addEventListener("click", function (e) { e.stopPropagation(); openConfig(); });
      if (cancelBtn) cancelBtn.addEventListener("click", function (e) { e.stopPropagation(); closeConfig(); });
      if (saveBtn) saveBtn.addEventListener("click", function (e) { e.stopPropagation(); commitConfig(); });
      if (freqInput) freqInput.addEventListener("keydown", function (e) {
        if (e.key === "Enter") { e.preventDefault(); commitConfig(); }
        else if (e.key === "Escape") { e.preventDefault(); closeConfig(); }
      });
    }
    if (deleteBtn) {
      deleteBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        if (!confirm("¿Quitar esta métrica del panel?")) return;
        deleteBtn.disabled = true;
        postJson(deleteUrl, {})
          .then(function () {
            markCatalogUnused(barEl.dataset.slug);
            barEl.remove();
            rebuildPickerIfOpen();
          })
          .catch(function (err) { alert("Error: " + err.message); deleteBtn.disabled = false; });
      });
    }
  }
  careBars.querySelectorAll(".care-bar--custom").forEach(wireCustomBar);

  if (!canManage) return;

  // --- Catalog picker ---
  var picker = document.querySelector("[data-care-metric-picker]");
  var addCard = careBars.querySelector("[data-care-add-card]");
  if (!picker || !addCard) return;

  var grid = picker.querySelector("[data-care-picker-grid]");
  var createUrl = picker.dataset.createUrl;
  var catalogEl = document.getElementById("care-catalog-data");
  var catalog = [];
  if (catalogEl) {
    try { catalog = JSON.parse(catalogEl.textContent || "[]"); } catch (e) { catalog = []; }
  }

  function markCatalogUnused(slug) {
    if (!slug) return;
    catalog.forEach(function (entry) {
      if (entry.slug === slug) entry.in_use = false;
    });
  }

  function rebuildPickerIfOpen() {
    if (picker && !picker.hidden) buildGrid();
  }

  function makeOption(iconUrl, name, title, onPick) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "care-metric-option";
    if (title) btn.title = title;
    btn.innerHTML =
      '<img src="' + iconUrl + '" alt="" aria-hidden="true">' +
      '<span>' + name + '</span>';
    btn.addEventListener("click", function () {
      btn.disabled = true;
      onPick(btn);
    });
    return btn;
  }

  // El selector lista lo que NO está en el panel: métricas base quitadas +
  // métricas de catálogo sin usar. Activar una la mueve al dashboard y la saca
  // de aquí; quitarla del dashboard la devuelve.
  function buildGrid() {
    grid.innerHTML = "";
    // 1. Métricas base (Agua/Abono/Poda) que fueron quitadas del panel
    careBars.querySelectorAll('.care-bar[data-bar-kind]:not(.care-bar--custom)').forEach(function (bar) {
      if (bar.dataset.barVisible !== "0") return;
      var label = bar.querySelector(".care-bar__label");
      var iconImg = bar.querySelector(".care-bar__icon");
      var toggleBtn = bar.querySelector("[data-builtin-toggle]");
      var name = label ? label.textContent.trim() : "";
      var iconUrl = iconImg ? iconImg.getAttribute("src") : "";
      var metricKey = toggleBtn ? toggleBtn.dataset.builtinToggle : "";
      grid.appendChild(makeOption(iconUrl, name, "Volver a agregar al panel", function (btn) {
        postJson(visibilityUrl, { metric: metricKey, visible: true })
          .then(function () {
            setBarVisible(bar, true);
            if (window.reloadCareBars) window.reloadCareBars();
            buildGrid();
          })
          .catch(function (err) { btn.disabled = false; alert("Error: " + err.message); });
      }));
    });
    // 2. Métricas de catálogo no usadas → al elegirlas se pregunta la frecuencia
    catalog.forEach(function (entry) {
      if (entry.in_use) return;
      grid.appendChild(makeOption(
        entry.icon_url, entry.name,
        entry.category + " · cada 30 días",
        function () { showMetricSetup(entry); }
      ));
    });
    // Estado vacío
    if (!grid.children.length) {
      var empty = document.createElement("p");
      empty.className = "muted";
      empty.style.cssText = "margin:0;font-size:0.85rem;";
      empty.textContent = "Todas las métricas ya están en el panel.";
      grid.appendChild(empty);
    }
  }

  // Paso de configuración: al elegir una métrica del catálogo se pregunta
  // cómo medirla (cada cuántos días) antes de agregarla al panel.
  function showMetricSetup(entry) {
    grid.innerHTML = "";
    var wrap = document.createElement("div");
    wrap.className = "care-metric-setup";
    wrap.innerHTML =
      '<div class="care-metric-setup__head">' +
        '<img src="' + entry.icon_url + '" alt="" aria-hidden="true">' +
        '<span>' + entry.name + '</span>' +
      '</div>' +
      '<label class="care-metric-setup__field">Medir cada ' +
        '<input type="number" min="1" max="365" value="30" data-setup-freq aria-label="Frecuencia en días"> días' +
      '</label>' +
      '<div class="care-metric-setup__actions">' +
        '<button type="button" class="btn small ghost" data-setup-cancel>Cancelar</button>' +
        '<button type="button" class="btn small primary" data-setup-add>Agregar</button>' +
      '</div>';
    grid.appendChild(wrap);
    var input = wrap.querySelector("[data-setup-freq]");
    var addBtn = wrap.querySelector("[data-setup-add]");
    var cancelBtn = wrap.querySelector("[data-setup-cancel]");
    if (input) { input.focus(); input.select(); }
    function commit() {
      var freq = parseInt(input.value, 10);
      if (!freq || freq < 1 || freq > 365) { alert("Frecuencia inválida (1-365 días)"); input.focus(); return; }
      addBtn.disabled = true;
      postJson(createUrl, { slug: entry.slug, name: entry.name, frequency_days: freq })
        .then(function (data) {
          renderNewBar(data.metric, entry.icon_url, entry.slug);
          entry.in_use = true;
          buildGrid();
        })
        .catch(function (err) { addBtn.disabled = false; alert("Error: " + err.message); });
    }
    addBtn.addEventListener("click", commit);
    cancelBtn.addEventListener("click", buildGrid);
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); commit(); }
      else if (e.key === "Escape") { e.preventDefault(); buildGrid(); }
    });
  }

  function renderNewBar(metric, iconUrl, slug) {
    var bar = document.createElement("div");
    bar.className = "care-bar care-bar--custom";
    bar.dataset.customMetricId = metric.id;
    bar.dataset.barKind = "custom";
    if (slug) bar.dataset.slug = slug;
    bar.dataset.barVisible = "1";
    bar.dataset.eventUrl = "/api/v1/plantas/" + recordId + "/metricas/" + metric.id + "/evento/";
    bar.dataset.deleteUrl = "/api/v1/plantas/" + recordId + "/metricas/" + metric.id + "/eliminar/";
    bar.dataset.toggleUrl = "/api/v1/plantas/" + recordId + "/metricas/" + metric.id + "/toggle/";
    bar.dataset.updateUrl = "/api/v1/plantas/" + recordId + "/metricas/" + metric.id + "/";
    bar.dataset.lastEventDate = metric.last_event_date || "";
    bar.dataset.frequencyDays = metric.frequency_days;
    bar.innerHTML =
      '<img class="care-bar__icon" src="' + (iconUrl || metric.icon_path) + '" alt="" aria-hidden="true">' +
      '<span class="care-bar__body">' +
        '<span class="care-bar__label">' + metric.name + '</span>' +
        '<span class="care-bar__track"><span class="care-bar__fill" style="width:' + (metric.age_pct || 0) + '%"></span></span>' +
      '</span>' +
      '<span class="care-bar__pct" data-custom-pct>' + formatDaysRemaining(metric.days_remaining) + '</span>' +
      '<span class="care-bar__actions"' + (editing ? '' : ' hidden') + '>' +
        '<button type="button" class="care-bar__action" data-custom-config aria-label="Configurar frecuencia" title="Configurar cada cuántos días">⚙</button>' +
        '<button type="button" class="care-bar__action care-bar__action--danger care-bar__action--remove" data-custom-delete aria-label="Quitar del panel" title="Quitar del panel">×</button>' +
      '</span>' +
      '<span class="care-bar__config" data-custom-config-panel hidden>' +
        '<input type="number" min="1" max="365" data-custom-freq-input aria-label="Frecuencia en días">' +
        '<span class="care-bar__config-unit">días</span>' +
        '<button type="button" class="care-bar__action" data-custom-config-save title="Guardar">✓</button>' +
        '<button type="button" class="care-bar__action care-bar__action--danger" data-custom-config-cancel title="Cancelar">×</button>' +
      '</span>';
    // Insertar antes del card "+"
    careBars.insertBefore(bar, addCard);
    wireCustomBar(bar);
    paintCustomBar(bar, metric.age_pct || 0, metric.days_remaining);
  }

  addCard.addEventListener("click", function () {
    buildGrid();
    picker.hidden = false;
    picker.scrollIntoView({ behavior: "smooth", block: "center" });
  });
  picker.querySelectorAll("[data-care-picker-close]").forEach(function (el) {
    el.addEventListener("click", function () { picker.hidden = true; });
  });
})();
