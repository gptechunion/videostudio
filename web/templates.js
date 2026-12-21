// The server snapshots the selected page when it creates a project.
window.designStudio = (() => {
  const select=$('#page-choice'), dialog=$('#page-dialog'), fields=$('#page-form').elements;
  let sampleIndex=0, templates={}, pages=[], page, chosen='namo', editId='', logo='', timer;
  const slideNames=['Обложка','Показатель','Список'];
  const src=(id,index)=>'/templates/'+id+'-'+index+'.jpg';
  const stored=()=>{try{return localStorage.getItem('studio.page');}catch{return '';}};
  const saveSelection=()=>{try{localStorage.setItem('studio.page',select.value);}catch{/* private tab */}};
  const fileImage=data=>'data:image/png;base64,'+data;

  function voice(){
    if(!['audio','ssml'].includes(mode) && page?.voice)
      $('#voice-name').textContent=page.voice.includes('Svetlana')?'Светлана':'Дмитрий';
    $('.music strong').textContent=page?.gap===25?'Едва слышно':page?.gap===17?'Чуть громче':'Тихое фортепиано';
  }
  function slide(n){
    sampleIndex=(n+3)%3;
    const theme=templates[chosen];
    $('#sample-number').textContent=slideNames[sampleIndex]+' · '+(sampleIndex+1)+' / 3';
    const frame=el('div',{className:'poster design-poster'},el('img',{src:src(chosen,sampleIndex),alt:theme.name+' — '+slideNames[sampleIndex]}));
    if(page){
      const label=el('div',{className:'brand-caption'},page.name);
      label.style.background=theme.paper;
      label.style.color=theme.ink;
      if(page.logo)label.prepend(el('img',{alt:'',src:fileImage(page.logo)}));
      frame.append(label);
    }
    $('#sample').replaceChildren(frame);
    $('#dots').replaceChildren(...slideNames.map((name,i)=>{
      const b=button('',()=>slide(i),i===sampleIndex?'chosen':'');
      b.setAttribute('aria-label',name);return b;
    }));
  }
  function stop(){
    clearInterval(timer);timer=null;
    $('#preview-play').replaceChildren(icon('play'),'Показать слайды');
  }
  function choose(id){
    chosen=templates[id]?id:'namo';
    const theme=templates[chosen];
    document.querySelectorAll('[data-theme]').forEach(node=>node.setAttribute('aria-pressed',String(node.dataset.theme===chosen)));
    $('#preview-name').replaceChildren(icon('layers'),theme.name);
    $('#page-pin').hidden=!page || page.template===chosen;
    $('.demo').style.setProperty('--tint',theme.accent);
    slide(0);
  }
  function pickPage(id){
    page=pages.find(x=>x.id===id);
    select.value=page?.id||'';
    $('#page-edit').hidden=!page;
    saveSelection();
    choose(page?.template||'namo');
    if(providerSettings)updateConfig(providerSettings);
    voice();
  }
  function list(data,id){
    pages=data.pages;
    select.replaceChildren(option('','Без привязки'),...pages.map(p=>option(p.id,p.name)));
    pickPage(id);
  }
  function galleryView(){
    $('#templates').replaceChildren(...Object.entries(templates).map(([key,theme])=>{
      const item=button('',()=>choose(key),'theme-tile');
      item.dataset.theme=key;
      item.setAttribute('aria-label',theme.name+' · '+theme.note);
      const art=el('div',{className:'tile-art'});
      art.style.setProperty('--tint',theme.accent);
      art.style.setProperty('--bg',theme.paper);
      art.append(el('img',{src:src(key,1),alt:''}),el('img',{src:src(key,0),alt:''}),el('span',{className:'tile-check'},'✓'));
      item.append(art,el('strong',{},theme.name),el('small',{},theme.note));
      return item;
    }));
    fields.template.replaceChildren(...Object.entries(templates).map(([key,t])=>option(key,t.name)));
  }
  function setLogo(data){
    logo=data||'';
    $('#logo-box').replaceChildren(logo?el('img',{alt:'Логотип',src:fileImage(logo)}):icon('photo'));
    $('#clear-logo').hidden=!logo;
  }
  function edit(record){
    editId=record?.id||'';
    $('#page-heading').textContent=editId?'Настройки страницы':'Новая страница';
    $('#page-delete').hidden=!editId;
    $('#page-error').hidden=true;
    fields.brand.value=record?.name||'';
    fields.template.value=record?.template||chosen;
    fields.voice.value=record?.voice||'';
    fields.gap.value=record?.gap||20;
    fields.cta.value=record?.cta||'Подпишитесь';
    fields.logo.value='';
    setLogo(record?.logo);
    dialog.showModal();
    fields.brand.focus();
  }
  async function save(data){
    const result=await api('/pages',data);
    dialog.close();
    list(result,data.delete?'':result.id);
    notice(data.delete?'Страница удалена. Проекты сохранены.':'Настройки страницы сохранены');
  }
  function showError(e){
    $('#page-error').hidden=false;
    $('#page-error').textContent=e.message;
  }
  fields.logo.onchange=async()=>{
    const f=fields.logo.files[0];
    if(!f)return;
    try{
      if(f.size>2*1024*1024)throw new Error('Выберите файл до 2 МБ.');
      const data=await fileBase64(f);
      if(fields.logo.files[0]!==f)return;
      $('#page-error').hidden=true;
      setLogo(data);
    }catch(e){showError(e);}
  };
  $('#clear-logo').onclick=()=>{fields.logo.value='';setLogo('');};
  onSubmit('#page-form',async()=>{
    try{
      await save({id:editId,name:fields.brand.value.trim(),template:fields.template.value,
        voice:fields.voice.value,gap:Number(fields.gap.value),cta:fields.cta.value.trim(),logo});
    }catch(e){showError(e);}
  });
  $('#page-delete').onclick=async()=>{
    if(!confirm('Удалить настройки страницы? Созданные проекты останутся в студии.'))return;
    try{await save({id:editId,delete:true});}catch(e){showError(e);}
  };
  $('#page-edit').onclick=()=>edit(page);
  $('#page-add').onclick=()=>edit(null);
  $('#page-pin').onclick=()=>task(()=>save({...page,template:chosen}));
  select.onchange=()=>pickPage(select.value);
  $('#back').onclick=()=>slide(sampleIndex-1);
  $('#forward').onclick=()=>slide(sampleIndex+1);
  $('#preview-play').onclick=()=>{
    if(timer)return stop();
    slide(sampleIndex+1);
    timer=setInterval(()=>slide(sampleIndex+1),2300);
    $('#preview-play').replaceChildren(icon('pause'),'Пауза');
  };
  window.addEventListener('hashchange',stop);
  async function load(){
    const data=await api('/designs');
    templates=data.templates;
    galleryView();
    list(data,stored());
  }
  task(load);
  return {voice,selection(){
    if(!templates[chosen])throw new Error('Шаблоны ещё не загрузились. Обновите страницу.');
    return {template:chosen,page:page?.id||''};
  }};
})();
