function initWeekSelection() {
  const grid = document.querySelector(".week-grid");
  const modal = document.getElementById("task-create-modal");
  if (!grid || !modal) {
    return;
  }

  let isSelecting = false;
  const selectedDates = new Set();

  function clearSelection() {
    selectedDates.clear();
    grid.querySelectorAll(".day-card.is-selected").forEach((card) => {
      card.classList.remove("is-selected");
    });
  }

  function selectCard(card) {
    if (!card) {
      return;
    }
    const date = card.dataset.scheduledDate;
    if (!date) {
      return;
    }
    if (!card.classList.contains("is-selected")) {
      card.classList.add("is-selected");
    }
    selectedDates.add(date);
  }

  function isInteractive(target) {
    if (!target) {
      return false;
    }
    return Boolean(
      target.closest(
        "a, button, input, select, textarea, .icon-btn, .task-item, .task-delete"
      )
    );
  }

  function openModalFromSelection() {
    const dates = Array.from(selectedDates);
    clearSelection();
    if (!dates.length) {
      return;
    }
    if (!window.MiFincaTaskCreate || typeof window.MiFincaTaskCreate.open !== "function") {
      return;
    }
    if (dates.length === 1) {
      window.MiFincaTaskCreate.open({ scheduledDate: dates[0] });
      return;
    }
    window.MiFincaTaskCreate.open({ scheduledDates: dates });
  }

  grid.addEventListener("mousedown", (event) => {
    if (event.button !== 0) {
      return;
    }
    if (isInteractive(event.target)) {
      return;
    }
    const card = event.target.closest(".day-card");
    if (!card) {
      return;
    }
    isSelecting = true;
    grid.classList.add("is-selecting");
    clearSelection();
    selectCard(card);
    event.preventDefault();
  });

  grid.addEventListener("mouseover", (event) => {
    if (!isSelecting) {
      return;
    }
    const card = event.target.closest(".day-card");
    if (!card) {
      return;
    }
    selectCard(card);
  });

  document.addEventListener("mouseup", () => {
    if (!isSelecting) {
      return;
    }
    isSelecting = false;
    grid.classList.remove("is-selecting");
    openModalFromSelection();
  });
}

document.addEventListener("DOMContentLoaded", initWeekSelection);
