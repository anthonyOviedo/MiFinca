function shouldIgnoreTaskClick(target) {
  if (!target) {
    return true;
  }
  return Boolean(
    target.closest(
      "a, button, input, select, textarea, form, .task-delete"
      + ", [data-kebab]"
    )
  );
}

function initTaskModal() {
  const modal = document.getElementById("task-modal");
  if (!modal) {
    return;
  }

  const title = document.getElementById("task-modal-title");
  const description = document.getElementById("task-modal-description");
  const status = document.getElementById("task-modal-status");
  const farm = document.getElementById("task-modal-farm");
  const assigned = document.getElementById("task-modal-assigned");
  const assignedSelect = document.getElementById("task-modal-assigned-select");
  const created = document.getElementById("task-modal-created");
  const due = document.getElementById("task-modal-due");
  const scheduled = document.getElementById("task-modal-scheduled");
  const commentsList = document.getElementById("task-modal-comments");
  const commentForm = document.getElementById("task-modal-comment-form");
  const commentBody = document.getElementById("task-modal-comment-body");
  const commentError = document.getElementById("task-modal-comment-error");
  const commentAttachment = document.getElementById("task-modal-comment-attachment");
  const commentFilename = document.getElementById("task-modal-comment-filename");
  const completeButton = document.getElementById("task-modal-complete");
  const completeLabel = completeButton ? completeButton.textContent : "";

  let currentTaskId = null;
  let currentTaskEl = null;

  function clearComments() {
    if (!commentsList) {
      return;
    }
    commentsList.innerHTML = '<div class="comment-empty">Sin comentarios.</div>';
  }

  function setCommentError(message) {
    if (!commentError) {
      return;
    }
    commentError.textContent = message || "";
  }

  var getCookie = window.MiFincaUtils.getCookie;

  function renderComments(comments) {
    if (!commentsList) {
      return;
    }
    if (!comments.length) {
      commentsList.innerHTML = '<div class="comment-empty">Sin comentarios.</div>';
      return;
    }
    commentsList.innerHTML = "";
    comments.forEach((comment) => {
      const item = document.createElement("div");
      item.className = "comment-item";
      const meta = document.createElement("div");
      meta.className = "comment-meta";
      meta.textContent = `${comment.author} · ${comment.created_at}`;
      const body = document.createElement("div");
      body.className = "comment-body";
      body.textContent = comment.body;
      item.appendChild(meta);
      item.appendChild(body);
      if (comment.attachment_url) {
        const link = document.createElement("a");
        link.className = "comment-attachment";
        link.href = comment.attachment_url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = comment.attachment_name || "Archivo adjunto";
        item.appendChild(link);
      }
      commentsList.appendChild(item);
    });
  }

  function setCompleteBusy(isBusy) {
    if (!completeButton) {
      return;
    }
    completeButton.disabled = isBusy;
    completeButton.textContent = isBusy ? "Completando..." : completeLabel;
  }

  function loadComments(taskId) {
    if (!commentsList) {
      return;
    }
    clearComments();
    fetch(`/tareas/${taskId}/comentarios/`, {
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error("No autorizado");
        }
        return response.json();
      })
      .then((data) => {
        renderComments(data.comments || []);
      })
      .catch(() => {
        commentsList.innerHTML =
          '<div class="comment-empty">No se pudieron cargar los comentarios.</div>';
      });
  }

  function setText(node, value) {
    if (!node) {
      return;
    }
    node.textContent = value || "-";
  }

  function openModal(taskEl) {
    if (!taskEl || taskEl.classList.contains("is-dragging")) {
      return;
    }
    currentTaskId = taskEl.dataset.taskId || null;
    currentTaskEl = taskEl;
    setText(title, taskEl.dataset.taskTitle);
    setText(description, taskEl.dataset.taskDescription);
    setText(status, taskEl.dataset.taskStatus);
    setText(farm, taskEl.dataset.taskFarm);
    setText(assigned, taskEl.dataset.taskAssigned);
    setText(created, taskEl.dataset.taskCreated);
    setText(due, taskEl.dataset.taskDue);
    setText(scheduled, taskEl.dataset.taskScheduled);
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    document.body.classList.add("modal-open");
    setCommentError("");
    if (commentBody) {
      commentBody.value = "";
    }
    if (commentAttachment) {
      commentAttachment.value = "";
    }
    if (commentFilename) {
      commentFilename.textContent = "";
    }
    if (currentTaskId) {
      loadComments(currentTaskId);
      loadAssignees(currentTaskId);
    } else {
      clearComments();
    }
  }

  function showAssignedText() {
    if (assigned) assigned.hidden = false;
    if (assignedSelect) assignedSelect.hidden = true;
  }

  function loadAssignees(taskId) {
    if (!assignedSelect) return;
    showAssignedText();
    fetch(`/tareas/${taskId}/asignar/`, {
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    })
      .then((r) => r.json())
      .then((data) => {
        if (!data || !data.ok || !data.can_assign) return;
        assignedSelect.innerHTML = "";
        const optNone = document.createElement("option");
        optNone.value = "";
        optNone.textContent = "Sin asignar";
        assignedSelect.appendChild(optNone);
        (data.users || []).forEach((u) => {
          const opt = document.createElement("option");
          opt.value = String(u.id);
          opt.textContent = u.label;
          assignedSelect.appendChild(opt);
        });
        assignedSelect.value = data.current_id ? String(data.current_id) : "";
        if (assigned) assigned.hidden = true;
        assignedSelect.hidden = false;
      })
      .catch(() => { /* deja el texto si falla */ });
  }

  if (assignedSelect) {
    assignedSelect.addEventListener("change", function () {
      if (!currentTaskId) return;
      const value = assignedSelect.value;
      assignedSelect.disabled = true;
      const body = new FormData();
      body.append("assigned_to", value);
      fetch(`/tareas/${currentTaskId}/asignar/`, {
        method: "POST",
        headers: { "X-CSRFToken": getCookie("csrftoken"), "X-Requested-With": "XMLHttpRequest" },
        credentials: "same-origin",
        body: body,
      })
        .then((r) => r.json())
        .then((data) => {
          if (!data || !data.ok) throw new Error((data && data.error) || "Error");
          const label = data.assigned_label || "-";
          setText(assigned, label);
          // Actualizar la fila de la tabla sin recargar.
          if (currentTaskEl) {
            currentTaskEl.dataset.taskAssigned = label;
            const cell = currentTaskEl.querySelector('[data-label="Asignado"]');
            if (cell) { cell.textContent = label; cell.setAttribute("title", label); }
          }
          if (window.MiFincaUtils && window.MiFincaUtils.showToast) {
            window.MiFincaUtils.showToast({ message: "Asignado actualizado.", kind: "success", spinner: false, duration: 1200 });
          }
        })
        .catch((err) => {
          if (window.MiFincaUtils && window.MiFincaUtils.showToast) {
            window.MiFincaUtils.showToast({ message: "No se pudo asignar: " + (err.message || ""), kind: "error", spinner: false, duration: 3000 });
          }
        })
        .finally(() => { assignedSelect.disabled = false; });
    });
  }

  function closeModal() {
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("modal-open");
    currentTaskId = null;
  }

  modal.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", closeModal);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeModal();
    }
  });

  document.querySelectorAll(".task-item").forEach((taskEl) => {
    taskEl.addEventListener("click", (event) => {
      if (shouldIgnoreTaskClick(event.target)) {
        return;
      }
      openModal(taskEl);
    });
  });

  if (commentForm) {
    commentForm.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!currentTaskId) {
        return;
      }
      const body = commentBody ? commentBody.value.trim() : "";
      if (!body) {
        setCommentError("Escribe un comentario.");
        return;
      }
      setCommentError("");
      const formData = new FormData();
      formData.append("body", body);
      if (commentAttachment && commentAttachment.files.length) {
        formData.append("attachment", commentAttachment.files[0]);
      }
      const toast = window.MiFincaUtils && window.MiFincaUtils.showToast
        ? window.MiFincaUtils.showToast({ message: "Guardando comentario...", spinner: true })
        : null;
      fetch(`/tareas/${currentTaskId}/comentarios/nuevo/`, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken"),
          "X-Requested-With": "XMLHttpRequest",
        },
        credentials: "same-origin",
        body: formData,
      })
        .then((response) => {
          if (!response.ok) {
            throw new Error("No autorizado");
          }
          return response.json();
        })
        .then(() => {
          if (commentBody) {
            commentBody.value = "";
          }
          if (commentAttachment) {
            commentAttachment.value = "";
          }
          if (commentFilename) {
            commentFilename.textContent = "";
          }
          loadComments(currentTaskId);
          if (toast) toast.update({ message: "Comentario guardado.", kind: "success", spinner: false, duration: 1200 });
        })
        .catch(() => {
          setCommentError("No se pudo guardar el comentario.");
          if (toast) toast.update({ message: "No se pudo guardar el comentario.", kind: "error", spinner: false, duration: 3000 });
        });
    });
  }

  if (commentAttachment && commentFilename) {
    commentAttachment.addEventListener("change", () => {
      const file = commentAttachment.files[0];
      commentFilename.textContent = file ? file.name : "";
    });
  }

  if (completeButton) {
    completeButton.addEventListener("click", () => {
      if (!currentTaskId) {
        return;
      }
      const comment = window.prompt("Comentario de cierre (opcional):");
      if (comment === null) {
        return;
      }
      const payload = new URLSearchParams();
      payload.append("comment", comment.trim());
      setCommentError("");
      setCompleteBusy(true);
      const toast = window.MiFincaUtils && window.MiFincaUtils.showToast
        ? window.MiFincaUtils.showToast({ message: "Completando tarea...", spinner: true })
        : null;
      fetch(`/tareas/${currentTaskId}/completar/`, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken"),
          "X-Requested-With": "XMLHttpRequest",
        },
        credentials: "same-origin",
        body: payload,
      })
        .then((response) => {
          if (!response.ok) {
            throw new Error("No autorizado");
          }
          return response.json();
        })
        .then(() => {
          if (toast) toast.update({ message: "Tarea completada.", kind: "success", spinner: false, duration: 1500 });
          closeModal();
          window.location.reload();
        })
        .catch(() => {
          setCommentError("No se pudo completar la tarea.");
          if (toast) toast.update({ message: "No se pudo completar la tarea.", kind: "error", spinner: false, duration: 3500 });
        })
        .finally(() => {
          setCompleteBusy(false);
        });
    });
  }
}

document.addEventListener("DOMContentLoaded", initTaskModal);
