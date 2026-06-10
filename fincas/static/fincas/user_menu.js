function initUserMenu() {
  const roots = Array.from(document.querySelectorAll("[data-user-menu]"));
  if (!roots.length) {
    return;
  }

  const menus = roots
    .map((root) => {
      const toggle = root.querySelector("[data-toggle]");
      const menu = root.querySelector("[data-menu]");
      if (!toggle || !menu) {
        return null;
      }
      return { root, toggle, menu };
    })
    .filter(Boolean);

  if (!menus.length) {
    return;
  }

  function closeMenu(item) {
    if (!item) {
      return;
    }
    const { root, toggle } = item;
    root.classList.remove("is-open");
    toggle.setAttribute("aria-expanded", "false");
  }

  function closeAll(exceptItem = null) {
    menus.forEach((item) => {
      if (item !== exceptItem) {
        closeMenu(item);
      }
    });
  }

  function openMenu(item) {
    if (!item) {
      return;
    }
    const { root, toggle } = item;
    closeAll(item);
    root.classList.add("is-open");
    toggle.setAttribute("aria-expanded", "true");
  }

  menus.forEach((item) => {
    item.toggle.addEventListener("click", (event) => {
      event.stopPropagation();
      if (item.root.classList.contains("is-open")) {
        closeMenu(item);
      } else {
        openMenu(item);
      }
    });

    item.menu.querySelectorAll("a, button").forEach((action) => {
      action.addEventListener("click", () => {
        closeMenu(item);
      });
    });
  });

  document.addEventListener("click", (event) => {
    menus.forEach((item) => {
      if (!item.root.contains(event.target)) {
        closeMenu(item);
      }
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeAll();
    }
  });
}

document.addEventListener("DOMContentLoaded", initUserMenu);
