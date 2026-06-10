function bindLeafletStickyClearance(map) {
  if (!map || typeof map.getContainer !== "function") {
    return;
  }

  const container = map.getContainer();
  const topbar = document.querySelector(".topbar");
  if (!container || !topbar) {
    return;
  }

  let frameId = null;
  let resizeObserver = null;

  function updateOffsets() {
    frameId = null;
    const topbarRect = topbar.getBoundingClientRect();
    const containerRect = container.getBoundingClientRect();
    const overlap = Math.max(topbarRect.bottom - containerRect.top, 0);
    const topOffset = Math.max(14, Math.ceil(overlap + 14));
    container.style.setProperty("--leaflet-control-top-offset", `${topOffset}px`);
  }

  function scheduleUpdate() {
    if (frameId !== null) {
      return;
    }
    frameId = window.requestAnimationFrame(updateOffsets);
  }

  updateOffsets();

  window.addEventListener("scroll", scheduleUpdate, { passive: true });
  window.addEventListener("resize", scheduleUpdate);

  if (typeof ResizeObserver === "function") {
    resizeObserver = new ResizeObserver(scheduleUpdate);
    resizeObserver.observe(topbar);
    resizeObserver.observe(container);
  }

  if (typeof map.on === "function") {
    map.on("resize move zoom layeradd layerremove", scheduleUpdate);
  }

  container.addEventListener("transitionend", scheduleUpdate);
  window.setTimeout(scheduleUpdate, 0);

  container.__leafletStickyCleanup = () => {
    window.removeEventListener("scroll", scheduleUpdate);
    window.removeEventListener("resize", scheduleUpdate);
    container.removeEventListener("transitionend", scheduleUpdate);
    if (resizeObserver) {
      resizeObserver.disconnect();
    }
    if (frameId !== null) {
      window.cancelAnimationFrame(frameId);
    }
  };
}

window.bindLeafletStickyClearance = bindLeafletStickyClearance;
