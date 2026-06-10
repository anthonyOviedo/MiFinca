// Carga incremental del inventario de plantas (en lotes), para no renderizar ni
// bajar todas las imágenes de una. Usa IntersectionObserver + botón de respaldo.
(function () {
  var list = document.querySelector("[data-plant-list]");
  var more = document.querySelector("[data-plant-list-more]");
  if (!list || !more) return;

  var btn = more.querySelector("[data-plant-list-more-btn]");
  var sentinel = more.querySelector("[data-plant-list-sentinel]");
  var moreUrl = list.dataset.moreUrl;
  var offset = parseInt(list.dataset.offset, 10) || 0;
  var hasMore = list.dataset.hasMore === "1";
  var loading = false;
  var observer = null;

  function finish() {
    more.hidden = true;
    if (observer) observer.disconnect();
  }

  function load() {
    if (loading || !hasMore) return;
    loading = true;
    if (btn) { btn.disabled = true; btn.textContent = "Cargando…"; }
    fetch(moreUrl + "?offset=" + offset, {
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!data || !data.ok) throw new Error("error");
        var tmp = document.createElement("div");
        tmp.innerHTML = data.html;
        var added = Array.prototype.slice.call(tmp.querySelectorAll(".plant-list__item"));
        added.forEach(function (node) { list.appendChild(node); });
        offset = data.next_offset != null ? data.next_offset : offset + added.length;
        hasMore = !!data.has_more;
        // Re-inicializar menús kebab de las filas nuevas (lightbox, modal de planta,
        // botscora y borrar usan delegación a nivel document, no requieren re-init).
        if (window.MiFincaUtils && window.MiFincaUtils.initKebabMenus) {
          window.MiFincaUtils.initKebabMenus(list);
        }
        if (!hasMore) finish();
      })
      .catch(function () { /* deja el botón para reintentar */ })
      .finally(function () {
        loading = false;
        if (btn) { btn.disabled = false; btn.textContent = "Cargar más plantas"; }
      });
  }

  if (btn) btn.addEventListener("click", load);

  if ("IntersectionObserver" in window && sentinel) {
    observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) load(); });
    }, { rootMargin: "250px" });
    observer.observe(sentinel);
  }
})();
