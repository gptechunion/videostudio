const $ = (selector) => document.querySelector(selector);
const stageNames = {
  motion_concept: "Editorial · режиссёр", motion_board: "Editorial · сценарные титры", motion_edit: "Editorial · композиция",
  script: "Сценарист", concept: "Режиссёр", sound: "Режиссёр звука", voice: "Актёр озвучки",
  board: "Режиссёр монтажа звука", edit: "Монтажёр", render: "Рендер",
};
const stageActions = {
  script: "Сценарий", concept: "Визуальная концепция", sound: "Разметка озвучки",
  voice: "Синтез речи", board: "Раскадровка", edit: "Монтаж", render: "Готовый ролик",
};
const statusNames = {
  ready: "Готов к запуску", running: "В работе", complete: "Готово", failed: "Ошибка",
  awaiting_approval: "На согласовании", cancelled: "Остановлен", interrupted: "Прерван",
  done: "Готово", pending: "Ожидает",
};
const inputNames = {topic: "Тема и бриф", script: "Готовый сценарий", ssml: "Разметка SSML", audio: "Озвучка WAV"};
const promptOrder = ["script", "concept", "sound", "voice", "board", "edit"];
let currentView;
let selectedProject = localStorage.getItem("videostudio-project");
let project;
let projectStamp;
let listStamp;
let refreshing = false;
let selectedPrompt;
let providerSettings;
let reviseAction;
let noticeTimer;

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value !== undefined) node[key] = value;
  }
  node.append(...children);
  return node;
}
const caption = (text) => el("p", {className: "subtle"}, text);
const badge = (status) => el("span", {className: "badge " + status}, statusNames[status] || status);
const option = (value, label) => el("option", {value}, label);

function button(label, fn, className = "", disabled = false) {
  return el("button", {type: "button", className, disabled, onclick: () => task(fn)}, label);
}
function notice(message, error = false) {
  const target = $("#notice");
  target.textContent = message;
  target.className = error ? "error" : "";
  target.hidden = false;
  target.setAttribute("role", error ? "alert" : "status");
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { target.hidden = true; }, error ? 10000 : 4500);
}
async function task(fn) {
  try { return await fn(); }
  catch (err) { notice(err.message, true); }
}
async function api(path, data) {
  const response = await fetch("/api" + path, data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json", "X-VideoStudio": "local"},
    body: JSON.stringify(data),
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "Запрос не выполнен.");
  return body;
}

