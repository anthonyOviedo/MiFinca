(function () {
  "use strict";
  window.PLANT_ICONS = [
    { key: "cafe", label: "Café", emoji: "☕" },
    { key: "rosa", label: "Rosa", emoji: "🌹" },
    { key: "limon", label: "Cítrico", emoji: "🍋" },
    { key: "naranja", label: "Naranja", emoji: "🍊" },
    { key: "manzana", label: "Manzana", emoji: "🍎" },
    { key: "uva", label: "Uva", emoji: "🍇" },
    { key: "fresa", label: "Fresa", emoji: "🍓" },
    { key: "cereza", label: "Cereza", emoji: "🍒" },
    { key: "tomate", label: "Tomate", emoji: "🍅" },
    { key: "maiz", label: "Maíz", emoji: "🌽" },
    { key: "platano", label: "Plátano", emoji: "🍌" },
    { key: "aguacate", label: "Aguacate", emoji: "🥑" },
    { key: "lechuga", label: "Lechuga", emoji: "🥬" },
    { key: "zanahoria", label: "Zanahoria", emoji: "🥕" },
    { key: "pepino", label: "Pepino", emoji: "🥒" },
    { key: "brocoli", label: "Brócoli", emoji: "🥦" },
    { key: "papa", label: "Papa", emoji: "🥔" },
    { key: "cebolla", label: "Cebolla", emoji: "🧅" },
    { key: "ajo", label: "Ajo", emoji: "🧄" },
    { key: "frijol", label: "Frijol", emoji: "🫘" },
    { key: "mani", label: "Maní", emoji: "🥜" },
    { key: "chile", label: "Chile", emoji: "🌶️" },
    { key: "papaya", label: "Papaya", emoji: "🥭" },
    { key: "coco", label: "Coco", emoji: "🥥" },
    { key: "pina", label: "Piña", emoji: "🍍" },
    { key: "sandia", label: "Sandía", emoji: "🍉" },
    { key: "melon", label: "Melón", emoji: "🍈" },
    { key: "kiwi", label: "Kiwi", emoji: "🥝" },
    { key: "berenjena", label: "Berenjena", emoji: "🍆" },
    { key: "champinon", label: "Hongo", emoji: "🍄" },
    { key: "arbol", label: "Árbol", emoji: "🌳" },
    { key: "palmera", label: "Palmera", emoji: "🌴" },
    { key: "conifera", label: "Conífera", emoji: "🌲" },
    { key: "cactus", label: "Cactus", emoji: "🌵" },
    { key: "planta", label: "Planta", emoji: "🌱" },
    { key: "hierba", label: "Hierba", emoji: "🌿" },
    { key: "trebol", label: "Trébol", emoji: "🍀" },
    { key: "hoja", label: "Hoja", emoji: "🍃" },
    { key: "flor", label: "Flor", emoji: "🌸" },
    { key: "tulipan", label: "Tulipán", emoji: "🌷" },
    { key: "girasol", label: "Girasol", emoji: "🌻" },
  ];

  window.emojiForPlantIcon = function (iconKey) {
    var icon = window.PLANT_ICONS.find(function (x) { return x.key === iconKey; });
    return icon ? icon.emoji : "🌱";
  };

  window.makePlantMarkerDivIcon = function (iconKey) {
    if (typeof L === "undefined") return null;
    var emoji = window.emojiForPlantIcon(iconKey);
    return L.divIcon({
      className: "plant-marker-icon plant-marker-icon--emoji",
      html: '<span class="plant-marker-emoji">' + emoji + '</span>',
      iconSize: [34, 34],
      iconAnchor: [17, 17],
    });
  };

  // Marcador con la foto de la planta (miniatura circular).
  window.makePlantPhotoDivIcon = function (url) {
    if (typeof L === "undefined" || !url) return null;
    var safe = String(url).replace(/'/g, "%27");
    return L.divIcon({
      className: "plant-marker-icon plant-marker-icon--photo",
      html: '<span class="plant-marker-photo" style="background-image:url(\'' + safe + '\')"></span>',
      iconSize: [38, 38],
      iconAnchor: [19, 19],
    });
  };

  function hydratePlantListIcons() {
    document.querySelectorAll(".plant-list__avatar--icon[data-marker-icon]").forEach(function (avatar) {
      avatar.textContent = window.emojiForPlantIcon(avatar.dataset.markerIcon || "");
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", hydratePlantListIcons);
  } else {
    hydratePlantListIcons();
  }
})();
