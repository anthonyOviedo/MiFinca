(function () {
  "use strict";

  const fieldsRoot = document.querySelector("[data-plant-edit-fields]");
  if (!fieldsRoot) return;

  const updateUrl = fieldsRoot.dataset.updateUrl;
  // Los botones de editar/guardar/cancelar viven en el section-head global,
  // por eso queryeamos desde document en vez de desde el panel.
  const toggleBtn = document.querySelector("[data-plant-edit-toggle]");
  const actionsEl = document.querySelector("[data-plant-edit-actions]");
  const saveBtn = document.querySelector("[data-plant-edit-save]");
  const exitBtn = document.querySelector("[data-plant-edit-exit]");
  const metricAddBtn = document.querySelector("[data-plant-metric-add]");
  const stateEl = fieldsRoot.querySelector("[data-plant-edit-state]");
  if (!toggleBtn || !saveBtn || !exitBtn) return;

  let choices = {};
  const choicesEl = document.getElementById("plant-edit-choices");
  if (choicesEl) {
    try { choices = JSON.parse(choicesEl.textContent || "{}"); } catch (e) { choices = {}; }
  }

  let editing = false;

  function confirmDialog(message) {
    if (window.MiFincaConfirm) {
      return window.MiFincaConfirm(message, { okLabel: "Sí", cancelLabel: "No" });
    }
    return Promise.resolve(window.confirm(message));
  }

  function csrfToken() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    if (m) return m[1];
    const el = document.querySelector("[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }

  function showState(msg, isError) {
    if (!stateEl) return;
    if (!msg) { stateEl.hidden = true; stateEl.textContent = ""; stateEl.style.color = ""; return; }
    stateEl.hidden = false;
    stateEl.textContent = msg;
    stateEl.style.color = isError ? "#b91c1c" : "";
  }

  function fieldNodes() {
    return Array.from(fieldsRoot.querySelectorAll("[data-edit-field]"));
  }

  function buildInput(node) {
    const type = node.dataset.editType;
    const name = node.dataset.editField;
    const value = node.dataset.editValue || "";
    const allowBlank = node.dataset.editBlank === "1";
    let input;
    if (type === "textarea") {
      input = document.createElement("textarea");
      input.rows = 3;
      input.value = value;
    } else if (type === "choice") {
      input = document.createElement("select");
      const opts = choices[node.dataset.editChoices] || [];
      if (allowBlank) {
        const blank = document.createElement("option");
        blank.value = "";
        blank.textContent = "-";
        input.appendChild(blank);
      }
      opts.forEach(function (pair) {
        const opt = document.createElement("option");
        opt.value = pair[0];
        opt.textContent = pair[1];
        if (pair[0] === value) opt.selected = true;
        input.appendChild(opt);
      });
    } else if (type === "date") {
      input = document.createElement("input");
      input.type = "date";
      input.value = value;
    } else if (type === "int") {
      input = document.createElement("input");
      input.type = "number";
      input.step = "1";
      input.min = "0";
      input.value = value;
    } else if (type === "decimal") {
      input = document.createElement("input");
      input.type = "number";
      input.step = "any";
      input.min = "0";
      input.value = value;
    } else {
      input = document.createElement("input");
      input.type = "text";
      input.value = value;
    }
    input.name = name;
    input.dataset.editInput = "1";
    input.classList.add("plant-edit-input");
    return input;
  }

  function emitEditState() {
    fieldsRoot.dispatchEvent(new CustomEvent("plant:edit-state", {
      bubbles: true,
      detail: { editing: editing },
    }));
  }

  function enterEdit() {
    editing = true;
    fieldNodes().forEach(function (node) {
      const display = node.querySelector("[data-edit-display]");
      if (display) display.hidden = true;
      const input = buildInput(node);
      node.appendChild(input);
      if (node.hasAttribute("data-edit-show-when-editing")) {
        node.hidden = false;
      }
    });
    toggleBtn.hidden = true;
    if (actionsEl) actionsEl.hidden = false;
    if (metricAddBtn) metricAddBtn.hidden = false;
    showState(null);
    emitEditState();
  }

  function exitEdit() {
    editing = false;
    fieldNodes().forEach(function (node) {
      const input = node.querySelector("[data-edit-input]");
      if (input) input.remove();
      const display = node.querySelector("[data-edit-display]");
      if (display) display.hidden = false;
      if (node.hasAttribute("data-edit-show-when-editing") && !node.dataset.editValue) {
        node.hidden = true;
      }
    });
    toggleBtn.hidden = false;
    if (actionsEl) actionsEl.hidden = true;
    if (metricAddBtn) metricAddBtn.hidden = true;
    emitEditState();
  }

  function applyUpdates(fields) {
    fieldNodes().forEach(function (node) {
      const name = node.dataset.editField;
      if (!(name in fields)) return;
      const newValue = fields[name];
      node.dataset.editValue = newValue == null ? "" : String(newValue);
      const display = node.querySelector("[data-edit-display]");
      if (!display) return;
      let displayText = "";
      if (node.dataset.editType === "choice") {
        displayText = fields[name + "_display"] || "-";
      } else if (node.dataset.editType === "date") {
        if (newValue) {
          const parts = newValue.split("-");
          if (parts.length === 3) displayText = parts[2] + "/" + parts[1] + "/" + parts[0];
          else displayText = newValue;
        } else {
          displayText = "-";
        }
      } else if (name === "size") {
        displayText = fields.size_display || "-";
      } else {
        displayText = newValue || "-";
      }
      display.textContent = displayText;
    });
  }

  function collectPayload() {
    const payload = {};
    fieldNodes().forEach(function (node) {
      const input = node.querySelector("[data-edit-input]");
      if (!input) return;
      payload[node.dataset.editField] = input.value;
    });
    return payload;
  }

  async function save() {
    if (!updateUrl) return;
    const payload = collectPayload();
    saveBtn.disabled = true;
    exitBtn.disabled = true;
    showState("Guardando...");
    try {
      const res = await fetch(updateUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "content-type": "application/json",
          "x-csrftoken": csrfToken(),
          "x-requested-with": "fetch",
        },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || "Error al guardar");
      applyUpdates(data.fields);
      exitEdit();
      showState("Guardado");
      setTimeout(function () { showState(null); }, 1500);
    } catch (err) {
      showState("Error: " + (err && err.message ? err.message : err), true);
    } finally {
      saveBtn.disabled = false;
      exitBtn.disabled = false;
    }
  }

  toggleBtn.addEventListener("click", function () {
    if (!editing) enterEdit();
  });
  saveBtn.addEventListener("click", function () {
    if (!editing) return;
    confirmDialog("¿Guardar los cambios?").then(function (ok) {
      if (ok) save();
    });
  });
  exitBtn.addEventListener("click", function () {
    if (!editing) return;
    confirmDialog("¿Salir sin guardar los cambios?").then(function (ok) {
      if (ok) { exitEdit(); showState(null); }
    });
  });
  // El botón "+ Métrica" es manejado por care_metrics.js
})();
