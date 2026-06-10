function initWeekSelection() {
  const grid = document.querySelector(".week-desktop");
  const modal = document.getElementById("task-create-modal");
  if (!grid || !modal) {
    return;
  }

  let isSelecting = false;
  const selectedDates = new Set();

  function clearSelection() {
    selectedDates.clear();
    grid.querySelectorAll(".week-col.is-selected").forEach((col) => {
      col.classList.remove("is-selected");
    });
  }

  function selectCol(col) {
    if (!col) {
      return;
    }
    const date = col.dataset.scheduledDate;
    if (!date) {
      return;
    }
    if (!col.classList.contains("is-selected")) {
      col.classList.add("is-selected");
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
    const col = event.target.closest(".week-col");
    if (!col) {
      return;
    }
    isSelecting = true;
    grid.classList.add("is-selecting");
    clearSelection();
    selectCol(col);
    event.preventDefault();
  });

  grid.addEventListener("mouseover", (event) => {
    if (!isSelecting) {
      return;
    }
    const col = event.target.closest(".week-col");
    if (!col) {
      return;
    }
    selectCol(col);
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
