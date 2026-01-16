function initOrganizationFarmsSearch() {
  const search = document.getElementById("farm-search");
  const list = document.getElementById("farm-search-list");
  const empty = document.getElementById("farm-search-empty");
  if (!search || !list) {
    return;
  }

  const rows = Array.from(list.querySelectorAll(".select-row"));

  function applyFilter() {
    const query = search.value.trim().toLowerCase();
    let visibleCount = 0;
    rows.forEach((row) => {
      const name = row.dataset.name || "";
      const visible = !query || name.includes(query);
      row.style.display = visible ? "" : "none";
      if (visible) {
        visibleCount += 1;
      }
    });
    if (empty) {
      empty.style.display = visibleCount === 0 ? "" : "none";
    }
  }

  search.addEventListener("input", applyFilter);
  applyFilter();
}

document.addEventListener("DOMContentLoaded", initOrganizationFarmsSearch);
