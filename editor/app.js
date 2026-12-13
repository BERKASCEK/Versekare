const $ = (id) => document.getElementById(id);

const FIT_MODES = ["cover", "contain"];
const LABELS = { cover: "Full Screen", contain: "Fit" };

const state = {
  photos: [],
  filter: "all",
  query: "",
  selected: new Set(),
  current: null,
};

const els = {
  summary: $("summary"),
  search: $("search"),
  filters: $("filters"),
  selectAll: $("selectAll"),
  bulkBar: $("bulkBar"),
  selectedCount: $("selectedCount"),
  clearSelection: $("clearSelection"),
  grid: $("grid"),
  empty: $("empty"),
  toast: $("toast"),
  modal: $("modal"),
  modalTitle: $("modalTitle"),
  closeModal: $("closeModal"),
  coverPreview: $("coverPreview"),
  containPreview: $("containPreview"),
  containBlur: $("containBlur"),
  modalFoot: document.querySelector(".modal-foot"),
};

let toastTimer = null;

function normalizeFit(value) {
  const text = String(value || "").trim().toLowerCase();
  return text === "contain" ? "contain" : "cover";
}

function fold(value) {
  return String(value || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/ı/g, "i");
}

function photoUrl(photo) {
  return `/photos/${photo.id}`;
}

function photoText(photo) {
  return [
    photo.name,
    photo.caption,
    photo.description,
    photo.place,
    photo.time_of_day,
    photo.weather,
    photo.setting,
    ...(photo.tags || []),
    ...(photo.lyric_hooks || []),
    ...(photo.subjects || []),
  ].join(" ");
}

function visiblePhotos() {
  const query = fold(state.query.trim());
  return state.photos.filter((photo) => {
    const fit = normalizeFit(photo.fit);
    if (state.filter !== "all" && fit !== state.filter) return false;
    return !query || fold(photoText(photo)).includes(query);
  });
}

function toast(message, isError = false) {
  els.toast.textContent = message;
  els.toast.classList.toggle("error", isError);
  els.toast.classList.remove("hidden");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => els.toast.classList.add("hidden"), 2400);
}

function updateSummary() {
  const counts = { all: state.photos.length, cover: 0, contain: 0 };
  for (const photo of state.photos) counts[normalizeFit(photo.fit)] += 1;
  els.summary.querySelector('[data-count="all"]').textContent = `${counts.all} photos`;
  els.summary.querySelector('[data-count="cover"]').textContent = `${counts.cover} full screen`;
  els.summary.querySelector('[data-count="contain"]').textContent = `${counts.contain} fit`;
}

function updateBulkBar() {
  const count = state.selected.size;
  els.selectedCount.textContent = `${count} selected`;
  els.bulkBar.classList.toggle("hidden", count === 0);
  const visible = visiblePhotos();
  els.selectAll.checked =
    visible.length > 0 && visible.every((photo) => state.selected.has(photo.id));
}

function setFilter(filter) {
  state.filter = filter;
  els.filters.querySelectorAll("button").forEach((button) => {
    button.classList.toggle("active", button.dataset.filter === filter);
  });
  render();
}

function setSelected(id, selected) {
  if (selected) state.selected.add(id);
  else state.selected.delete(id);
  updateBulkBar();
}

function card(photo) {
  const fit = normalizeFit(photo.fit);
  const el = document.createElement("article");
  el.className = "card";
  el.dataset.id = String(photo.id);
  el.dataset.fit = fit;

  const pick = document.createElement("label");
  pick.className = "pick";
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.checked = state.selected.has(photo.id);
  checkbox.addEventListener("change", () => setSelected(photo.id, checkbox.checked));
  pick.append(checkbox);

  const thumb = document.createElement("button");
  thumb.type = "button";
  thumb.className = "thumb";
  thumb.title = "Compare";
  const image = document.createElement("img");
  image.loading = "lazy";
  image.decoding = "async";
  image.src = photoUrl(photo);
  image.alt = photo.caption || photo.name || `Photo ${photo.id}`;
  const badge = document.createElement("span");
  badge.className = "badge";
  badge.textContent = LABELS[fit];
  thumb.append(image, badge);
  thumb.addEventListener("click", () => openCompare(photo));

  const body = document.createElement("div");
  body.className = "card-body";
  const title = document.createElement("h3");
  title.textContent = photo.caption || photo.name || `Photo ${photo.id}`;
  const meta = document.createElement("p");
  meta.textContent =
    [photo.place, photo.time_of_day, photo.weather]
      .filter((value) => value && value !== "unknown" && value !== "belirsiz")
      .join(" · ") || photo.name || "";
  body.append(title, meta);

  const modes = document.createElement("div");
  modes.className = "modes";
  modes.setAttribute("role", "group");
  modes.setAttribute("aria-label", "Fit mode");
  for (const mode of FIT_MODES) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.fit = mode;
    button.textContent = LABELS[mode];
    button.setAttribute("aria-pressed", String(fit === mode));
    button.addEventListener("click", () => saveFit(photo.id, mode));
    modes.append(button);
  }

  const compare = document.createElement("button");
  compare.type = "button";
  compare.className = "compare-btn";
  compare.textContent = "Compare";
  compare.addEventListener("click", () => openCompare(photo));

  el.append(pick, thumb, body, modes, compare);
  return el;
}

