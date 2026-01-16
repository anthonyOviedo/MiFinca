function initHarvestCounter() {
  const container = document.querySelector("[data-counter]");
  if (!container) {
    return;
  }

  const input = container.querySelector("input[type='number']");
  if (!input) {
    return;
  }

  const min = Number.parseFloat(input.min || "0");
  const max = Number.parseFloat(input.max || "2000");

  container.querySelectorAll("[data-step]").forEach((button) => {
    button.addEventListener("click", () => {
      const step = Number.parseFloat(button.dataset.step || "0");
      const current = Number.parseFloat(input.value || "0");
      const next = Math.min(max, Math.max(min, current + step));
      input.value = String(next);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  });
}

document.addEventListener("DOMContentLoaded", initHarvestCounter);
