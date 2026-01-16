function initThemeToggle() {
  const select = document.getElementById("theme-select");
  const storageKey = "mifinca-theme";
  const defaultTheme = "claro";

  function applyTheme(theme) {
    const value = theme || defaultTheme;
    document.body.dataset.theme = value;
  }

  const stored = window.localStorage.getItem(storageKey);
  if (stored) {
    applyTheme(stored);
  }

  if (!select) {
    return;
  }

  const initial = stored || defaultTheme;
  select.value = initial;
  applyTheme(initial);

  select.addEventListener("change", () => {
    const value = select.value || defaultTheme;
    window.localStorage.setItem(storageKey, value);
    applyTheme(value);
  });
}

document.addEventListener("DOMContentLoaded", initThemeToggle);
