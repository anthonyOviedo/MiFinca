function getCookieValue(name) {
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

function updateEmptySlot(zone, message) {
  if (!zone) {
    return;
  }
  const hasTasks = zone.querySelector(".task-item");
  const empty = zone.querySelector(".empty-slot");
  if (hasTasks) {
    if (empty) {
      empty.remove();
    }
    return;
  }
  if (!empty) {
    const slot = document.createElement("div");
    slot.className = "empty-slot";
    slot.textContent = message;
    zone.appendChild(slot);
  }
}

function updateWeekCounts() {
  document.querySelectorAll(".day-card").forEach((card) => {
    const zone = card.querySelector(".day-body");
    const count = zone ? zone.querySelectorAll(".task-item").length : 0;
    const pill = card.querySelector(".day-actions .pill");
    if (pill) {
      pill.textContent = count;
    }
    updateEmptySlot(zone, "Sin tareas");
  });

  const noDateZone = document.querySelector(".no-date-body");
  if (noDateZone) {
    const count = noDateZone.querySelectorAll(".task-item").length;
    const pill = document.querySelector(".no-date .section-head .pill");
    if (pill) {
      pill.textContent = count;
    }
    updateEmptySlot(noDateZone, "Sin tareas sin fecha");
  }
}

function initWeekDrag() {
  const grid = document.querySelector(".week-grid");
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
          zone.prepend(dragged);
          updateWeekCounts();
        })
        .catch(() => {
          window.alert("No se pudo agendar la tarea.");
        })
        .finally(() => {
          dragged = null;
        });
    });
  });

  updateWeekCounts();
}

document.addEventListener("DOMContentLoaded", initWeekDrag);
