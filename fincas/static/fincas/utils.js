/* Shared utilities — imported by other scripts via global window.MiFincaUtils */

window.MiFincaUtils = (function () {
  function getCookie(name) {
    if (!document.cookie) return null;
    var cookies = document.cookie.split(";");
    for (var i = 0; i < cookies.length; i++) {
      var cookie = cookies[i].trim();
      if (cookie.startsWith(name + "=")) {
        return decodeURIComponent(cookie.substring(name.length + 1));
      }
    }
    return null;
  }

  function toRadians(value) {
    return (value * Math.PI) / 180;
  }

  function haversineDistance(lat1, lon1, lat2, lon2) {
    var radius = 6371;
    var dLat = toRadians(lat2 - lat1);
    var dLon = toRadians(lon2 - lon1);
    var a =
      Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(toRadians(lat1)) *
        Math.cos(toRadians(lat2)) *
        Math.sin(dLon / 2) *
        Math.sin(dLon / 2);
    return radius * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function parseNumber(value) {
    var parsed = Number.parseFloat(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  var aerialUrlCache = {};

  function aerialTransparentUrl(srcUrl, threshold) {
    if (!srcUrl) return Promise.resolve(srcUrl);
    var thr = typeof threshold === "number" ? threshold : 12;
    var cacheKey = srcUrl + "|" + thr;
    if (aerialUrlCache[cacheKey]) {
      return aerialUrlCache[cacheKey];
    }
    var promise = new Promise(function (resolve) {
      var img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = function () {
        try {
          var canvas = document.createElement("canvas");
          canvas.width = img.naturalWidth;
          canvas.height = img.naturalHeight;
          var ctx = canvas.getContext("2d");
          ctx.drawImage(img, 0, 0);
          var data = ctx.getImageData(0, 0, canvas.width, canvas.height);
          var px = data.data;
          for (var i = 0; i < px.length; i += 4) {
            if (px[i] <= thr && px[i + 1] <= thr && px[i + 2] <= thr) {
              px[i + 3] = 0;
            }
          }
          ctx.putImageData(data, 0, 0);
          canvas.toBlob(function (blob) {
            if (!blob) { resolve(srcUrl); return; }
            resolve(URL.createObjectURL(blob));
          }, "image/png");
        } catch (err) {
          resolve(srcUrl);
        }
      };
      img.onerror = function () { resolve(srcUrl); };
      img.src = srcUrl;
    });
    aerialUrlCache[cacheKey] = promise;
    return promise;
  }

  function normalizeAerialRotation(value) {
    var parsed = Number.parseFloat(String(value || 0));
    if (!Number.isFinite(parsed)) {
      return 0;
    }
    return ((parsed % 360) + 360) % 360;
  }

  function normalizeLatLngPair(value) {
    if (!Array.isArray(value) || value.length < 2 || !window.L) {
      return null;
    }
    var lat = Number.parseFloat(String(value[0]));
    var lng = Number.parseFloat(String(value[1]));
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
      return null;
    }
    return L.latLng(lat, lng);
  }

  function normalizeAerialAnchors(value) {
    if (!Array.isArray(value) || value.length !== 3) {
      return null;
    }
    var anchors = value.map(normalizeLatLngPair);
    return anchors.every(Boolean) ? anchors : null;
  }

  function aerialAnchorGeometry(map, anchors, opts) {
    if (!map || !anchors || anchors.length !== 3 || !window.L) {
      return null;
    }
    var hasAnimationTarget =
      opts &&
      opts.toZoom !== undefined &&
      opts.toCenter !== undefined &&
      typeof map._latLngToNewLayerPoint === "function";
    var project = hasAnimationTarget
      ? function (latLng) { return map._latLngToNewLayerPoint(latLng, opts.toZoom, opts.toCenter); }
      : function (latLng) { return map.latLngToLayerPoint(latLng); };
    var topLeft = project(anchors[0]);
    var topRight = project(anchors[1]);
    var bottomLeft = project(anchors[2]);
    var bottomRight = L.point(
      topRight.x + bottomLeft.x - topLeft.x,
      topRight.y + bottomLeft.y - topLeft.y
    );
    var points = [topLeft, topRight, bottomLeft, bottomRight];
    var minX = Math.min.apply(null, points.map(function (point) { return point.x; }));
    var minY = Math.min.apply(null, points.map(function (point) { return point.y; }));
    var maxX = Math.max.apply(null, points.map(function (point) { return point.x; }));
    var maxY = Math.max.apply(null, points.map(function (point) { return point.y; }));
    var width = Math.max(1, maxX - minX);
    var height = Math.max(1, maxY - minY);
    var northWest = map.layerPointToLatLng(L.point(minX, minY));
    var southEast = map.layerPointToLatLng(L.point(maxX, maxY));
    return {
      bounds: L.latLngBounds(southEast, northWest),
      translate: L.point(minX, minY),
      width: width,
      height: height,
      matrix: {
        a: (topRight.x - topLeft.x) / width,
        b: (topRight.y - topLeft.y) / width,
        c: (bottomLeft.x - topLeft.x) / height,
        d: (bottomLeft.y - topLeft.y) / height,
        e: topLeft.x - minX,
        f: topLeft.y - minY,
      },
    };
  }

  function applyAerialRotation(image, degrees) {
    if (!image) {
      return;
    }
    var baseTransform = (image.style.transform || "")
      .replace(/\s*rotate\([^)]+\)/g, "")
      .trim();
    image.style.transformOrigin = "center center";
    image.style.transform = (baseTransform + " rotate(" + degrees + "deg)").trim();
  }

  function applyAerialAffineOverlay(map, overlay, anchors, opts) {
    var geometry = aerialAnchorGeometry(map, anchors, opts);
    if (!geometry || !overlay || !overlay.getElement) {
      return;
    }
    var isAnimationFrame = opts && opts.toZoom !== undefined && opts.toCenter !== undefined;
    if (!isAnimationFrame && overlay.setBounds) {
      overlay.setBounds(geometry.bounds);
    }
    var image = overlay.getElement();
    image.style.width = geometry.width + "px";
    image.style.height = geometry.height + "px";
    image.style.transformOrigin = "0 0";
    image.style.transform = [
      "translate3d(" + geometry.translate.x + "px, " + geometry.translate.y + "px, 0px)",
      "matrix(" +
        geometry.matrix.a + ", " +
        geometry.matrix.b + ", " +
        geometry.matrix.c + ", " +
        geometry.matrix.d + ", " +
        geometry.matrix.e + ", " +
        geometry.matrix.f +
      ")",
    ].join(" ");
  }

  function aerialBoundsFromPlacement(map, aerial, anchors) {
    var bounds = aerial && aerial.bounds;
    if (anchors) {
      var geometry = aerialAnchorGeometry(map, anchors);
      if (geometry && geometry.bounds) {
        return geometry.bounds;
      }
    }
    if (Array.isArray(bounds) && bounds.length === 2) {
      return bounds;
    }
    return null;
  }

  function showAerialSpinner(map) {
    if (!map || !map.getContainer) return null;
    var container = map.getContainer();
    var node = document.createElement("div");
    node.className = "aerial-spinner";
    node.innerHTML = '<span class="aerial-spinner__ring"></span>' +
      '<span class="aerial-spinner__label">Cargando mapa aéreo…</span>';
    container.appendChild(node);
    return node;
  }

  function removeAerialSpinner(node) {
    if (node && node.parentNode) {
      node.parentNode.removeChild(node);
    }
  }

  function addAerialOverlay(map, aerial, opts) {
    var options = opts || {};
    if (!map || !window.L || !aerial) {
      return null;
    }
    var imageUrl = typeof aerial === "string"
      ? aerial
      : (aerial.image_url || aerial.imageUrl || aerial.url || "");
    var anchors = typeof aerial === "string" ? null : normalizeAerialAnchors(aerial.anchors);
    var overlayBounds = typeof aerial === "string" ? null : aerialBoundsFromPlacement(map, aerial, anchors);
    if (!imageUrl || !overlayBounds) {
      return null;
    }

    var rotation = typeof aerial === "string" ? 0 : normalizeAerialRotation(aerial.rotation);
    // Arranca oculta y muestra un spinner: evita ver el ortomosaico cargando a medias.
    var targetOpacity = typeof options.opacity === "number" ? options.opacity : 1;
    var overlay = L.imageOverlay(imageUrl, overlayBounds, {
      opacity: 0,
      interactive: false,
      className: options.className || "aerial-overlay-img",
    }).addTo(map);
    var removed = false;
    var spinner = options.spinner === false ? null : showAerialSpinner(map);

    function reveal() {
      if (removed) return;
      overlay.setOpacity(targetOpacity);
      if (spinner) {
        removeAerialSpinner(spinner);
        spinner = null;
      }
    }

    function refresh(refreshOpts) {
      if (anchors) {
        applyAerialAffineOverlay(map, overlay, anchors, refreshOpts);
        return;
      }
      applyAerialRotation(overlay.getElement(), rotation);
    }

    function onZoomAnim(event) {
      refresh({ toZoom: event.zoom, toCenter: event.center });
    }

    function onViewChanged() {
      refresh();
    }

    refresh();
    overlay.once("load", function () { refresh(); reveal(); });
    overlay.once("error", function () { reveal(); });
    // Si la imagen ya estaba en caché, "load" pudo no dispararse: revela por seguridad.
    var revealFallback = setTimeout(reveal, 6000);
    overlay.once("load", function () { clearTimeout(revealFallback); });
    if (anchors) {
      map.on("zoomanim", onZoomAnim);
      map.on("zoomend viewreset moveend", onViewChanged);
    }

    if (options.transparent !== false && typeof aerialTransparentUrl === "function") {
      aerialTransparentUrl(imageUrl).then(function (processedUrl) {
        if (removed || !processedUrl || processedUrl === imageUrl) {
          return;
        }
        overlay.setUrl(processedUrl);
        overlay.once("load", function () { refresh(); });
      });
    }

    return {
      overlay: overlay,
      bounds: overlay.getBounds ? overlay.getBounds() : L.latLngBounds(overlayBounds),
      anchors: anchors,
      refresh: refresh,
      remove: function () {
        removed = true;
        if (spinner) {
          removeAerialSpinner(spinner);
          spinner = null;
        }
        if (anchors) {
          map.off("zoomanim", onZoomAnim);
          map.off("zoomend viewreset moveend", onViewChanged);
        }
        if (map.hasLayer && map.hasLayer(overlay)) {
          map.removeLayer(overlay);
        }
      },
    };
  }

  function ensureToastHost() {
    var host = document.getElementById("mifinca-toast-host");
    if (host) return host;
    host = document.createElement("div");
    host.id = "mifinca-toast-host";
    host.className = "mifinca-toast-host";
    document.body.appendChild(host);
    return host;
  }

  function showToast(opts) {
    var options = opts || {};
    var host = ensureToastHost();
    var node = document.createElement("div");
    node.className = "mifinca-toast mifinca-toast--" + (options.kind || "info");
    var spinner = document.createElement("span");
    spinner.className = "mifinca-toast__spinner";
    if (!options.spinner) spinner.style.display = "none";
    var text = document.createElement("span");
    text.className = "mifinca-toast__text";
    text.textContent = options.message || "";
    node.appendChild(spinner);
    node.appendChild(text);
    host.appendChild(node);

    var dismissTimer = null;
    function clearTimer() {
      if (dismissTimer) { clearTimeout(dismissTimer); dismissTimer = null; }
    }
    function dismiss() {
      clearTimer();
      node.classList.add("mifinca-toast--leaving");
      setTimeout(function () {
        if (node.parentNode) node.parentNode.removeChild(node);
      }, 220);
    }
    function update(next) {
      var n = next || {};
      if (typeof n.message === "string") text.textContent = n.message;
      if (typeof n.kind === "string") {
        node.className = "mifinca-toast mifinca-toast--" + n.kind;
      }
      if (typeof n.spinner === "boolean") {
        spinner.style.display = n.spinner ? "" : "none";
      }
      if (typeof n.duration === "number" && n.duration > 0) {
        clearTimer();
        dismissTimer = setTimeout(dismiss, n.duration);
      }
    }
    if (typeof options.duration === "number" && options.duration > 0) {
      dismissTimer = setTimeout(dismiss, options.duration);
    }
    requestAnimationFrame(function () { node.classList.add("mifinca-toast--in"); });
    return { update: update, dismiss: dismiss };
  }

  function initKebabMenus(root) {
    var scope = root || document;
    var menus = scope.querySelectorAll("[data-kebab]:not([data-kebab-init])");
    Array.prototype.forEach.call(menus, function (menu) {
      var trigger = menu.querySelector("[data-kebab-trigger]");
      var panel = menu.querySelector("[data-kebab-panel]");
      if (!trigger || !panel) return;
      menu.setAttribute("data-kebab-init", "1");
      trigger.addEventListener("click", function (e) {
        e.stopPropagation();
        var isOpen = !panel.hidden;
        document.querySelectorAll("[data-kebab-panel]").forEach(function (p) {
          if (p !== panel) {
            p.hidden = true;
            var t = p.closest("[data-kebab]")
              ? p.closest("[data-kebab]").querySelector("[data-kebab-trigger]")
              : null;
            if (t) t.setAttribute("aria-expanded", "false");
          }
        });
        panel.hidden = isOpen;
        trigger.setAttribute("aria-expanded", isOpen ? "false" : "true");
      });
      panel.addEventListener("click", function (e) {
        // Items inside trigger form submits or links; do not close immediately
        // for forms (they navigate). For buttons (e.g. Bitácora), close after click.
        var target = e.target.closest("[role='menuitem']");
        if (!target) return;
        if (target.tagName === "BUTTON" && target.type !== "submit") {
          panel.hidden = true;
          trigger.setAttribute("aria-expanded", "false");
        }
      });
    });
  }

  document.addEventListener("click", function (e) {
    if (!e.target.closest("[data-kebab]")) {
      document.querySelectorAll("[data-kebab-panel]").forEach(function (p) {
        p.hidden = true;
        var t = p.closest("[data-kebab]")
          ? p.closest("[data-kebab]").querySelector("[data-kebab-trigger]")
          : null;
        if (t) t.setAttribute("aria-expanded", "false");
      });
    }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      document.querySelectorAll("[data-kebab-panel]").forEach(function (p) {
        if (!p.hidden) {
          p.hidden = true;
          var t = p.closest("[data-kebab]")
            ? p.closest("[data-kebab]").querySelector("[data-kebab-trigger]")
            : null;
          if (t) t.setAttribute("aria-expanded", "false");
        }
      });
    }
  });
  document.addEventListener("DOMContentLoaded", function () { initKebabMenus(); });

  // Spinner automático al enviar un formulario marcado con data-submit-loading.
  // El texto del atributo (o "Guardando...") se muestra junto al spinner.
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || form.tagName !== "FORM") return;
    if (!form.hasAttribute("data-submit-loading")) return;
    if (event.defaultPrevented) return;
    var btn = form.querySelector('button[type="submit"], input[type="submit"]');
    if (!btn || btn.classList.contains("is-loading")) return;
    var label = form.getAttribute("data-submit-loading") || "Guardando...";
    btn.classList.add("is-loading");
    if (btn.tagName === "BUTTON") {
      btn.innerHTML = '<span class="btn-inline-spinner"></span>' + label;
    } else {
      btn.value = label;
    }
  });

  return {
    getCookie: getCookie,
    toRadians: toRadians,
    haversineDistance: haversineDistance,
    parseNumber: parseNumber,
    escapeHtml: escapeHtml,
    aerialTransparentUrl: aerialTransparentUrl,
    addAerialOverlay: addAerialOverlay,
    normalizeAerialAnchors: normalizeAerialAnchors,
    showToast: showToast,
    initKebabMenus: initKebabMenus,
  };
})();
