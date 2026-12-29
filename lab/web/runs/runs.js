// All model and tool text is data, including any markup in generated programs.
"use strict";
const $ = id => document.getElementById(id);
const sec = n => !Number.isFinite(n) ? "未报" : n > 0 && n < 0.01 ? "<0.01" : n.toFixed(2);
const count = n => Number.isFinite(n) ? n.toLocaleString("en-US") : "未报";
const number = i => String(i).padStart(3, "0");
const text = value => typeof value === "string" ? value : JSON.stringify(value, null, 2);

function el(tag, label, cls) {
  const node = document.createElement(tag);
  if (label != null) node.textContent = label;
  if (cls) node.className = cls;
  return node;
}

function link(label, href) {
  const a = el("a", label);
  a.href = href;
  return a;
}

async function load(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${response.status} ${url}`);
  return response.json();
}

function bar(a, b, max) {
  const box = el("div", null, "spark");
  box.setAttribute("aria-hidden", "true");
  for (const n of [a, b]) {
    const fill = el("i");
    fill.style.width = `${100 * n / (max || 1)}%`;
    box.append(fill);
  }
  return box;
}

function comparison(cases) {
  const max = Math.max(...cases.map(c => c.elapsed_s));
  for (const c of cases) {
    const pilot = c.id.startsWith("test-");
    if (!pilot) $("cases").append(link(c.title, `#${c.id}`));
    const row = link("", `#${c.id}`);
    row.className = "case";
    const id = el("div"), timing = el("div"), tokens = el("div");
    const after = c.elapsed_s - c.first_s;
    id.append(el("b", c.title), el("span", `${c.calls} 次请求 · ${c.model}`));
    timing.append(el("small", `全程 ${sec(c.elapsed_s)} s`), bar(c.first_s, after, max),
      el("span", `至首稿 ${sec(c.first_s)} s · 之后 ${sec(after)} s`));
    tokens.append(el("small", `输入 ${count(c.input)} · 输出 ${count(c.output)}`),
      el("span", `含缓存 ${count(c.cached)} · 含推理 ${count(c.reasoning)}`));
    row.append(id, timing, tokens);
    row.addEventListener("click", () => $("cases").scrollIntoView());
    if (pilot) $("pilots").hidden = false;
    $(pilot ? "pilots" : "comparison").append(row);
  }
  $("overview").hidden = false;
}

function media(report) {
  const {id, first, final} = report;
  const same = first === final;
  const items = same
    ? [["输入首帧", "workspace/first_frame.png"], [`初稿即终稿 · #${number(final)}`, "final"]]
    : [[`第一份有效程序 · #${number(first)}`, "first"], [`最终程序 · #${number(final)}`, "final"]];
  $("media").replaceChildren();
  for (const [label, name] of items) {
    const figure = el("figure"), caption = el("figcaption");
    const still = name.endsWith(".png");
    const path = `${id}/${name}`;
    caption.append(el("b", label), link(still ? "原图" : "程序源码", still ? path : `${path}.py`));
    const asset = el(still ? "img" : "video");
    if (still) {
      asset.src = path;
      asset.alt = report.title + label;
    } else {
      asset.controls = asset.muted = asset.playsInline = true;
      asset.preload = "metadata";
      asset.poster = `${id}/workspace/first_frame.png`;
      asset.src = `${path}.mp4`;
      asset.setAttribute("aria-label", report.title + label);
    }
    figure.append(caption, asset);
    $("media").append(figure);
  }
  $("frame").hidden = same;
  $("frame").href = `${id}/workspace/first_frame.png`;
}

function images(parent, id, references) {
  const grid = el("div", null, "images");
  for (const {png} of references || []) {
    if (!png || !/^[a-z0-9_/-]+\.png$/i.test(png)) continue;
    const a = link("", `${id}/${png}`);
    const img = el("img");
    img.src = a.href;
    img.alt = png;
    img.loading = "lazy";
    a.target = "_blank";
    a.rel = "noopener";
    a.append(img, png);
    grid.append(a);
  }
  if (grid.childNodes.length) parent.append(grid);
}

function messages(parent, id, items) {
  for (const m of items) {
    parent.append(el("h4", m.role || m.type));
    if (m.type === "function_call_output") {
      parent.append(el("pre", m.output));
      continue;
    }
    if (!Array.isArray(m.content)) {
      parent.append(el("pre", text(m.content ?? m)));
      continue;
    }
    for (const part of m.content) {
      if (!part.png) parent.append(el("pre", part.text ?? text(part)));
    }
    images(parent, id, m.content);
  }
}

// Load the full request only when its row opens. Show the newest turn first.
async function record(host, id, event) {
  const path = `${id}/${number(event.index)}/input.json`;
  const links = el("div", null, "resources");
  links.append(link("完整输入 JSON", path), link("本次链接", `#${id}-call-${event.index}`));
  if (event.first_visible_s != null) links.append(`首段可见输出 ${sec(event.first_visible_s)} s`);
  if (event.lines != null) links.append(`程序 ${count(event.lines)} 行`);
  if (event.program) links.append(`SHA-256 ${event.program.slice(0,12)}`);
  const input = el("div", "正在载入输入…");
  host.append(links, input, el("h4", "模型输出"));
  if (event.comment) host.append(el("pre", event.comment));
  host.append(el("pre", text(event.output) || "无可见输出"));
  if (event.functions?.length) {
    const args = el("details");
    args.append(el("summary", "原始函数调用"), el("pre", text(event.functions)));
    host.append(args);
  }
  host.append(el("h4", event.action === "API" ? "请求状态" : "工具回执"), el("pre", text(event.feedback) || "无文本回执"));
  if (event.texture) {
    host.append(el("pre", text(event.texture)));
    images(host, id, [{png:"texture.png"}]);
  }
  images(host, id, event.images);
  try {
    const req = await load(path);
    input.replaceChildren(el("h4", `本次输入 · 共 ${req.input.length} 条消息`));
    const {input:items, ...options} = req;
    const schema = el("details");
    schema.append(el("summary", options.tools ? "请求参数与完整工具定义" : "请求参数"), el("pre", text(options)));
    input.append(schema);
    const latest = items.at(-1)?.role === "user" && items.at(-2)?.type === "function_call_output" ? 2 : 1;
    if (items.length > latest) {
      const history = el("details");
      history.append(el("summary", `此前 ${items.length - latest} 条消息`));
      history.addEventListener("toggle", () => {
        if (history.open && history.childElementCount === 1) messages(history, id, items.slice(0, -latest));
      });
      input.append(history);
    }
    messages(input, id, items.slice(-latest));
  } catch {
    input.textContent = "该次输入暂时无法载入。";
  }
}

