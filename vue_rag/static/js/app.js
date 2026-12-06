// Логика страницы: запросы к /api, рендер ответа агента, результатов поиска и окна с разделом.
const $ = (id) => document.getElementById(id);
const out = $("out"), dlg = $("dlg");
$("dlg-close").onclick = () => dlg.close();
let kind = "ask", agentOn = false;

const EXAMPLES = [
  "Как кешируется computed и чем он отличается от метода?",
  "Как передать данные от родителя к дочернему компоненту?",
  "Что такое Teleport и когда его использовать?",
  "Как сделать v-model на своём компоненте?",
];

// Русские названия режимов поиска для интерфейса
const MODE_RU = { hybrid: "гибридный", semantic: "по смыслу", keyword: "по ключевым словам" };
const TOOL_RU = {
  search_documentation: "Поиск фрагментов",
  get_documentation_tree: "Дерево документации",
  get_section_contents: "Подразделы раздела",
  search_documentation_sections: "Поиск раздела по названию",
  get_file_content: "Текст файла",
  get_content_by_lines: "Строки файла",
  get_section_content: "Полный текст раздела",
};
const RANK_RU = { semantic: "по смыслу", keyword: "по словам" };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Небольшой рендер Markdown: блоки кода, заголовки, списки, `код`, **жирный**, ссылки.
function md(src) {
  const parts = String(src || "").split(/^```[^\n]*\n([\s\S]*?)^```\s*$/m);
  let html = "";
  parts.forEach((part, i) => {
    if (i % 2) { html += `<pre><code>${esc(part.replace(/\n$/, ""))}</code></pre>`; return; }
    const blocks = part.split(/\n{2,}/);
    for (const b of blocks) {
      const t = b.trim(); if (!t) continue;
      const lines = t.split("\n");
      if (lines.every((l) => /^\s*([-*]|\d+\.)\s+/.test(l))) {
        const ordered = /^\s*\d+\./.test(lines[0]);
        html += `<${ordered ? "ol" : "ul"}>` +
          lines.map((l) => `<li>${inline(l.replace(/^\s*([-*]|\d+\.)\s+/, ""))}</li>`).join("") +
          `</${ordered ? "ol" : "ul"}>`;
      } else if (/^#{1,4}\s/.test(t) && lines.length === 1) {
        html += `<h3>${inline(t.replace(/^#+\s*/, ""))}</h3>`;
      } else {
        html += `<p>${lines.map(inline).join("<br>")}</p>`;
      }
    }
  });
  return html;
}
function inline(s) {
  const codes = [];
  s = s.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  s = esc(s)
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${esc(codes[+i])}</code>`);
}

async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" },
                                       body: JSON.stringify(body) } : {});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${r.status}`);
  return data;
}

function setKind(k) {
  kind = k;
  document.querySelectorAll(".seg button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.kind === k));
  $("mode").hidden = k !== "search";
  $("go").textContent = { ask: "Спросить", search: "Найти", tree: "Показать" }[k];
  $("q").placeholder = k === "tree"
    ? "Название раздела, например: slots. Пусто — всё дерево документации."
    : "Задайте вопрос о Vue.js, например: чем ref отличается от reactive?";
}
document.querySelectorAll(".seg button").forEach((b) => b.onclick = () => setKind(b.dataset.kind));

EXAMPLES.forEach((e) => {
  const b = document.createElement("button"); b.type = "button"; b.textContent = e;
  b.onclick = () => { $("q").value = e; $("f").requestSubmit(); };
  $("examples").append(b);
});

$("q").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) $("f").requestSubmit();
});

$("f").onsubmit = async (e) => {
  e.preventDefault();
  const q = $("q").value.trim();
  if (kind === "tree" && !q) return loadTree("/");
  if (!q) { $("q").focus(); return; }
  $("go").disabled = true;
  out.innerHTML = `<div class="card loading">${kind === "ask" ? "Агент ищет в документации" : "Поиск"}</div>`;
  try {
    if (kind === "tree") renderSections(await api("/api/sections?q=" + encodeURIComponent(q)));
    else if (kind === "ask") renderAnswer(await api("/api/ask", { question: q }));
    else renderSearch(await api("/api/search", { query: q, mode: $("mode").value, top_k: 5 }), $("mode").value);
  } catch (err) {
    out.innerHTML = `<div class="card error">${esc(err.message)}</div>`;
  } finally { $("go").disabled = false; }
};

function srcRow(s, extra = "") {
  const lines = s.start_line ? `:${s.start_line}-${s.end_line}` : "";
  const open = s.section_id
    ? `<button class="linkbtn" data-sec="${esc(s.section_id)}">текст</button>` : "";
  const link = s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">на сайте Vue ↗</a>` : "";
  return `<div class="src"><div class="t">${esc(s.title || s.section || s.file_path)}${extra}
    <div class="path">${esc(s.file_path)}${lines}</div></div>${open}${link}</div>`;
}

function renderAnswer(d) {
  const trace = d.tool_calls.map((t) =>
    `<li class="${t.error ? "err" : ""}"><b>${esc(TOOL_RU[t.name] || t.name)}</b> <span class="meta">${esc(t.name)}(${esc(JSON.stringify(t.arguments, null, 0))})</span>${t.error ? " → " + esc(t.error) : ""}</li>`).join("");
  out.innerHTML = `
    <div class="card answer">${md(d.answer) || "<p class='meta'>Пустой ответ.</p>"}</div>
    ${d.sources.length ? `<h2 class="sec">Что прочитал агент (${d.sources.length})</h2>
      <div class="card">${d.sources.map((s) => srcRow(s)).join("")}</div>` : ""}
    <details class="card"><summary>Как агент искал ответ: обращений к документации ${d.tool_calls.length}, шагов ${d.steps}${d.stopped_by_limit ? " (лимит)" : ""}</summary>
      <ul class="trace">${trace || "<li>без вызовов</li>"}</ul></details>`;
}

