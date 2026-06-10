const STORAGE_KEY = "mifinca-theme";
const THEMES = [
  { id: "claro",  label: "Claro"  },
  { id: "oscuro", label: "Bosque" },
  { id: "noche",  label: "Noche"  },
  { id: "carbon", label: "Carbon" },
  { id: "cafe",   label: "Café"   },
];
const AUTO_LABEL = "Automático";

function resolveTheme(themeId) {
  return THEMES.find((theme) => theme.id === themeId) || null;
}

function getStoredTheme() {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch (error) {
    return null;
  }
}

function setStoredTheme(themeId) {
  try {
    window.localStorage.setItem(STORAGE_KEY, themeId);
  } catch (error) {}
}

function removeStoredTheme() {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch (error) {}
}

function getDeviceTheme(darkQuery) {
  return darkQuery && darkQuery.matches ? "oscuro" : "claro";
}

function getNextTheme(currentThemeId) {
  const currentIndex = THEMES.findIndex((theme) => theme.id === currentThemeId);
  const nextIndex = currentIndex >= 0 ? (currentIndex + 1) % THEMES.length : 0;
  return THEMES[nextIndex];
}

function updateThemeControls(theme, isAuto) {
  const cycleButtons = document.querySelectorAll("[data-theme-cycle]");
  const labels = document.querySelectorAll("[data-theme-label]");
  const summaries = document.querySelectorAll("[data-theme-summary]");
  const optionButtons = document.querySelectorAll("[data-theme-option]");
  const displayLabel = isAuto ? AUTO_LABEL : theme.label;

  cycleButtons.forEach((button) => {
    button.dataset.theme = theme.id;
    button.setAttribute("aria-label", `Cambiar tema. Actual: ${displayLabel}`);
    button.setAttribute("title", `Tema actual: ${displayLabel}`);
  });

  labels.forEach((label) => {
    label.textContent = displayLabel;
  });

  summaries.forEach((summary) => {
    summary.textContent = displayLabel;
  });

  optionButtons.forEach((button) => {
    let isActive;
    if (button.dataset.themeOption === "auto") {
      isActive = isAuto;
    } else {
      isActive = !isAuto && button.dataset.themeOption === theme.id;
    }
    button.classList.toggle("is-active", isActive);
    button.setAttribute("aria-pressed", isActive ? "true" : "false");
  });
}

function applyTheme(themeId, isAuto) {
  const theme = resolveTheme(themeId) || THEMES[0];
  document.body.dataset.theme = theme.id;
  document.documentElement.dataset.theme = theme.id;
  updateThemeControls(theme, isAuto);
  return theme;
}

function initThemeToggle() {
  if (!document.body) {
    return;
  }

  const cycleButtons = document.querySelectorAll("[data-theme-cycle]");
  const optionButtons = document.querySelectorAll("[data-theme-option]");
  const darkQuery =
    typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-color-scheme: dark)")
      : null;

  const storedId = getStoredTheme();
  const storedTheme = resolveTheme(storedId);
  let usesStoredTheme = Boolean(storedTheme);
  let activeTheme = applyTheme(
    storedTheme ? storedTheme.id : getDeviceTheme(darkQuery),
    !usesStoredTheme
  );

  function syncToDevice(event) {
    if (usesStoredTheme) return;
    activeTheme = applyTheme(event.matches ? "oscuro" : "claro", true);
  }

  if (darkQuery && typeof darkQuery.addEventListener === "function") {
    darkQuery.addEventListener("change", syncToDevice);
  }

  window.addEventListener("storage", (event) => {
    if (event.key !== STORAGE_KEY) return;
    const syncedTheme = resolveTheme(event.newValue);
    usesStoredTheme = Boolean(syncedTheme);
    activeTheme = applyTheme(
      syncedTheme ? syncedTheme.id : getDeviceTheme(darkQuery),
      !usesStoredTheme
    );
  });

  cycleButtons.forEach((button) => {
    button.addEventListener("click", () => {
      const nextTheme = getNextTheme(activeTheme.id);
      usesStoredTheme = true;
      setStoredTheme(nextTheme.id);
      activeTheme = applyTheme(nextTheme.id, false);
    });
  });

  optionButtons.forEach((button) => {
    button.addEventListener("click", () => {
      if (button.dataset.themeOption === "auto") {
        usesStoredTheme = false;
        removeStoredTheme();
        activeTheme = applyTheme(getDeviceTheme(darkQuery), true);
        return;
      }
      const selectedTheme = resolveTheme(button.dataset.themeOption);
      if (!selectedTheme) return;
      usesStoredTheme = true;
      setStoredTheme(selectedTheme.id);
      activeTheme = applyTheme(selectedTheme.id, false);
    });
  });
}

document.addEventListener("DOMContentLoaded", initThemeToggle);