function callRow(id, event, max, first) {
  const {index, action, ok, model_s, tool_s, usage} = event;
  const row = el("details", null, "call");
  row.id = `${id}-call-${index}`;
  const head = el("summary");
  const actionCell = el("div", null, "action");
  const status = !ok ? " · 失败" : first === index ? " · 首稿通过" : event.valid ? " · 通过" : "";
  actionCell.append(el("b", action + status, ok ? "" : "failure"), event.note || "");
  const times = el("div", `模型 ${sec(model_s)} s`, "duration");
  times.append(el("span", `工具 ${sec(tool_s)} s`));
  const input = el("div", `输入 ${count(usage?.input)}`, "counter");
  const output = el("div", `输出 ${count(usage?.output)}`, "counter");
  input.append(el("span", `缓存 ${count(usage?.cached)}`));
  output.append(el("span", `推理 ${count(usage?.reasoning)}`));
  head.append(el("span", `#${number(index)}`, "step"), actionCell, bar(model_s, tool_s, max), times, input, output);
  const detail = el("div", null, "record");
  row.append(head, detail);
  row.addEventListener("toggle", () => {
    if (row.open && !detail.childNodes.length) record(detail, id, event);
  });
  return row;
}

function phase(report, before) {
  const label = before ? "至首份有效程序" : "首稿之后";
  const events = report.events.filter(e => (e.index <= report.first) === before);
  if (!events.length) return;
  const duration = before ? report.first_s : report.elapsed_s - report.first_s;
  const sum = fn => events.reduce((n, e) => n + (fn(e) ?? NaN), 0);
  const tokens = field => count(sum(e => e.usage?.[field]));
  const box = el("div", null, "phase");
  box.append(el("strong", `${sec(duration)} s`), el("b", `${label} · ${events.length} 次`),
    el("p", `模型 ${sec(sum(e => e.model_s))} s · 工具 ${sec(sum(e => e.tool_s))} s`),
    el("p", `输入 ${tokens("input")}（含缓存 ${tokens("cached")}）`),
    el("p", `输出 ${tokens("output")}（含推理 ${tokens("reasoning")}）`));
  $("phases").append(box);
  const title = el("h3", label, "trace-title");
  title.append(el("span", `${events.length} 次 · ${sec(duration)} s`));
  const max = Math.max(...report.events.map(e => e.model_s + e.tool_s));
  $("trace").append(title, ...events.map(e => callRow(report.id, e, max, report.first)));
}

function show(r) {
  document.title = `${r.title} · PixelWorld 生成实验`;
  $("title").replaceChildren(r.title, el("small", r.id.startsWith("test-") ? `${r.benchmark} · 文本接口预试验` : r.benchmark));
  $("model").textContent = [r.model, r.effort, `${r.calls} 次请求`].filter(Boolean).join(" · ");
  $("summary").textContent = r.summary;
  media(r);
  $("input").href = `${r.id}/001/input.json`;
  $("prompt").open = false;
  $("prompt").querySelector("p").textContent = r.prompt;
  $("dataset").hidden = !/^https?:\/\//.test(r.source_url);
  if (!$("dataset").hidden) {
    $("dataset").href = r.source_url;
    $("dataset").textContent = r.source || "输入来源";
  }
  $("report").href = `${r.id}/report.json`;
  $("trace").replaceChildren();
  $("phases").replaceChildren();
  phase(r, true);
  phase(r, false);
  $("findings").replaceChildren(...(r.findings || []).map(x => el("li", x)));
  $("notes").open = false;
  $("notes").hidden = !r.notes?.length;
  $("notes").querySelector("ul").replaceChildren(...(r.notes || []).map(x => el("li", x)));
  $("experiment").hidden = false;
  $("status").hidden = true;
}

let active;
async function select(cases) {
  const hash = location.hash.slice(1);
  const entry = cases.find(c => hash === c.id || hash.startsWith(`${c.id}-call-`))
    || cases.find(c => !c.id.startsWith("test-")) || cases[0];
  if (active !== entry.id) {
    active = entry.id;
    for (const a of $("cases").children) {
      if (a.hash === `#${active}`) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    }
    $("status").hidden = false;
    $("experiment").hidden = true;
    $("status").textContent = "正在加载实验记录…";
    const data = await load(`${active}/report.json`);
    if (entry.id !== active) return;
    show(data);
  }
  if ($(hash)?.classList.contains("call")) {
    $(hash).open = true;
    $(hash).scrollIntoView();
  }
}

function failed() {
  active = null;
  $("status").hidden = false;
  $("status").textContent = "实验记录暂时无法加载，请稍后重试。";
}

load("index.json").then(({cases}) => {
  comparison(cases);
  window.addEventListener("hashchange", () => select(cases).catch(failed));
  return select(cases);
}).catch(failed);
