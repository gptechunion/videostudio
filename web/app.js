const $ = (selector) => document.querySelector(selector);
const stageNames = {
  motion_concept: "Визуальный стиль", motion_board: "Текст на экране", motion_edit: "Оформление сцен",
  script: "Сценарист", concept: "Режиссёр", sound: "Произношение и паузы", voice: "Голос диктора",
  board: "Режиссёр монтажа звука", edit: "Монтажёр", render: "Сборка видео",
};
const stageActions = {
  script: "Сценарий", concept: "Выбор оформления", sound: "Подготовка речи",
  voice: "Озвучка", board: "План сцен", edit: "Монтаж", render: "Готовый ролик",
};
const statusNames = {
  ready: "Готов к запуску", running: "В работе", complete: "Готово", failed: "Ошибка",
  awaiting_approval: "На согласовании", cancelled: "Остановлен", interrupted: "Прерван",
  done: "Готово", pending: "Ожидает",
};
const inputNames = {topic: "Тема видео", script: "Готовый сценарий", ssml: "Текст с настройками речи (SSML)", audio: "Запись голоса"};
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
function friendlyError(message) {
  if (!message) return 'Не удалось выполнить действие. Повторите попытку.';
  const line = message.split('\n')[0];
  if (/^(Проверьте настройки Azure Foundry для ролей )/.test(line))
    return 'Откройте настройки и проверьте адрес, модель и ключ Azure Foundry.';
  if (/Проверь номер фото/.test(line)) return 'Не удалось подобрать фото или подписи для сцены. Нажмите «Запустить», чтобы повторить монтаж.';
  if (/endpoint ресурса Azure/.test(line)) return 'Укажите HTTPS-адрес Azure Foundry с окончанием /openai/v1.';
  if (/Промпт не может/.test(line)) return 'Введите инструкцию перед сохранением.';
  if (/^[^а-яё]*$/i.test(line)) return 'Студия не смогла выполнить действие. Проверьте исходные данные и подключение к Azure.';
  return line;
}
async function api(path, data) {
  const response = await fetch("/api" + path, data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json", "X-VideoStudio": "local"},
    body: JSON.stringify(data),
  }).catch(() => { throw new Error("Нет связи со студией. Проверьте, что VideoStudio запущена, и повторите попытку."); });
  const body = await response.json().catch(() => { throw new Error("Не удалось прочитать ответ студии. Обновите страницу."); });
  if (!response.ok) throw new Error(friendlyError(body.error));
  return body;
}

