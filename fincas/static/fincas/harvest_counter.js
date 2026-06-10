function parseDecimal(value) {
  const normalized = String(value || "0").trim().replace(",", ".");
  const parsed = Number.parseFloat(normalized);
  return Number.isFinite(parsed) ? parsed : 0;
}

function distanceKm(lat1, lon1, lat2, lon2) {
  if (window.MiFincaUtils && window.MiFincaUtils.haversineDistance) {
    return window.MiFincaUtils.haversineDistance(lat1, lon1, lat2, lon2);
  }

  const earthRadiusKm = 6371;
  const toRad = (value) => (value * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(lat1)) *
      Math.cos(toRad(lat2)) *
      Math.sin(dLon / 2) *
      Math.sin(dLon / 2);
  return earthRadiusKm * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function formatCajuelas(value) {
  const rounded = Math.round(value * 100) / 100;
  return new Intl.NumberFormat("es-CR", {
    minimumFractionDigits: Number.isInteger(rounded) ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(rounded);
}

function initNearestFarmDefault() {
  const state = document.getElementById("register-geo-state");
  const dataScript = document.getElementById("register-farms-geo-data");
  const farmSelect = document.querySelector("[data-register-form] select[name='farm']");
  const url = new URL(window.location.href);

  if (
    !state ||
    state.dataset.autoNearest !== "1" ||
    !dataScript ||
    !farmSelect ||
    farmSelect.value ||
    url.searchParams.has("farm") ||
    !navigator.geolocation
  ) {
    return;
  }

  let farms = [];
  try {
    farms = JSON.parse(dataScript.textContent || "[]");
  } catch (error) {
    farms = [];
  }

  farms = farms
    .map((farm) => ({
      id: String(farm.id || ""),
      latitude: parseDecimal(farm.latitude),
      longitude: parseDecimal(farm.longitude),
    }))
    .filter((farm) => farm.id && farm.latitude && farm.longitude);

  if (!farms.length) {
    return;
  }

  navigator.geolocation.getCurrentPosition(
    (position) => {
      const lat = position.coords.latitude;
      const lon = position.coords.longitude;
      let nearest = null;
      let nearestDistance = Infinity;

      farms.forEach((farm) => {
        const distance = distanceKm(lat, lon, farm.latitude, farm.longitude);
        if (distance < nearestDistance) {
          nearestDistance = distance;
          nearest = farm;
        }
      });

      if (nearest) {
        farmSelect.value = nearest.id;
        farmSelect.dispatchEvent(new Event("change", { bubbles: true }));
      }
    },
    () => {},
    {
      enableHighAccuracy: true,
      timeout: 5000,
      maximumAge: 60000,
    }
  );
}

function initQuarterPicker() {
  const form = document.querySelector("[data-register-form]");
  if (!form) return;

  const wholeInput = form.querySelector("[data-register-whole]");
  const quarterInput = form.querySelector("[data-register-quarters]");
  const quarterLabel = form.querySelector("[data-quarter-label]");
  const totalEl = form.querySelector("[data-register-total]");
  const cells = Array.from(form.querySelectorAll("[data-quarter-cell]"));
  if (!wholeInput || !quarterInput || !cells.length) return;

  function selectedQuarters() {
    return cells.filter((cell) => cell.classList.contains("is-selected")).length;
  }

  function syncTotal() {
    const whole = Math.max(0, Math.floor(parseDecimal(wholeInput.value)));
    if (String(wholeInput.value) !== String(whole)) {
      wholeInput.value = String(whole);
    }

    const quarters = selectedQuarters() * 0.25;
    quarterInput.value = quarters.toFixed(2);
    if (quarterLabel) {
      quarterLabel.textContent = quarters ? `+${formatCajuelas(quarters)}` : "+0";
    }
    if (totalEl) {
      totalEl.textContent = formatCajuelas(whole + quarters);
    }
  }

  cells.forEach((cell) => {
    cell.addEventListener("click", () => {
      const isSelected = cell.classList.toggle("is-selected");
      cell.setAttribute("aria-pressed", isSelected ? "true" : "false");
      syncTotal();
    });
  });

  wholeInput.addEventListener("input", syncTotal);
  wholeInput.addEventListener("blur", syncTotal);
  syncTotal();
}

function initHarvesterPicker() {
  const panel = document.querySelector("[data-harvester-panel]");
  if (!panel) return;
  const hiddenInput = panel.querySelector("[data-register-harvester]");
  const label = panel.querySelector("[data-harvester-selected-label]");
  const cells = Array.from(panel.querySelectorAll("[data-harvester-cell]"));
  if (!hiddenInput || !cells.length) return;

  function select(cell) {
    cells.forEach((other) => {
      const isThis = other === cell;
      other.classList.toggle("is-selected", isThis);
      other.setAttribute("aria-pressed", isThis ? "true" : "false");
    });
    hiddenInput.value = cell.dataset.harvesterId || "";
    if (label) {
      label.textContent = cell.dataset.harvesterName || "Sin asignar";
    }
  }

  const initialId = hiddenInput.value;
  if (initialId) {
    const initialCell = cells.find((c) => c.dataset.harvesterId === initialId);
    if (initialCell) select(initialCell);
  }

  cells.forEach((cell) => {
    cell.addEventListener("click", () => select(cell));
  });
}

function initFarmChangeReload() {
  const farmSelect = document.querySelector("[data-register-form] select[name='farm']");
  if (!farmSelect) return;

  function reloadWithFarm(farmId) {
    const url = new URL(window.location.href);
    url.searchParams.set("mode", "registrar");
    url.searchParams.set("started", "1");
    url.searchParams.set("farm", farmId);
    url.searchParams.delete("done");
    url.searchParams.delete("report");
    window.location.href = url.toString();
  }

  farmSelect.addEventListener("change", (event) => {
    const target = event.currentTarget;
    if (!target || !target.value) return;
    reloadWithFarm(target.value);
  });

  // Si hay una finca seleccionada en el dropdown pero no en la URL, aplicarla de inmediato.
  const url = new URL(window.location.href);
  if (farmSelect.value && !url.searchParams.has("farm")) {
    reloadWithFarm(farmSelect.value);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initNearestFarmDefault();
  initQuarterPicker();
  initHarvesterPicker();
  initFarmChangeReload();
});
