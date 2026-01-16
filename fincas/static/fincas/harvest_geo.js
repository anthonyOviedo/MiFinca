function toRadians(value) {
  return (value * Math.PI) / 180;
}

function haversineDistance(lat1, lon1, lat2, lon2) {
  const radius = 6371;
  const dLat = toRadians(lat2 - lat1);
  const dLon = toRadians(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRadians(lat1)) *
      Math.cos(toRadians(lat2)) *
      Math.sin(dLon / 2) *
      Math.sin(dLon / 2);
  return radius * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function initHarvestGeo() {
  const dataScript = document.getElementById("farms-geo-data");
  const farmSelect = document.getElementById("id_farm");
  const state = document.getElementById("harvest-form-state");
  if (!dataScript || !farmSelect || !state) {
    return;
  }

  if (state.dataset.keepSelection === "1") {
    return;
  }

  let farms = [];
  try {
    farms = JSON.parse(dataScript.textContent || "[]");
  } catch (error) {
    farms = [];
  }

  if (!farms.length || !navigator.geolocation) {
    return;
  }

  navigator.geolocation.getCurrentPosition(
    (position) => {
      const lat = position.coords.latitude;
      const lon = position.coords.longitude;
      let nearest = null;
      let nearestDistance = Infinity;
      farms.forEach((farm) => {
        const farmLat = Number.parseFloat(farm.latitude);
        const farmLon = Number.parseFloat(farm.longitude);
        if (!Number.isFinite(farmLat) || !Number.isFinite(farmLon)) {
          return;
        }
        const distance = haversineDistance(lat, lon, farmLat, farmLon);
        if (distance < nearestDistance) {
          nearestDistance = distance;
          nearest = farm;
        }
      });
      if (nearest) {
        farmSelect.value = String(nearest.id);
        farmSelect.dispatchEvent(new Event("change", { bubbles: true }));
      }
    },
    () => {},
    {
      enableHighAccuracy: true,
      timeout: 5000,
      maximumAge: 60000,
    }
  );
}

document.addEventListener("DOMContentLoaded", initHarvestGeo);
