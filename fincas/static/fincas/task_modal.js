function shouldIgnoreTaskClick(target) {
  if (!target) {
    return true;
  }
  return Boolean(
    target.closest(
      "a, button, input, select, textarea, form, .task-delete"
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

  function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) {
      return parts.pop().split(";").shift();
    }
    return "";
  }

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
    } else {
      clearComments();
    }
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
        })
        .catch(() => {
          setCommentError("No se pudo guardar el comentario.");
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
          closeModal();
          window.location.reload();
        })
        .catch(() => {
          setCommentError("No se pudo completar la tarea.");
        })
        .finally(() => {
          setCompleteBusy(false);
        });
    });
  }
}

document.addEventListener("DOMContentLoaded", initTaskModal);
