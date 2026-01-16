function getCookie(name) {
  if (!document.cookie) {
    return null;
  }
  const cookies = document.cookie.split(";");
  for (let i = 0; i < cookies.length; i += 1) {
    const cookie = cookies[i].trim();
    if (cookie.startsWith(name + "=")) {
      return decodeURIComponent(cookie.substring(name.length + 1));
    }
  }
  return null;
}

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
