function nextWeekDateString() {
  const d = new Date();
  d.setDate(d.getDate() + 7);
  return d.toISOString().slice(0, 10);
}

function initTaskCreateModal() {
  const modal = document.getElementById("task-create-modal");
  if (!modal) {
    return;
  }

  const form = document.getElementById("task-create-form");
  const titleInput = document.getElementById("task-create-title");
  const farmSelect = document.getElementById("task-create-farm");
  const assignedSelect = document.getElementById("task-create-assigned");
  const dueInput = document.getElementById("task-create-due-date");
  const scheduledInput = document.getElementById("task-create-scheduled-date");
  const scheduledDatesInput = document.getElementById("task-create-scheduled-dates");
  const errorBox = document.getElementById("task-create-error");
  const submitButton = document.getElementById("task-create-submit");
  const scheduleSummary = document.getElementById("task-create-schedule-summary");

  var getCookie = window.MiFincaUtils.getCookie;

  function setError(message) {
    if (!errorBox) {
      return;
    }
    errorBox.textContent = message || "";
  }

  function resetForm() {
    if (form) {
      form.reset();
    }
    if (dueInput) {
      dueInput.value = nextWeekDateString();
    }
    if (scheduledInput) {
      scheduledInput.value = "";
    }
    if (scheduledDatesInput) {
      scheduledDatesInput.value = "";
    }
    if (scheduleSummary) {
      scheduleSummary.textContent = "";
      scheduleSummary.hidden = true;
    }
    setError("");
  }

  function openModal(data = {}) {
    resetForm();
    const farmId = data.farmId || "";
    const assignedId = data.assignedId || "";
    const scheduledDate = data.scheduledDate || "";
    let scheduledDates = data.scheduledDates || [];
    if (typeof scheduledDates === "string") {
      scheduledDates = scheduledDates
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean);
    }
    if (!Array.isArray(scheduledDates)) {
      scheduledDates = [];
    }
    if (farmSelect && farmId) {
      farmSelect.value = farmId;
    }
    if (assignedSelect && assignedId) {
      assignedSelect.value = assignedId;
    }
    if (dueInput && !dueInput.value) {
      dueInput.value = nextWeekDateString();
    }
    if (scheduledDates.length > 1 && scheduledDatesInput) {
      scheduledDatesInput.value = scheduledDates.join(",");
      if (scheduleSummary) {
        scheduleSummary.textContent = `Se creara en ${scheduledDates.length} dias.`;
        scheduleSummary.hidden = false;
      }
    } else if (scheduledInput && scheduledDate) {
      scheduledInput.value = scheduledDate;
    }
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    document.body.classList.add("modal-open");
    if (titleInput) {
      titleInput.focus();
    }
  }

  function closeModal() {
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("modal-open");
  }

  modal.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", closeModal);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeModal();
    }
  });

  document.querySelectorAll(".task-create-trigger").forEach((trigger) => {
    trigger.addEventListener("click", (event) => {
      event.preventDefault();
      openModal({
        farmId: trigger.dataset.farmId || "",
        scheduledDate: trigger.dataset.scheduledDate || "",
        scheduledDates: trigger.dataset.scheduledDates || "",
      });
    });
  });

  if (form) {
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      setError("");
      if (submitButton) {
        submitButton.disabled = true;
      }
      const formData = new FormData(form);
      const toast = window.MiFincaUtils && window.MiFincaUtils.showToast
        ? window.MiFincaUtils.showToast({ message: "Creando tarea...", spinner: true })
        : null;
      fetch(form.action, {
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
            return response.json().then((data) => {
              const errors = data.errors || {};
              const messages = [];
              Object.values(errors).forEach((items) => {
                items.forEach((item) => {
                  if (item && typeof item === "object" && item.message) {
                    messages.push(item.message);
                  } else {
                    messages.push(item);
                  }
                });
              });
              setError(messages.join(" "));
              throw new Error("Invalid");
            });
          }
          return response.json();
        })
        .then(() => {
          if (toast) toast.update({ message: "Tarea creada.", kind: "success", spinner: false, duration: 1500 });
          closeModal();
          window.location.reload();
        })
        .catch(() => {
          if (toast) {
            const msg = errorBox && errorBox.textContent ? errorBox.textContent : "No se pudo crear la tarea.";
            toast.update({ message: msg, kind: "error", spinner: false, duration: 3500 });
          }
          if (!errorBox || errorBox.textContent) {
            return;
          }
          setError("No se pudo crear la tarea.");
        })
        .finally(() => {
          if (submitButton) {
            submitButton.disabled = false;
          }
        });
    });
  }
  window.MiFincaTaskCreate = {
    open: openModal,
  };
}

document.addEventListener("DOMContentLoaded", initTaskCreateModal);
