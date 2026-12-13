"use strict";

const $ = (id) => document.getElementById(id);

const els = {
  idle: $("idle"),
  player: $("player"),
  meta: $("meta"),
  linePrev: $("linePrev"),
  lineCur: $("lineCur"),
  lineText: $("lineText"),
  lineNext: $("lineNext"),
  title: $("title"),
  artist: $("artist"),
  bar: $("bar"),
  pos: $("pos"),
  dur: $("dur"),
  clock: $("clock"),
  conn: $("conn"),
  badge: $("badge"),
  photoLayer: $("photoLayer"),
  photoBlur: $("photoBlur"),
  photoA: $("photoA"),
  photoB: $("photoB"),
  photoNote: $("photoNote"),
  photoCaption: $("photoCaption"),
  photoMeta: $("photoMeta"),
  cover: $("cover"),
  coverImg: $("coverImg"),
  peakGlow: $("peakGlow"),
};

const WS_URL = (() => {
  const params = new URLSearchParams(location.search);
  return params.get("ws") || "ws://127.0.0.1:8765/ws";
})();

const STATE_URL = (() => {
  const params = new URLSearchParams(location.search);
  const explicit = params.get("state");
  if (explicit) return explicit;
  return WS_URL.replace(/^ws/, "http").replace(/\/ws$/, "/api/state");
})();

let socket = null;
let retryDelay = 400;
let pollTimer = null;
let lineText = "";
let currentPhotoId = null;
let currentPhoto = null;
let currentFit = null;
let frontPhoto = null;
let coverId = null;

const API_ORIGIN = (() => {
  try {
    const url = new URL(WS_URL);
    const scheme = url.protocol === "wss:" ? "https:" : "http:";
    return `${scheme}//${url.host}`;
  } catch (error) {
    return "http://127.0.0.1:8765";
  }
})();

function setConnected(on) {
  els.conn.classList.toggle("on", on);
  els.conn.title = on ? "connected to server" : "cannot connect to server";
}

function sendClient(message) {
  if (!socket || socket.readyState !== WebSocket.OPEN) return;
  try {
    socket.send(JSON.stringify(message));
  } catch (error) {
    /* bağlantı kapanmışsa yoksay */
  }
}

function connect() {
  try {
    socket = new WebSocket(WS_URL);
  } catch (error) {
    scheduleReconnect();
    return;
  }

  socket.addEventListener("open", () => {
    setConnected(true);
    retryDelay = 400;
    stopPolling();
    sendClient({
      type: "hello",
      hasPeak: typeof flashPeak === "function",
      version: "5",
      href: location.href,
    });
  });

  socket.addEventListener("message", (event) => {
    try {
      const data = JSON.parse(event.data);
      if (data && data.type === "peak") {
        flashPeak(data);
        return;
      }
      if (data && data.type === "peak_end") {
        endPeak(data);
        return;
      }
      render(data);
    } catch (error) {
      /* bozuk mesajı yut */
    }
  });

  socket.addEventListener("close", () => {
    setConnected(false);
    clearPeak();
    startPolling();
    scheduleReconnect();
  });

  socket.addEventListener("error", () => {
    try {
      socket.close();
    } catch (error) {
      /* yoksay */
    }
  });
}

function scheduleReconnect() {
  const delay = retryDelay;
  retryDelay = Math.min(8000, retryDelay * 1.7);
  window.setTimeout(connect, delay);
}

function startPolling() {
  if (pollTimer !== null) return;
  pollTimer = window.setInterval(async () => {
    try {
      const response = await fetch(STATE_URL, { cache: "no-store" });
      if (response.ok) {
        render(await response.json());
        setConnected(true);
      }
    } catch (error) {
      setConnected(false);
    }
  }, 700);
}

function stopPolling() {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
}

