var getCookieValue = window.MiFincaUtils.getCookie;

function updateEmptySlot(zone) {
  if (!zone) {
    return;
  }
  const hasTasks = zone.querySelector(".task-item");
  const empty = zone.querySelector(".week-empty");
  if (hasTasks) {
    if (empty) {
      empty.remove();
    }
    return;
  }
  if (!empty) {
    const span = document.createElement("span");
    span.className = "week-empty";
    span.textContent = "Libre";
    zone.appendChild(span);
  }
}

function initWeekDrag() {
  const grid = document.querySelector(".week-desktop");
  if (!grid || grid.dataset.canMove !== "true") {
    return;
  }

  let dragged = null;

  document.querySelectorAll(".task-item[draggable='true']").forEach((card) => {
    card.addEventListener("dragstart", (event) => {
      dragged = card;
      event.dataTransfer.effectAllowed = "move";
      card.classList.add("is-dragging");
    });

    card.addEventListener("dragend", () => {
      card.classList.remove("is-dragging");
    });
  });

  document.querySelectorAll("[data-dropzone]").forEach((zone) => {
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

      const taskId = dragged.dataset.taskId;
      if (!taskId) {
        return;
      }

      const scheduledDate = zone.dataset.scheduledDate || "";
      const payload = new URLSearchParams();
      if (scheduledDate) {
        payload.append("scheduled_date", scheduledDate);
      }

      fetch(`/tareas/${taskId}/agendar/`, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookieValue("csrftoken"),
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
          const prevZone = dragged.closest("[data-dropzone]");
          zone.prepend(dragged);
          if (prevZone && prevZone !== zone) {
            updateEmptySlot(prevZone);
          }
          updateEmptySlot(zone);
        })
        .catch(() => {
          window.alert("No se pudo agendar la tarea.");
        })
        .finally(() => {
          dragged = null;
        });
    });
  });
}

document.addEventListener("DOMContentLoaded", initWeekDrag);