const paths = {
  trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  help:'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20 M9 9a3 3 0 1 1 4.5 2.6Q12 12.4 12 14 M12 17h.01',
  download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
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
  ['burger','Бургер на цветных слоях'],
  ['bill','Чек с ценами и итогом'],
  ['breakfast','Кофе и круассан'],
  ['comparison','План и покупка на общей шкале']
];
function poster(index) {
  const [file,alt]=samples[index];
  return el('img',{className:'poster',src:'/samples/'+file+'.jpg',alt});
}
function sample(index) {
  sampleIndex=(index+samples.length)%samples.length;
  $('#sample-number').textContent='Кадр '+(sampleIndex+1)+' из '+samples.length;
  $('#sample').replaceChildren(poster(sampleIndex));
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
  $('#connection').textContent=ready?'Azure настроен':'Подключить Azure';
  $('#connection').title='Проверяем заполнение настроек. Доступ к Azure проверяется при запуске видео.';
  $('#setup-note').hidden=Boolean(ready);
  $('#connection').classList.toggle('connected',Boolean(ready));
  const name=c.voices[c.default_language].name.split('-').at(-1).replace('Neural','');
  const fixedVoice=['audio','ssml'].includes(mode);
  if(fixedVoice) $('.voice').removeAttribute('href');
  else $('.voice').href='#settings';
  $('.voice>span:last-child').hidden=fixedVoice;
  $('#voice-name').textContent=mode==='audio'?'Из файла':mode==='ssml'?'Из SSML':name==='Dmitry'?'Дмитрий':name;
}
async function showView() {
  const [hash,id]=location.hash.slice(1).split('/');
  if(currentView==='projects') {
    selection.clear();
    listStamp=null;
  }
  currentView=['projects','prompts','settings','video'].includes(hash)?hash:'studio';
  music.pause();
  document.title=({studio:'Создать видео',projects:'Мои видео',settings:'Настройки',prompts:'Инструкции ИИ',video:'Проект'})[currentView]+' · VideoStudio';
  if(hash==='guide' || (currentView==='studio' && !guideSeen)) openGuide();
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
let libraryFilter='current', trashed=[], selectable=[], requestNumber=0;
const selection=new Set();
const deleteDialog=$('#delete-dialog');

function syncSelection(){
  const n=selection.size;
  $('#select-all').checked=n>0 && n===selectable.length;
  $('#select-all').indeterminate=n>0 && n<selectable.length;
  $('#selected-count').textContent=n?'Выбрано '+n+' из '+selectable.length:'';
  $('#restore-selected').hidden=!n || libraryFilter!=='trash';
  $('#remove-selected').hidden=!n;
  $('#remove-selected').textContent=libraryFilter==='trash'?'Удалить навсегда':'В корзину';
  document.querySelectorAll('.pick').forEach(box=>{box.checked=selection.has(box.value);});
}
$('#select-all').onchange=e=>{
  selection.clear();
  if(e.target.checked) selectable.forEach(p=>selection.add(p.id));
  syncSelection();
};
$('#remove-selected').onclick=()=>askRemoval(selectable.filter(p=>selection.has(p.id)));
$('#restore-selected').onclick=()=>task(()=>changeProjects('restore',[...selection]));

async function changeProjects(action,ids){
  const result=await api('/library',{action,ids,permanent:action==='purge'});
  deleteDialog.close();
  selection.clear();
  listStamp=null;
  if(currentView==='video' && result.changed.includes(selectedProject)){
    $('#project-content').replaceChildren();
    location.hash='projects';
  }else await refreshProjects();
  const verb={restore:'Восстановлено',trash:'Перемещено в корзину',purge:'Удалено навсегда'}[action];
  const missed=result.skipped.length;
  notice(verb+' — '+result.changed.length+(missed?'. Не удалось обработать — '+missed+'. Проверьте, завершилась ли сборка и закрыты ли файлы.':''),!!missed);
}
function askRemoval(rows){
  if(!rows.length) return;
  const purge=rows[0].status==='trashed';
  const ids=rows.map(p=>p.id);
  $('#delete-heading').textContent=purge?'Удалить навсегда?':'Переместить в корзину?';
  $('#delete-name').textContent=rows.length===1?'«'+rows[0].title+'»':'Выбрано проектов — '+ids.length;
  $('#delete-copy').textContent=(purge?'Сценарии, загруженные материалы и все версии проектов будут удалены без возможности восстановления. ':'Проекты можно восстановить из корзины. ')+
    'Копии MP4 в папках «Готовые видео» и «Архив» останутся на компьютере.';
  const submit=$('#confirm-delete'), error=$('#delete-error');
  error.hidden=true;
  submit.textContent=purge?'Удалить навсегда':'В корзину';
  submit.onclick=async()=>{
    submit.disabled=true;
    try{await changeProjects(purge?'purge':'trash',ids);}
    catch(err){error.textContent=err.message;error.hidden=false;}
    finally{submit.disabled=false;}
  };
  deleteDialog.showModal();
}
function removalButton(p){
  const label=p.status==='trashed'?'Удалить навсегда':'Удалить';
  const b=button('',()=>askRemoval([p]),'remove-card');
  b.title=label;
  b.setAttribute('aria-label',label+' — '+p.title);
  b.append(icon('trash'));
  return b;
}
function projectRow(p,card,action){
  const row=el('article',{className:'library-card'},card);
  const footer=el('div',{className:'card-actions'},action);
  if(p.status!=='running'){
    const box=el('input',{type:'checkbox',className:'pick',value:p.id});
    box.setAttribute('aria-label','Выбрать — '+p.title);
    box.onchange=()=>{if(box.checked)selection.add(p.id);else selection.delete(p.id);syncSelection();};
    row.prepend(box);
    footer.append(removalButton(p));
  }
  row.append(footer);
  return row;
}
const libraryLabels = {
  trash:'Корзина пуста.',
  current:'Здесь будут ваши новые проекты.',
  progress:'Сейчас нет незавершённых проектов.',
  complete:'Здесь появятся готовые видео.',
  archive:'В архиве пока нет видео.'
};
function gallery(node,rows) {
  const cards=rows.map(p=>{
    if(p.status==='trashed'){
      const info=el('div',{className:'trash-info'},el('strong',{},p.title),
        caption('Изменён '+new Date(p.updated*1000).toLocaleDateString('ru')));
      return projectRow(p,info,button('Восстановить',()=>changeProjects('restore',[p.id]),'link'));
    }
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
    const date=new Date(p.updated*1000).toLocaleDateString('ru',{day:'numeric',month:'long',year:'numeric'});
    card.append(art,el('strong',{title:p.title},shortTitle(p.title)),caption(date));
    if(node.id==='recent') return card;
    if(p.status==='complete' && p.version) {
      const file=artifact(p,'video.mp4','Скачать MP4');
      file.className='link';
      file.setAttribute('aria-label','Скачать MP4 — '+p.title);
      file.prepend(icon('download'));
      return projectRow(p,card,file);
    } else {
      const label={failed:'Посмотреть ошибку',awaiting_approval:'Проверить',running:'Следить за сборкой'};
      return projectRow(p,card,el('a',{className:'link',href:card.href},label[p.status]||'Продолжить'));
    }
  });
  node.replaceChildren(...cards);
  if(!cards.length) {
    const searching=node.id==='project-list' && $('#search').value.trim();
    const empty=el('div',{className:'empty'},caption(searching?'В этом разделе ничего не найдено.':libraryLabels[node.id==='recent'?'current':libraryFilter]));
    if(searching) empty.append(button('Сбросить поиск',()=>{$('#search').value='';drawLibrary();},'link'));
    else if(currentView==='projects' && libraryFilter==='trash') empty.append(button('К проектам',()=>{libraryFilter='current';drawLibrary();},'link'));
    else if(currentView==='projects') empty.append(el('a',{className:'link',href:'#studio'},'Создать первое видео'));
    else empty.append(button('Как создать видео',openGuide,'link'));
    node.append(empty);
  }
}
function drawLibrary(){
  const current=items.filter(p=>p.profile==='studio');
  if(currentView==='studio') gallery($('#recent'),current.slice(0,4));
  if(currentView!=='projects') return;
  const groups={
    current, progress:current.filter(p=>p.status!=='complete'),
    complete:current.filter(p=>p.status==='complete'),
    trash:trashed, archive:items.filter(p=>p.profile!=='studio')
  };
  document.querySelectorAll('[data-library]').forEach(b=>{
    b.setAttribute('aria-pressed',String(b.dataset.library===libraryFilter));
    b.querySelector('span').textContent=groups[b.dataset.library].length;
  });
  const query=$('#search').value.trim().toLowerCase();
  const rows=groups[libraryFilter].filter(p=>p.title.toLowerCase().includes(query));
  selectable=rows.filter(p=>p.status!=='running');
  const available=new Set(selectable.map(p=>p.id));
  for(const id of selection) if(!available.has(id)) selection.delete(id);
  $('#batch').hidden=!selectable.length;
  $('#library-summary').textContent=libraryFilter==='trash'?'Восстановите проект или удалите его навсегда. Сохранённые копии MP4 останутся на компьютере.':libraryFilter==='archive'?'Видео из прежних версий студии. Их можно посмотреть, скачать или взять за основу нового проекта.':
    libraryFilter==='progress'?'Чтобы удалить проект в процессе сборки, сначала остановите его.':
    'Готовые ролики также сохраняются на компьютере в папке «Студия → Готовые видео».';
  gallery($('#project-list'),rows);
  syncSelection();
}
document.querySelectorAll('[data-library]').forEach(b=>{
  b.append(el('span',{ariaHidden:'true'}));
  b.onclick=()=>{selection.clear();libraryFilter=b.dataset.library;drawLibrary();};
});
$('#search').oninput=()=>{selection.clear();drawLibrary();};
async function refreshProjects(){
  const view=currentView;
  if(view==='video'){
    const id=selectedProject;
    let data;
    try { data=await api('/projects/'+id); }
    catch(err) {
      if(view===currentView && id===selectedProject && !project){
        $('#project-content').replaceChildren(caption(err.message),button('Загрузить снова',refreshProjects));
        return;
      }
      throw err;
    }
    if(view===currentView && id===selectedProject) showProject(data);
    return;
  }
  const token=++requestNumber;
  const [list,trash]=await Promise.all([api('/projects'),view==='projects'?api('/trash'):[]]);
  if(token!==requestNumber || view!==currentView)return;
  trashed=trash;
  if(list.some(p=>p.brief)){
    const link=el('a',{href:'http://127.0.0.1:8766/',className:'primary'},'Открыть обновлённую студию');
    $('main').replaceChildren(caption('На этом порту работает старая версия VideoStudio.'),link);
    return;
  }
  const stamp=view+JSON.stringify([list,trash]);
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
  const title=data.display_title||data.brief.title||data.brief.topic||data.script||'Моя озвучка';
  const h=el('header',{className:'page-header'},el('h1',{className:'project-title'},shortTitle(title)),badge(data.status));
  const main=el('section',{className:'panel stack'});
  const steps={...stageActions};
  if(data.brief.mode==='audio') Object.assign(steps,{script:'Распознавание речи',voice:'Подготовка записи'});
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
    preview.append(icon('layers'),el('strong',{},data.active.length?data.active.map(k=>steps[k]).join(' · '):statusNames[data.status]));
    if(busy) preview.append(el('progress',{max:100,...(data.percent==null?{}:{value:data.percent})}),caption(data.percent==null?'Идёт подготовка…':data.percent+'%'));
  }
  if(data.error||data.worker_error) {
    const raw=data.error||data.worker_error;
    const message=friendlyError(raw);
    main.append(el('p',{className:'error'},message));
    if(raw!==message) main.append(el('details',{},el('summary',{},'Подробности ошибки'),el('pre',{},raw)));
  }
  if(!archive && !ready) {
    if(busy) main.append(caption('Можно перейти в «Мои видео». Студия продолжит работу, пока запущена на компьютере.'));
    else if(approved.length) main.append(caption(['audio','ssml'].includes(data.brief.mode)?
      'Проверьте текст. Для замены записи или файла создайте новое видео.':
      'Прочитайте сценарий ниже. При необходимости измените его, затем утвердите текст для озвучки.'));
    else if(!stopped) main.append(caption('Нажмите «Запустить», чтобы продолжить сборку видео.'));
  }

  if(!archive) {
    if(busy) actions.append(button('Остановить',()=>action('cancel'),'danger',stopped));
    else if(approved.length) approved.forEach(stage=>actions.append(button('Утвердить и продолжить',()=>action('approve',{stage,continue:true}),'primary')));
    else if(!ready) actions.append(button(stopped?'Продолжить':'Запустить',()=>action('run',{resume:stopped}),'primary'));
  } else main.append(caption('Архивный проект. Его текст можно перенести в студию и сделать новую версию.'));
  if(!archive && !ready){
    main.append(el('h2',{},'Подготовка видео'),el('ol',{className:'stage-list'},...data.stages.map(stage=>{
      const status=data.active.includes(stage)?'running':approved.includes(stage)?'awaiting_approval':data.done[stage]?'done':'pending';
      return el('li',{className:'stage'},el('span',{className:'stage-dot '+status}),el('span',{},steps[stage]),caption(statusNames[status]));
    })));
  }
  if(data.script){
    const script=el('details',{open:!ready},el('summary',{},'Сценарий'),el('pre',{className:'script-preview'},data.script));
    if(!busy&&!archive&&['topic','script'].includes(data.brief.mode))script.append(button('Изменить сценарий',()=>revise('set-script')));
    main.append(script);
    if(!busy) actions.append(button('Скопировать текст в студию',()=>{
      if((mode==='script'?forms.content.value:drafts.script).trim()&&!confirm('Заменить черновик в студии текстом этого проекта?'))return;
      chooseMode('script');forms.content.value=data.script;count();location.hash='studio';
    }));
  }
  if(!busy)actions.append(button('Удалить проект',()=>askRemoval([{id:data.id,title,status:data.status}]),'danger'));
  main.append(actions);
  if(data.timeline?.length && !archive){
    main.append(el('h2',{},'Сцены'));
    if(video) main.append(caption('Нажмите на сцену для просмотра. «Заголовок» меняет текст на экране, «Графика» — оформление сцены.'));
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
    for(const [key,label] of Object.entries({'grid.jpg':'Все сцены (JPG)','motion.jpg':'Кадры анимации (JPG)','captions.srt':'Субтитры (SRT)','music.wav':'Музыка','voiceover.wav':'Голос','sources.zip':'Скачать исходники (ZIP)'})){
      if(data.artifacts.includes(key))files.append(artifact(data,key,label));
    }
    if(!data.artifacts.includes('sources.zip'))files.append(button('Подготовить архив исходников',()=>action('export'),'link',busy));
    main.append(el('h2',{},'Скачать материалы'),files);
    const other=data.artifacts.filter(k=>!['grid.jpg','motion.jpg','captions.srt','music.wav','voiceover.wav','sources.zip','video.mp4'].includes(k));
    main.append(el('details',{},el('summary',{},'Технические файлы и отчёты'),el('div',{className:'artifact-list'},...other.map(k=>artifact(data,k)))));
  }
  if(!archive) {
    const select=el('select',{ariaLabel:'Этап'},...data.stages.map(s=>option(s,steps[s])));
    select.value='render';
    main.append(el('details',{},el('summary',{},'Повторить отдельный этап'),caption('Студия заново выполнит выбранный этап. Последующие этапы потребуется запустить снова. Возможны расходы в Azure.'),el('div',{className:'toolbar'},select,
      button('Повторить этап',()=>action('rerun',{stage:select.value}),'',busy||stopped))));
  }
  $('#project-content').replaceChildren(h,el('div',{className:'detail-grid'},main,preview));
}