function render() {
  updateSummary();
  updateBulkBar();
  els.filters.querySelectorAll("button").forEach((button) => {
    button.classList.toggle("active", button.dataset.filter === state.filter);
  });
  const photos = visiblePhotos();
  els.grid.replaceChildren(...photos.map(card));
  els.empty.classList.toggle("hidden", photos.length > 0);
}

async function saveFit(id, fit, options = {}) {
  const photo = state.photos.find((item) => item.id === id);
  if (!photo) return;
  const previous = normalizeFit(photo.fit);
  const next = normalizeFit(fit);
  if (previous === next) {
    if (options.close) closeCompare();
    return;
  }

  photo.fit = next;
  render();
  if (state.current && state.current.id === id) updateCompareSelection();

  try {
    const response = await fetch(`/api/photos/${id}/fit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fit: next }),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    toast(`${LABELS[next]} saved`);
    if (options.close) closeCompare();
  } catch (error) {
    photo.fit = previous;
    render();
    toast(`Could not save: ${error.message}`, true);
  }
}

async function applyBulk(fit) {
  const ids = [...state.selected];
  if (!ids.length) return;
  const previous = new Map(
    ids.map((id) => [id, normalizeFit(state.photos.find((p) => p.id === id)?.fit)])
  );
  for (const id of ids) {
    const photo = state.photos.find((item) => item.id === id);
    if (photo) photo.fit = fit;
  }
  render();

  try {
    const response = await fetch("/api/photos/fit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids, fit }),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    toast(`${ids.length} photos set to ${LABELS[fit]}`);
    state.selected.clear();
    render();
  } catch (error) {
    for (const [id, value] of previous) {
      const photo = state.photos.find((item) => item.id === id);
      if (photo) photo.fit = value;
    }
    render();
    toast(`Bulk save failed: ${error.message}`, true);
  }
}

function updateCompareSelection() {
  const fit = state.current ? normalizeFit(state.current.fit) : null;
  els.modalFoot.querySelectorAll("button").forEach((button) => {
    button.classList.toggle("current", button.dataset.choose === fit);
  });
}

function openCompare(photo) {
  state.current = photo;
  els.modalTitle.textContent = photo.caption || photo.name || `Photo ${photo.id}`;
  const url = photoUrl(photo);
  els.coverPreview.src = url;
  els.containPreview.src = url;
  els.containBlur.style.backgroundImage = `url("${url}")`;
  updateCompareSelection();
  els.modal.classList.remove("hidden");
  document.body.style.overflow = "hidden";
}

function closeCompare() {
  els.modal.classList.add("hidden");
  document.body.style.overflow = "";
  state.current = null;
}

async function load() {
  try {
    const response = await fetch("/api/photos", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    state.photos = (data.photos || []).map((photo) => ({
      ...photo,
      fit: normalizeFit(photo.fit),
    }));
    render();
  } catch (error) {
    toast(`Could not load photos: ${error.message}`, true);
  }
}

els.search.addEventListener("input", () => {
  state.query = els.search.value;
  render();
});

els.filters.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-filter]");
  if (button) setFilter(button.dataset.filter);
});

els.selectAll.addEventListener("change", () => {
  const visible = visiblePhotos();
  if (els.selectAll.checked) visible.forEach((photo) => state.selected.add(photo.id));
  else visible.forEach((photo) => state.selected.delete(photo.id));
  render();
});

els.bulkBar.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-bulk]");
  if (button) applyBulk(button.dataset.bulk);
});

els.clearSelection.addEventListener("click", () => {
  state.selected.clear();
  render();
});

els.closeModal.addEventListener("click", closeCompare);
els.modal.addEventListener("click", (event) => {
  if (event.target === els.modal) closeCompare();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !els.modal.classList.contains("hidden")) closeCompare();
});

els.modalFoot.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-choose]");
  if (button && state.current) saveFit(state.current.id, button.dataset.choose, { close: true });
});

load();