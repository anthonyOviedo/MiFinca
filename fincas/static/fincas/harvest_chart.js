const HARVEST_GRANULARITIES = {
  day: "diario",
  week: "semanal",
  month: "mensual",
  year: "anual",
};

const HARVEST_PERIOD_NOUNS = {
  day: "dia",
  week: "semana",
  month: "mes",
  year: "año",
};

const HARVEST_MONTHS = [
  "ene",
  "feb",
  "mar",
  "abr",
  "may",
  "jun",
  "jul",
  "ago",
  "sep",
  "oct",
  "nov",
  "dic",
];

function parseIsoDate(dateText) {
  if (!dateText || typeof dateText !== "string") {
    return null;
  }
  const [year, month, day] = dateText.split("-").map((value) => Number.parseInt(value, 10));
  if (!year || !month || !day) {
    return null;
  }
  return new Date(Date.UTC(year, month - 1, day));
}

function addUtcDays(date, amount) {
  const result = new Date(date.getTime());
  result.setUTCDate(result.getUTCDate() + amount);
  return result;
}

function startOfUtcWeek(date) {
  const day = date.getUTCDay() || 7;
  return addUtcDays(date, 1 - day);
}

function startOfUtcMonth(date) {
  return new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1));
}

function endOfUtcMonth(date) {
  return new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0));
}

function startOfUtcYear(date) {
  return new Date(Date.UTC(date.getUTCFullYear(), 0, 1));
}

function endOfUtcYear(date) {
  return new Date(Date.UTC(date.getUTCFullYear(), 11, 31));
}

function isoDate(date) {
  return date.toISOString().slice(0, 10);
}

function formatNumber(value) {
  const safeValue = Number.isFinite(value) ? value : 0;
  const fractionDigits = Number.isInteger(safeValue) ? 0 : 1;
  return new Intl.NumberFormat("es-CR", {
    minimumFractionDigits: 0,
    maximumFractionDigits: fractionDigits,
  }).format(safeValue);
}

function formatShortDate(date) {
  const day = String(date.getUTCDate()).padStart(2, "0");
  const month = String(date.getUTCMonth() + 1).padStart(2, "0");
  return `${day}/${month}`;
}

function formatMonthLabel(date, includeYear = true) {
  const monthLabel = HARVEST_MONTHS[date.getUTCMonth()];
  return includeYear ? `${monthLabel} ${date.getUTCFullYear()}` : monthLabel;
}

function formatRangeLabel(startDate, endDate) {
  const sameMonth =
    startDate.getUTCFullYear() === endDate.getUTCFullYear() &&
    startDate.getUTCMonth() === endDate.getUTCMonth();
  if (sameMonth) {
    return `${startDate.getUTCDate()}-${endDate.getUTCDate()} ${HARVEST_MONTHS[startDate.getUTCMonth()]}`;
  }
  return `${startDate.getUTCDate()} ${HARVEST_MONTHS[startDate.getUTCMonth()]} - ${endDate.getUTCDate()} ${HARVEST_MONTHS[endDate.getUTCMonth()]}`;
}

function getBucketMeta(date, granularity) {
  if (granularity === "day") {
    return {
      key: isoDate(date),
      startDate: date,
      endDate: date,
    };
  }

  if (granularity === "week") {
    const startDate = startOfUtcWeek(date);
    return {
      key: isoDate(startDate),
      startDate,
      endDate: addUtcDays(startDate, 6),
    };
  }

  if (granularity === "month") {
    const startDate = startOfUtcMonth(date);
    return {
      key: `${startDate.getUTCFullYear()}-${String(startDate.getUTCMonth() + 1).padStart(2, "0")}`,
      startDate,
      endDate: endOfUtcMonth(date),
    };
  }

  const startDate = startOfUtcYear(date);
  return {
    key: String(startDate.getUTCFullYear()),
    startDate,
    endDate: endOfUtcYear(date),
  };
}