async function showView() {
  const view = location.hash.slice(1);
  currentView = ["projects", "prompts", "settings"].includes(view) ? view : "projects";
  document.querySelectorAll(".view").forEach((section) => { section.hidden = section.id !== currentView; });
  document.querySelectorAll("nav a").forEach((link) => {
    if (link.hash === "#" + currentView) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  if (currentView === "projects") await refreshProjects();
  if (currentView === "prompts" && !selectedPrompt) await loadPromptList();
  if (currentView === "settings" && !providerSettings) await loadSettings();
}

function projectName(p) {
  return p.brief.topic || p.brief.title || inputNames[p.brief.mode] + " · " + p.id.slice(0, 8);
}

async function refreshProjects() {
  if (refreshing) return;
  refreshing = true;
  try {
    const items = await api("/projects");
    if (currentView !== "projects") return;
    if (!items.some((p) => p.id === selectedProject)) selectedProject = items[0]?.id;
    const stamp = JSON.stringify([selectedProject, items]);
    if (stamp !== listStamp) {
      listStamp = stamp;
      $("#project-list").replaceChildren(...items.map((p) => {
        const select = button("", () => chooseProject(p.id), p.id === selectedProject ? "active" : "");
        select.append(el("span", {className: "project-label", title: projectName(p)}, projectName(p)), badge(p.status));
        select.setAttribute("aria-pressed", p.id === selectedProject);
        return select;
      }));
    }
    if (!selectedProject) {
      $("#project-content").replaceChildren(el("div", {className: "panel stack"},
        el("h2", {}, "Пока нет проектов"), caption("Создайте проект из темы, сценария или озвучки.")));
      return;
    }
    const id = selectedProject;
    const data = await api("/projects/" + id);
    if (id === selectedProject && currentView === "projects") showProject(data);
  } finally {
    refreshing = false;
  }
}

async function chooseProject(id) {
  selectedProject = id;
  localStorage.setItem("videostudio-project", id);
  project = null;
  projectStamp = null;
  $("#project-content").replaceChildren(caption("Загрузка проекта…"));
  const data = await api("/projects/" + id);
  if (selectedProject === id) showProject(data);
  await refreshProjects();
}

function artifact(p, name, label = name, preview = false) {
  return el("a", {href: "/api/projects/" + p.id + "/" + (preview ? "preview/" : "download/") +
    encodeURIComponent(name) + (p.done.render ? "?v=" + p.done.render.version : "")}, label);
}
function showProject(data) {
  const stamp = JSON.stringify(data);
  if (stamp === projectStamp) return;
  projectStamp = stamp;
  project = data;
  const busy = data.status === "running" || data.active.length > 0;
  const stopped = data.cancel_requested || data.status === "cancelled";
  const select = el("select", {title: "Этап"},
    ...data.stages.map((stage) => option(stage, stageActions[stage])));
  select.setAttribute("aria-label", "Этап запуска");
  select.value = "render";
  const approvals = data.brief.review.filter((stage) => data.done[stage] &&
    data.approved[stage] !== data.done[stage].version);
  const controls = el("div", {className: "toolbar"}, select,
    button(stopped ? "Продолжить" : "Запустить", () => action("run", {stage: select.value, resume: stopped}), "primary", busy),
    button("Повторить этап", () => action("rerun", {stage: select.value}), "", busy || stopped),
    button(data.cancel_requested && busy ? "Останавливается…" : "Остановить", () => action("cancel"), "danger", !busy || data.cancel_requested));
  const head = el("section", {className: "panel project-head"},
    el("div", {className: "section-header"},
      el("div", {}, el("h2", {className: "project-title"}, projectName(data)),
        el("p", {className: "mono"}, data.id.slice(0, 8) + "  ·  " + data.brief.language + "  ·  " + data.brief.fps + " FPS" + (data.seconds ? "  ·  "+data.seconds+" с" : ""))),
      badge(data.status)), controls);
  if (data.error || data.worker_error) head.append(el("p", {className: "error note"}, (data.error || data.worker_error).split("\n")[0]));
  if (approvals.length) {
    head.append(el("div", {className: "toolbar"},
      ...approvals.map((stage) => button("Утвердить и продолжить · " + stageActions[stage], () => action("approve", {stage,continue:true}), "", busy))));
  }
  if (busy && data.active.includes("render")) {
    head.append(caption(data.percent == null ? "Подготовка рендера…" : "Рендер · "+data.percent+"%"));
    head.append(el("progress",{max:100,value:data.percent}));
  }
  if (data.brief.profile === "editorial") head.append(caption("Editorial · " +
    (data.brief.planner === "local" ? "локально" : "Microsoft Foundry") +
    (data.brief.soundtrack === "music" ? " · музыка и эффекты" : " · без звука")));
  const stageList = el("ol", {className: "stage-list"}, ...data.stages.map((stage) => {
    const status = data.active.includes(stage) ? "running" : approvals.includes(stage) ? "awaiting_approval" : data.done[stage] ? "done" : "pending";
    return el("li", {className: "stage"}, el("span", {className: "stage-dot " + status}),
      el("span", {}, stageActions[stage]), el("span", {className: "stage-status"}, statusNames[status]));
  }));
  const work = el("section", {className: "panel stack"}, el("h2", {}, "Этапы"), stageList);
  if (data.script) {
    const script = el("details", {open: approvals.includes("script")}, el("summary", {}, "Сценарий"),
      el("pre", {className: "script-preview"}, data.script));
    if (["topic", "script"].includes(data.brief.mode)) {
      script.append(button("Изменить сценарий", () => revise("set-script"), "", busy));
    }
    work.append(script);
  }
  if (data.scenes.length && data.brief.planner !== "local") {
    const edits = el("div", {className: "toolbar"},
      button("Переделать сцену", () => revise("scene"), "", busy || stopped));
    if (data.brief.profile !== "editorial") edits.append(
      button("Изменить заголовок", () => revise("title"), "", busy || stopped));
    work.append(edits);
  }

  const preview = el("section", {className: "panel stack"}, el("h2", {}, "Предпросмотр"));
  const video = data.artifacts.includes("video.mp4");
  const videoUrl = video ? artifact(data, "video.mp4", "", true).getAttribute("href") : "";
  const previousPlayer = $("#project-content video");
  const player = video && previousPlayer?.getAttribute("src") === videoUrl ? previousPlayer :
    video ? el("video", {controls: true, preload: "metadata", playsInline: true, src: videoUrl}) : caption("Видео появится после рендера.");
  preview.append(el("div", {className: "video-frame"}, player));
  if (video) {
    const links = el("div", {className: "artifact-list preview-links"}, artifact(data, "video.mp4", "Скачать MP4"));
    if (data.artifacts.includes("sources.zip")) links.append(artifact(data, "sources.zip", "Исходники ZIP"));
    else links.append(button("Собрать ZIP", () => action("export"), "", busy || data.status !== "complete"));
    if (data.artifacts.includes("cover.jpg")) {
      links.append(artifact(data,"cover.jpg","Обложка"),artifact(data,"grid.jpg","Лист кадров"));
      if(data.artifacts.includes("motion.jpg")) links.append(artifact(data,"motion.jpg","Фазы движения"));
      work.append(el("a",{href:artifact(data,"grid.jpg","",true).href,target:"_blank",rel:"noopener"},
        el("img",{className:"grid-preview",alt:"Раскадровка",src:artifact(data,"grid.jpg","",true).href})));
    }
    preview.append(links);
    if (data.brief.profile === "editorial" && data.status === "complete") {
      const current = data.brief.take || 0;
      const variants = el("div", {className:"toolbar"},
        button("Ещё вариант", () => action("variant"), "primary", busy));
      if (data.takes_edit === data.done.edit?.version && Object.keys(data.takes || {}).length > 1) {
        const choices = el("select", {ariaLabel:"Версия ролика"},
          ...Object.keys(data.takes).map(n => option(n, "Вариант " + (Number(n) + 1))));
        choices.value = String(current);
        choices.onchange = () => task(() => action("variant", {restore:Number(choices.value)}));
        variants.append(choices);
      }
      preview.append(caption("Вариант " + (current + 1) + (data.direction?.name ? " · " + data.direction.name : "")),
        variants, caption("Меняет композиции, движение и переходы без запросов к моделям. Текст и предыдущая версия сохраняются."));
    }
  }
  const other = data.artifacts.filter((name) => !["video.mp4", "sources.zip","cover.jpg","grid.jpg","motion.jpg"].includes(name));
  if (other.length) preview.append(el("details", {}, el("summary", {}, "Файлы проекта"),
    el("div", {className: "artifact-list"}, ...other.map((name) => artifact(data, name)))));
  $("#project-content").replaceChildren(head, el("div", {className: "project-grid"}, work, preview));
}

async function action(name, fields = {}) {
  const id = selectedProject;
  const data = await api("/projects/" + id + "/actions", {action: name, ...fields});
  if (selectedProject === id) showProject(data);
  if (name === "export") notice("Исходники собираются. Ссылка появится в проекте.");
  if (name === "cancel") notice("Отправлена команда остановки.");
  await refreshProjects();
}

function revise(kind) {
  reviseAction = kind;
  const form = $("#revise-form");
  const scene = kind === "scene";
  const title = kind === "title";
  $("#revise-title").textContent = title ? "Изменить заголовок" : scene ? "Переделать сцену" : "Изменить сценарий";
  $("#revise-label").textContent = title ? "До 5 слов и 44 знаков. Выделите *главное* звёздочками. Очистите для сброса." :
    scene ? "Что изменить" : "Новый текст";
  $("#scene-field").hidden = !scene && !title;
  form.elements.scene.replaceChildren(...project.scenes.filter(id=>id!=="cta").map((id) =>
    option(id, id+" · "+project.scene_titles[id].replaceAll("*",""))));
  form.elements.text.required = !title;
  form.elements.scene.onchange = () => {
    form.elements.text.value = title ? project.scene_titles[form.elements.scene.value] : scene ? "" : project.script;
  };
  form.elements.scene.onchange();
  $("#revise-dialog").showModal();
}

async function loadPromptList() {
  const list = await api("/prompts");
  const roles = new Map(list.map((role) => [role.stage, role]));
  $("#role-list").replaceChildren(...[...promptOrder,"motion_concept","motion_board","motion_edit"].filter((stage) => roles.has(stage)).map((stage) => {
    const control = button(stageNames[stage], async () => {
      if (promptDirty() && !window.confirm("Открыть другую роль без сохранения изменений?")) return;
      await loadPrompt(stage);
    });
    control.dataset.stage = stage;
    return control;
  }));
  await loadPrompt("script");
}

function promptDirty() {
  return selectedPrompt && $("#prompt-text").value !== selectedPrompt.content;
}
function promptStatus() {
  $("#prompt-state").textContent = promptDirty() ? "Есть несохранённые изменения" : "Сохранённая версия";
}
function promptTab(effective) {
  $("#prompt-form").hidden = effective;
  $("#effective-panel").hidden = !effective;
  $("#edit-tab").classList.toggle("active", !effective);
  $("#effective-tab").classList.toggle("active", effective);
  $("#edit-tab").setAttribute("aria-pressed", !effective);
  $("#effective-tab").setAttribute("aria-pressed", effective);
}
function displayPrompt(data) {
  selectedPrompt = data;
  $("#prompt-editor").hidden = false;
  $("#role-title").textContent = stageNames[data.stage];
  $("#prompt-file").textContent = data.file;
  $("#role-type").textContent = data.stage === "voice" ? "Azure Speech" : "Azure Foundry";
  $("#prompt-tabs").hidden = data.stage === "voice";
  $("#prompt-text").value = data.content;
  $("#prompt-note").textContent = data.stage === "voice" ?
    "Документация роли. Голос и паузы задаются в настройках Speech." : "";
  $("#context-docs").textContent = data.documents.length ?
    "Сохранённый текст роли, материалы Namo (" + data.documents.join(", ") + ") и схема ответа." :
    "Сохранённый текст роли и схема ответа.";
  $("#effective-text").textContent = data.effective || "";
  document.querySelectorAll("#role-list button").forEach((control) => {
    const active = control.dataset.stage === data.stage;
    control.classList.toggle("active", active);
    control.setAttribute("aria-pressed", active);
  });
  promptTab(false);
  promptStatus();
}
async function loadPrompt(stage) {
  displayPrompt(await api("/prompts/" + stage));
}

function populateVoice(language) {
  const form = $("#settings-form");
  const voice = providerSettings.voices[language];
  form.elements.voice.value = voice.name;
  for (const key of ["rate", "intro_ms", "outro_ms", "sentence_ms", "comma_ms"]) form.elements[key].value = voice[key];
}
function displaySettings(data, language = data.default_language) {
  providerSettings = data;
  const form = $("#settings-form");
  for (const key of ["base_url", "deployment", "region"]) form.elements[key].value = data[key];
  for (const key of ["foundry_key", "speech_key"]) form.elements[key].value = "";
  $("#foundry-key-status").textContent = data.foundry_configured ? "· ключ сохранён" : "· ключ не задан";
  $("#speech-key-status").textContent = data.speech_configured ? "· ключ сохранён" : "· ключ не задан";
  form.elements.language.replaceChildren(...Object.keys(data.voices).map((key) => option(key, key)));
  form.elements.language.value = language;
  populateVoice(language);
  $("#role-models").replaceChildren(...promptOrder.filter((key) => key !== "voice")
    .flatMap((key) => [el("dt", {}, stageNames[key]), el("dd", {}, data.roles[key] || "Не задана")]));
}
async function loadSettings() { displaySettings(await api("/settings")); }

function createMode() {
  const form = $("#create-form");
  const mode = form.elements.mode.value;
  const audio = mode === "audio";
  const fields = form.elements;
  const voiceOnly = audio || mode === "ssml";
  fields.profile.disabled = voiceOnly;
  if (voiceOnly) fields.profile.value = "classic";
  const editorial = fields.profile.value === "editorial";
  if (mode === "topic") fields.planner.value = "foundry";
  fields.planner.disabled = mode === "topic";
  $("#motion-options").hidden = $("#editorial-fields").hidden = !editorial;
  $("#examples").hidden = mode !== "script";
  $("#project-hint").textContent = !editorial ? "Нужны Foundry и Azure Speech. Монтаж по времени произнесённых слов." :
    fields.planner.value === "local" ? "Без ключей. Текст остаётся дословным. Разделите мысли точками или переносами строк." :
    "Foundry адаптирует текст в титры и выбирает графику. Проверьте цифры и формулировки перед публикацией.";
  $("#create-error").hidden = true;
  $("#input-label").textContent = inputNames[mode];
  $("#create-text-label").hidden = audio;
  $("#create-wav-label").hidden = !audio;
  form.elements.content.required = !audio;
  form.elements.audio.required = audio;
  form.elements.content.placeholder = mode === "topic" ? "О чём ролик?" : "Вставьте текст";
}
function fileBase64(file) {
  if (file.size > 32 * 1024 * 1024) throw new Error("Через панель можно загрузить WAV до 32 МБ.");
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("Не удалось прочитать файл."));
    reader.readAsDataURL(file);
  });
}

