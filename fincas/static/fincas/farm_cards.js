function shouldIgnoreClick(target) {
  if (!target) {
    return true;
  }
  return Boolean(
    target.closest(
      "a, button, input, select, textarea, summary, form, .action-menu"
    )
  );
}

function initFarmCards() {
  document.querySelectorAll(".farm-card.is-clickable, .farm-list-row.is-clickable").forEach((card) => {
    const href = card.dataset.href;
    if (!href) {
      return;
    }
    card.addEventListener("click", (event) => {
      if (shouldIgnoreClick(event.target)) {
        return;
      }
      window.location.href = href;
    });
  });
}

document.addEventListener("DOMContentLoaded", initFarmCards);