function buildBucketLabels(bucket, granularity, hasMultipleYears) {
  if (granularity === "day") {
    return {
      shortLabel: formatShortDate(bucket.startDate),
      longLabel: bucket.startDate.toLocaleDateString("es-CR", {
        timeZone: "UTC",
        day: "numeric",
        month: "short",
        year: "numeric",
      }),
    };
  }

  if (granularity === "week") {
    return {
      shortLabel: formatRangeLabel(bucket.startDate, bucket.endDate),
      longLabel: `Semana del ${bucket.startDate.toLocaleDateString("es-CR", {
        timeZone: "UTC",
        day: "numeric",
        month: "short",
        year: "numeric",
      })} al ${bucket.endDate.toLocaleDateString("es-CR", {
        timeZone: "UTC",
        day: "numeric",
        month: "short",
        year: "numeric",
      })}`,
    };
  }

  if (granularity === "month") {
    return {
      shortLabel: formatMonthLabel(bucket.startDate, hasMultipleYears),
      longLabel: bucket.startDate.toLocaleDateString("es-CR", {
        timeZone: "UTC",
        month: "long",
        year: "numeric",
      }),
    };
  }

  return {
    shortLabel: String(bucket.startDate.getUTCFullYear()),
    longLabel: `Año ${bucket.startDate.getUTCFullYear()}`,
  };
}

function aggregateHarvestData(rawData, granularity) {
  const buckets = new Map();
  const parsedPoints = rawData
    .map((point) => {
      const date = parseIsoDate(point.date);
      if (!date) {
        return null;
      }
      return {
        date,
        total: Number(point.total || 0) || 0,
      };
    })
    .filter(Boolean);

  parsedPoints.forEach((point) => {
    const meta = getBucketMeta(point.date, granularity);
    if (!buckets.has(meta.key)) {
      buckets.set(meta.key, {
        key: meta.key,
        startDate: meta.startDate,
        endDate: meta.endDate,
        total: 0,
      });
    }
    buckets.get(meta.key).total += point.total;
  });

  const result = Array.from(buckets.values()).sort((left, right) => left.startDate - right.startDate);
  const years = new Set(result.map((bucket) => bucket.startDate.getUTCFullYear()));
  const hasMultipleYears = years.size > 1;

  return result.map((bucket) => ({
    ...bucket,
    ...buildBucketLabels(bucket, granularity, hasMultipleYears),
  }));
}

function getLabelStep(bucketCount) {
  if (bucketCount <= 8) {
    return 1;
  }
  if (bucketCount <= 16) {
    return 2;
  }
  if (bucketCount <= 32) {
    return 4;
  }
  if (bucketCount <= 60) {
    return 6;
  }
  return Math.ceil(bucketCount / 8);
}

function getSlotWidth(granularity, bucketCount) {
  if (granularity === "year") {
    return 56;
  }
  if (granularity === "month") {
    return bucketCount <= 12 ? 44 : 34;
  }
  if (granularity === "week") {
    return bucketCount <= 24 ? 24 : 18;
  }
  return bucketCount <= 45 ? 14 : 10;
}

function updateChartSummary({
  countNode,
  captionNode,
  totalNode,
  averageNode,
  summaryNode,
  granularity,
  buckets,
}) {
  const granularityLabel = HARVEST_GRANULARITIES[granularity] || HARVEST_GRANULARITIES.week;
  const periodNoun = HARVEST_PERIOD_NOUNS[granularity] || HARVEST_PERIOD_NOUNS.week;
  const total = buckets.reduce((sum, bucket) => sum + bucket.total, 0);
  const average = buckets.length ? total / buckets.length : 0;

  if (countNode) {
    const suffix = buckets.length === 1 ? "periodo" : "periodos";
    countNode.textContent = `${buckets.length} ${suffix}`;
  }
  if (captionNode) {
    captionNode.textContent = `Vista ${granularityLabel} de cajuelas cosechadas.`;
  }
  if (summaryNode) {
    summaryNode.hidden = !buckets.length;
  }
  if (totalNode) {
    totalNode.textContent = `Total ${formatNumber(total)} cajuelas`;
  }
  if (averageNode) {
    averageNode.textContent = `Promedio ${formatNumber(average)} por ${periodNoun}`;
  }
}