async function action(name, fields = {}) {
  const id = selectedProject;
  const data = await api("/projects/" + id + "/actions", {action: name, ...fields});
  if (selectedProject === id) showProject(data);
  if (name === "export") notice("Готовим архив. Ссылка появится в разделе «Скачать материалы».");
  if (name === "scene") notice("Обновляем графику. Когда сцена будет готова, нажмите «Запустить».");
  if (name === "cancel") notice("Останавливаем работу. Позже её можно продолжить.");
  await refreshProjects();
}

function revise(kind, sceneId) {
  reviseAction = kind;
  const form = $("#revise-form");
  const scene = kind === "scene";
  const title = kind === "title";
  $("#revise-title").textContent = title ? "Изменить заголовок" : scene ? "Переделать сцену" : "Изменить сценарий";
  $("#revise-label").textContent = title ? "Заголовок без цифр и знаков валюты" :
    scene ? "Что изменить в оформлении?" : "Текст для диктора";
  $("#revise-hint").textContent = title ? "До 5 слов и 44 знаков. Обрамите *главное* звёздочками. Чтобы вернуть исходный заголовок, очистите поле." :
    scene ? "Например, замените корзину на подарок. ИИ изменит только выбранную сцену. Затем нажмите «Запустить»." :
    "После сохранения нажмите «Запустить». Студия заново подготовит озвучку и сцены.";
  $("#scene-field").hidden = !scene && !title;
  form.elements.scene.replaceChildren(...project.scenes.filter(id=>id!=="cta").map((id,i) =>
    option(id, "Сцена "+(i+1)+" · "+project.scene_titles[id].replaceAll("*",""))));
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
    "Это справочный текст. Чтобы изменить голос, скорость или паузы, откройте настройки." : "";
  $("#context-docs").textContent = data.documents.length ?
    "Инструкция, правила оформления (" + data.documents.join(", ") + ") и схема ответа." :
    "Сохранённая инструкция и формат ответа ИИ.";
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
  form.elements.image_deployment.value = data.image_deployment || "";
  for (const key of ["foundry_key", "speech_key"]) form.elements[key].value = "";
  $("#foundry-key-status").textContent = data.foundry_configured ? "· ключ сохранён" : "· ключ не задан";
  $("#speech-key-status").textContent = data.speech_configured ? "· ключ сохранён" : "· ключ не задан";
  form.elements.language.replaceChildren(...Object.keys(data.voices).map((key) => option(key, key==="ru-RU"?"Русский":key)));
  form.elements.language.value = language;
  populateVoice(language);
  $("#role-models").replaceChildren(...promptOrder.filter((key) => key !== "voice")
    .flatMap((key) => [el("dt", {}, stageNames[key]), el("dd", {}, data.roles[key.replace('motion_', '')] || "Не задана")]));
}
async function loadSettings() { displaySettings(await api("/settings")); }

