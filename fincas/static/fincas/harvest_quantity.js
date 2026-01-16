function initHarvestQuantity() {
  const slider = document.getElementById("id_quantity");
  const valueEl = document.querySelector("[data-quantity-value]");
  const dial = document.querySelector("[data-quantity-dial]");
  if (!slider || !valueEl || !dial) {
    return;
  }

  function update() {
    const value = slider.value || "0";
    const min = Number.parseFloat(slider.min || "0");
    const max = Number.parseFloat(slider.max || "100");
    const current = Number.parseFloat(value || "0");
    const range = max - min || 1;
    const ratio = Math.max(0, Math.min(1, (current - min) / range));
    valueEl.textContent = value;
    dial.style.setProperty("--turn", ratio.toString());
  }

  slider.addEventListener("input", update);
  update();
}

document.addEventListener("DOMContentLoaded", initHarvestQuantity);