function renderHarvestChart(svg, buckets) {
  const widthBase = 640;
  const height = 280;
  const padLeft = 52;
  const padRight = 18;
  const padTop = 18;
  const padBottom = 52;

  const values = buckets.map((bucket) => bucket.total);
  const maxValue = Math.max(...values, 1);
  const slotWidth = getSlotWidth(window.__harvestChartGranularity || "week", buckets.length);
  const width = Math.max(widthBase, padLeft + padRight + buckets.length * slotWidth);
  const plotHeight = height - padTop - padBottom;
  const barWidth = Math.max(6, Math.min(26, slotWidth * 0.68));
  const labelStep = getLabelStep(buckets.length);

  const gridLines = [];
  for (let index = 0; index <= 4; index += 1) {
    const ratio = index / 4;
    const y = padTop + plotHeight * ratio;
    const value = Math.round(maxValue * (1 - ratio));
    gridLines.push(`
      <line x1="${padLeft}" y1="${y}" x2="${width - padRight}" y2="${y}" stroke="rgba(47, 74, 58, 0.12)" stroke-width="1" />
      <text x="${padLeft - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="#6f856f">${formatNumber(value)}</text>
    `);
  }

  const bars = buckets
    .map((bucket, index) => {
      const x = padLeft + index * slotWidth + (slotWidth - barWidth) / 2;
      const normalized = maxValue > 0 ? bucket.total / maxValue : 0;
      const barHeight = bucket.total > 0 ? Math.max(4, normalized * plotHeight) : 0;
      const y = padTop + plotHeight - barHeight;
      return `
        <g>
          <rect x="${x}" y="${y}" width="${barWidth}" height="${barHeight}" rx="8" fill="#2f4a3a">
            <title>${bucket.longLabel}: ${formatNumber(bucket.total)} cajuelas</title>
          </rect>
        </g>
      `;
    })
    .join("");

  const xLabels = buckets
    .map((bucket, index) => {
      if (index % labelStep !== 0 && index !== buckets.length - 1) {
        return "";
      }
      const x = padLeft + index * slotWidth + slotWidth / 2;
      return `<text x="${x}" y="${height - 14}" text-anchor="middle" font-size="11" fill="#6f856f">${bucket.shortLabel}</text>`;
    })
    .join("");

  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("width", String(width));
  svg.setAttribute("height", String(height));
  svg.innerHTML = `
    <line x1="${padLeft}" y1="${height - padBottom}" x2="${width - padRight}" y2="${height - padBottom}" stroke="rgba(47, 74, 58, 0.18)" stroke-width="1.2" />
    ${gridLines.join("")}
    ${bars}
    ${xLabels}
  `;
}

function initHarvestChart() {
  const dataScript = document.getElementById("harvest-chart-data");
  const svg = document.getElementById("harvest-chart");
  const empty = document.getElementById("harvest-chart-empty");
  const countNode = document.getElementById("harvest-chart-count");
  const captionNode = document.getElementById("harvest-chart-caption");
  const totalNode = document.getElementById("harvest-chart-total");
  const averageNode = document.getElementById("harvest-chart-average");
  const summaryNode = document.getElementById("harvest-chart-summary");
  const buttons = Array.from(document.querySelectorAll("[data-harvest-granularity]"));
  if (!dataScript || !svg || !empty) {
    return;
  }

  let rawData = [];
  try {
    rawData = JSON.parse(dataScript.textContent || "[]");
  } catch (error) {
    rawData = [];
  }

  function setActiveButton(granularity) {
    buttons.forEach((button) => {
      const isActive = button.dataset.harvestGranularity === granularity;
      button.classList.toggle("is-active", isActive);
      button.setAttribute("aria-pressed", isActive ? "true" : "false");
    });
  }

  function render(granularity) {
    window.__harvestChartGranularity = granularity;
    const buckets = aggregateHarvestData(rawData, granularity);
    setActiveButton(granularity);

    if (!buckets.length) {
      empty.style.display = "block";
      svg.innerHTML = "";
      if (summaryNode) {
        summaryNode.hidden = true;
      }
      if (countNode) {
        countNode.textContent = "0 periodos";
      }
      if (captionNode) {
        captionNode.textContent = "Sin reportes para graficar.";
      }
      return;
    }

    empty.style.display = "none";
    updateChartSummary({
      countNode,
      captionNode,
      totalNode,
      averageNode,
      summaryNode,
      granularity,
      buckets,
    });
    renderHarvestChart(svg, buckets);
  }

  buttons.forEach((button) => {
    button.addEventListener("click", () => {
      render(button.dataset.harvestGranularity || "week");
    });
  });

  render("week");
}

document.addEventListener("DOMContentLoaded", initHarvestChart);