function onSubmit(selector, fn) {
  const form = $(selector);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const control = event.submitter || form.querySelector(".primary");
    if (control.disabled) return;
    control.disabled = true;
    task(async () => {
      try { await fn(form); }
      finally { control.disabled = false; }
    });
  });
}
$("[data-open=create]").onclick = () => task(async () => {
  const config = await api("/settings");
  const form = $("#create-form");
  form.reset();
  form.elements.planner.value = config.ready.concept && config.ready.board && config.ready.edit ? "foundry" : "local";
  form.elements.language.replaceChildren(...Object.keys(config.voices).map((lang) => option(lang, lang)));
  form.elements.language.value = config.default_language;
  createMode();
  $("#create-dialog").showModal();
});
document.querySelectorAll("[data-close]").forEach((control) => {
  control.onclick = () => control.closest("dialog").close();
});
const createFields = $("#create-form").elements;
for (const field of ["profile","mode","planner"]) createFields[field].onchange = createMode;
$("#example").onclick = async () => {
  if (createFields.content.value.trim() && !confirm("Заменить введённый текст примером?")) return;
  try {
    const data = await api("/examples/" + $("#example-name").value);
    createFields.content.value = data.content;
    $("#create-error").hidden = true;
  } catch (err) {
    $("#create-error").hidden = false;
    $("#create-error").textContent = err.message;
  }
};

