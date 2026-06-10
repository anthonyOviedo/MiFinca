var getCookie = window.MiFincaUtils.getCookie;

function updateCounts(board) {
  board.querySelectorAll(".board-column").forEach((column) => {
    const count = column.querySelectorAll(".task-card").length;
    const pill = column.querySelector(".pill");
    if (pill) {
      pill.textContent = count;
    }
  });
}

function initBoard() {
  const board = document.querySelector(".board");
  if (!board) {
    return;
  }
  const canMove = board.dataset.canMove === "true";
  if (!canMove) {
    return;
  }

  let dragged = null;

  board.querySelectorAll(".task-card[draggable='true']").forEach((card) => {
    card.addEventListener("dragstart", (event) => {
      dragged = card;
      event.dataTransfer.effectAllowed = "move";
      card.classList.add("is-dragging");
    });

    card.addEventListener("dragend", () => {
      card.classList.remove("is-dragging");
    });
  });

  board.querySelectorAll("[data-dropzone]").forEach((zone) => {
    zone.addEventListener("dragover", (event) => {
      event.preventDefault();
      zone.classList.add("is-over");
    });

    zone.addEventListener("dragleave", () => {
      zone.classList.remove("is-over");
    });

    zone.addEventListener("drop", (event) => {
      event.preventDefault();
      zone.classList.remove("is-over");
      if (!dragged) {
        return;
      }

      const column = zone.closest(".board-column");
      const statusId = column ? column.dataset.statusId : "";
      const taskId = dragged.dataset.taskId;
      if (!taskId) {
        return;
      }

      const payload = new URLSearchParams();
      if (statusId) {
        payload.append("status_id", statusId);
      }

      fetch(`/tareas/${taskId}/mover/`, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken"),
        },
        body: payload,
      })
        .then((response) => {
          if (!response.ok) {
            throw new Error("No autorizado");
          }
          return response.json();
        })
        .then(() => {
          zone.prepend(dragged);
          updateCounts(board);
        })
        .catch(() => {
          window.alert("No se pudo mover la tarea.");
        })
        .finally(() => {
          dragged = null;
        });
    });
  });
}

document.addEventListener("DOMContentLoaded", initBoard);

// ─── confirm modal ────────────────────────────────────────────────────────────
(function () {
  var modal = document.getElementById("confirm-modal");
  if (!modal) return;

  var msgEl = document.getElementById("confirm-modal-msg");
  var okBtn = document.getElementById("confirm-modal-ok");
  var cancelBtn = document.getElementById("confirm-modal-cancel");
  var pendingForm = null;
  var pendingResolve = null;

  function open(message, form, opts) {
    opts = opts || {};
    msgEl.textContent = message;
    pendingForm = form;
    okBtn.textContent = opts.okLabel || "Continuar";
    cancelBtn.textContent = opts.cancelLabel || "Cancelar";
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    okBtn.focus();
  }

  function close(result) {
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    pendingForm = null;
    if (pendingResolve) {
      var r = pendingResolve;
      pendingResolve = null;
      r(!!result);
    }
  }

  // Confirmación programática (Promesa<bool>). Reusa el mismo modal.
  window.MiFincaConfirm = function (message, opts) {
    return new Promise(function (resolve) {
      pendingResolve = resolve;
      open(message, null, opts);
    });
  };

  function csrfToken(form) {
    var input = form.querySelector("[name=csrfmiddlewaretoken]");
    if (input) return input.value;
    var m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : "";
  }

  function asyncSubmit(form) {
    var removeSelector = form.getAttribute("data-async-remove");
    var label = form.getAttribute("data-async-label") || "Eliminando...";
    var doneLabel = form.getAttribute("data-async-done") || "Eliminado.";
    var rowEl = removeSelector ? form.closest(removeSelector) : null;
    var utils = window.MiFincaUtils;
    var toast = utils && utils.showToast
      ? utils.showToast({ message: label, spinner: true })
      : null;
    if (rowEl) rowEl.style.opacity = "0.5";

    var body = new FormData(form);
    fetch(form.action, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "x-requested-with": "XMLHttpRequest",
        "x-csrftoken": csrfToken(form),
      },
      body: body,
    })
      .then(function (resp) {
        return resp.json().catch(function () { return { ok: resp.ok }; }).then(function (data) {
          if (!resp.ok || !data.ok) {
            throw new Error((data && data.error) || ("HTTP " + resp.status));
          }
          return data;
        });
      })
      .then(function () {
        if (rowEl && rowEl.parentNode) rowEl.parentNode.removeChild(rowEl);
        if (toast) toast.update({ message: doneLabel, kind: "success", spinner: false, duration: 1500 });
      })
      .catch(function (err) {
        if (rowEl) rowEl.style.opacity = "";
        if (toast) toast.update({ message: "Error: " + err.message, kind: "error", spinner: false, duration: 3500 });
      });
  }

  okBtn.addEventListener("click", function () {
    var form = pendingForm;
    if (!form) {
      close(true);  // confirmación programática
      return;
    }
    close(true);
    if (form.hasAttribute("data-async")) {
      asyncSubmit(form);
      return;
    }
    form.removeAttribute("data-confirm");
    form.submit();
  });

  cancelBtn.addEventListener("click", function () { close(false); });
  modal.querySelector(".modal-backdrop").addEventListener("click", function () { close(false); });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && modal.classList.contains("is-open")) close(false);
  });

  document.addEventListener("submit", function (e) {
    var form = e.target.closest("form[data-confirm]");
    if (!form) return;
    var message = form.getAttribute("data-confirm");
    e.preventDefault();
    open(message, form);
  }, true);
})();
