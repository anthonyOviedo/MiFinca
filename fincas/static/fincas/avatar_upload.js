function initAvatarUpload() {
  const input = document.getElementById("id_avatar");
  const clearBox = document.getElementById("id_avatar_clear");
  const preview = document.querySelector("[data-avatar-preview]");
  const filename = document.querySelector("[data-avatar-filename]");
  if (!input || !preview) {
    return;
  }

  const initialSrc = preview.dataset.initialSrc || "";

  preview.addEventListener("click", () => {
    input.click();
  });

  preview.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      input.click();
    }
  });

  function setPlaceholder() {
    preview.innerHTML = "<span class=\"avatar-placeholder\">Sin foto</span>";
  }

  function setImage(src) {
    preview.innerHTML = `<img src="${src}" alt="Avatar">`;
  }

  function updateFilename(text) {
    if (filename) {
      filename.textContent = text;
    }
  }

  if (!initialSrc) {
    setPlaceholder();
  }

  input.addEventListener("change", () => {
    const file = input.files && input.files[0];
    if (!file) {
      updateFilename("Ningun archivo seleccionado");
      if (initialSrc) {
        setImage(initialSrc);
      } else {
        setPlaceholder();
      }
      return;
    }
    if (clearBox) {
      clearBox.checked = false;
    }
    updateFilename(file.name);
    if (file.type && !file.type.startsWith("image/")) {
      setPlaceholder();
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setImage(reader.result);
      }
    };
    reader.readAsDataURL(file);
  });

  if (clearBox) {
    clearBox.addEventListener("change", () => {
      if (!clearBox.checked) {
        if (initialSrc) {
          setImage(initialSrc);
        } else {
          setPlaceholder();
        }
        return;
      }
      input.value = "";
      updateFilename("Ningun archivo seleccionado");
      setPlaceholder();
    });
  }
}

document.addEventListener("DOMContentLoaded", initAvatarUpload);
