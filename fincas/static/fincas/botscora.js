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

  ready(() => {
    const modal = document.getElementById("botscora-modal");
    if (!modal) {
      return;
    }
    const target = document.getElementById("botscora-target");
    const form = document.getElementById("botscora-form");
    const input = document.getElementById("botscora-input");
    const preview = document.getElementById("botscora-preview");
    const submit = document.getElementById("botscora-submit");
    const stateBox = document.getElementById("botscora-state");
    const resultBox = document.getElementById("botscora-result");
    const resultText = document.getElementById("botscora-text");
    const resultMeta = document.getElementById("botscora-meta");

    let activeUrl = "";

    function open(triggerEl) {
      activeUrl = triggerEl.dataset.scanUrl || "";
      target.textContent = triggerEl.dataset.recordLabel || "";
      preview.hidden = true;
      preview.src = "";
      input.value = "";
      stateBox.hidden = true;
      stateBox.textContent = "";
      resultBox.hidden = true;
      resultText.textContent = "";
      resultMeta.textContent = "";
      submit.disabled = false;
      modal.hidden = false;
      document.body.classList.add("botscora-open");
    }

    function close() {
      modal.hidden = true;
      document.body.classList.remove("botscora-open");
    }

    // Delegado: cubre también filas agregadas por la carga incremental.
    document.addEventListener("click", (e) => {
      const btn = e.target.closest(".botscora-trigger");
      if (btn) open(btn);
    });
    modal.querySelectorAll("[data-botscora-close]").forEach((el) => {
      el.addEventListener("click", close);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !modal.hidden) {
        close();
      }
    });

    input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      if (!file) {
        preview.hidden = true;
        preview.src = "";
        return;
      }
      const url = URL.createObjectURL(file);
      preview.src = url;
      preview.hidden = false;
    });

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const file = input.files && input.files[0];
      if (!file || !activeUrl) {
        return;
      }
      submit.disabled = true;
      stateBox.hidden = false;
      stateBox.textContent = "Subiendo foto y consultando a la IA…";
      resultBox.hidden = true;

      const fd = new FormData();
      fd.append("image", file);

      try {
        const res = await fetch(activeUrl, {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": getCsrfToken(form) },
          body: fd,
        });
        const data = await res.json().catch(() => null);
        if (!res.ok) {
          stateBox.textContent =
            (data && data.error) || `Error ${res.status} al guardar el escaneo.`;
          submit.disabled = false;
          return;
        }
        stateBox.hidden = true;
        resultBox.hidden = false;
        if (data.ai_text) {
          resultText.textContent = data.ai_text;
        } else if (data.agent_configured === false) {
          resultText.textContent =
            "Foto guardada. La IA no está configurada en este servidor, así que no hay recomendación automática.";
        } else if (data.agent_error) {
          resultText.textContent =
            "Foto guardada. La IA no respondió esta vez. Probá de nuevo en unos minutos.";
        } else {
          resultText.textContent =
            "Foto guardada. La IA no devolvió recomendaciones esta vez.";
        }
        const metaBits = [];
        if (data.created_at) {
          metaBits.push(new Date(data.created_at).toLocaleString());
        }
        if (data.ai_model) {
          metaBits.push(`modelo: ${data.ai_model}`);
        }
        resultMeta.textContent = metaBits.join(" · ");
      } catch (err) {
        stateBox.textContent =
          "No se pudo enviar la foto. Revisá la conexión y probá de nuevo.";
      } finally {
        submit.disabled = false;
      }
    });
  });
})();
