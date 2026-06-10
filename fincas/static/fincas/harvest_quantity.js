function parseHarvestDecimal(value) {
  const parsed = Number.parseFloat(String(value || "0").trim().replace(",", "."));
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatHarvestDecimal(value) {
  const rounded = Math.round(value * 4) / 4;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(2);
}

function initHarvestQuantity() {
  const input = document.getElementById("id_quantity");
  if (!input) return;

  document.querySelectorAll("[data-quantity-step]").forEach((button) => {
    button.addEventListener("click", () => {
      const min = parseHarvestDecimal(input.min || "0");
      const max = parseHarvestDecimal(input.max || "2000");
      const current = parseHarvestDecimal(input.value);
      const step = parseHarvestDecimal(button.dataset.quantityStep);
      const next = Math.min(max, Math.max(min, current + step));
      input.value = formatHarvestDecimal(next);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  });

  document.querySelectorAll("[data-quantity-reset]").forEach((button) => {
    button.addEventListener("click", () => {
      input.value = "0";
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  });

  input.addEventListener("blur", () => {
    input.value = formatHarvestDecimal(parseHarvestDecimal(input.value));
  });
}

document.addEventListener("DOMContentLoaded", initHarvestQuantity);