function fileBase64(file) {
  if (file.size > 32 * 1024 * 1024) throw new Error("Выберите запись WAV размером до 32 МБ.");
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
  $('#input-label').textContent=mode==='script'?'Текст для диктора':inputNames[mode];
  $('#mode-tip').textContent={
    script:'Вставьте только речь диктора, без заголовка и пометок. Можно загрузить TXT, MD или SSML.',
    topic:'Опишите идею, аудиторию и желаемую длительность. ИИ напишет сценарий.',
    audio:'Студия сохранит ваш голос и подберёт графику по произнесённым словам.',
    ssml:'Студия возьмёт голос и произношение из разметки файла.'
  }[mode];
  $('#review-label').textContent=mode==='audio'?'Проверить распознанный текст':'Проверить текст до озвучки';
  $('#input-label').htmlFor=mode==='audio'?'voice-file':'content';
  $('#import').closest('label').hidden=mode==='topic';
  $('#script-editor').hidden=mode==='audio';
  $('#wav').hidden=mode!=='audio';
  $('#example').hidden=mode==='audio';
  forms.content.required=mode!=='audio';
  forms.audio.required=mode==='audio';
  forms.content.value=drafts[mode]||'';
  forms.content.placeholder=mode==='topic'?'Например, объясните за 30 секунд, как магазины выбирают размер скидки…':'Напишите или вставьте текст…';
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
  $('#import').value='';
  if(file.size>65536)throw new Error('Выберите текстовый файл до 64 КБ.');
  if(!/\.(txt|md|ssml)$/i.test(file.name))throw new Error('Выберите текстовый файл TXT, MD или SSML.');
  const text=await file.text();
  const target=file.name.toLowerCase().endsWith('.ssml')?'ssml':'script';
  if((target===mode?forms.content.value:drafts[target]).trim()&&!confirm('Заменить текст содержимым файла?'))return;
  chooseMode(target);
  forms.content.value=text;
  count();
});
forms.images.onchange=()=>{
  const n=forms.images.files.length;
  $('#photo-count').textContent=n?'Выбрано '+n+' из 6':'До 6 фото по 5 МБ';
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
  if (!value && reviseAction !== "title") {
    $("#revise-error").textContent="Введите текст перед сохранением.";
    return;
  }
  const fields = reviseAction === "set-script" ? {script: value} : {scene: form.elements.scene.value, note: value};
  try { await action(reviseAction, fields); }
  catch(err) { $("#revise-error").textContent=err.message; return; }
  $("#revise-dialog").close();
  if (reviseAction !== "scene") notice("Изменения сохранены. Для сборки видео нажмите «Запустить».");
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
  notice("Инструкция сохранена.");
});
$("#settings-form").elements.language.onchange = (event) => populateVoice(event.target.value);
onSubmit("#settings-form", async (form) => {
  const data = Object.fromEntries(new FormData(form));
  for (const key of ["intro_ms", "outro_ms", "sentence_ms", "comma_ms"]) data[key] = Number(data[key]);
  displaySettings(await api("/settings", data), data.language);
  notice("Настройки сохранены.");
});
const guide = $('#guide');
const guideKey = 'videostudio.guide.v1';
let guideSeen = false;
try { guideSeen = localStorage.getItem(guideKey) === 'seen'; } catch { /* Private browsing */ }
let guideIndex;
const guideSteps = [
  ['С чего начать видео?', 'Есть готовый текст? Вставьте его во вкладке «Сценарий». Если есть только идея, выберите «Тема», и ИИ напишет сценарий. Свою запись в формате WAV можно загрузить во вкладке «Моя озвучка».'],
  ['Проверьте текст и звук', 'Нажмите ▶ рядом с музыкой, чтобы её послушать. Хотите прочитать сценарий до записи голоса? Отметьте «Проверить текст до озвучки» и нажмите «Создать видео». После проверки выберите «Утвердить и продолжить».'],
  ['Отредактируйте и скачайте', 'Откройте проект в разделе «Мои видео». Нажмите на название сцены, чтобы перейти к ней. После правок нажмите «Запустить» и дождитесь сборки. Готовое видео можно скачать в формате MP4.']
];
function showStep(index) {
  guideIndex = index;
  const art = $('.guide-art');
  art.dataset.step = index;
  if (index === 0) art.replaceChildren(poster(1), poster(2), poster(0));
  if (index === 1) {
    const wave = el('div', {className:'guide-wave'}, icon('play'));
    for (let i=0; i<37; i++) {
      const bar = el('i');
      bar.style.height = (8 + Math.abs(Math.sin(i*.34)*Math.cos(i*.92))*40)+'px';
      wave.append(bar);
    }
    art.replaceChildren(wave);
  }
  if (index === 2) art.replaceChildren(poster(2), el('strong',{},icon('download'),'Скачать MP4'));
  $('#guide-step').textContent = 'Шаг '+(index+1)+' из '+guideSteps.length;
  [...$('#guide-progress').children].forEach((bar,i)=>bar.classList.toggle('filled',i<=index));
  $('#guide-title').textContent = guideSteps[index][0];
  $('#guide-copy').textContent = guideSteps[index][1];
  $('#guide-prev').textContent = index ? 'Назад' : 'Пропустить';
  $('#guide-next').replaceChildren(index===guideSteps.length-1 ? 'Понятно' : 'Далее', icon('arrow'));
  guide.scrollTop = 0;
}
function openGuide() {
  music.pause();
  $('#project-content video')?.pause();
  showStep(0);
  guide.showModal();
  $('#guide-next').focus({preventScroll:true});
}
$('#guide-open').onclick = openGuide;
$('#guide-prev').onclick = () => guideIndex ? showStep(guideIndex-1) : guide.close();
$('#guide-next').onclick = () => guideIndex < guideSteps.length-1 ? showStep(guideIndex+1) : guide.close();
guide.onclose = () => {
  guideSeen = true;
  if(location.hash==='#guide') history.replaceState(null,'','#studio');
  try { localStorage.setItem(guideKey,'seen'); } catch { /* Keep the choice for this page. */ }
};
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
chooseMode('script');
task(showView);
setInterval(() => {
  if(document.hidden)return;
  const activeVideo=currentView==='video' && (project?.status==='running' || project?.active.length);
  const activeLibrary=['studio','projects'].includes(currentView) && items.some(p=>p.status==='running');
  if(activeVideo || activeLibrary) refreshProjects().catch(() => {});
}, 2000);
