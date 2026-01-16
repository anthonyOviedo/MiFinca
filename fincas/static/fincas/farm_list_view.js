function initFarmListView() {
  const toggle = document.querySelector("[data-farm-view]");
  const cards = document.querySelector("[data-farm-cards]");
  if (!toggle || !cards) {
    return;
  }

  const buttons = Array.from(toggle.querySelectorAll("[data-view]"));
  const stored = window.localStorage.getItem("farmView") || "cards";

  function setView(view) {
    const mode = view === "list" ? "list" : "cards";
    cards.dataset.view = mode;
    cards.classList.toggle("is-list", mode === "list");
    buttons.forEach((button) => {
      const isActive = button.dataset.view === mode;
      button.classList.toggle("is-active", isActive);
      button.setAttribute("aria-pressed", isActive ? "true" : "false");
    });
    window.localStorage.setItem("farmView", mode);
  }

  buttons.forEach((button) => {
    button.addEventListener("click", () => setView(button.dataset.view));
  });

  setView(stored);
}

document.addEventListener("DOMContentLoaded", initFarmListView);
