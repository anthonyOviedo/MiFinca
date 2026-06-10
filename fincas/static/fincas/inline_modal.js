(function () {
  "use strict";

  function csrfToken() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    if (m) return m[1];
    const el = document.querySelector("[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }

  function reExecuteScripts(target) {
    target.querySelectorAll("script").forEach(function (oldScript) {
      const newScript = document.createElement("script");
      Array.from(oldScript.attributes).forEach(function (attr) {
        newScript.setAttribute(attr.name, attr.value);
      });
      newScript.textContent = oldScript.textContent;
      oldScript.parentNode.replaceChild(newScript, oldScript);
    });
  }

  function injectHtml(target, htmlString, baseUrl) {
    const doc = new DOMParser().parseFromString(htmlString, "text/html");
    const main = doc.querySelector("main.content") || doc.body;
    // Append head stylesheets that aren't already present on parent
    doc.querySelectorAll("head link[rel=stylesheet]").forEach(function (link) {
      const href = link.getAttribute("href");
      if (!href) return;
      if (document.querySelector('link[rel=stylesheet][href="' + href + '"]')) return;
      document.head.appendChild(link.cloneNode(true));
    });
    // Recolectar scripts del body que vengan después de main (extra_js block en base.html)
    const extraScripts = [];
    if (main && main.parentNode) {
      let node = main.nextSibling;
      while (node) {
        if (node.nodeName === "SCRIPT") {
          const src = node.getAttribute("src");
          if (src) {
            if (!document.querySelector('script[src="' + src + '"]')) {
              extraScripts.push(node.cloneNode(true));
            }
          } else if (node.textContent && node.textContent.trim()) {
            extraScripts.push(node.cloneNode(true));
          }
        }
        node = node.nextSibling;
      }
    }
    target.innerHTML = "";
    while (main.firstChild) target.appendChild(main.firstChild);
    extraScripts.forEach(function (s) { target.appendChild(s); });
    // Fijar action de los forms con URL relativa con query (?modal=1) al baseUrl correcto
    target.querySelectorAll("form").forEach(function (form) {
      const action = form.getAttribute("action");
      if (!action || action.startsWith("?")) {
        try {
          form.setAttribute("action", new URL(action || "", baseUrl).href);
        } catch (e) { /* ignore */ }
      }
    });
    reExecuteScripts(target);
  }

  function formDataHasRealFile(fd, name) {
    if (typeof File === "undefined") return false;
    return fd.getAll(name).some(function (value) {
      return value instanceof File && value.size > 0;
    });
  }

  function appendCameraFileFallback(fd, form) {
    if (!form.querySelector("#crop-camera-image-data")) return;
    if (formDataHasRealFile(fd, "images")) return;
    const api = window.MiFincaCropCamera;
    const file = api && typeof api.getPickedFile === "function" ? api.getPickedFile() : null;
    if (!file) return;
    fd.append("images", file, file.name || "foto-camara.jpg");
  }

  function createModalController(modalEl, contentEl, titleEl, closeSelectors) {
    let activeUrl = null;
    let onCloseReload = false;

    function open(url, label) {
      activeUrl = url;
      onCloseReload = false;
      if (label && titleEl) titleEl.textContent = label;
      contentEl.innerHTML = '<p class="muted" style="padding:1.5rem">Cargando...</p>';
      modalEl.hidden = false;
      document.body.style.overflow = "hidden";
      fetch(url, {
        credentials: "same-origin",
        headers: { "x-requested-with": "fetch" },
      })
        .then(function (res) { return res.text().then(function (t) { return { url: res.url, text: t }; }); })
        .then(function (data) {
          injectHtml(contentEl, data.text, data.url || url);
        })
        .catch(function (err) {
          contentEl.innerHTML = '<p class="muted" style="padding:1.5rem;color:#b91c1c">Error al cargar: ' + (err && err.message ? err.message : err) + '</p>';
        });
    }

    function close() {
      const shouldReload = onCloseReload;
      modalEl.hidden = true;
      contentEl.innerHTML = "";
      document.body.style.overflow = "";
      activeUrl = null;
      onCloseReload = false;
      if (shouldReload) window.location.reload();
    }

    closeSelectors.forEach(function (sel) {
      modalEl.querySelectorAll(sel).forEach(function (el) {
        el.addEventListener("click", close);
      });
    });

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !modalEl.hidden) close();
    });

    // Interceptar submit de formularios dentro del modal
    contentEl.addEventListener("submit", function (e) {
      const form = e.target.closest("form");
      if (!form || form.dataset.skipModalSubmit === "1") return;
      e.preventDefault();
      const submitter = e.submitter;
      const buttons = Array.from(form.querySelectorAll("button, input[type=submit]"));
      buttons.forEach(function (b) { b.disabled = true; });
      const fd = new FormData(form);
      if (submitter && submitter.name) {
        fd.set(submitter.name, submitter.value || "");
      }
      appendCameraFileFallback(fd, form);
      const action = form.getAttribute("action") || activeUrl || window.location.href;
      const method = (form.getAttribute("method") || "POST").toUpperCase();
      fetch(action, {
        method: method,
        body: fd,
        credentials: "same-origin",
        redirect: "follow",
        headers: {
          "x-requested-with": "fetch",
          "x-csrftoken": csrfToken(),
        },
      })
        .then(function (res) {
          return res.text().then(function (t) { return { url: res.url, text: t, ok: res.ok, redirected: res.redirected }; });
        })
        .then(function (data) {
          let finalUrl = null;
          try { finalUrl = new URL(data.url); } catch (e) {}
          let finalIsModal = false;
          if (finalUrl) {
            finalIsModal = finalUrl.searchParams.get("modal") === "1";
          }
          // Si el server redirigió fuera del modal (sin ?modal=1), consideramos éxito
          if (data.redirected && !finalIsModal) {
            onCloseReload = true;
            close();
            return;
          }
          // Si el response final sigue siendo el form (con errores), re-renderizar
          injectHtml(contentEl, data.text, data.url || action);
        })
        .catch(function (err) {
          buttons.forEach(function (b) { b.disabled = false; });
          alert("Error al guardar: " + (err && err.message ? err.message : err));
        });
    });

    return { open: open, close: close };
  }

  // --- Form modal ---
  const formModal = document.getElementById("form-modal");
  if (formModal) {
    const ctrl = createModalController(
      formModal,
      document.getElementById("form-modal-content"),
      document.getElementById("form-modal-title"),
      ["[data-form-modal-close]"]
    );

    document.addEventListener("click", function (e) {
      const a = e.target.closest("[data-form-modal]");
      if (!a) return;
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1) return;
      e.preventDefault();
      const url = a.dataset.formUrl || a.getAttribute("href");
      const label = a.dataset.formTitle || a.textContent.trim();
      ctrl.open(url, label);
    });
  }

  // --- Plant detail modal ---
  const plantModal = document.getElementById("plant-modal");
  if (plantModal) {
    const ctrl = createModalController(
      plantModal,
      document.getElementById("plant-modal-content"),
      document.getElementById("plant-modal-title"),
      ["[data-plant-modal-close]"]
    );

    document.addEventListener("click", function (e) {
      const a = e.target.closest("[data-plant-modal]");
      if (!a) return;
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1) return;
      e.preventDefault();
      const url = a.dataset.plantUrl || a.getAttribute("href");
      ctrl.open(url, a.textContent.trim());
    });

    // Expose programmatic opener for non-anchor triggers (e.g., Leaflet markers)
    window.openPlantModal = function (url, label) {
      ctrl.open(url, label || "Planta");
    };
  }
})();
