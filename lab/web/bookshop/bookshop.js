"use strict";
const $ = id => document.getElementById(id);
const pair = [$("left"), $("right")];
const modes = {
  spatial:["spatial", "spatial-flux", "左右各自生成轨迹，片内两个机位共享一次掉落。两版剪辑时刻不同，近景都能看到衣摆截断和手部变形。"],
  original:["human", "hybrid", "两份独立程序用画面透视变换模拟第二机位。人物动作幅度较小，视角变化没有完整三维遮挡。"],
  swap:["human", null, "左右共用纯程序第 4 次调用的首稿，只有照片正面的纹理不同。第 58 帧进入近景，第 102 帧回到全景。"],
  plate:["spatial-flux", null, "额外的事后对照。第 56–90 帧共用一张 ImageGen 人物底图，握姿固定，照片仍由原程序驱动。其余 85 帧完全相同。"]
};
const labels = {human:"原始 · 纯程序", hybrid:"原始 · 扩散", spatial:"三维 · 纯程序", "spatial-flux":"三维 · 扩散"};
const controls = [$("play"), $("scrub"), ...document.querySelectorAll("[data-frame]")];
const clips = new Map();
let active;

// Each five-second clip is small. A local blob supports frame seeks even when
// the CDN ignores a Range request. Share the same clip across comparisons.
function clip(path) {
  if (!clips.has(path)) {
    clips.set(path, fetch(path).then(async response => {
      if (!response.ok) throw new Error(path);
      return URL.createObjectURL(await response.blob());
    }).catch(error => {
      clips.delete(path);
      throw error;
    }));
  }
  return clips.get(path);
}
function loading(busy) {
  $("compare").setAttribute("aria-busy", busy);
  for (const control of controls) control.disabled = busy;
}
function ready() {
  if (pair.every(v => v.readyState >= 3 && !v.error)) loading(false);
}
const frame = () => Math.min(119, Math.floor(pair[0].currentTime * 24));
function clock(i) {
  $("scrub").value = i;
  $("clock").textContent = `F${String(i).padStart(3,"0")} / 119`;
}
let raf;
function pause() {
  pair.forEach(v => v.pause());
  cancelAnimationFrame(raf);
  $("play").classList.remove("playing");
  $("play").title = $("play").ariaLabel = "同步播放";
}
function seek(i) {
  pause();
  pair.forEach(v => v.currentTime = (i + 0.1)/24);
  clock(i);
}
function tick() {
  const [a,b] = pair;
  clock(frame());
  if (a.ended || b.ended) return seek(119);
  if (!b.seeking && Math.abs(a.currentTime-b.currentTime) > 0.06) b.currentTime = a.currentTime;
  raf = requestAnimationFrame(tick);
}
function fail() {
  pause();
  $("error").hidden = false;
  $("error").textContent = "加载失败，请刷新页面。";
}
$("play").onclick = async () => {
  if (!pair[0].paused) return pause();
  if (frame() >= 119) seek(0);
  try {
    await Promise.all(pair.map(v => v.play()));
    $("play").classList.add("playing");
    $("play").title = $("play").ariaLabel = "暂停";
    tick();
  } catch (e) { if (e.name !== "AbortError") fail(); }
};
$("scrub").oninput = e => seek(Number(e.target.value));
for (const b of document.querySelectorAll("[data-frame]")) b.onclick = () => seek(Number(b.dataset.frame));
function select() {
  const hash = location.hash.slice(1);
  if (!Object.hasOwn(modes,hash) && active) return;
  const mode = Object.hasOwn(modes,hash) ? hash : "spatial";
  active = mode;
  loading(true);
  $("error").hidden = true;
  const plate = mode === "plate";
  $("leftTitle").textContent = plate ? "三维扩散组原片" : "纯程序";
  $("rightTitle").textContent = plate ? "额外补一张人物底图" : "程序 + 单次扩散";
  pause();
  for (const b of document.querySelectorAll("[data-mode]")) b.setAttribute("aria-pressed", b.dataset.mode === mode);
  for (const [i,v] of pair.entries()) {
    const id = modes[mode][i], a = $(i ? "rightLink" : "leftLink");
    a.href = id ? `../runs/#${id}` : (plate ? "plate.json" : "report.json");
    a.textContent = id ? "逐次调用" : "逐帧验证";
    const path = id ? `../runs/${id}/${mode === "swap" ? "first" : "final"}.mp4` : (plate ? "plate.mp4" : "swapped.mp4");
    v.dataset.src = path;
    v.removeAttribute("src");
    v.load();
    clip(path).then(url => {
      if (mode !== active) return;
      v.oncanplay = ready;
      v.onerror = fail;
      v.src = url;
    }).catch(() => { if (mode === active) fail(); });
  }
  $("caption").textContent = modes[mode][2];
  clock(0);
  if (hash === "swap" || plate) window.scrollTo(0,0);
}
for (const b of document.querySelectorAll("[data-mode]")) b.onclick = () => location.hash = b.dataset.mode;
addEventListener("hashchange", select);
select();
async function table() {
  const rows = await Promise.all(Object.keys(labels).map(id => fetch(`../runs/${id}/report.json`).then(r => r.json())));
  for (const r of rows) {
    const tr = $("results").insertRow(), a = document.createElement("a");
    a.href = `../runs/#${r.id}`;
    a.textContent = labels[r.id];
    tr.insertCell().replaceWith(Object.assign(document.createElement("th"), {scope:"row"}));
    tr.cells[0].append(a);
    for (const v of [r.events[r.first-1].lines,r.before.output,r.first_s.toFixed(2)+" s",r.input,r.output,r.elapsed_s.toFixed(2)+" s"]) {
      tr.insertCell().textContent = v.toLocaleString("en-US");
    }
  }
}
table().catch(fail);
