(function () {
  "use strict";

  const root = document.querySelector("[data-right-side]");
  if (!root) return;

  const controls = Array.from(root.querySelectorAll("[data-right-control]"));
  const mapControl = root.querySelector('[data-right-control="map"]');
  const climateControl = root.querySelector('[data-right-control="climate"]');
  const metricControl = root.querySelector('[data-right-control="metric"]');
  const mapPanel = root.querySelector('[data-right-panel="map"]');
  const chartPanel = root.querySelector('[data-right-panel="chart"]');
  const actions = Array.from(root.querySelectorAll("[data-right-actions-for]"));
  const canvas = chartPanel ? chartPanel.querySelector("canvas") : null;
  const stateEl = chartPanel ? chartPanel.querySelector("[data-chart-state]") : null;

  if (!mapPanel || !chartPanel || !canvas) return;

  const climateUrl = root.dataset.climateUrl;
  const humidityUrl = root.dataset.humidityUrl;
  const harvestUrl = root.dataset.harvestUrl;

  const MONTH_LABELS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];

  const METRIC_SPECS = {
    precip: { source: "climate", key: "precip_mm_sum", unit: "mm", label: "Lluvia mensual (mm)", shortLabel: "Lluvia" },
    temp: { source: "climate", key: "temp_max_avg_c", unit: "°C", label: "Temperatura máx (prom mensual)", shortLabel: "Temperatura" },
    wind: { source: "climate", key: "wind_max_avg_kph", unit: "km/h", label: "Viento máx (prom mensual)", shortLabel: "Viento" },
    sun: { source: "climate", key: "sunshine_hours_sum", unit: "h", label: "Sol acumulado mensual", shortLabel: "Sol" },
    humidity: { source: "humidity", key: "humidity_avg_pct", unit: "%", label: "Humedad relativa (prom mensual)", shortLabel: "Humedad" },
    harvest: { source: "harvest", key: "harvest_total", unit: "cajuelas", label: "Cosecha mensual", shortLabel: "Cosecha" },
  };

  let chart = null;
  const cache = { climate: null, humidity: null, harvest: null };
  let currentView = "map";
  let currentMetric = "precip";

  const AUTO_INTERVAL_MS = 12000;
  const METRIC_ORDER = ["precip", "humidity", "harvest", "wind", "sun", "temp"];
  const VIEW_ORDER = ["map"].concat(METRIC_ORDER);
  let autoTimer = null;
  let hovering = false;

  function setState(msg, isError) {
    if (!stateEl) return;
    if (!msg) { stateEl.hidden = true; stateEl.textContent = ""; stateEl.style.color = ""; return; }
    stateEl.hidden = false;
    stateEl.textContent = msg;
    stateEl.style.color = isError ? "#b91c1c" : "";
  }

  function metricLabel(metric) {
    const spec = METRIC_SPECS[metric] || METRIC_SPECS.precip;
    return spec.shortLabel || spec.label || "Lluvia";
  }

  function updateControls(view) {
    const isMap = view === "map";
    controls.forEach(function (control) {
      control.classList.remove("is-active", "is-muted");
      control.setAttribute("aria-pressed", "false");
    });
    if (mapControl) {
      mapControl.classList.toggle("is-active", isMap);
      mapControl.setAttribute("aria-pressed", isMap ? "true" : "false");
    }
    if (climateControl) {
      climateControl.classList.toggle("is-active", !isMap);
      climateControl.setAttribute("aria-pressed", !isMap ? "true" : "false");
    }
    if (metricControl) {
      metricControl.textContent = metricLabel(currentMetric);
      metricControl.classList.toggle("is-muted", isMap);
      metricControl.setAttribute("aria-pressed", !isMap ? "true" : "false");
      metricControl.setAttribute("aria-label", isMap ? "Ver " + metricLabel(currentMetric) : "Cambiar variable de clima");
      metricControl.setAttribute("title", isMap ? "Ver " + metricLabel(currentMetric) : "Cambiar variable de clima");
    }
  }

  function isDarkTheme() {
    const t = (document.body.getAttribute("data-theme") || "").toLowerCase();
    return t === "oscuro" || t === "noche" || t === "carbon" || t === "cafe";
  }

  function colorForYear(year, years) {
    if (!years.length) return "#22c55e";
    const idx = years.indexOf(year);
    const t = years.length > 1 ? idx / (years.length - 1) : 1;
    if (isDarkTheme()) {
      // Rango ancho: año viejo = verde medio, año nuevo = casi blanco.
      const sat = Math.round(75 - t * 35);   // 75% → 40% (el más nuevo, casi blanco)
      const light = Math.round(40 + t * 55); // 40% → 95%
      return "hsl(140, " + sat + "%, " + light + "%)";
    }
    const sat = Math.round(30 + t * 50);
    const light = Math.round(8 + t * 42);
    return "hsl(140, " + sat + "%, " + light + "%)";
  }

  async function ensureSource(name) {
    if (cache[name]) return cache[name];
    let url = null;
    if (name === "climate") url = climateUrl;
    else if (name === "humidity") url = humidityUrl;
    else if (name === "harvest") url = harvestUrl;
    if (!url) throw new Error("Sin endpoint para " + name);
    const res = await fetch(url, { credentials: "same-origin" });
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || "Error");
    cache[name] = data;
    return data;
  }

  function buildDatasets(payload, key) {
    const years = payload.years || [];
    return years.map(function (year) {
      const color = colorForYear(year, years);
      const byMonth = (payload.monthly_by_year[String(year)] || []).reduce(function (acc, m) {
        acc[m.month] = m[key];
        return acc;
      }, {});
      const data = MONTH_LABELS.map(function (_, i) {
        const v = byMonth[i + 1];
        return (v === undefined || v === null) ? null : v;
      });
      return {
        label: String(year),
        data: data,
        borderColor: color,
        backgroundColor: color,
        pointRadius: 3,
        pointHoverRadius: 5,
        borderWidth: 2,
        tension: 0.25,
        spanGaps: true,
      };
    });
  }

  async function renderChart(metric) {
    const spec = METRIC_SPECS[metric];
    if (!spec) return;
    if (!window.Chart) {
      setState("Esperando Chart.js...");
      setTimeout(function () { renderChart(metric); }, 200);
      return;
    }
    // Solo mostrar "Cargando" si la fuente aún no está cacheada (evita flash en cada rotación)
    if (!cache[spec.source]) setState("Cargando...");
    try {
      const payload = await ensureSource(spec.source);
      const datasets = buildDatasets(payload, spec.key);
      if (chart) { chart.destroy(); chart = null; }
      chart = new Chart(canvas, {
        type: "line",
        data: { labels: MONTH_LABELS, datasets: datasets },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            title: { display: true, text: spec.label },
            legend: { position: "bottom" },
            tooltip: {
              callbacks: {
                label: function (ctx) {
                  const v = ctx.parsed.y;
                  if (v === null || v === undefined) return ctx.dataset.label + ": s/d";
                  return ctx.dataset.label + ": " + Number(v).toFixed(metric === "sun" ? 1 : 2) + " " + spec.unit;
                },
              },
            },
          },
          scales: {
            y: { beginAtZero: metric === "precip" || metric === "sun" || metric === "harvest" || metric === "humidity" },
          },
        },
      });
      const hasData = (payload.years || []).length > 0;
      setState(hasData ? null : "Sin datos disponibles.");
    } catch (err) {
      setState("Error: " + (err && err.message ? err.message : err), true);
    }
  }

  function setView(view) {
    currentView = view === "map" ? "map" : (METRIC_SPECS[view] ? view : currentMetric);
    if (view === "map") {
      updateControls("map");
      mapPanel.hidden = false;
      chartPanel.hidden = true;
      actions.forEach(function (a) { a.style.display = a.dataset.rightActionsFor === "map" ? "" : "none"; });
      // Force map redraw in case it was hidden
      setTimeout(function () { if (window._farmMap) window._farmMap.invalidateSize(); }, 50);
      return;
    }
    currentMetric = currentView;
    updateControls(currentView);
    mapPanel.hidden = true;
    chartPanel.hidden = false;
    actions.forEach(function (a) { a.style.display = "none"; });
    renderChart(currentView);
  }

  function nextMetric() {
    const idx = METRIC_ORDER.indexOf(currentMetric);
    return METRIC_ORDER[(idx + 1) % METRIC_ORDER.length];
  }

  function advanceAuto() {
    if (!VIEW_ORDER.length) return;
    const idx = VIEW_ORDER.indexOf(currentView);
    const next = VIEW_ORDER[(idx + 1) % VIEW_ORDER.length];
    setView(next);
  }

  function startAuto() {
    stopAuto();
    // No rotar mientras el usuario tiene el mouse encima o la pestaña está oculta.
    if (hovering || document.hidden) return;
    autoTimer = setInterval(advanceAuto, AUTO_INTERVAL_MS);
  }

  function stopAuto() {
    if (autoTimer) { clearInterval(autoTimer); autoTimer = null; }
  }

  controls.forEach(function (control) {
    control.addEventListener("click", function () {
      const action = control.dataset.rightControl;
      if (action === "map") {
        setView("map");
      } else if (action === "climate") {
        setView(currentMetric);
      } else if (action === "metric") {
        setView(currentView === "map" ? currentMetric : nextMetric());
      }
      startAuto();
    });
  });

  // Pausar mientras el usuario interactúa (mouse encima); reanudar al salir.
  root.addEventListener("mouseenter", function () { hovering = true; stopAuto(); });
  root.addEventListener("mouseleave", function () { hovering = false; startAuto(); });
  // En táctil: pausar al tocar; reanudar tras un rato de inactividad.
  root.addEventListener("pointerdown", function (e) {
    if (e.pointerType === "touch") {
      hovering = true;
      stopAuto();
      clearTimeout(root._autoResumeTimer);
      root._autoResumeTimer = setTimeout(function () { hovering = false; startAuto(); }, 20000);
    }
  });

  // Pausar auto-rotación cuando la pestaña no es visible
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) stopAuto(); else startAuto();
  });

  updateControls(currentView);
  startAuto();
})();