function renderSearch(d, requestedMode) {
  const fallback = d.mode !== requestedMode
    ? "Поиск по смыслу сейчас недоступен, поэтому использован поиск по ключевым словам." : "";
  const noteText = fallback || (d.results.length ? "" : "Ничего не найдено. Попробуйте переформулировать вопрос или откройте «Дерево».");
  const note = noteText ? `<div class="card meta">${esc(noteText)}</div>` : "";
  out.innerHTML = note + `<h2 class="sec">Поиск ${esc(MODE_RU[d.mode] || d.mode)}, фрагментов: ${d.results.length}</h2>` +
    (d.results.length ? `<p class="meta">Фрагменты показаны так, как они написаны в документации Vue (на английском). Ответ на русском даёт режим «Ответ агента».</p>` : "") +
    d.results.map((h) => `<div class="card">
      ${srcRow(h, ` <span class="meta">· релевантность ${h.score} · ${esc(Object.entries(h.ranks).map(([k, v]) => `${RANK_RU[k] || k}: ${v}-е место`).join(", "))}</span>`)}
      <div class="hit-text">${esc(h.text)}</div></div>`).join("");
}

// ---------- Навигация по дереву ----------
const isFolder = (id) => id === "/" || id.endsWith("/");

async function loadTree(root) {
  out.innerHTML = `<div class="card loading">Загрузка дерева</div>`;
  try {
    const d = await api(`/api/tree?root=${encodeURIComponent(root)}&depth=${root === "/" ? 2 : 3}`);
    const lines = d.tree.split("\n").map((line) => {
      const m = line.match(/^(.*?)(\S.*?) \[([^\]]+)\](.*)$/);
      if (!m) return esc(line);
      const [, prefix, title, id, more] = m;
      const attr = isFolder(id) ? `data-tree="${esc(id)}"` : `data-sec="${esc(id)}"`;
      return `${esc(prefix)}<button class="linkbtn tree-node" ${attr} title="${esc(id)}">${esc(title)}</button>` +
             `<span class="meta">${esc(more)}</span>`;
    });
    const up = root === "/" ? "" : `<button class="linkbtn" data-tree="/">← всё дерево</button>`;
    out.innerHTML = `<h2 class="sec">Дерево: ${esc(d.root)}</h2>
      <div class="card"><div class="row" style="margin:0 0 8px">${up}<span class="meta">Папка открывает поддерево, страница или раздел — свой текст.</span></div>
      <pre class="tree">${lines.join("\n")}</pre></div>`;
  } catch (err) { out.innerHTML = `<div class="card error">${esc(err.message)}</div>`; }
}

function renderSections(d) {
  const kinds = { directory: "папка", page: "страница", section: "раздел" };
  out.innerHTML = `<h2 class="sec">Разделы по запросу «${esc(d.query)}»: ${d.results.length}</h2>` +
    (d.results.length ? `<div class="card">${d.results.map((r) => {
      const open = isFolder(r.id) ? `<button class="linkbtn" data-tree="${esc(r.id)}">дерево</button>`
                                  : `<button class="linkbtn" data-sec="${esc(r.id)}">текст</button>`;
      const link = r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">на сайте Vue ↗</a>` : "";
      const lines = r.start_line ? `:${r.start_line}-${r.end_line}` : "";
      return `<div class="src"><div class="t">${esc(r.heading_path || r.title)} <span class="meta">· ${kinds[r.kind] || r.kind}</span>
        <div class="path">${esc(r.file_path || r.id)}${lines}</div></div>${open}${link}</div>`;
    }).join("")}</div>` : `<div class="card meta">Ничего не найдено. Названия разделов в документации на английском: попробуйте slots, props, computed.</div>`);
}

out.addEventListener("click", (e) => {
  const t = e.target.closest && e.target.closest("[data-tree]");
  if (t) loadTree(t.dataset.tree);
});

out.addEventListener("click", async (e) => {
  const id = e.target.dataset && e.target.dataset.sec; if (!id) return;
  $("dlg-title").textContent = id; $("dlg-body").textContent = "Загрузка…"; $("dlg-link").hidden = true;
  dlg.showModal();
  try {
    const s = await api("/api/section?id=" + encodeURIComponent(id));
    $("dlg-title").textContent = `${s.heading_path}  ·  ${s.file_path}:${s.start_line}-${s.end_line}`;
    $("dlg-body").textContent = s.content + (s.truncated ? "\n… (раздел обрезан)" : "");
    if (s.url) { $("dlg-link").href = s.url; $("dlg-link").hidden = false; }
  } catch (err) { $("dlg-body").textContent = err.message; }
});

api("/api/status").then((s) => {
  agentOn = s.agent;
  $("status").innerHTML =
    `<span class="badge${s.agent ? "" : " off"}">агент ${s.agent ? esc(s.model) : "выключен"}</span>` +
    `<span class="badge${s.semantic ? "" : " off"}">${s.semantic ? "гибридный поиск" : "только поиск по ключевым словам"}</span>` +
    ` ${s.pages} страниц, ${s.chunks} фрагментов`;
  if (!s.semantic) $("mode").value = "keyword";
  if (!s.agent) {
    const b = document.querySelector('.seg button[data-kind="ask"]');
    b.disabled = true; b.title = "Нужен OPENROUTER_API_KEY";
    setKind("search");
  }
}).catch(() => { $("status").textContent = "Сервер недоступен"; });
