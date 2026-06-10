function initMonthSelection() {
  const grid = document.querySelector("[data-month-grid]");
  if (!grid) {
    return;
  }

  if (window.matchMedia && window.matchMedia("(max-width: 900px)").matches) {
    return;
  }

  let isSelecting = false;
  const selectedDates = new Set();

  function clearSelection() {
    selectedDates.clear();
    grid.querySelectorAll(".month-cell.is-selected").forEach((cell) => {
      cell.classList.remove("is-selected");
    });
  }

  function selectCell(cell) {
    if (!cell) {
      return;
    }
    const date = cell.dataset.scheduledDate;
    if (!date) {
      return;
    }
    if (!cell.classList.contains("is-selected")) {
      cell.classList.add("is-selected");
    }
    selectedDates.add(date);
  }

  function isInteractive(target) {
    if (!target) {
      return false;
    }
    return Boolean(
      target.closest(
        "a, button, input, select, textarea, .task-item, .task-delete"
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
    const cell = event.target.closest(".month-cell");
    if (!cell) {
      return;
    }
    isSelecting = true;
    grid.classList.add("is-selecting");
    clearSelection();
    selectCell(cell);
    event.preventDefault();
  });

  grid.addEventListener("mouseover", (event) => {
    if (!isSelecting) {
      return;
    }
    const cell = event.target.closest(".month-cell");
    if (!cell) {
      return;
    }
    selectCell(cell);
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

document.addEventListener("DOMContentLoaded", initMonthSelection);
