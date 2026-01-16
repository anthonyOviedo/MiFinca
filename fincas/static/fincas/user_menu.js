function initUserMenu() {
  const root = document.querySelector("[data-user-menu]");
  if (!root) {
    return;
  }
  const toggle = root.querySelector("[data-toggle]");
  const menu = root.querySelector("[data-menu]");
  if (!toggle || !menu) {
    return;
  }

  function closeMenu() {
    root.classList.remove("is-open");
    toggle.setAttribute("aria-expanded", "false");
  }

  function openMenu() {
    root.classList.add("is-open");
    toggle.setAttribute("aria-expanded", "true");
  }

  toggle.addEventListener("click", (event) => {
    event.stopPropagation();
    if (root.classList.contains("is-open")) {
      closeMenu();
    } else {
      openMenu();
    }
  });

  document.addEventListener("click", (event) => {
    if (!root.contains(event.target)) {
      closeMenu();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeMenu();
    }
  });
}

document.addEventListener("DOMContentLoaded", initUserMenu);
