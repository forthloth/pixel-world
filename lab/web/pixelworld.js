// The two PixelWorld treatments share a single frame-indexed video.
const $ = selector => document.querySelector(selector);
const fps = 24;
const video = $("#replay");
const scrub = $("#scrub");
const play = $("#play");
const marks = [...document.querySelectorAll(".marks a")];
const panels = [...document.querySelectorAll("canvas")].map(canvas => canvas.getContext("2d"));
const frameLink = () => /^#frame-(\d+)$/.exec(location.hash)?.[1];
const clamp = frame => Math.max(0, Math.min(Number(scrub.max), frame));
let frame = clamp(Number(frameLink() ?? 60));
let poster = frameLink() === undefined;
let track, anchors;

function annotate(ctx, hand, target, color) {
  const [x, y] = hand;
  const [tx, ty] = target;
  ctx.save();
  ctx.scale(720 / 1152, 450 / 720);
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(tx, ty);
  ctx.lineWidth = 6;
  ctx.strokeStyle = "#13211dd9";
  ctx.stroke();
  ctx.lineWidth = 3;
  ctx.strokeStyle = color;
  ctx.stroke();
  for (const [px, py, fill] of [[x, y, "white"], [tx, ty, color]]) {
    ctx.beginPath();
    ctx.arc(px, py, 7, 0, 2 * Math.PI);
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.strokeStyle = "#172420";
    ctx.stroke();
  }
  ctx.restore();
}

function paint(index) {
  if (video.readyState < 2 || video.seeking || !track) return;
  frame = clamp(index);
  const pose = track[frame];
  const points = anchors[frame];
  for (const [i, key] of ["normal", "fixed"].entries()) {
    const ctx = panels[i];
    ctx.drawImage(video, i * 720, 0, 720, 450, 0, 0, 720, 450);
    if ($("#overlay").checked) {
      points[key].forEach((hand, j) => annotate(ctx, hand, points.goal[j], i ? "#ffae6c" : "#6affc8"));
    }
    $("#" + key).value = pose[key].map(v => v.toFixed(2)).join(" / ");
  }
  scrub.value = frame;
  $("#clock").textContent = `F${String(frame).padStart(3, "0")} · ${(frame / fps).toFixed(3)} s`;
  $("#center").textContent = `(${pose.center.map(v => v.toFixed(2)).join(", ")})`;
  for (const mark of marks) {
    if (mark.hash === `#frame-${frame}`) mark.setAttribute("aria-current", "true");
    else mark.removeAttribute("aria-current");
  }
}

function seek(index) {
  video.pause();
  frame = clamp(index);
  scrub.value = frame;
  // Avoid rounding onto the previous presentation timestamp at frame boundaries.
  video.currentTime = frame / fps + 0.002;
}

function jump(index) {
  poster = false;
  seek(index);
  history.replaceState(null, "", `#frame-${frame}`);
}

function syncButton() {
  play.classList.toggle("playing", !video.paused);
  play.title = video.paused ? "播放" : "暂停";
  play.setAttribute("aria-label", play.title);
}

function unavailable() {
  $("#error").hidden = false;
}

async function load(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(url);
  return response.json();
}

// Buffer these small clips locally so seeking works even without HTTP ranges.
async function bufferMovie(movie) {
  const response = await fetch(movie.src);
  if (!response.ok) throw new Error(movie.src);
  movie.preload = "auto";
  movie.src = URL.createObjectURL(await response.blob());
}

async function setup() {
  if (video.error) return unavailable();
  video.addEventListener("error", unavailable);
  [track, anchors] = await Promise.all([load("media/track.json"), load("media/anchors.json"), bufferMovie(video)]);
  video.addEventListener("seeked", () => paint(Math.floor(video.currentTime * fps)));
  if (video.requestVideoFrameCallback) {
    const tick = (_, {mediaTime}) => {
      if (!video.paused) paint(Math.round(mediaTime * fps));
      video.requestVideoFrameCallback(tick);
    };
    video.requestVideoFrameCallback(tick);
  } else {
    video.addEventListener("timeupdate", () => paint(Math.floor(video.currentTime * fps)));
  }
  video.addEventListener("play", syncButton);
  video.addEventListener("pause", () => {
    syncButton();
    paint(Math.floor(video.currentTime * fps));
  });
  play.onclick = () => {
    if (!video.paused) return video.pause();
    if (poster || frame === Number(scrub.max)) video.currentTime = 0;
    poster = false;
    video.play().catch(error => {
      if (error.name !== "AbortError") unavailable();
    });
  };
  $("#back").onclick = () => jump(frame - 1);
  $("#forward").onclick = () => jump(frame + 1);
  $("#overlay").onchange = () => paint(frame);
  scrub.oninput = () => jump(Number(scrub.value));
  for (const mark of marks) {
    mark.onclick = event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      jump(Number(mark.hash.slice(7)));
    };
  }
  window.addEventListener("hashchange", () => {
    if (frameLink() !== undefined) jump(Number(frameLink()));
  });
  if (video.readyState >= 1) seek(frame);
  else video.addEventListener("loadedmetadata", () => seek(frame), {once:true});
}

async function setupBall() {
  const ball = $("#rolling");
  const events = [...document.querySelectorAll("[data-event]")];
  const [results] = await Promise.all([load("audit.json"), bufferMovie(ball)]);
  const {times} = results.ball;
  for (const button of events) {
    const target = Math.round(times[button.dataset.event] * fps);
    button.onclick = () => {
      ball.pause();
      ball.currentTime = target / fps + 0.002;
    };
  }
  const highlight = () => {
    const current = Math.floor(ball.currentTime * fps);
    for (const button of events) {
      if (current === Math.round(times[button.dataset.event] * fps)) button.setAttribute("aria-current", "true");
      else button.removeAttribute("aria-current");
    }
  };
  ball.addEventListener("timeupdate", highlight);
  ball.addEventListener("seeked", highlight);
}

setup().catch(unavailable);
setupBall().catch(() => {
  for (const button of document.querySelectorAll("[data-event]")) button.disabled = true;
});
