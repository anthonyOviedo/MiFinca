(function () {
  const form = document.getElementById("agronomy-chat-form");
  const organizationField = document.getElementById("agronomy-org-filter");
  const farmField = document.getElementById("id_farm");
  const plantField = document.getElementById("id_plant");
  const promptField = document.getElementById("id_prompt");
  const suggestionsEl = document.querySelector("[data-agronomy-suggestions]");
  if (suggestionsEl && promptField) {
    const hideSuggestions = function () { suggestionsEl.hidden = true; };
    suggestionsEl.querySelectorAll("[data-suggestion]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        promptField.value = btn.dataset.suggestion || "";
        promptField.focus();
        hideSuggestions();
      });
    });
    promptField.addEventListener("input", function () {
      if (promptField.value.trim().length > 0) hideSuggestions();
    });
    if (promptField.value.trim().length > 0) hideSuggestions();
  }
  const contextBox = document.getElementById("agronomy-context");
  const responsePanel = document.getElementById("agronomy-response-panel");
  const answerBox = document.getElementById("agronomy-answer");
  const recommendationsBox = document.getElementById("agronomy-recommendations");
  const applyForm = document.getElementById("agronomy-apply-form");
  const applyResult = document.getElementById("agronomy-apply-result");
  const dismissButton = document.getElementById("agronomy-dismiss-btn");
  const errorBox = document.getElementById("agronomy-form-error");
  const libraryField = document.getElementById("agronomy-library-slug");
  const libraryBrowser = document.querySelector("[data-library-browser]");
  const libraryTabs = libraryBrowser ? Array.from(libraryBrowser.querySelectorAll("[data-library-tab]")) : [];
  const libraryPanels = libraryBrowser ? Array.from(libraryBrowser.querySelectorAll("[data-library-panel]")) : [];
  const uploadLibraryInput = document.getElementById("id_library_name");

  const modalClose = document.getElementById("agronomy-modal-close");
  const modalBackdrop = document.getElementById("agronomy-modal-backdrop");
  const docPicker = document.getElementById("agronomy-doc-picker");
  const libraryDocsEl = document.getElementById("agronomy-library-docs");
  const libraryDocsBySlug = libraryDocsEl ? JSON.parse(libraryDocsEl.textContent || "{}") : {};
  const LIBRARY_SLUGS = {
    cafe: "biblioteca-de-cafe",
    botanica: "botanica-general-de-la-region",
    arboles: "arboles-de-la-region-america-central",
  };

  if (!form || !farmField || !promptField || !contextBox || !responsePanel || !answerBox || !recommendationsBox) {
    return;
  }

  function openResponseModal() {
    responsePanel.hidden = false;
    requestAnimationFrame(function () {
      responsePanel.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  function closeResponseModal() {
    responsePanel.hidden = true;
  }

  if (modalClose) {
    modalClose.addEventListener("click", closeResponseModal);
  }
  if (modalBackdrop) {
    modalBackdrop.addEventListener("click", closeResponseModal);
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !responsePanel.hidden) {
      closeResponseModal();
    }
  });

  function openSideModal(modalId) {
    const modal = document.getElementById(modalId);
    if (!modal) return;
    modal.classList.add("is-open");
    document.body.classList.add("modal-open");
  }

  function closeSideModal(modal) {
    if (!modal) return;
    modal.classList.remove("is-open");
    if (!document.querySelector(".modal.is-open")) {
      document.body.classList.remove("modal-open");
    }
  }

  document.querySelectorAll("[data-open-modal]").forEach((btn) => {
    btn.addEventListener("click", () => openSideModal(btn.dataset.openModal));
  });
  document.querySelectorAll("[data-close-modal]").forEach((el) => {
    el.addEventListener("click", () => closeSideModal(el.closest(".modal")));
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    const openModal = document.querySelector(
      ".modal.is-open:not(#agronomy-response-panel)"
    );
    if (openModal) closeSideModal(openModal);
  });

  let currentRecommendationId = null;
  let libraryManuallySelected = false;
  const farmPlaceholderLabel = (farmField.querySelector("option")?.textContent || "-----").trim();
  const farmOptions = Array.from(farmField.querySelectorAll("option"))
    .filter((option) => option.value)
    .map((option) => ({
      value: option.value,
      label: option.textContent,
      orgId: option.dataset.orgId || "",
    }));

  function syncUploadLibraryInput(libraryName) {
    if (!uploadLibraryInput) {
      return;
    }
    const currentValue = uploadLibraryInput.value.trim();
    const isManual = uploadLibraryInput.dataset.manual === "1";
    if (isManual && currentValue) {
      return;
    }
    uploadLibraryInput.value = libraryName || "";
    uploadLibraryInput.dataset.manual = "";
  }

  function activateLibrary(librarySlug) {
    if (!libraryTabs.length) {
      if (libraryField && librarySlug) {
        libraryField.value = librarySlug;
      }
      renderDocPicker(librarySlug);
      return;
    }
    const targetTab =
      libraryTabs.find((button) => button.dataset.libraryTab === librarySlug) || libraryTabs[0];
    const activeSlug = targetTab.dataset.libraryTab || "";
    if (libraryField) {
      libraryField.value = activeSlug;
    }
    if (libraryBrowser) {
      libraryBrowser.dataset.activeLibrary = activeSlug;
    }
    libraryTabs.forEach((button) => {
      const isActive = button === targetTab;
      button.classList.toggle("is-active", isActive);
      button.setAttribute("aria-pressed", isActive ? "true" : "false");
    });
    libraryPanels.forEach((panel) => {
      panel.hidden = panel.dataset.libraryPanel !== activeSlug;
    });
    syncUploadLibraryInput(targetTab.dataset.libraryName || "");
    renderDocPicker(activeSlug);
  }

  function normalizeCropText(value) {
    return String(value || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();
  }

  function prettifyLibrarySlug(value) {
    const slug = String(value || "").trim();
    if (!slug) {
      return "esta biblioteca";
    }
    return slug
      .split("-")
      .filter(Boolean)
      .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
      .join(" ");
  }

  function preferredLibraryForContext(payload) {
    const records = Array.isArray(payload.crop_records) ? payload.crop_records : [];
    const haystack = records
      .map((record) => [
        record.crop_name,
        record.category,
        record.species_name,
        record.variety_name,
      ].join(" "))
      .join(" ");
    const normalized = normalizeCropText(haystack);
    if (/\b(cafe|cafeto|coffee|coffea)\b/.test(normalized)) {
      return LIBRARY_SLUGS.cafe;
    }
    if (/\b(arbol|arboles)\b/.test(normalized)) {
      return LIBRARY_SLUGS.arboles;
    }
    return LIBRARY_SLUGS.botanica;
  }

  function syncLibraryWithContext(payload) {
    if (libraryManuallySelected) {
      return;
    }
    activateLibrary(preferredLibraryForContext(payload));
  }

  var getCookie = window.MiFincaUtils.getCookie;
  var escapeHtml = window.MiFincaUtils.escapeHtml;

  const currentUserId = docPicker && docPicker.dataset.currentUserId
    ? Number(docPicker.dataset.currentUserId)
    : null;
  let docPickerScope = "all"; // "mine" | "all"
  const docPickerSelected = new Set();

  function getAllDocs() {
    const seen = new Set();
    const flat = [];
    Object.values(libraryDocsBySlug).forEach((items) => {
      if (!Array.isArray(items)) return;
      items.forEach((doc) => {
        if (!doc || seen.has(doc.id)) return;
        seen.add(doc.id);
        flat.push(doc);
      });
    });
    return flat;
  }

  function syncSelectedFromDom() {
    if (!docPicker) return;
    docPicker.querySelectorAll('input[name="doc_ids"]').forEach((input) => {
      const id = Number(input.value);
      if (!Number.isFinite(id)) return;
      if (input.checked) {
        docPickerSelected.add(id);
      } else {
        docPickerSelected.delete(id);
      }
    });
  }

  function renderDocPicker(librarySlug) {
    if (!docPicker) return;
    const panel = docPicker.closest(".agronomy-doc-picker-panel");
    if (panel) panel.hidden = false;

    const allDocs = getAllDocs();
    const mineCount = currentUserId
      ? allDocs.filter((doc) => doc.uploaded_by_id === currentUserId || doc.is_mine).length
      : 0;
    if (docPickerScope === "mine" && mineCount === 0) {
      docPickerScope = "all";
    }

    const filtered = docPickerScope === "mine"
      ? allDocs.filter((doc) => doc.uploaded_by_id === currentUserId || doc.is_mine)
      : allDocs;

    const sorted = filtered.slice().sort((a, b) => {
      const aActive = a.library_slug === librarySlug ? 0 : 1;
      const bActive = b.library_slug === librarySlug ? 0 : 1;
      if (aActive !== bActive) return aActive - bActive;
      const aLib = (a.library_name || "").toLowerCase();
      const bLib = (b.library_name || "").toLowerCase();
      if (aLib !== bLib) return aLib < bLib ? -1 : 1;
      return (a.title || "").localeCompare(b.title || "");
    });

    const tabsMarkup = `
      <div class="agronomy-doc-scope" role="tablist" aria-label="Origen de documentos">
        <button type="button" class="agronomy-doc-scope__tab${docPickerScope === "mine" ? " is-active" : ""}"
          data-doc-scope="mine" role="tab" aria-selected="${docPickerScope === "mine"}"
          ${mineCount === 0 ? "disabled" : ""}>
          Mios <span class="agronomy-doc-scope__count">${mineCount}</span>
        </button>
        <button type="button" class="agronomy-doc-scope__tab${docPickerScope === "all" ? " is-active" : ""}"
          data-doc-scope="all" role="tab" aria-selected="${docPickerScope === "all"}">
          Disponibles <span class="agronomy-doc-scope__count">${allDocs.length}</span>
        </button>
      </div>
    `;

    if (!sorted.length) {
      const emptyMsg = docPickerScope === "mine"
        ? "No has subido documentos todavia."
        : "Aun no hay documentos cargados en ninguna biblioteca.";
      docPicker.innerHTML = `
        ${tabsMarkup}
        <div class="empty-state agronomy-doc-empty">
          <p>${escapeHtml(emptyMsg)}</p>
        </div>
      `;
      wireDocPickerTabs(librarySlug);
      return;
    }

    docPicker.innerHTML = `
      ${tabsMarkup}
      <div class="agronomy-doc-picker-head">
        <button type="button" class="link" id="agronomy-doc-toggle-all">Marcar todos</button>
      </div>
      <div class="agronomy-doc-list">
        ${sorted.map((doc) => {
          const isActive = doc.library_slug === librarySlug;
          const libraryLabel = doc.library_name || prettifyLibrarySlug(doc.library_slug || "");
          const checked = docPickerSelected.has(doc.id) ? " checked" : "";
          return `
          <label class="agronomy-doc-item">
            <input type="checkbox" name="doc_ids" value="${doc.id}"${checked}>
            <span class="agronomy-doc-item__title">${escapeHtml(doc.title)}</span>
            <span class="agronomy-doc-item__lib${isActive ? " is-active" : ""}" title="Biblioteca">${escapeHtml(libraryLabel)}</span>
            ${doc.source_name ? `<span class="agronomy-doc-item__source">${escapeHtml(doc.source_name)}</span>` : ""}
          </label>
        `;
        }).join("")}
      </div>
    `;
    const toggleBtn = docPicker.querySelector("#agronomy-doc-toggle-all");
    if (toggleBtn) {
      toggleBtn.addEventListener("click", () => {
        const checks = docPicker.querySelectorAll('input[name="doc_ids"]');
        const anyChecked = Array.from(checks).some((c) => c.checked);
        checks.forEach((c) => {
          c.checked = !anyChecked;
          const id = Number(c.value);
          if (!Number.isFinite(id)) return;
          if (c.checked) docPickerSelected.add(id);
          else docPickerSelected.delete(id);
        });
        toggleBtn.textContent = anyChecked ? "Marcar todos" : "Desmarcar todos";
        updateDocsSelectedBadge();
      });
    }
    docPicker.querySelectorAll('input[name="doc_ids"]').forEach((input) => {
      input.addEventListener("change", () => {
        const id = Number(input.value);
        if (!Number.isFinite(id)) return;
        if (input.checked) docPickerSelected.add(id);
        else docPickerSelected.delete(id);
        updateDocsSelectedBadge();
      });
    });
    wireDocPickerTabs(librarySlug);
    updateDocsSelectedBadge();
  }

  function updateDocsSelectedBadge() {
    const badge = document.getElementById("agronomy-docs-selected-count");
    if (!badge) return;
    const n = docPickerSelected ? docPickerSelected.size : 0;
    badge.textContent = String(n);
    badge.hidden = n === 0;
  }

  function wireDocPickerTabs(librarySlug) {
    if (!docPicker) return;
    docPicker.querySelectorAll("[data-doc-scope]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const next = btn.dataset.docScope === "mine" ? "mine" : "all";
        if (next === docPickerScope) return;
        syncSelectedFromDom();
        docPickerScope = next;
        renderDocPicker(librarySlug);
      });
    });
  }

  async function fetchJson(url, options) {
    const response = await fetch(url, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.error || "No pude completar la solicitud.");
    }
    return data;
  }

  function stripMarkdown(value) {
    return String(value || "")
      .replace(/^#{1,6}\s+/gm, "")
      .replace(/^\>\s?/gm, "")
      .replace(/^\d+\.\s+/gm, "")
      .replace(/\*\*(.*?)\*\*/g, "$1")
      .replace(/\*(.*?)\*/g, "$1")
      .replace(/`(.*?)`/g, "$1")
      .replace(/\|/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function clampText(value, limit = 220) {
    const text = String(value || "").trim();
    if (!text || text.length <= limit) {
      return text;
    }
    const clipped = text.slice(0, limit);
    const boundary = clipped.lastIndexOf(" ");
    const safeIndex = boundary > Math.floor(limit * 0.65) ? boundary : limit;
    return `${clipped.slice(0, safeIndex).trim()}...`;
  }

  function firstSentence(value) {
    const text = String(value || "").trim();
    if (!text) {
      return "";
    }
    const match = text.match(/^.*?[.!?](?:\s|$)/);
    return match ? match[0].trim() : text;
  }

  function parseTableBlock(block) {
    return block
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line.startsWith("|"))
      .map((line) => line.split("|").slice(1, -1).map((part) => stripMarkdown(part)))
      .filter((columns) => columns.length >= 2)
      .filter((columns) => !columns.every((value) => /^-+$/.test(value.replace(/\s+/g, ""))))
      .filter((columns) => !(columns[0].toLowerCase() === "campo" && columns[1].toLowerCase() === "dato"))
      .map((columns) => ({
        label: columns[0],
        value: columns[1],
      }));
  }

  function parseChecklistBlock(block) {
    return block
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean)
      .map((line) => line.match(/^\d+\.\s+(.*)$/))
      .filter(Boolean)
      .map((match) => {
        const cleaned = stripMarkdown(match[1]);
        const pieces = cleaned.split(/\s+[—-]\s+/, 2);
        return {
          title: pieces[0] || cleaned,
          detail: pieces[1] || "",
        };
      });
  }

  function parseAnswerText(answerText) {
    const blocks = String(answerText || "")
      .replace(/\r/g, "")
      .trim()
      .split(/\n{2,}/)
      .map((block) => block.trim())
      .filter(Boolean);
    const parsed = {
      title: "",
      introParagraphs: [],
      facts: [],
      sections: [],
      action: "",
    };
    let currentSection = null;

    blocks.forEach((block) => {
      if (/^##\s+/.test(block)) {
        parsed.title = stripMarkdown(block.replace(/^##\s+/, ""));
        currentSection = null;
        return;
      }

      if (/^---+$/.test(block)) {
        return;
      }

      if (/^###\s+/.test(block)) {
        currentSection = {
          heading: stripMarkdown(block.replace(/^###\s+/, "")),
          paragraphs: [],
          list: [],
          facts: [],
        };
        parsed.sections.push(currentSection);
        return;
      }

      if (block.startsWith(">")) {
        parsed.action = stripMarkdown(block.replace(/^>\s?/gm, " "));
        return;
      }

      if (/^\|/.test(block) || block.includes("\n|")) {
        const rows = parseTableBlock(block);
        if (currentSection) {
          currentSection.facts = currentSection.facts.concat(rows);
        } else {
          parsed.facts = parsed.facts.concat(rows);
        }
        return;
      }

      if (/^\d+\.\s+/.test(block)) {
        const items = parseChecklistBlock(block);
        if (currentSection) {
          currentSection.list = currentSection.list.concat(items);
        } else if (items.length) {
          parsed.sections.push({
            heading: "Pendientes",
            paragraphs: [],
            list: items,
            facts: [],
          });
        }
        return;
      }

      const paragraph = stripMarkdown(
        block
          .split("\n")
          .map((line) => line.trim())
          .filter(Boolean)
          .join(" ")
      );
      if (!paragraph) {
        return;
      }
      if (currentSection) {
        currentSection.paragraphs.push(paragraph);
      } else {
        parsed.introParagraphs.push(paragraph);
      }
    });

    return parsed;
  }

  function buildAnswerSummary(parsed) {
    const lead = parsed.introParagraphs[0]
      || parsed.sections.find((section) => section.paragraphs.length)?.paragraphs[0]
      || "";
    const summary = firstSentence(lead);
    const gapsSection = parsed.sections.find(
      (section) => section.list.length && /falt|pendient|dato/i.test(section.heading)
    );
    const gapNote = gapsSection
      ? `Faltan ${gapsSection.list.length} dato${gapsSection.list.length === 1 ? "" : "s"} clave.`
      : "";
    return [summary, gapNote].filter(Boolean).join(" ");
  }

  function buildGlanceFacts(parsed) {
    const preferredFacts = parsed.facts.filter(
      (item) => item.label && item.value && item.value.length <= 30
    );
    return (preferredFacts.length ? preferredFacts : parsed.facts).slice(0, 3);
  }

  function renderFactGrid(facts) {
    if (!facts.length) {
      return "";
    }
    return `
      <section class="agronomy-answer-section agronomy-answer-section--facts">
        <div class="agronomy-answer-section__head">
          <span class="agronomy-answer-kicker">Ficha rapida</span>
          <h3>Datos del registro</h3>
        </div>
        <div class="agronomy-fact-grid">
          ${facts
            .map(
              (item) => `
                <article class="agronomy-fact-card">
                  <span>${escapeHtml(item.label)}</span>
                  <strong>${escapeHtml(item.value || "Sin dato")}</strong>
                </article>
              `
            )
            .join("")}
        </div>
      </section>
    `;
  }

  function renderDetailSection(parsed) {
    const detailSections = parsed.sections.filter((section) => !/falt|pendient|dato/i.test(section.heading));
    const detailParagraphs = parsed.introParagraphs.slice(1);
    const blocks = [];

    if (detailParagraphs.length) {
      blocks.push(`
        <article class="agronomy-detail-block">
          <h3>Lectura rapida</h3>
          <p>${escapeHtml(clampText(detailParagraphs.join(" "), 240))}</p>
        </article>
      `);
    }

    detailSections.forEach((section) => {
      const body = clampText(section.paragraphs.join(" "), 240);
      if (!section.heading && !body) {
        return;
      }
      blocks.push(`
        <article class="agronomy-detail-block">
          <h3>${escapeHtml(section.heading || "Detalle")}</h3>
          ${body ? `<p>${escapeHtml(body)}</p>` : ""}
        </article>
      `);
    });

    if (!blocks.length && parsed.introParagraphs[0]) {
      blocks.push(`
        <article class="agronomy-detail-block">
          <h3>Detalle</h3>
          <p>${escapeHtml(clampText(parsed.introParagraphs[0], 240))}</p>
        </article>
      `);
    }

    if (!blocks.length) {
      return "";
    }

    return `
      <section class="agronomy-answer-section">
        <div class="agronomy-answer-section__head">
          <span class="agronomy-answer-kicker">Contexto util</span>
          <h3>Lo importante</h3>
        </div>
        <div class="agronomy-detail-stack">${blocks.join("")}</div>
      </section>
    `;
  }

  function renderChecklistSection(parsed) {
    const checklistSection = parsed.sections.find(
      (section) => section.list.length && /falt|pendient|dato/i.test(section.heading)
    ) || parsed.sections.find((section) => section.list.length);

    if (!checklistSection) {
      return "";
    }

    return `
      <section class="agronomy-answer-section agronomy-answer-section--alert">
        <div class="agronomy-answer-section__head">
          <span class="agronomy-answer-kicker">Falta confirmar</span>
          <h3>${escapeHtml(checklistSection.heading || "Pendientes")}</h3>
        </div>
        <ol class="agronomy-answer-list">
          ${checklistSection.list
            .map(
              (item) => `
                <li>
                  <strong>${escapeHtml(item.title)}</strong>
                  ${item.detail ? `<span>${escapeHtml(item.detail)}</span>` : ""}
                </li>
              `
            )
            .join("")}
        </ol>
      </section>
    `;
  }

  function renderActionCallout(actionText) {
    if (!actionText) {
      return "";
    }
    const cleaned = stripMarkdown(actionText);
    const match = cleaned.match(/^([^:]{3,80}):\s*(.+)$/);
    const title = match ? match[1] : "Accion sugerida";
    const detail = match ? match[2] : cleaned;
    return `
      <section class="agronomy-answer-callout">
        <strong>${escapeHtml(title)}</strong>
        <p>${escapeHtml(detail)}</p>
      </section>
    `;
  }

  function renderStructuredAnswer(answerText) {
    const parsed = parseAnswerText(answerText);
    const summary = buildAnswerSummary(parsed) || "Respuesta lista para revisar.";
    const glanceFacts = buildGlanceFacts(parsed);
    const factMarkup = renderFactGrid(parsed.facts);
    const detailMarkup = renderDetailSection(parsed);
    const checklistMarkup = renderChecklistSection(parsed);
    const actionMarkup = renderActionCallout(parsed.action);
    const hasColumns = Boolean(detailMarkup || checklistMarkup);

    return `
      <div class="agronomy-answer-shell">
        <article class="agronomy-answer-hero">
          <span class="agronomy-answer-kicker">Resumen corto</span>
          <h3>${escapeHtml(parsed.title || "Respuesta del agente")}</h3>
          <p class="agronomy-answer-summary">${escapeHtml(summary)}</p>
          ${glanceFacts.length
            ? `
                <div class="agronomy-answer-glance">
                  ${glanceFacts
                    .map(
                      (item) => `
                        <div class="agronomy-answer-chip">
                          <span>${escapeHtml(item.label)}</span>
                          <strong>${escapeHtml(item.value)}</strong>
                        </div>
                      `
                    )
                    .join("")}
                </div>
              `
            : ""}
        </article>
        ${factMarkup}
        ${hasColumns ? `<div class="agronomy-answer-columns">${detailMarkup}${checklistMarkup}</div>` : ""}
        ${actionMarkup}
      </div>
    `;
  }

  function formatCompactNumber(value, digits = 0) {
    const parsed = Number.parseFloat(value);
    if (!Number.isFinite(parsed)) {
      return null;
    }
    return parsed.toFixed(digits).replace(/\.0+$/, "").replace(/(\.\d*[1-9])0+$/, "$1");
  }

  function parseMetricValue(value, emptyFallback = null) {
    if (value === "" || value === null || value === undefined) {
      return emptyFallback;
    }
    const parsed = Number.parseFloat(value);
    return Number.isFinite(parsed) ? parsed : emptyFallback;
  }

  function formatForecastDateParts(rawValue) {
    if (!rawValue) {
      return { dayLabel: "Sin fecha", dateLabel: "" };
    }
    const dateValue = new Date(`${rawValue}T12:00:00`);
    if (Number.isNaN(dateValue.getTime())) {
      return { dayLabel: rawValue, dateLabel: "" };
    }

    const today = new Date();
    const todayKey = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
    const currentKey = new Date(
      dateValue.getFullYear(),
      dateValue.getMonth(),
      dateValue.getDate(),
    ).getTime();
    const diffDays = Math.round((currentKey - todayKey) / 86400000);
    const dateLabel = new Intl.DateTimeFormat("es-CR", {
      day: "numeric",
      month: "short",
    }).format(dateValue);

    if (diffDays === 0) {
      return { dayLabel: "Hoy", dateLabel };
    }
    if (diffDays === 1) {
      return { dayLabel: "Manana", dateLabel };
    }

    const weekday = new Intl.DateTimeFormat("es-CR", { weekday: "short" })
      .format(dateValue)
      .replace(".", "");
    return {
      dayLabel: weekday.charAt(0).toUpperCase() + weekday.slice(1),
      dateLabel,
    };
  }

  function describeForecastWeather(item) {
    const code = Number.parseInt(item.weather_code, 10);
    const rain = parseMetricValue(item.precipitation_mm, 0);

    if (Number.isFinite(code)) {
      if (code >= 95) {
        return { label: "Tormenta", tone: "is-storm" };
      }
      if ([61, 63, 65, 66, 67, 80, 81, 82].includes(code)) {
        return { label: "Lluvia", tone: "is-rainy" };
      }
      if ([51, 53, 55, 56, 57].includes(code)) {
        return { label: "Llovizna", tone: "is-drizzle" };
      }
      if ([45, 48].includes(code)) {
        return { label: "Neblina", tone: "is-fog" };
      }
      if (code === 0) {
        return { label: "Despejado", tone: "is-clear" };
      }
      if ([1, 2, 3].includes(code)) {
        return { label: "Nubosidad", tone: "is-cloudy" };
      }
    }

    if (Number.isFinite(rain) && rain >= 4) {
      return { label: "Lluvia", tone: "is-rainy" };
    }
    if (Number.isFinite(rain) && rain > 0) {
      return { label: "Llovizna", tone: "is-drizzle" };
    }
    return { label: "Estable", tone: "is-clear" };
  }

  function buildForecastOverview(forecast) {
    const rainValues = forecast
      .map((item) => parseMetricValue(item.precipitation_mm, 0))
      .filter((value) => Number.isFinite(value));
    const windValues = forecast
      .map((item) => Number.parseFloat(item.wind_kph))
      .filter((value) => Number.isFinite(value));
    const maxTemps = forecast
      .map((item) => Number.parseFloat(item.temp_max_c))
      .filter((value) => Number.isFinite(value));

    const totalRain = rainValues.reduce((sum, value) => sum + value, 0);
    const peakWind = windValues.length ? Math.max(...windValues) : null;
    const hottestDay = maxTemps.length ? Math.max(...maxTemps) : null;
    let trendLabel = "Semana estable";

    if (totalRain >= 12) {
      trendLabel = "Semana lluviosa";
    } else if (totalRain >= 3) {
      trendLabel = "Lluvias ligeras";
    } else if (forecast.length) {
      trendLabel = "Ventana seca";
    }

    return `
      <div class="agronomy-forecast-overview">
        <div class="agronomy-forecast-kpi">
          <span class="agronomy-kpi-label">Tendencia</span>
          <strong>${trendLabel}</strong>
        </div>
        <div class="agronomy-forecast-kpi">
          <span class="agronomy-kpi-label">Lluvia total</span>
          <strong>${formatCompactNumber(totalRain, 1) || "0"} mm</strong>
        </div>
        <div class="agronomy-forecast-kpi">
          <span class="agronomy-kpi-label">Pico termico</span>
          <strong>${formatCompactNumber(hottestDay, 0) || "-"} C</strong>
        </div>
        <div class="agronomy-forecast-kpi">
          <span class="agronomy-kpi-label">Viento max.</span>
          <strong>${formatCompactNumber(peakWind, 0) || "-"} km/h</strong>
        </div>
      </div>
    `;
  }

  const HEALTH_TONES = {
    estable: "is-ok",
    sano: "is-ok",
    saludable: "is-ok",
    bueno: "is-ok",
    alerta: "is-warn",
    estres: "is-warn",
    "estres hidrico": "is-warn",
    debil: "is-warn",
    enfermo: "is-bad",
    plaga: "is-bad",
    critico: "is-bad",
  };

  function healthTone(value) {
    if (!value) return "is-muted";
    const key = String(value)
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .toLowerCase()
      .trim();
    return HEALTH_TONES[key] || "is-neutral";
  }

  function fieldRow(label, value, opts = {}) {
    const safe = value == null || value === "" ? "" : String(value).trim();
    const display = safe || "—";
    const muted = safe ? "" : " is-muted";
    const tone = opts.tone ? ` ${opts.tone}` : "";
    return `
      <div class="agronomy-field${muted}">
        <span class="agronomy-field__label">${escapeHtml(label)}</span>
        <span class="agronomy-field__value${tone}">${escapeHtml(display)}</span>
      </div>
    `;
  }

  function formatRelativeDate(rawValue) {
    if (!rawValue) return { label: "—", muted: true };
    const dateValue = new Date(`${rawValue}T12:00:00`);
    if (Number.isNaN(dateValue.getTime())) return { label: rawValue, muted: false };
    const today = new Date();
    const tKey = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
    const dKey = new Date(dateValue.getFullYear(), dateValue.getMonth(), dateValue.getDate()).getTime();
    const diff = Math.round((dKey - tKey) / 86400000);
    const short = new Intl.DateTimeFormat("es-CR", { day: "numeric", month: "short" }).format(dateValue);
    if (diff === 0) return { label: `Hoy · ${short}`, muted: false, diff };
    if (diff === 1) return { label: `Manana · ${short}`, muted: false, diff };
    if (diff === -1) return { label: `Ayer · ${short}`, muted: false, diff };
    if (diff > 1 && diff <= 7) return { label: `En ${diff} d · ${short}`, muted: false, diff };
    if (diff < -1 && diff >= -7) return { label: `Hace ${-diff} d · ${short}`, muted: false, diff };
    return { label: short, muted: false, diff };
  }

  function climateUpdatedLabel(iso) {
    if (!iso) return "";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    const diffMin = Math.round((Date.now() - date.getTime()) / 60000);
    if (diffMin < 1) return "Actualizado ahora";
    if (diffMin < 60) return `Actualizado hace ${diffMin} min`;
    const diffH = Math.round(diffMin / 60);
    if (diffH < 24) return `Actualizado hace ${diffH} h`;
    const diffD = Math.round(diffH / 24);
    return `Actualizado hace ${diffD} d`;
  }

  const ICON_ALTURA = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 20 9 9l4 6 2-3 5 8H3Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const ICON_TEMP = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 14.76V5a2 2 0 0 0-4 0v9.76a3 3 0 1 0 4 0Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><line x1="12" y1="9" x2="12" y2="14" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
  const ICON_HUMEDAD = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2s6 7 6 11a6 6 0 1 1-12 0c0-4 6-11 6-11Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const ICON_LLUVIA = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 18a4 4 0 1 1 1-7.87A5 5 0 0 1 18 12h1a3 3 0 1 1 0 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><line x1="9" y1="20" x2="9" y2="22" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><line x1="13" y1="20" x2="13" y2="22" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><line x1="17" y1="20" x2="17" y2="22" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';

  function renderFarmCard(farm) {
    const metrics = [
      { label: "Altura", value: formatCompactNumber(farm.elevation, 0), unit: "m", icon: ICON_ALTURA },
      { label: "Temp", value: formatCompactNumber(farm.current_temp_c, 0), unit: "°C", icon: ICON_TEMP },
      { label: "Humedad", value: formatCompactNumber(farm.current_humidity, 0), unit: "%", icon: ICON_HUMEDAD },
      { label: "Lluvia", value: formatCompactNumber(farm.current_precip_mm, 1), unit: "mm", icon: ICON_LLUVIA },
    ];
    const updated = climateUpdatedLabel(farm.climate_updated_at);
    return `
      <article class="agronomy-context-card agronomy-context-card--farm">
        <header class="agronomy-context-card__head">
          <div>
            <span class="agronomy-context-kicker">Finca</span>
            <h3>${escapeHtml(farm.name || "-")}</h3>
            <p class="agronomy-context-card__sub">${escapeHtml(farm.location || "Sin ubicacion registrada")}</p>
          </div>
        </header>
        <div class="agronomy-metric-grid">
          ${metrics.map((m) => `
            <div class="agronomy-metric${m.value ? "" : " is-muted"}">
              <span class="agronomy-metric__icon" aria-hidden="true">${m.icon}</span>
              <span class="agronomy-metric__label">${m.label}</span>
              <strong class="agronomy-metric__value">${m.value || "—"}${m.value ? `<small>${m.unit}</small>` : ""}</strong>
            </div>
          `).join("")}
        </div>
        ${updated ? `<p class="agronomy-context-foot">${escapeHtml(updated)}</p>` : ""}
      </article>
    `;
  }

  function renderCropsCard(records) {
    const body = records.length
      ? `
        <div class="agronomy-crop-list">
          ${records.map((item) => {
            const tone = healthTone(item.health_status);
            const title = item.location_detail || item.crop_name || "Registro de cultivo";
            return `
              <article class="agronomy-crop-card">
                <header class="agronomy-crop-card__head">
                  <strong>${escapeHtml(title)}</strong>
                  <span class="agronomy-status-badge ${tone}">${escapeHtml(item.health_status || "sin estado")}</span>
                </header>
                <div class="agronomy-field-grid">
                  ${fieldRow("Cultivo", item.crop_name)}
                  ${fieldRow("Especie", item.species_name)}
                  ${fieldRow("Variedad", item.variety_name)}
                  ${fieldRow("Etapa", item.phenological_stage)}
                </div>
              </article>
            `;
          }).join("")}
        </div>
      `
      : `<p class="agronomy-context-empty">No hay registros de cultivo en esta finca.</p>`;
    return `
      <article class="agronomy-context-card agronomy-context-card--crops">
        <header class="agronomy-context-card__head">
          <div>
            <span class="agronomy-context-kicker">Cultivos</span>
            <h3>${records.length ? `${records.length} registro${records.length === 1 ? "" : "s"}` : "Sin registros"}</h3>
          </div>
        </header>
        ${body}
      </article>
    `;
  }

  function renderOperationsCard(operations) {
    const ops = operations || {};
    const nextTasks = Array.isArray(ops.next_tasks) ? ops.next_tasks : [];
    const pending = Number.parseInt(ops.tasks_pending_count, 10) || 0;
    const overdue = Number.parseInt(ops.tasks_overdue_count, 10) || 0;
    const crops = Number.parseInt(ops.crop_record_count, 10) || 0;
    const harvest = ops.last_harvest || null;

    const tasksMarkup = nextTasks.length
      ? `
        <ul class="agronomy-task-list">
          ${nextTasks.map((task) => {
            const dateRaw = task.scheduled_date || task.due_date || null;
            const relative = formatRelativeDate(dateRaw);
            const overdueTask = typeof relative.diff === "number" && relative.diff < 0;
            return `
              <li class="agronomy-task-item${overdueTask ? " is-overdue" : ""}">
                <span class="agronomy-task-item__title">${escapeHtml(task.title || "Tarea")}</span>
                <span class="agronomy-task-item__meta">
                  <span>${escapeHtml(relative.label)}</span>
                  ${task.status ? `<span class="agronomy-task-item__status">${escapeHtml(task.status)}</span>` : ""}
                </span>
              </li>
            `;
          }).join("")}
        </ul>
      `
      : `<p class="agronomy-context-empty">No hay tareas pendientes.</p>`;

    const harvestMarkup = harvest
      ? `
        <div class="agronomy-ops-stat">
          <span class="agronomy-ops-stat__label">Ultima cosecha</span>
          <strong>${escapeHtml(formatCompactNumber(harvest.quantity, 2) || "0")} ${escapeHtml(harvest.unit || "cajuelas")}</strong>
          <span class="agronomy-ops-stat__sub">${escapeHtml(formatRelativeDate(harvest.date).label)}</span>
        </div>
      `
      : `
        <div class="agronomy-ops-stat is-muted">
          <span class="agronomy-ops-stat__label">Ultima cosecha</span>
          <strong>—</strong>
          <span class="agronomy-ops-stat__sub">Sin reportes</span>
        </div>
      `;

    return `
      <article class="agronomy-context-card agronomy-context-card--ops">
        <header class="agronomy-context-card__head">
          <div>
            <span class="agronomy-context-kicker">Operaciones</span>
            <h3>Estado de la finca</h3>
          </div>
        </header>
        <div class="agronomy-ops-grid">
          <div class="agronomy-ops-stat${pending ? "" : " is-muted"}">
            <span class="agronomy-ops-stat__label">Tareas pendientes</span>
            <strong>${pending}</strong>
            ${overdue ? `<span class="agronomy-ops-stat__sub is-bad">${overdue} vencida${overdue === 1 ? "" : "s"}</span>` : `<span class="agronomy-ops-stat__sub">al dia</span>`}
          </div>
          <div class="agronomy-ops-stat${crops ? "" : " is-muted"}">
            <span class="agronomy-ops-stat__label">Registros de cultivo</span>
            <strong>${crops}</strong>
            <span class="agronomy-ops-stat__sub">${crops === 1 ? "registro" : "registros"}</span>
          </div>
          ${harvestMarkup}
        </div>
        <div class="agronomy-ops-tasks">
          <span class="agronomy-context-kicker">Proximas tareas</span>
          ${tasksMarkup}
        </div>
      </article>
    `;
  }

  function renderForecastCard(forecast) {
    if (!forecast.length) {
      return `
        <article class="agronomy-context-card agronomy-context-card--forecast">
          <header class="agronomy-context-card__head">
            <div>
              <span class="agronomy-context-kicker">Pronostico</span>
              <h3>Sin datos</h3>
            </div>
          </header>
          <p class="agronomy-context-empty">Aun no hay pronostico almacenado para esta finca.</p>
        </article>
      `;
    }
    const days = forecast.map((item) => {
      const dateMeta = formatForecastDateParts(item.date);
      const weather = describeForecastWeather(item);
      const rain = parseMetricValue(item.precipitation_mm, 0);
      const rainLabel = Number.isFinite(rain) && rain > 0 ? `${formatCompactNumber(rain, 1)} mm` : "—";
      const tempMax = formatCompactNumber(item.temp_max_c, 0) || "—";
      const tempMin = formatCompactNumber(item.temp_min_c, 0) || "—";
      const isAlert = weather.tone === "is-storm" || (Number.isFinite(rain) && rain >= 10);
      return { dateMeta, weather, rainLabel, tempMax, tempMin, isAlert };
    });
    return `
      <article class="agronomy-context-card agronomy-context-card--forecast">
        <header class="agronomy-context-card__head">
          <div>
            <span class="agronomy-context-kicker">Pronostico</span>
            <h3>${forecast.length} dia${forecast.length === 1 ? "" : "s"}</h3>
          </div>
        </header>
        ${buildForecastOverview(forecast)}
        <div class="agronomy-forecast-cards">
          ${days.map((d) => `
            <div class="agronomy-forecast-card ${d.weather.tone}${d.isAlert ? " is-alert" : ""}">
              <div class="agronomy-forecast-card__head">
                <span class="agronomy-forecast-card__day">${escapeHtml(d.dateMeta.dayLabel)}</span>
                <span class="agronomy-forecast-card__date">${escapeHtml(d.dateMeta.dateLabel)}</span>
              </div>
              <div class="agronomy-forecast-card__weather">
                <span class="agronomy-weather-dot ${d.weather.tone}" aria-hidden="true"></span>
                <span>${escapeHtml(d.weather.label)}</span>
              </div>
              <div class="agronomy-forecast-card__temps">
                <strong>${d.tempMax}°</strong>
                <span class="muted">${d.tempMin}°</span>
              </div>
              <div class="agronomy-forecast-card__rain">${escapeHtml(d.rainLabel)}</div>
            </div>
          `).join("")}
        </div>
      </article>
    `;
  }

  function populatePlantField(records) {
    if (!plantField) return;
    const previous = plantField.value;
    plantField.innerHTML = "";
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = records.length ? "Toda la finca" : "Sin plantas";
    plantField.appendChild(placeholder);
    records.forEach((record) => {
      const opt = document.createElement("option");
      opt.value = record.id;
      opt.textContent =
        record.display_name ||
        record.crop_name ||
        record.species_name ||
        `Registro ${record.id}`;
      plantField.appendChild(opt);
    });
    plantField.disabled = !records.length;
    if (previous && records.some((r) => String(r.id) === previous)) {
      plantField.value = previous;
    } else {
      plantField.value = "";
    }
  }

  function resetPlantField(message) {
    if (!plantField) return;
    plantField.innerHTML = "";
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = message || "Toda la finca";
    plantField.appendChild(opt);
    plantField.disabled = true;
    plantField.value = "";
  }

  function renderContext(payload) {
    const farm = payload.farm || {};
    const forecast = Array.isArray(payload.forecast) ? payload.forecast : [];
    const records = Array.isArray(payload.crop_records) ? payload.crop_records : [];
    const operations = payload.operations || {};
    populatePlantField(records);
    contextBox.innerHTML = `
      <div class="agronomy-context-grid">
        ${renderFarmCard(farm)}
        ${renderCropsCard(records)}
        ${renderOperationsCard(operations)}
        ${renderForecastCard(forecast)}
      </div>
    `;
  }

  function recommendationCard(item, index, selectable) {
    const factors = Array.isArray(item.factors) ? item.factors.join(" · ") : "";
    const docs = Array.isArray(item.source_documents)
      ? item.source_documents
          .map((doc) => {
            const links = [];
            if (doc.file_url) {
              links.push(`<a class="link" href="${doc.file_url}" target="_blank" rel="noreferrer">Abrir copia</a>`);
            }
            if (doc.source_url) {
              links.push(`<a class="link" href="${doc.source_url}" target="_blank" rel="noreferrer">Fuente</a>`);
            }
            const meta = [doc.source_name, doc.library_name].filter(Boolean).join(" · ");
            return `
              <span class="agronomy-doc-link">
                ${meta ? `<strong>${meta}</strong>` : ""}
                ${links.length ? `<span>${links.join(" ")}</span>` : ""}
              </span>
            `;
          })
          .join(" ")
      : "";
    const checkbox = selectable
      ? `<label class="check-row"><input type="checkbox" name="selected_indexes" value="${index}" checked> Aceptar tarea</label>`
      : "";
    return `
      <article class="mini-card agronomy-recommendation-card">
        <div class="agronomy-recommendation-top">
          <div>
            <h3>${item.title || "Tarea sugerida"}</h3>
            <p class="muted">${item.category || "seguimiento"} · confianza ${item.confidence || "-"}</p>
          </div>
          ${checkbox}
        </div>
        <p>${item.description || ""}</p>
        <p class="muted"><strong>Motivo:</strong> ${item.reasoning || "-"}</p>
        <div class="agronomy-meta">
          <span>Programada: ${item.scheduled_date || "-"}</span>
          <span>Limite: ${item.due_date || "-"}</span>
        </div>
        ${factors ? `<p class="muted"><strong>Factores:</strong> ${factors}</p>` : ""}
        ${docs ? `<div class="field-inline">${docs}</div>` : ""}
      </article>
    `;
  }

  function renderRecommendation(payload) {
    const recommendation = payload.recommendation || {};
    currentRecommendationId = recommendation.id || null;
    answerBox.innerHTML = renderStructuredAnswer(recommendation.answer_text || "");
    const items = Array.isArray(recommendation.recommendations) ? recommendation.recommendations : [];
    const canApply = form.dataset.canApply === "1";
    recommendationsBox.innerHTML = items.length
      ? items.map((item, index) => recommendationCard(item, index, canApply)).join("")
      : `<div class="agronomy-context-empty">El agente no devolvio tareas para esta consulta.</div>`;
    if (applyResult) {
      applyResult.textContent = "";
    }
    if (dismissButton) {
      dismissButton.hidden = !(canApply && items.length);
      dismissButton.disabled = false;
    }
    openResponseModal();
  }

  function resetRecommendation() {
    currentRecommendationId = null;
    closeResponseModal();
    answerBox.innerHTML = "";
    recommendationsBox.innerHTML = "";
    if (applyResult) {
      applyResult.textContent = "";
    }
    if (dismissButton) {
      dismissButton.hidden = true;
      dismissButton.disabled = false;
    }
  }

  function rebuildFarmOptions() {
    const selectedOrgId = organizationField ? organizationField.value : "";
    const previousValue = farmField.value;
    const filtered = farmOptions.filter((option) => !selectedOrgId || option.orgId === selectedOrgId);

    farmField.innerHTML = "";

    const placeholderOption = document.createElement("option");
    placeholderOption.value = "";
    placeholderOption.textContent = filtered.length ? farmPlaceholderLabel : "No hay fincas para esa organizacion";
    farmField.appendChild(placeholderOption);

    filtered.forEach((option) => {
      const node = document.createElement("option");
      node.value = option.value;
      node.textContent = option.label;
      node.dataset.orgId = option.orgId;
      farmField.appendChild(node);
    });

    if (filtered.some((option) => option.value === previousValue)) {
      farmField.value = previousValue;
    } else if (filtered.length === 1) {
      farmField.value = filtered[0].value;
    } else {
      farmField.value = "";
    }

    farmField.disabled = filtered.length === 0;
    return previousValue !== farmField.value;
  }

  async function loadContext() {
    const farmId = farmField.value;
    if (!farmId) {
      const emptyMessage = farmField.disabled
        ? "No hay fincas disponibles para la organizacion seleccionada."
        : "Selecciona una finca para ver altura, clima y registros del cultivo.";
      contextBox.innerHTML = `<div class="agronomy-context-empty">${emptyMessage}</div>`;
      resetPlantField("Toda la finca");
      return;
    }
    const base = contextBox.dataset.contextBase || "/api/v1/agronomo/fincas/";
    try {
      const payload = await fetchJson(`${base}${farmId}/contexto/`);
      syncLibraryWithContext(payload);
      renderContext(payload);
    } catch (error) {
      contextBox.innerHTML = `<div class="agronomy-context-empty">${error.message}</div>`;
    }
  }

  if (organizationField) {
    organizationField.addEventListener("change", async () => {
      const selectionChanged = rebuildFarmOptions();
      if (selectionChanged) {
        resetRecommendation();
      }
      await loadContext();
    });
  }

  farmField.addEventListener("change", async () => {
    resetRecommendation();
    await loadContext();
  });

  rebuildFarmOptions();
  loadContext();

  if (uploadLibraryInput && uploadLibraryInput.value.trim()) {
    const matchesExistingLibrary = libraryTabs.some(
      (button) => button.dataset.libraryName === uploadLibraryInput.value.trim()
    );
    if (!matchesExistingLibrary) {
      uploadLibraryInput.dataset.manual = "1";
    }
    uploadLibraryInput.addEventListener("input", () => {
      uploadLibraryInput.dataset.manual = uploadLibraryInput.value.trim() ? "1" : "";
    });
  }

  const initialLibrary =
    (libraryBrowser && libraryBrowser.dataset.activeLibrary) || (libraryField ? libraryField.value : "");
  if (libraryTabs.length) {
    activateLibrary(initialLibrary);
    libraryTabs.forEach((button) => {
      button.addEventListener("click", () => {
        libraryManuallySelected = true;
        activateLibrary(button.dataset.libraryTab || "");
      });
    });
  } else {
    renderDocPicker(initialLibrary);
  }

  const submitButton = form.querySelector('button[type="submit"]');

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorBox.textContent = "";
    if (applyResult) {
      applyResult.textContent = "";
    }
    if (!farmField.value) {
      errorBox.textContent = "Elegí una finca antes de consultar.";
      farmField.focus();
      return;
    }

    const toast =
      window.MiFincaUtils && window.MiFincaUtils.showToast
        ? window.MiFincaUtils.showToast({ message: "Consultando al agrónomo...", spinner: true })
        : null;
    let originalLabel = "";
    if (submitButton) {
      originalLabel = submitButton.textContent;
      submitButton.disabled = true;
      submitButton.textContent = "Consultando...";
    }

    try {
      const payload = await fetchJson(form.dataset.recommendUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
        },
        body: JSON.stringify({
          farm_id: farmField.value,
          prompt: promptField.value,
          library: libraryField ? libraryField.value : "",
          crop_record_id: plantField && plantField.value ? Number(plantField.value) : null,
          document_ids: docPicker
            ? Array.from(docPicker.querySelectorAll('input[name="doc_ids"]:checked')).map((c) => Number(c.value))
            : [],
        }),
      });
      renderRecommendation(payload);
      await loadContext();
      if (toast) toast.update({ message: "Listo. Revisá la respuesta.", kind: "success", spinner: false, duration: 1800 });
    } catch (error) {
      errorBox.textContent = error.message;
      if (toast) toast.update({ message: "Error: " + error.message, kind: "error", spinner: false, duration: 3500 });
    } finally {
      if (submitButton) {
        submitButton.disabled = false;
        submitButton.textContent = originalLabel || "Consultar agronomo";
      }
    }
  });

  if (applyForm) {
    applyForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!currentRecommendationId) {
        if (applyResult) {
          applyResult.textContent = "No hay recomendacion activa para confirmar.";
        }
        return;
      }

      const selectedIndexes = Array.from(
        applyForm.querySelectorAll('input[name="selected_indexes"]:checked')
      ).map((input) => Number(input.value));
      if (!selectedIndexes.length) {
        if (applyResult) {
          applyResult.textContent = "Selecciona al menos una tarea o cancela la propuesta.";
        }
        return;
      }
      const toast = window.MiFincaUtils && window.MiFincaUtils.showToast
        ? window.MiFincaUtils.showToast({ message: "Creando tareas...", spinner: true })
        : null;
      try {
        const confirmBase = applyForm.dataset.confirmBase || "/api/v1/agronomo/recomendaciones/";
        const payload = await fetchJson(`${confirmBase}${currentRecommendationId}/confirmar/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCookie("csrftoken"),
          },
          body: JSON.stringify({ selected_indexes: selectedIndexes }),
        });
        const createdTasks = Array.isArray(payload.created_tasks) ? payload.created_tasks : [];
        const skippedTitles = Array.isArray(payload.skipped_titles) ? payload.skipped_titles : [];
        const pieces = [];
        if (createdTasks.length) {
          pieces.push(`${createdTasks.length} tarea(s) creada(s)`);
        }
        if (skippedTitles.length) {
          pieces.push(`${skippedTitles.length} duplicada(s) omitida(s)`);
        }
        const summary = pieces.join(" · ") || "No se creo ninguna tarea.";
        if (applyResult) {
          applyResult.textContent = summary;
        }
        if (dismissButton) {
          dismissButton.hidden = true;
        }
        applyForm.querySelectorAll('input[name="selected_indexes"]').forEach((input) => {
          input.disabled = true;
        });
        if (toast) toast.update({ message: summary, kind: "success", spinner: false, duration: 2200 });
        closeResponseModal();
      } catch (error) {
        if (applyResult) {
          applyResult.textContent = error.message;
        }
        if (toast) toast.update({ message: "Error: " + error.message, kind: "error", spinner: false, duration: 3500 });
      }
    });
  }

  if (dismissButton && applyForm) {
    dismissButton.addEventListener("click", async () => {
      if (!currentRecommendationId) {
        if (applyResult) {
          applyResult.textContent = "No hay recomendacion activa para cancelar.";
        }
        return;
      }

      dismissButton.disabled = true;
      if (applyResult) {
        applyResult.textContent = "Cancelando propuesta...";
      }
      try {
        const confirmBase = applyForm.dataset.confirmBase || "/api/v1/agronomo/recomendaciones/";
        await fetchJson(`${confirmBase}${currentRecommendationId}/confirmar/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCookie("csrftoken"),
          },
          body: JSON.stringify({ action: "dismiss" }),
        });
        applyForm.querySelectorAll('input[name="selected_indexes"]').forEach((input) => {
          input.checked = false;
          input.disabled = true;
        });
        dismissButton.hidden = true;
        if (applyResult) {
          applyResult.textContent = "Propuesta cancelada. No se crearon tareas.";
        }
      } catch (error) {
        dismissButton.disabled = false;
        if (applyResult) {
          applyResult.textContent = error.message;
        }
      }
    });
  }
})();
