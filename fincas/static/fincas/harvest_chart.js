function initHarvestChart() {
  const dataScript = document.getElementById("harvest-chart-data");
  const svg = document.getElementById("harvest-chart");
  const axis = document.getElementById("harvest-chart-axis");
  const empty = document.getElementById("harvest-chart-empty");
  if (!dataScript || !svg || !axis || !empty) {
    return;
  }

  let data = [];
  try {
    data = JSON.parse(dataScript.textContent || "[]");
  } catch (error) {
    data = [];
  }

  if (!data.length) {
    empty.style.display = "block";
    svg.innerHTML = "";
    axis.innerHTML = "";
    return;
  }
  empty.style.display = "none";

  const width = 640;
  const height = 240;
  const pad = 32;
  const values = data.map((point) => Number(point.total || 0));
  const max = Math.max(...values, 1);
  const step = data.length > 1 ? (width - pad * 2) / (data.length - 1) : 0;

  const points = data.map((point, index) => {
    const x = pad + step * index;
    const ratio = (Number(point.total || 0) || 0) / max;
    const y = height - pad - ratio * (height - pad * 2);
    return { x, y };
  });

  const linePath = points
    .map((point, index) => `${index === 0 ? "M" : "L"} ${point.x} ${point.y}`)
    .join(" ");
  const areaPath = `${linePath} L ${points[points.length - 1].x} ${
    height - pad
  } L ${points[0].x} ${height - pad} Z`;

  svg.innerHTML = `
    <defs>
      <linearGradient id="harvestChartFill" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="rgba(47, 74, 58, 0.35)" />
        <stop offset="100%" stop-color="rgba(47, 74, 58, 0.02)" />
      </linearGradient>
    </defs>
    <path d="${areaPath}" fill="url(#harvestChartFill)"></path>
    <path d="${linePath}" fill="none" stroke="#2f4a3a" stroke-width="3" stroke-linecap="round"></path>
    ${points
      .map(
        (point) =>
          `<circle cx="${point.x}" cy="${point.y}" r="4" fill="#d27a4f"></circle>`
      )
      .join("")}
  `;

  const maxLabels = 7;
  const jump = Math.max(1, Math.ceil(data.length / maxLabels));
  axis.innerHTML = data
    .map((point, index) => {
      if (index % jump !== 0 && index !== data.length - 1) {
        return "";
      }
      return `<span>${point.label}</span>`;
    })
    .join("");
}

document.addEventListener("DOMContentLoaded", initHarvestChart);
