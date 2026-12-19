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
const promptOrder = ["script", "motion_concept", "sound", "voice", "motion_board", "motion_edit"];
let currentView;
let selectedProject;
let project;
let projectStamp;
let listStamp;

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

const paths = {
  studio:'M4 5h16v14H4z M10 9l5 3-5 3z',
  library:'M3 4h7v7H3z M14 4h7v7h-7z M3 15h7v6H3z M14 15h7v6h-7z',
  sliders:'M3 7h4m4 0h10M3 17h10m4 0h4 M7 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M13 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  settings:'M9 4l1-2h4l1 2 2 1 2-.3 2 3-1 2v4l1 2-2 3-2-.3-2 1-1 2h-4l-1-2-2-1-2 .3-2-3 1-2v-4l-1-2 2-3 2 .3z M8.5 12a3.5 3.5 0 1 0 7 0 3.5 3.5 0 1 0-7 0',
  portrait:'M6 3q0-1 2-1h8q2 0 2 2v16q0 2-2 2H8q-2 0-2-2z M11 19h2',
  script:'M5 2h10l4 4v16H5z M14 2v5h5M8.5 11h7m-7 4h5',
  spark:'M10 5Q11 13 18 14Q11 15 10 22Q9 15 2 14Q9 13 10 5Z M18 1v7M14.5 4.5h7',
  mic:'M9 5a3 3 0 0 1 6 0v6a3 3 0 1 1-6 0z M5 10v1a7 7 0 0 0 14 0v-1M12 18v4M9 22h6',
  wand:'M3 18L16 5l3 3L6 21z M13 8l3 3 M5 4v5M2.5 6.5h5 M19 14v5M16.5 16.5h5',
  upload:'M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5',
  photo:'M12 4H5Q3 4 3 6v12q0 2 2 2h14q2 0 2-2v-6 M3 17l6-6 5 5 3-3 4 4 M18 2v7m-3.5-3.5h7 M7 8h.1',
  wave:'M3 10v4 M7.5 6v12 M12 2v20 M16.5 7v10 M21 9v6',
  music:'M9 17V5l11-2v12 M9 17a3 3 0 1 1-3-3h3 M20 15a3 3 0 1 1-3-3h3 M9 9l11-2',
  chevron:'M9 5l7 7-7 7', back:'M15 5l-7 7 7 7', arrow:'M4 12h16m-7-7 7 7-7 7',
  plus:'M12 4v16M4 12h16', play:'M7 4l12 8-12 8z', pause:'M8 5v14M16 5v14',
  layers:'M12 2l10 5-10 5L2 7zM2 12l10 5 10-5M2 17l10 5 10-5',
};
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 24 24');
  svg.setAttribute('aria-hidden','true');
  const path=document.createElementNS(svg.namespaceURI,'path');
  path.setAttribute('d',paths[name]);
  svg.append(path);
  svg.classList.add('ico');
  return svg;
}
document.querySelectorAll('[data-icon]').forEach(node => node.prepend(icon(node.dataset.icon)));
let items=[], mode='script', sampleIndex=0;
const forms=$("#create-form").elements;
const when = seconds => Math.floor(seconds/60)+':'+String(Math.floor(seconds%60)).padStart(2,'0');
const samples=[
  ['Почему тратим<br>больше?', 'pink', 'M15 42h70v16H15zM21 58v29h58V58M49 42v45M49 41C6 38 22 4 39 21Q47 30 49 41C92 38 76 4 60 21Q51 31 49 41Z'],
  ['Что в корзине?', 'lime', 'M11 17h13l12 48h42l10-34H30M45 80a5 5 0 1 1-10 0 5 5 0 1 1 10 0M78 80a5 5 0 1 1-10 0 5 5 0 1 1 10 0'],
  ['Рост выручки','orange','M15 85V57h15v28zM43 85V45h15v40zM71 85V30h15v55z M15 41l24-18 13 4 25-17m-16 0h16v14']
];
function sample(index) {
  sampleIndex=(index+samples.length)%samples.length;
  const [title,color,drawing]=samples[sampleIndex];
  const card=el('div',{className:'poster '+color});
  // Sample artwork is local and independent of the user's script.
  card.innerHTML='<strong>'+title+'</strong><div><svg viewBox="0 0 100 100"><path d="'+drawing+'"/></svg></div>';
  $('#sample').replaceChildren(card);
  $('#dots').replaceChildren(...samples.map((_,i)=>{
    const dot=button('',()=>sample(i),i===sampleIndex?'chosen':'');
    dot.ariaLabel='Кадр '+(i+1);return dot;
  }));
}
sample(0);
$('#back').onclick=()=>sample(sampleIndex-1);
$('#forward').onclick=()=>sample(sampleIndex+1);
const music=new Audio();
music.preload='none';
music.src='/music.wav';
const listen=$('#listen');
music.onplaying=()=>{listen.replaceChildren(icon('pause'));listen.setAttribute('aria-label','Пауза');};
music.onpause=()=>{listen.replaceChildren(icon('play'));listen.setAttribute('aria-label','Послушать музыку');};
listen.onclick=()=>task(async()=>{if(music.paused) await music.play(); else music.pause();});
function updateConfig(c) {
  const ready=c.speech_configured && c.region && Object.values(c.ready).every(Boolean);
  $('#connection').textContent=ready?'Azure настроен':'Настроить Azure';
  $('#connection').classList.toggle('connected',Boolean(ready));
  const name=c.voices[c.default_language].name.split('-').at(-1).replace('Neural','');
  $('#voice-name').textContent=mode==='audio'?'Из файла':mode==='ssml'?'Из SSML':name==='Dmitry'?'Дмитрий':name;
}
async function showView() {
  const [hash,id]=location.hash.slice(1).split('/');
  currentView=['projects','prompts','settings','video'].includes(hash)?hash:'studio';
  music.pause();
  document.querySelectorAll('.view').forEach(s=>{s.hidden=s.id!==currentView;});
  document.querySelectorAll('.topbar a').forEach(a=>{
    if(a.hash==='#'+(currentView==='video'?'projects':currentView)) a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  });
  $('#project-content video')?.pause();
  window.scrollTo(0,0);
  if(currentView==='video'){
    project=null;
    selectedProject=id;
    projectStamp=null;
    $('#project-content').replaceChildren(caption('Загрузка…'));
    await refreshProjects();
  }else if(['studio','projects'].includes(currentView)) await refreshProjects();
  if(currentView==='prompts' && !selectedPrompt) await loadPromptList();
  if(!providerSettings) await loadSettings();
}
function mediaUrl(p,file) {
  return '/api/projects/'+p.id+'/preview/'+file+'?v='+(p.version||p.done?.render?.version||'');
}
function shortTitle(value){
  const text=value.replace(/^#+\s+/, '').replace(/\s+/g,' ').trim();
  const firstQuestion=text.match(/^.{1,62}?[?!](?=\s|$)/u);
  if(firstQuestion) return firstQuestion[0];
  if(text.length<64) return text;
  const head=text.slice(0,61).replace(/\s+\S*$/,'').replace(/[,.:—–-]+$/,'');
  return head+'…';
}
function gallery(node,rows) {
  const cards=rows.map(p=>{
    const card=el('a',{href:'#video/'+p.id,className:'project-card'});
    const art=el('div',{className:'thumb'});
    if(p.cover) {
      const url=mediaUrl(p,'cover.jpg');
      art.append(el('img',{className:'wash',src:url,alt:''}),el('img',{className:'cover',src:url,alt:''}));
    } else if(p.version) {
      art.append(el('video',{preload:'metadata',muted:true,src:mediaUrl(p,'video.mp4')+'#t=0.4'}));
    } else art.append(icon('studio'));
    if(p.seconds) art.append(el('span',{className:'duration'},when(p.seconds)));
    if(p.status!=='complete') art.append(badge(p.status));
    card.append(art,el('strong',{title:shortTitle(p.title)},shortTitle(p.title)),
      caption(new Date(p.updated*1000).toLocaleDateString('ru',{day:'numeric',month:'long'})+' · '+(p.profile==='studio'?'С голосом и музыкой':'Архив')));
    return card;
  });
  node.replaceChildren(...cards);
  if(!cards.length) node.append(caption(items.length?'Ничего не найдено':'Здесь появится первое видео.'));
}
function drawLibrary(){
  if(currentView==='studio') gallery($('#recent'),items.slice(0,4));
  if(currentView==='projects') gallery($('#project-list'),items.filter(p=>p.title.toLowerCase().includes($('#search').value.trim().toLowerCase())));
}
$('#search').oninput=drawLibrary;
async function refreshProjects(){
  const view=currentView;
  if(view==='video'){
    const id=selectedProject;
    const data=await api('/projects/'+id);
    if(view===currentView && id===selectedProject) showProject(data);
    return;
  }
  const list=await api('/projects');
  if(list.some(p=>p.brief)){
    const link=el('a',{href:'http://127.0.0.1:8766/',className:'primary'},'Открыть обновлённую студию');
    $('main').replaceChildren(caption('На этом порту работает старая версия VideoStudio.'),link);
    return;
  }
  const stamp=view+JSON.stringify(list);
  if(listStamp!==stamp){items=list;listStamp=stamp;drawLibrary();}
}
function artifact(p,name,label=name,preview=false){
  return el('a',{href:preview?mediaUrl(p,name):'/api/projects/'+p.id+'/download/'+encodeURIComponent(name)},label);
}
function showProject(data){
  const stamp=JSON.stringify(data);
  if(stamp===projectStamp)return;
  projectStamp=stamp;
  project=data;
  const busy=data.status==='running'||data.active.length>0;
  const archive=data.brief.profile!=='studio';
  const stopped=data.cancel_requested||data.status==='cancelled';
  const ready=data.status==='complete';
  const approved=data.brief.review.filter(s=>data.done[s]&&data.approved[s]!==data.done[s].version);
  const title=data.brief.title||data.brief.topic||data.script||'Моя озвучка';
  const h=el('header',{className:'page-header'},el('h1',{className:'project-title'},shortTitle(title)),badge(data.status));
  const main=el('section',{className:'panel stack'});
  const preview=el('section',{className:'screen'});
  const hasVideo=data.artifacts.includes('video.mp4');
  const actions=el('div',{className:'toolbar'});
  const player=$('#project-content video');
  let video;
  if(hasVideo){
    const src=mediaUrl(data,'video.mp4');
    video=player?.getAttribute('src')===src?player:el('video',{controls:true,playsInline:true,src,preload:'metadata'});
    if(data.artifacts.includes('cover.jpg'))video.poster=mediaUrl(data,'cover.jpg');
    const download=artifact(data,'video.mp4','Скачать MP4');
    download.className='primary';
    preview.append(video,download);
  } else {
    preview.append(icon('layers'),el('strong',{},data.active.length?data.active.map(k=>stageActions[k]).join(' · '):statusNames[data.status]));
    if(busy) preview.append(el('progress',{max:100,...(data.percent==null?{}:{value:data.percent})}),caption(data.percent==null?'Идёт подготовка…':data.percent+'%'));
  }
  if(data.error||data.worker_error) main.append(el('p',{className:'error'},(data.error||data.worker_error).split('\n')[0]));
  if(!archive) {
    if(busy) actions.append(button('Остановить',()=>action('cancel'),'danger',stopped));
    else if(approved.length) approved.forEach(stage=>actions.append(button('Утвердить и продолжить',()=>action('approve',{stage,continue:true}),'primary')));
    else if(!ready) actions.append(button(stopped?'Продолжить':'Запустить',()=>action('run',{resume:stopped}),'primary'));
  } else main.append(caption('Архивный проект. Его текст можно перенести в студию и сделать новую версию.'));
  if(!archive && !ready){
    main.append(el('h2',{},'Подготовка видео'),el('ol',{className:'stage-list'},...data.stages.map(stage=>{
      const status=data.active.includes(stage)?'running':approved.includes(stage)?'awaiting_approval':data.done[stage]?'done':'pending';
      return el('li',{className:'stage'},el('span',{className:'stage-dot '+status}),el('span',{},stageActions[stage]),caption(statusNames[status]));
    })));
  }
  if(data.script){
    const script=el('details',{open:!ready},el('summary',{},'Сценарий'),el('pre',{className:'script-preview'},data.script));
    if(!busy&&!archive&&['topic','script'].includes(data.brief.mode))script.append(button('Изменить сценарий',()=>revise('set-script')));
    main.append(script);
    if(!busy) actions.append(button('Новая версия по тексту',()=>{
      chooseMode('script');forms.content.value=data.script;count();location.hash='studio';
    }));
  }
  main.append(actions);
  if(data.timeline?.length && !archive){
    main.append(el('h2',{},'Сцены'));
    const rows=el('div',{className:'timeline'});
    data.timeline.forEach((s,i)=>{
      const name=data.scene_titles[s.id];
      const jump=button('',()=>{if(video){video.pause();video.currentTime=s.start+.42;if(matchMedia('(max-width:790px)').matches)video.scrollIntoView({block:'center'});}},'jump',!video);
      jump.append(el('span',{},when(s.start)),el('strong',{},name.replaceAll('*','')));
      const row=el('div',{className:'shot'},jump);
      if(!busy && s.id!=='cta') row.append(button('Заголовок',()=>revise('title',s.id),'link'),button('Графика',()=>revise('scene',s.id),'link'));
      rows.append(row);
    });
    if(video){
      const follow=()=>{
        const index=data.timeline.findLastIndex(s=>s.start<=video.currentTime);
        const active=rows.children[index];
        if(!active || active.hasAttribute('aria-current'))return;
        rows.querySelector('[aria-current]')?.removeAttribute('aria-current');
        active.setAttribute('aria-current','step');
        const offset=active.getBoundingClientRect().top-rows.getBoundingClientRect().top;
        if(!video.paused && (offset<0 || offset+active.offsetHeight>rows.clientHeight)){
          rows.scrollTop+=offset;
        }
      };
      video.ontimeupdate=follow;
      follow();
    }
    main.append(rows);
  }
  if(ready){
    const files=el('div',{className:'artifact-list'});
    for(const [key,label] of Object.entries({'grid.jpg':'Лист кадров','motion.jpg':'Движение','captions.srt':'Субтитры','music.wav':'Музыка','voiceover.wav':'Голос','sources.zip':'Исходники ZIP'})){
      if(data.artifacts.includes(key))files.append(artifact(data,key,label));
    }
    if(!data.artifacts.includes('sources.zip'))files.append(button('Собрать ZIP',()=>action('export'),'link',busy));
    main.append(files);
    const other=data.artifacts.filter(k=>!['grid.jpg','motion.jpg','captions.srt','music.wav','voiceover.wav','sources.zip','video.mp4'].includes(k));
    main.append(el('details',{},el('summary',{},'Файлы и проверка'),el('div',{className:'artifact-list'},...other.map(k=>artifact(data,k)))));
  }
  if(!archive) {
    const select=el('select',{ariaLabel:'Этап'},...data.stages.map(s=>option(s,stageActions[s])));
    select.value='render';
    main.append(el('details',{},el('summary',{},'Управление этапами'),el('div',{className:'toolbar'},select,
      button('Повторить этап',()=>action('rerun',{stage:select.value}),'',busy||stopped))));
  }
  $('#project-content').replaceChildren(h,el('div',{className:'detail-grid'},main,preview));
}

async function action(name, fields = {}) {
  const id = selectedProject;
  const data = await api("/projects/" + id + "/actions", {action: name, ...fields});
  if (selectedProject === id) showProject(data);
  if (name === "export") notice("Исходники собраны.");
  if (name === "cancel") notice("Отправлена команда остановки.");
  await refreshProjects();
}

function revise(kind, sceneId) {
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
  if(sceneId)form.elements.scene.value=sceneId;
  form.elements.text.required = !title;
  form.elements.scene.onchange = () => {
    form.elements.text.value = title ? project.scene_titles[form.elements.scene.value] : scene ? "" : project.script;
  };
  form.elements.scene.onchange();
  $("#revise-error").textContent="";
  $("#revise-dialog").showModal();
}

async function loadPromptList() {
  const list = await api("/prompts");
  const roles = new Map(list.map((role) => [role.stage, role]));
  $("#role-list").replaceChildren(...promptOrder.filter((stage) => roles.has(stage)).map((stage) => {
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
  updateConfig(data);
  const form = $("#settings-form");
  for (const key of ["base_url", "deployment", "region"]) form.elements[key].value = data[key];
  for (const key of ["foundry_key", "speech_key"]) form.elements[key].value = "";
  $("#foundry-key-status").textContent = data.foundry_configured ? "· ключ сохранён" : "· ключ не задан";
  $("#speech-key-status").textContent = data.speech_configured ? "· ключ сохранён" : "· ключ не задан";
  form.elements.language.replaceChildren(...Object.keys(data.voices).map((key) => option(key, key)));
  form.elements.language.value = language;
  populateVoice(language);
  $("#role-models").replaceChildren(...promptOrder.filter((key) => key !== "voice")
    .flatMap((key) => [el("dt", {}, stageNames[key]), el("dd", {}, data.roles[key.replace('motion_', '')] || "Не задана")]));
}
async function loadSettings() { displaySettings(await api("/settings")); }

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
const drafts={script:'',topic:'',ssml:''};
function chooseMode(value){
  if(mode!=='audio') drafts[mode]=forms.content.value;
  mode=value;
  $('#create-error').hidden=true;
  document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===(mode==='ssml'?'script':mode))));
  $('#input-label').textContent=mode==='script'?'Текст сценария':inputNames[mode];
  $('#script-editor').hidden=mode==='audio';
  $('#wav').hidden=mode!=='audio';
  $('#example').hidden=mode==='audio';
  forms.content.required=mode!=='audio';
  forms.audio.required=mode==='audio';
  forms.content.value=drafts[mode]||'';
  forms.content.placeholder=mode==='topic'?'О чём будет видео? Расскажите, для кого оно и что важно показать…':'Вставьте готовый сценарий или напишите текст, который прочитает диктор…';
  if(providerSettings)updateConfig(providerSettings);
  count();
}
function count(){
  const len=forms.content.value.length;
  $('#counter').textContent=len+' / 4096';
  $('#counter').classList.toggle('error',len>4096);
}
forms.content.oninput=count;
document.querySelectorAll('[data-mode]').forEach(node=>node.onclick=()=>chooseMode(node.dataset.mode));
$('#example').onclick=()=>{
  if(forms.content.value.trim()&&!confirm('Заменить текст примером?'))return;
  if(mode==='ssml')chooseMode('script');
  forms.content.value=mode==='topic'?'Почему бесплатный подарок увеличивает чек? Объясни за 30 секунд на условном примере покупки косметики.':'Почему бесплатный подарок заставляет нас тратить больше?\nВ вашей корзине косметика на $38.\nПри покупке от $50 вы получите набор миниатюр в подарок.\nДо подарка осталось всего $12.\nВы добавляете ещё один продукт за $15.\nТеперь ваш чек составляет $53.\nЭто эффект нулевой цены. Бесплатные вещи кажутся особенно привлекательными.';
  count();
};
$('#import').onchange=()=>task(async()=>{
  const file=$('#import').files[0];
  if(!file)return;
  if(file.size>65536)throw new Error('Выберите текстовый файл до 64 КБ.');
  const text=await file.text();
  chooseMode(file.name.toLowerCase().endsWith('.ssml')?'ssml':'script');
  forms.content.value=text;
  count();
  $('#import').value='';
});
forms.images.onchange=()=>{
  const n=forms.images.files.length;
  $('#photo-count').textContent=n?'Выбрано '+n+' из 6':'до 6 файлов';
  $('#clear-photos').hidden=!n;
};
$('#clear-photos').onclick=()=>{forms.images.value='';forms.images.onchange();};
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
onSubmit('#create-form',async form=>{
  const error=$('#create-error');
  error.hidden=true;
  try{
    const config=await api('/settings');
    const content=mode==='audio'?await fileBase64(forms.audio.files[0]):forms.content.value.trim();
    if(!content || (mode!=='audio' && content.length>4096))throw new Error('Введите от 1 до 4096 знаков.');
    const images=Array.from(forms.images.files);
    if(images.length>6||images.some(f=>f.size>5*1024**2))throw new Error('Можно добавить до 6 фото по 5 МБ.');
    const photos=await Promise.all(images.map(async f=>({name:f.name,content:await fileBase64(f)})));
    const result=await api('/projects',{mode,content,photos,language:config.default_language,fps:24,review:forms.review.checked,autostart:true});
    form.reset();drafts.script=drafts.topic=drafts.ssml='';chooseMode('script');forms.images.onchange();
    location.hash='video/'+result.id;
  }catch(err){error.hidden=false;error.textContent=err.message;}
});

onSubmit("#revise-form", async (form) => {
  const value = form.elements.text.value.trim();
  if (!value && reviseAction !== "title") throw new Error("Введите текст.");
  const fields = reviseAction === "set-script" ? {script: value} : {scene: form.elements.scene.value, note: value};
  try { await action(reviseAction, fields); }
  catch(err) { $("#revise-error").textContent=err.message; return; }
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
// A project can finish in the CLI while a failed run is still open in the browser.
window.addEventListener('focus', () => {
  if (['studio','projects','video'].includes(currentView) && !$('#revise-dialog').open) {
    refreshProjects().catch(() => {});
  }
});
task(showView);
setInterval(() => {
  if(document.hidden)return;
  const activeVideo=currentView==='video' && (project?.status==='running' || project?.active.length || !project);
  const activeLibrary=['studio','projects'].includes(currentView) && items.some(p=>p.status==='running');
  if(activeVideo || activeLibrary) refreshProjects().catch(() => {});
}, 2000);