function fmt(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

function applyPalette(mood) {
  if (!mood || !Array.isArray(mood.palette) || mood.palette.length < 3) return;
  const root = document.documentElement.style;
  root.setProperty("--c1", mood.palette[0]);
  root.setProperty("--c2", mood.palette[1]);
  root.setProperty("--c3", mood.palette[2]);
}

function updateLines(line, previous, next) {
  els.linePrev.textContent = previous || "";
  els.lineNext.textContent = next || "";

  let text = "";
  if (line && line.text) {
    text = line.text;
  } else if (line) {
    text = "♪";
  }

  if (text === lineText) return;
  lineText = text;
  els.lineText.textContent = text;
  els.lineCur.classList.remove("anim");
  void els.lineCur.offsetWidth;
  els.lineCur.classList.add("anim");
}

let peakTimer = null;
let peakCleanupTimer = null;
let peakStartedAt = 0;
const PEAK_MIN_MS = 1200;
const PEAK_FADE_MS = 600;

function setPeakColors(payload) {
  const palette = payload && Array.isArray(payload.palette) ? payload.palette : [];
  const fallback = payload && Array.isArray(payload.fallback) ? payload.fallback : [];
  const idle =
    !document.body.classList.contains("playing") &&
    !document.body.classList.contains("paused");
  const root = document.documentElement.style;
  root.setProperty(
    "--peak-a",
    idle ? fallback[0] || "#ff7a45" : palette[1] || fallback[0] || "#ff7a45"
  );
  root.setProperty(
    "--peak-b",
    idle
      ? fallback[1] || "#ff3b30"
      : palette[2] || palette[0] || fallback[1] || "#ff3b30"
  );
}

function flashPeak(payload) {
  const el = els.lineText;
  if (!el) return;
  setPeakColors(payload);
  if (peakTimer !== null) window.clearTimeout(peakTimer);
  if (peakCleanupTimer !== null) window.clearTimeout(peakCleanupTimer);
  peakTimer = null;
  peakCleanupTimer = null;

  el.classList.remove("peak-active", "peak-out");
  void el.offsetWidth;
  el.classList.add("peak-active");
  peakStartedAt = performance.now();
  const glow = els.peakGlow;
  if (glow) {
    glow.classList.remove("closing");
    glow.classList.remove("on");
    void glow.offsetWidth;
    glow.classList.add("on");
  }
  sendClient({
    type: "peak_ack",
    at: payload && payload.at,
    state: "start",
    line: el.className,
    anim: getComputedStyle(el).animationName,
    duration: getComputedStyle(el).animationDuration,
    glow: glow ? glow.className : "",
    glowAnim: glow ? getComputedStyle(glow).animationName : "",
    visibility: document.visibilityState,
  });

  // Tekrar çalımda aralık süresi bilinir; canlıda kapanış mesajı beklenir.
  if (payload && Number(payload.duration) > 0) {
    const hold = Math.max(PEAK_MIN_MS, Number(payload.duration) * 1000);
    peakTimer = window.setTimeout(() => endPeak(payload), hold);
  }
}

function endPeak(payload) {
  const el = els.lineText;
  if (!el) return;
  if (peakTimer !== null) {
    window.clearTimeout(peakTimer);
    peakTimer = null;
  }
  if (!el.classList.contains("peak-active") && !el.classList.contains("peak-out")) {
    return;
  }
  // Canlı kapanış çok erken gelirse efekt en az PEAK_MIN_MS görünsün.
  const elapsed = performance.now() - peakStartedAt;
  if (el.classList.contains("peak-active") && elapsed < PEAK_MIN_MS) {
    peakTimer = window.setTimeout(() => endPeak(payload), PEAK_MIN_MS - elapsed);
    return;
  }
  el.classList.remove("peak-active");
  el.classList.add("peak-out");
  const glow = els.peakGlow;
  if (glow) {
    glow.classList.remove("on");
    glow.classList.add("closing");
  }
  if (peakCleanupTimer !== null) window.clearTimeout(peakCleanupTimer);
  peakCleanupTimer = window.setTimeout(() => {
    el.classList.remove("peak-out");
    if (glow) glow.classList.remove("closing");
    peakCleanupTimer = null;
  }, PEAK_FADE_MS);
}

function clearPeak() {
  if (peakTimer !== null) {
    window.clearTimeout(peakTimer);
    peakTimer = null;
  }
  if (peakCleanupTimer !== null) {
    window.clearTimeout(peakCleanupTimer);
    peakCleanupTimer = null;
  }
  peakStartedAt = 0;
  const el = els.lineText;
  if (el) el.classList.remove("peak-active", "peak-out");
  const glow = els.peakGlow;
  if (glow) glow.classList.remove("on", "closing");
}

function updateProgress(track) {
  const position = Number(track.position) || 0;
  const duration = Number(track.duration) || 0;
  const ratio = duration > 0 ? Math.max(0, Math.min(1, position / duration)) : 0;
  els.bar.style.transform = `scaleX(${ratio})`;
  els.pos.textContent = fmt(position);
  els.dur.textContent = fmt(duration);
}

function updateBadge(track, lyrics) {
  els.badge.classList.toggle("muted", !track.playing);
  if (!track.playing) {
    els.badge.textContent = "paused";
    return;
  }
  const status = lyrics && lyrics.status;
  if (status === "loading") {
    els.badge.textContent = "finding lyrics";
  } else if (status === "plain") {
    els.badge.textContent = "plain lyrics";
  } else if (status === "none") {
    els.badge.textContent = "no lyrics";
  } else if (status === "error") {
    els.badge.textContent = "offline";
  } else {
    els.badge.textContent = "live";
  }
}

function photoSrc(photo) {
  if (!photo || !photo.url) return "";
  return /^https?:\/\//.test(photo.url) ? photo.url : API_ORIGIN + photo.url;
}

function setCover(photo) {
  if (!photo || !photo.id) {
    els.coverImg.classList.remove("on");
    els.cover.classList.remove("has-img");
    coverId = null;
    return;
  }
  if (coverId === photo.id) return;
  coverId = photo.id;
  els.coverImg.onload = () => {
    els.coverImg.classList.add("on");
    els.cover.classList.add("has-img");
  };
  els.coverImg.onerror = () => {
    els.coverImg.classList.remove("on");
    els.cover.classList.remove("has-img");
  };
  els.coverImg.src = photoSrc(photo);
}

function resolveFit(photo) {
  return String((photo && photo.fit) || "cover").toLowerCase() === "contain"
    ? "contain"
    : "cover";
}

function applyFit(photo) {
  const fit = resolveFit(photo);
  currentFit = fit;
  els.photoLayer.classList.toggle("contain", fit === "contain");
  els.photoBlur.classList.toggle("on", fit === "contain");
  els.photoBlur.style.backgroundImage = `url("${photoSrc(photo)}")`;
}

function showPhoto(photo) {
  if (!photo || !photo.id) {
    hidePhoto();
    return;
  }

  currentPhoto = photo;
  els.photoCaption.textContent = photo.caption || "";
  els.photoMeta.textContent = photo.meta || "";
  els.photoMeta.classList.toggle("hidden", !photo.meta);
  els.photoNote.classList.toggle("hidden", !photo.caption && !photo.meta);
  setCover(photo);

  if (currentPhotoId === photo.id) {
    if (frontPhoto) applyFit(photo);
    return;
  }
  currentPhotoId = photo.id;

  const target = frontPhoto === els.photoA ? els.photoB : els.photoA;
  const loader = new Image();
  loader.decoding = "async";
  loader.onload = () => {
    if (currentPhotoId !== photo.id) return;
    target.src = loader.src;
    applyFit(photo);
    target.classList.add("active");
    if (frontPhoto && frontPhoto !== target) frontPhoto.classList.remove("active");
    frontPhoto = target;
    els.photoLayer.classList.add("on");
    document.body.classList.add("has-photo");
  };
  loader.onerror = () => {
    /* görsel yüklenemedi; akış devam etsin */
  };
  loader.src = photoSrc(photo);
}

function hidePhoto() {
  if (currentPhotoId === null) return;
  currentPhotoId = null;
  currentPhoto = null;
  currentFit = null;
  if (frontPhoto) {
    frontPhoto.classList.remove("active");
    frontPhoto = null;
  }
  els.photoLayer.classList.remove("on", "contain");
  els.photoBlur.classList.remove("on");
  els.photoBlur.style.backgroundImage = "";
  document.body.classList.remove("has-photo");
  els.photoNote.classList.add("hidden");
  els.photoCaption.textContent = "";
  els.photoMeta.textContent = "";
  setCover(null);
}

function render(state) {
  const track = state && state.track;
  const playing = Boolean(track && track.playing);

  document.body.classList.toggle("playing", playing);
  document.body.classList.toggle("paused", Boolean(track) && !playing);

  if (!track) {
    els.idle.classList.remove("hidden");
    els.player.classList.add("hidden");
    els.meta.classList.add("hidden");
    lineText = "";
    els.lineText.textContent = "";
    clearPeak();
    els.linePrev.textContent = "";
    els.lineNext.textContent = "";
    hidePhoto();
    return;
  }

  els.idle.classList.add("hidden");
  els.player.classList.remove("hidden");
  els.meta.classList.remove("hidden");

  els.title.textContent = track.title || "";
  els.artist.textContent = track.artist || "";
  document.title = track.title ? `${track.title} — ${track.artist}` : "Versekare";

  applyPalette(state.mood);
  updateLines(state.line, state.prev, state.next);
  updateProgress(track);
  updateBadge(track, state.lyrics);
  showPhoto(state.photo);
}

function tickClock() {
  const now = new Date();
  els.clock.textContent = now.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

tickClock();
window.setInterval(tickClock, 1000);
connect();
