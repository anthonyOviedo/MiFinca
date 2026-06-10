(function () {
  "use strict";

  const trigger = document.querySelector("[data-climate-trigger]");
  if (!trigger) return;

  const apiUrl = trigger.dataset.historyUrl;
  const modal = document.getElementById("climate-modal");
  const stateEl = document.getElementById("climate-state");
  const lastSyncEl = document.getElementById("climate-last-sync");
  const refreshBtn = document.getElementById("climate-refresh");
  const loadMoreBtn = document.getElementById("climate-load-more");
  const yearsLabel = document.getElementById("climate-years-label");
  const canvas = document.getElementById("climate-chart");
  const tabs = document.querySelectorAll("[data-climate-metric]");

  const MAX_YEARS = 30;
  const YEAR_STEP = 10;
  let chart = null;
  let payload = null;
  let currentMetric = "precip";
  let currentYears = 10;

  const MONTH_LABELS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];

  function open() {
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    if (!payload) load(false);
    else render();
  }

  function close() {
    modal.hidden = true;
    document.body.style.overflow = "";
  }

  function showState(msg, isError) {
    if (!msg) { stateEl.hidden = true; stateEl.textContent = ""; return; }
    stateEl.hidden = false;
    stateEl.textContent = msg;
    stateEl.style.color = isError ? "#b91c1c" : "";
  }

  async function load(forceRefresh) {
    showState(forceRefresh ? "Refrescando desde Open-Meteo..." : "Cargando histórico...");
    try {
      const params = new URLSearchParams();
      params.set("years", String(currentYears));
      if (forceRefresh) params.set("refresh", "1");
      const url = apiUrl + "?" + params.toString();
      const res = await fetch(url, { credentials: "same-origin" });
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || "Error");
      payload = data;
      if (lastSyncEl) {
        lastSyncEl.textContent = data.last_synced_at
          ? "Última sincronización: " + new Date(data.last_synced_at).toLocaleString() + " · actualización diaria 11:59 p. m."
          : "Actualización diaria 11:59 p. m.";
      }
      updateYearsUI();
      showState(null);
      render();
    } catch (err) {
      showState("Error: " + err.message, true);
    }
  }

  // Escala negro → verde: año más antiguo casi negro, más reciente verde brillante
  function isDarkTheme() {
    const t = (document.body.getAttribute("data-theme") || "").toLowerCase();
    return t === "oscuro" || t === "noche" || t === "carbon" || t === "cafe";
  }

  function colorForYear(year, years) {
    if (!years.length) return "#22c55e";
    const idx = years.indexOf(year);
    const t = years.length > 1 ? idx / (years.length - 1) : 1;
    // Interpolar en HSL — hue 140 (verde), saturación y luminosidad crecientes.
    const hue = 140;
    if (isDarkTheme()) {
      // Rango ancho: año viejo = verde medio visible, año nuevo = casi blanco.
      const sat = Math.round(75 - t * 35);   // 75% → 40% (el más nuevo, casi blanco)
      const light = Math.round(40 + t * 55); // 40% → 95%
      return `hsl(${hue}, ${sat}%, ${light}%)`;
    }
    const sat = Math.round(30 + t * 50);   // 30% → 80%
    const light = Math.round(8 + t * 42);  // 8% (casi negro) → 50% (verde vivo)
    return `hsl(${hue}, ${sat}%, ${light}%)`;
  }

  function metricFields() {
    if (currentMetric === "precip") return { key: "precip_mm_sum", unit: "mm", label: "Lluvia mensual" };
    if (currentMetric === "temp") return { key: "temp_max_avg_c", unit: "°C", label: "Temp máx (prom mensual)" };
    if (currentMetric === "wind") return { key: "wind_max_avg_kph", unit: "km/h", label: "Viento máx (prom mensual)" };
    return { key: "sunshine_hours_sum", unit: "h", label: "Sol acumulado mensual" };
  }

  function forecastMonthlyExtension() {
    // Sum/avg forecast 7d into current month for current year
    if (!payload.forecast_7d || !payload.forecast_7d.length) return null;
    const fields = metricFields();
    const today = new Date();
    const ym = { year: today.getFullYear(), month: today.getMonth() + 1 };

    let sum = 0, count = 0, max = -Infinity, min = Infinity;
    payload.forecast_7d.forEach((d) => {
      let v = null;
      if (currentMetric === "precip") v = d.precip_mm;
      else if (currentMetric === "temp") v = d.temp_max_c;
      else if (currentMetric === "wind") v = d.wind_max_kph;
      else v = d.sunshine_hours;
      if (v !== null && Number.isFinite(v)) {
        sum += v;
        count += 1;
        if (v > max) max = v;
        if (v < min) min = v;
      }
    });
    if (!count) return null;
    let value;
    if (currentMetric === "precip" || currentMetric === "sun") value = sum;
    else value = sum / count;
    return { year: ym.year, month: ym.month, value };
  }

  function buildDatasets() {
    const fields = metricFields();
    const years = payload.years || [];
    const datasets = years.map((year) => {
      const color = colorForYear(year, years);
      const byMonth = (payload.monthly_by_year[String(year)] || []).reduce((acc, m) => {
        acc[m.month] = m[fields.key];
        return acc;
      }, {});
      const data = MONTH_LABELS.map((_, i) => {
        const m = i + 1;
        const v = byMonth[m];
        return (v === undefined || v === null) ? null : v;
      });
      return {
        label: String(year),
        data: data,
        borderColor: color,
        backgroundColor: color,
        pointRadius: 4,
        pointHoverRadius: 6,
        borderWidth: 2,
        tension: 0.25,
        spanGaps: true,
      };
    });

    // Forecast tail: a dotted point on current year for current month (or appended)
    const ext = forecastMonthlyExtension();
    if (ext) {
      const yearStr = String(ext.year);
      // try to find existing current-year dataset
      let curr = datasets.find((d) => d.label === yearStr);
      if (!curr) {
        // create one
        const color = colorForYear(ext.year, [...years, ext.year]);
        curr = {
          label: yearStr + " (forecast)",
          data: MONTH_LABELS.map(() => null),
          borderColor: color,
          backgroundColor: color,
          borderWidth: 2,
          tension: 0.25,
          spanGaps: true,
          borderDash: [5, 5],
          pointRadius: 5,
        };
        datasets.push(curr);
      }
      curr.data[ext.month - 1] = ext.value;
    }
    return datasets;
  }

  function render() {
    if (!window.Chart) {
      showState("Esperando Chart.js...", false);
      setTimeout(render, 200);
      return;
    }
    const fields = metricFields();
    const datasets = buildDatasets();

    if (chart) chart.destroy();
    chart = new Chart(canvas, {
      type: "line",
      data: { labels: MONTH_LABELS, datasets: datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          title: { display: true, text: fields.label },
          legend: { position: "bottom" },
          tooltip: {
            callbacks: {
              label: (ctx) => {
                const v = ctx.parsed.y;
                if (v === null || v === undefined) return ctx.dataset.label + ": s/d";
                return `${ctx.dataset.label}: ${v.toFixed(currentMetric === "sun" ? 1 : 2)} ${fields.unit}`;
              },
            },
          },
        },
        scales: {
          x: { title: { display: true, text: "Mes" } },
          y: {
            title: { display: true, text: fields.unit },
            beginAtZero: currentMetric === "precip" || currentMetric === "sun",
          },
        },
      },
    });
  }

  // Wire up triggers
  trigger.addEventListener("click", function (e) {
    // avoid recursion if clicking inside a child link
    if (e.target.closest("a, button")) return;
    open();
  });
  trigger.addEventListener("keydown", function (e) {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
  });

  modal.querySelectorAll("[data-climate-close]").forEach((el) => {
    el.addEventListener("click", close);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !modal.hidden) close();
  });

  tabs.forEach((tab) => {
    tab.addEventListener("click", function () {
      currentMetric = tab.dataset.climateMetric;
      tabs.forEach((t) => t.classList.toggle("is-active", t === tab));
      if (payload) render();
    });
  });

  function updateYearsUI() {
    const shown = payload && payload.years ? payload.years.length : currentYears;
    if (yearsLabel) yearsLabel.textContent = "Mostrando " + shown + " años";
    if (loadMoreBtn) {
      if (shown >= MAX_YEARS) {
        loadMoreBtn.disabled = true;
        loadMoreBtn.textContent = "Máximo " + MAX_YEARS + " años";
      } else {
        loadMoreBtn.disabled = false;
        const nextTarget = Math.min(shown + YEAR_STEP, MAX_YEARS);
        loadMoreBtn.textContent = "+ Cargar " + (nextTarget - shown) + " años más";
      }
    }
  }

  if (refreshBtn) refreshBtn.addEventListener("click", () => load(true));

  if (loadMoreBtn) {
    loadMoreBtn.addEventListener("click", function () {
      const shown = payload && payload.years ? payload.years.length : currentYears;
      currentYears = Math.min(shown + YEAR_STEP, MAX_YEARS);
      payload = null;
      load(false);
    });
  }
})();
