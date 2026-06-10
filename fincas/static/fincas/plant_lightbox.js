(function () {
  "use strict";

  // Visor de fotos tipo "historias de Instagram":
  //  - El nombre de la planta y la fecha de la foto van sobrepuestos en la imagen.
  //  - Flechas (y la barra de progreso superior) saltan entre la foto principal
  //    de cada planta; las miniaturas recorren las fotos de la planta actual.
  // Funciona por delegación de eventos, así también cubre contenido inyectado en modales.

  let overlay = null;
  let thumbsEl = null;
  let stageImg = null;
  let nameEl = null;
  let dateEl = null;
  let progressEl = null;
  let spinnerEl = null;

  let plants = []; // [{ title, photos: [{ src, date }] }]
  let plantIdx = 0;
  let photoIdx = 0;

  function build() {
    if (overlay) return;
    overlay = document.createElement("div");
    overlay.className = "plant-lightbox";
    overlay.hidden = true;
    overlay.innerHTML =
      '<div class="plant-lightbox__backdrop" data-lb-close></div>' +
      '<div class="plant-lightbox__dialog" role="dialog" aria-modal="true" aria-label="Fotos de la planta">' +
      '  <button type="button" class="plant-lightbox__close" data-lb-close aria-label="Cerrar">&times;</button>' +
      '  <div class="plant-lightbox__thumbs" data-lb-thumbs></div>' +
      '  <div class="plant-lightbox__stage">' +
      '    <button type="button" class="plant-lightbox__nav plant-lightbox__nav--prev" data-lb-plant="-1" aria-label="Planta anterior">&#8249;</button>' +
      '    <div class="plant-lightbox__frame">' +
      '      <div class="plant-lightbox__progress" data-lb-progress></div>' +
      '      <div class="plant-lightbox__spinner" data-lb-spinner hidden aria-label="Cargando imagen"></div>' +
      '      <img class="plant-lightbox__img" alt="" data-lb-img>' +
      '      <div class="plant-lightbox__caption">' +
      '        <span class="plant-lightbox__name" data-lb-name></span>' +
      '        <span class="plant-lightbox__date" data-lb-date></span>' +
      '      </div>' +
      '    </div>' +
      '    <button type="button" class="plant-lightbox__nav plant-lightbox__nav--next" data-lb-plant="1" aria-label="Siguiente planta">&#8250;</button>' +
      '  </div>' +
      "</div>";
    document.body.appendChild(overlay);
    thumbsEl = overlay.querySelector("[data-lb-thumbs]");
    stageImg = overlay.querySelector("[data-lb-img]");
    nameEl = overlay.querySelector("[data-lb-name]");
    dateEl = overlay.querySelector("[data-lb-date]");
    progressEl = overlay.querySelector("[data-lb-progress]");
    spinnerEl = overlay.querySelector("[data-lb-spinner]");

    stageImg.addEventListener("load", hideSpinner);
    stageImg.addEventListener("error", hideSpinner);

    overlay.querySelectorAll("[data-lb-close]").forEach(function (el) {
      el.addEventListener("click", close);
    });
    overlay.querySelectorAll("[data-lb-plant]").forEach(function (el) {
      el.addEventListener("click", function () {
        stepPlant(parseInt(el.getAttribute("data-lb-plant"), 10) || 0);
      });
    });
    document.addEventListener("keydown", function (e) {
      if (overlay.hidden) return;
      if (e.key === "Escape") close();
      else if (e.key === "ArrowRight") stepPlant(1);
      else if (e.key === "ArrowLeft") stepPlant(-1);
      else if (e.key === "ArrowDown") stepPhoto(1);
      else if (e.key === "ArrowUp") stepPhoto(-1);
    });
  }

  function currentPlant() {
    return plants[plantIdx] || { title: "", photos: [] };
  }

  function showSpinner() {
    if (spinnerEl) spinnerEl.hidden = false;
    if (stageImg) stageImg.style.opacity = "0";
  }

  function hideSpinner() {
    if (spinnerEl) spinnerEl.hidden = true;
    if (stageImg) stageImg.style.opacity = "1";
  }

  function renderProgress() {
    progressEl.innerHTML = "";
    plants.forEach(function (plant, i) {
      const seg = document.createElement("button");
      seg.type = "button";
      seg.className =
        "plant-lightbox__seg" + (i === plantIdx ? " is-active" : "");
      seg.setAttribute("aria-label", plant.title || "Planta " + (i + 1));
      seg.addEventListener("click", function () {
        if (i === plantIdx) return;
        plantIdx = i;
        photoIdx = 0;
        renderThumbs();
        renderPhoto();
        renderProgress();
      });
      progressEl.appendChild(seg);
    });
    progressEl.hidden = plants.length < 2;
  }

  function renderThumbs() {
    const photos = currentPlant().photos;
    thumbsEl.innerHTML = "";
    photos.forEach(function (photo, i) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "plant-lightbox__thumb";
      b.style.backgroundImage = 'url("' + photo.src + '")';
      b.setAttribute("aria-label", "Foto " + (i + 1));
      b.addEventListener("click", function () {
        photoIdx = i;
        renderPhoto();
      });
      thumbsEl.appendChild(b);
    });
    thumbsEl.hidden = photos.length < 2;
  }

  function renderPhoto() {
    const plant = currentPlant();
    const photo = plant.photos[photoIdx] || {};
    showSpinner();
    stageImg.src = photo.src || "";
    stageImg.alt = plant.title || "";
    // Imagen ya cacheada: el evento load no se dispara, ocultar de inmediato.
    if (stageImg.complete && stageImg.naturalWidth > 0) hideSpinner();

    nameEl.textContent = plant.title || "";
    nameEl.hidden = !plant.title;
    dateEl.textContent = photo.date || "";
    dateEl.hidden = !photo.date;

    Array.prototype.forEach.call(
      thumbsEl.querySelectorAll(".plant-lightbox__thumb"),
      function (t, i) {
        t.classList.toggle("is-active", i === photoIdx);
        if (i === photoIdx) t.setAttribute("aria-current", "true");
        else t.removeAttribute("aria-current");
      }
    );
  }

  // Saltar entre la foto principal de cada planta (estilo historias).
  function stepPlant(delta) {
    if (plants.length < 2) return;
    plantIdx = (plantIdx + delta + plants.length) % plants.length;
    photoIdx = 0;
    renderThumbs();
    renderPhoto();
    renderProgress();
  }

  // Recorrer las fotos de la planta actual.
  function stepPhoto(delta) {
    const photos = currentPlant().photos;
    if (photos.length < 2) return;
    photoIdx = (photoIdx + delta + photos.length) % photos.length;
    renderPhoto();
  }

  function open(allPlants, startPlant) {
    build();
    plants = allPlants;
    plantIdx = startPlant || 0;
    photoIdx = 0;
    renderProgress();
    renderThumbs();
    renderPhoto();
    overlay.hidden = false;
    document.body.style.overflow = "hidden";
  }

  function close() {
    if (!overlay) return;
    overlay.hidden = true;
    document.body.style.overflow = "";
  }

  function readPlant(trigger) {
    const data = trigger.querySelector("[data-lb-gallery]");
    let photos = [];
    if (data) {
      photos = Array.prototype.map
        .call(data.querySelectorAll("i"), function (i) {
          return { src: i.getAttribute("data-img"), date: i.getAttribute("data-date") || "" };
        })
        .filter(function (p) {
          return p.src;
        });
    }
    return {
      title: trigger.getAttribute("data-plant-title") || "",
      photos: photos,
    };
  }

  document.addEventListener("click", function (e) {
    const trigger = e.target.closest("[data-plant-lightbox]");
    if (!trigger) return;

    // Reunir todas las plantas con foto del mismo listado para navegar entre ellas.
    const scope = trigger.closest(".plant-list") || document;
    const triggers = Array.prototype.slice.call(
      scope.querySelectorAll("[data-plant-lightbox]")
    );
    const allPlants = triggers
      .map(readPlant)
      .filter(function (p) {
        return p.photos.length;
      });
    if (!allPlants.length) return;

    // Índice de la planta sobre la que se hizo click dentro de la lista filtrada.
    const clicked = readPlant(trigger);
    let start = 0;
    for (let i = 0; i < allPlants.length; i++) {
      if (
        allPlants[i].title === clicked.title &&
        allPlants[i].photos[0] &&
        clicked.photos[0] &&
        allPlants[i].photos[0].src === clicked.photos[0].src
      ) {
        start = i;
        break;
      }
    }

    e.preventDefault();
    open(allPlants, start);
  });
})();
