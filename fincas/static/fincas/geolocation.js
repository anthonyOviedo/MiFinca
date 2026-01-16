function setGeoStatus(button, text, disabled) {
  if (!button) {
    return;
  }
  button.textContent = text;
  button.disabled = disabled;
}

function initGeolocation() {
  const button = document.getElementById("geo-button");
  if (!button) {
    return;
  }
  const latInput = document.getElementById("id_latitude");
  const lonInput = document.getElementById("id_longitude");

  button.addEventListener("click", () => {
    if (!navigator.geolocation) {
      window.alert("Geolocalizacion no disponible en este navegador.");
      return;
    }
    setGeoStatus(button, "Buscando...", true);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const lat = position.coords.latitude.toFixed(6);
        const lon = position.coords.longitude.toFixed(6);
        if (latInput) {
          latInput.value = lat;
          latInput.dispatchEvent(new Event("input", { bubbles: true }));
        }
        if (lonInput) {
          lonInput.value = lon;
          lonInput.dispatchEvent(new Event("input", { bubbles: true }));
        }
        setGeoStatus(button, "Ubicacion lista", true);
        window.setTimeout(() => {
          setGeoStatus(button, "Usar ubicacion", false);
        }, 1200);
      },
      () => {
        window.alert("No se pudo obtener la ubicacion.");
        setGeoStatus(button, "Usar ubicacion", false);
      },
      {
        enableHighAccuracy: true,
        timeout: 10000,
      }
    );
  });
}

document.addEventListener("DOMContentLoaded", initGeolocation);