onSubmit("#create-form", async (form) => {
  const data = Object.fromEntries(new FormData(form));
  data.fps = Number(data.fps);
  data.review = form.elements.review.checked;
  try {
  data.profile = form.elements.profile.value;
  data.planner = form.elements.planner.value;
  if (data.mode === "audio") data.content = await fileBase64(data.audio);
  if (data.profile === "editorial") {
    const images = Array.from(form.elements.images.files);
    if (images.length > 6 || images.some(f=>f.size>5*1024**2)) throw new Error("Можно добавить до 6 фото размером до 5 МБ каждое.");
    data.photos = await Promise.all(images.map(async f=>({name:f.name,content:await fileBase64(f)})));
  }
  delete data.images;
  delete data.audio;
  data.autostart = true;
  const result = await api("/projects", data);
  $("#create-dialog").close();
  await chooseProject(result.id);
  notice("Проект создан. Студия начала работу.");
  } catch(err) {
    if (!$("#create-dialog").open) throw err;
    $("#create-error").hidden = false;
    $("#create-error").textContent = err.message;
    $("#create-error").scrollIntoView({block:"nearest"});
  }
});
onSubmit("#revise-form", async (form) => {
  const value = form.elements.text.value.trim();
  if (!value && reviseAction !== "title") throw new Error("Введите текст.");
  const fields = reviseAction === "set-script" ? {script: value} : {scene: form.elements.scene.value, note: value};
  await action(reviseAction, fields);
  $("#revise-dialog").close();
  if (reviseAction === "title") notice("Заголовок сохранён. Для сборки ролика нажмите «Запустить».");
});
$("#prompt-text").oninput = promptStatus;
$("#edit-tab").onclick = () => promptTab(false);
$("#effective-tab").onclick = () => promptTab(true);
$("#reload-prompt").onclick = () => task(() => loadPrompt(selectedPrompt.stage));
onSubmit("#prompt-form", async () => {
  const stage = selectedPrompt.stage;
  const data = await api("/prompts/" + stage, {
    revision: selectedPrompt.revision, content: $("#prompt-text").value,
  });
  if (selectedPrompt.stage === stage) displayPrompt(data);
  notice("Промпт сохранён.");
});
$("#settings-form").elements.language.onchange = (event) => populateVoice(event.target.value);
onSubmit("#settings-form", async (form) => {
  const data = Object.fromEntries(new FormData(form));
  for (const key of ["intro_ms", "outro_ms", "sentence_ms", "comma_ms"]) data[key] = Number(data[key]);
  displaySettings(await api("/settings", data), data.language);
  notice("Настройки сохранены.");
});
window.addEventListener("beforeunload", (event) => {
  if (promptDirty()) event.preventDefault();
});
window.addEventListener("hashchange", () => task(showView));
task(showView);
setInterval(() => {
  if (currentView === "projects" && !document.hidden) refreshProjects().catch(() => {});
}, 2000);
