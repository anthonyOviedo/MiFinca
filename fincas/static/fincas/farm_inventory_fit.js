(function () {
  "use strict";

  // Hace que la columna de info (con el Inventario) tenga la misma altura que la
  // columna de la derecha (mapa/gráficos + clima), para mantener simetría. El
  // inventario crece hasta el fondo y la lista de plantas hace scroll si hay
  // demasiadas. En móvil (una sola columna) no se fuerza altura.

  var info = document.querySelector(".farm-2col__info");
  var map = document.querySelector(".farm-2col__map");
  if (!info || !map) return;

  var mq = window.matchMedia("(min-width: 900px)");

  function fit() {
    if (mq.matches) {
      // Igualar a la altura real de la columna derecha.
      info.style.height = map.offsetHeight + "px";
    } else {
      info.style.height = "";
    }
  }

  function scheduleFit() {
    window.requestAnimationFrame(fit);
  }

  scheduleFit();
  // Reajustar tras cargas tardías (gráfico/mapa que cambian de alto) y al redimensionar.
  window.addEventListener("load", scheduleFit);
  window.addEventListener("resize", scheduleFit);
  if (mq.addEventListener) mq.addEventListener("change", scheduleFit);

  // La columna derecha cambia de alto al rotar entre mapa y gráficos.
  if (typeof ResizeObserver !== "undefined") {
    var ro = new ResizeObserver(scheduleFit);
    ro.observe(map);
  } else {
    // Fallback: reintentos cortos tras la carga inicial.
    [400, 1000, 2000].forEach(function (ms) { setTimeout(scheduleFit, ms); });
  }
})();
