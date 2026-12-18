'use strict';
(async () => {
  const $ = id => document.getElementById(id);
  const fail = err => {
    $('error').hidden = false;
    $('error').textContent = err.message || 'Ошибка соединения';
  };
  async function api(url, method='GET', body) {
    const res = await fetch(url,{method,headers:{'Content-Type':'application/json'},
      body:body ? JSON.stringify(body):undefined});
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail==='string' ? data.detail : 'Ошибка запроса. Обновите страницу.');
    return data;
  }
  const {topics,papers:items,related} = await api('/catalog');
  const health = await api('/health');
  $('status').textContent = health.publications+' статей · '+health.fragments+
    ' фрагментов · E5, '+health.dimension+' признака · Qwen '+(health.qwen?'доступна':'отключена');
  const norm = s => s.toLowerCase().replaceAll('ё','е');
  function matches(p,query,topic,year) {
    const text=norm([p.title,p.abstract,p.authors,p.keywords,p.journal].join(' '));
    return (!topic || topic===p.topic) && p.year>=Number(year) &&
      norm(query).trim().split(/\s+/).every(term=>text.includes(term));
  }
  const all=items.map(p=>({p})).sort((a,b)=>b.p.year-a.p.year || a.p.id.localeCompare(b.p.id));
  let state, view='feed', limit=8, feed=[], queue=Promise.resolve(), revision=0;
  const escape = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const fixed = x => x.toFixed(3).replace('.',',');
  const nav = [...document.querySelectorAll('nav button')];
  for (const [k,v] of Object.entries(topics)) $('topic').add(new Option(v,k));
  for (let y=2021;y>=2008;y--) $('year').add(new Option('С '+y,y));

  function save() {
    const name=$('profile').value, data=JSON.parse(JSON.stringify(state)), ticket=++revision;
    $('error').hidden=true;
    queue=queue.then(async()=>{
      await api('/profiles/'+name,'PUT',data);
      if (revision!==ticket) return;
      const result=await api('/recommendations/'+name);
      if (revision===ticket) { feed=result; render(); }
    }).catch(fail);
  }
  async function load() {
    const name=$('profile').value, ticket=++revision;
    $('profile').disabled=true;
    document.querySelector('main').inert=true;
    try {
      await queue;
      const [data, result]=await Promise.all([api('/profiles/'+name),api('/recommendations/'+name)]);
      if (revision!==ticket) return;
      state=data;
      feed=result;
      $('mode').value=state.mode;
      sliders();
      switchView('feed');
    } catch (e) { fail(e); }
    finally { $('profile').disabled=false; document.querySelector('main').inert=false; }
  }
  function sliders() {
    $('sliders').replaceChildren();
    for (const [k,v] of Object.entries(topics)) {
      const row = document.createElement('div');
      row.innerHTML = '<label for="'+k+'">'+v+'<strong></strong></label>'+
        '<input type="range" min="0" max="5" id="'+k+'">';
      const input = row.querySelector('input');
      input.value = state.weights[k] || 0;
      row.querySelector('strong').textContent = input.value;
      input.oninput = () => {
        row.querySelector('strong').textContent = input.value;
        state.weights[k] = Number(input.value);
        save();
      };
      $('sliders').append(row);
    }
  }
  function switchView(name) {
    view = name;
    for (const b of nav) b.classList.toggle('active',b.dataset.view===view);
    $('query').value = $('topic').value = '';
    $('year').value = '0';
    $('only-pdf').checked=false;
    limit = 8;
    render();
  }
  function reason(r,full) {
    if (view!=='feed' || state.mode==='year') return '';
    const parts = [];
    if (r.bonus) parts.push('Вес темы '+state.weights[r.p.topic]+' из 5');
    if (r.source) parts.push('По вашей оценке «'+escape(r.source.title)+'»');
    if (r.common?.length) parts.push('Общие основы слов: '+escape(r.common.join(', ')));
    if (r.penalty) parts.push('Учтена отрицательная оценка');
    if (full && parts.length) parts.push('Расчёт: '+fixed(r.positive)+' − '+fixed(r.penalty)+
      ' + '+fixed(r.bonus)+' = '+fixed(r.score)+' (с округлением)');
    return parts.length ? '<div class="why">'+parts.join(' · ')+'</div>' : '';
  }
  const lookup = new Map(items.map(p=>[p.id,p]));
  const reading = await api('/static/reading.json');
  function readActions(id) {
    const p = lookup.get(id);
    if (!p) return '';
    const ref = reading[id];
    const search = 'https://cyberleninka.ru/search?q='+encodeURIComponent(p.title);
    const url = ref?.article || search;
    const label = ref ? 'Читать статью' : 'Найти статью';
    const title = ref ? 'Открыть оригинал в новой вкладке' : 'Поиск по названию в КиберЛенинке';
    return '<div class="read-actions"><a class="read-original" target="_blank" rel="noopener noreferrer" href="'+
      escape(url).replaceAll('"','&quot;')+'" title="'+title+'">'+label+'</a>'+
      (ref?.pdf ? '<button data-action="pdf" data-id="'+id+'">Читать PDF</button>' :
        '<span>'+(ref ? 'PDF можно проверить на сайте журнала' : 'Поиск по названию в КиберЛенинке')+'</span>')+'</div>';
  }
  let request, activeFile;
  function unload() {
    request?.abort();
    request = null;
    $('pdf-frame').removeAttribute('src');
    $('pdf-frame').hidden = true;
    if (activeFile) URL.revokeObjectURL(activeFile);
    activeFile = null;
  }
  $('reader').addEventListener('close',unload);
  async function openPdf(id) {
    unload();
    const ref = reading[id];
    const p = lookup.get(id);
    if (!ref?.pdf || !p) return;
    const controller = new AbortController();
    request = controller;
    $('pdf-title').textContent = p.title;
    $('pdf-page').href = ref.article;
    $('pdf-tab').href = ref.pdf;
    $('pdf-status').textContent = 'Загружаем PDF с сайта издателя…';
    $('reader').showModal();
    try {
      const response = await fetch('/papers/'+encodeURIComponent(id)+'/pdf',{signal:controller.signal});
      if (!response.ok || response.headers.get('Content-Type')!=='application/pdf') throw Error();
      const file = await response.blob();
      if (request!==controller) return;
      activeFile = URL.createObjectURL(file);
      $('pdf-tab').href = activeFile;
      $('pdf-frame').src = activeFile;
      $('pdf-frame').hidden = false;
      $('pdf-status').textContent = 'Если документ не отображается, откройте PDF отдельно.';
    } catch (e) {
      if (request===controller) $('pdf-status').textContent =
        'Не удалось показать PDF внутри приложения. Проверьте подключение или откройте оригинал на сайте издателя.';
    }
  }
  function card(r,full=false) {
    const {p} = r;
    const mark = state.ratings[p.id];
    const saved = state.saved.includes(p.id);
    const btn = (action,text,on=false) => '<button data-id="'+p.id+'" data-action="'+action+
      '" class="'+(on?'on':'')+'" aria-pressed="'+on+'">'+text+'</button>';
    return '<div class="meta"><span class="tag">'+topics[p.topic]+'</span>'+p.year+' · '+escape(p.archive)+
      (view==='feed' && state.mode!=='year' ? ' · Балл '+fixed(r.score):'')+'</div>'+
      '<h3>'+(full ? escape(p.title) : '<button class="link" data-action="open" data-id="'+p.id+'">'+
      escape(p.title)+'</button>')+'</h3><div class="meta">'+escape(p.authors)+' · '+escape(p.journal)+'</div>'+
      '<p class="'+(full?'':'excerpt')+'">'+escape(p.abstract)+'</p>'+
      (full && p.keywords ? '<p><b>Ключевые слова</b> · '+escape(p.keywords)+'</p>':'')+reason(r,full)+readActions(p.id)+
      '<div class="actions">'+btn('like',mark===1?'Интересно ✓':'Интересно',mark===1)+
      btn('dislike',mark===-1?'Не подходит ✓':'Не подходит',mark===-1)+
      btn('save',saved?'В сохранённых':'Сохранить',saved)+'</div>';
  }
  let rows = [];
  function render() {
    const n = Object.keys(state.ratings).length;
    const weighted = Object.values(state.weights).some(Boolean);
    $('heading').textContent = nav.find(b=>b.dataset.view===view).textContent;
    $('info').textContent = 'Оценок: '+n+' · Сохранено: '+state.saved.length+' · Neo4j';
    $('qa').hidden = view!=='ask';
    $('catalog').hidden = view==='ask';
    const near=related[$('topic').value] || [];
    $('adjacent').textContent=near.length ? 'Связанные темы по онтологии: '+near.map(t=>topics[t]).join(', '):'';
    $('intro').textContent = {
      ask:'Поиск по аннотациям в ChromaDB. Ответ локальной модели Qwen можно сверить с фрагментами.',
      feed: state.mode==='year' ? 'Сначала новые публикации. Веса и оценки не влияют на порядок.' :
        n || weighted ? 'Подборка по интересам. Откройте статью, чтобы увидеть расчёт балла.' :
        'Пока статьи отсортированы по году. Выберите тему слева или оцените публикацию.',
      all:'Поиск по 144 публикациям. Оцените работу, чтобы уточнить рекомендации.',
      history:'Повторное нажатие снимает оценку и возвращает статью в подборку.',
      saved:'В файл RIS попадут все сохранённые статьи этого профиля.'
    }[view];
    $('export').hidden = view!=='saved' || !state.saved.length;
    rows = (view==='feed' ? feed : all)
      .filter(({p})=>view==='saved' ? state.saved.includes(p.id) : view!=='history' || state.ratings[p.id])
      .filter(({p})=>!$('only-pdf').checked || reading[p.id]?.verified)
      .filter(({p})=>matches(p,$('query').value,$('topic').value,$('year').value));
    $('count').textContent = 'Найдено: '+rows.length+'   /   Показано: '+Math.min(rows.length,limit);
    $('list').innerHTML = rows.slice(0,limit).map(r=>'<article>'+card(r)+'</article>').join('') ||
      '<article>Здесь пока нет публикаций. Измените условия или откройте каталог.</article>';
    $('more').hidden = rows.length<=limit;
  }
  document.addEventListener('click',e=>{
    const {action,id} = e.target.dataset;
    if (!action) return;
    if (action==='pdf') { openPdf(id); return; }
    if (action==='open') {
      $('content').innerHTML = card(rows.find(r=>r.p.id===id),true);
      $('detail').showModal();
      return;
    }
    if (action==='save') {
      state.saved = state.saved.includes(id) ? state.saved.filter(x=>x!==id) : [...state.saved,id];
    } else {
      const v = action==='like' ? 1 : -1;
      if (state.ratings[id]===v) delete state.ratings[id];
      else state.ratings[id] = v;
    }
    $('detail').close();
    save();
  });
  $('export').onclick = () => {
    const text = items.filter(p=>state.saved.includes(p.id)).map(p=>[
      'TY  - JOUR','TI  - '+p.title,'AU  - '+p.authors,'PY  - '+p.year,
      'JO  - '+p.journal,'AB  - '+p.abstract,'ER  - ',''
    ].join('\r\n')).join('\r\n');
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([text],{type:'application/x-research-info-systems'}));
    link.download = 'papers.ris';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  };
  nav.forEach(b=>b.onclick=()=>switchView(b.dataset.view));
  for (const id of ['query','year','topic','only-pdf']) $(id).oninput = ()=>{limit=8;render();};
  $('mode').onchange = ()=>{state.mode=$('mode').value;save();};
  $('reset').onclick = ()=>{state.weights={};sliders();save();};
  $('more').onclick = ()=>{limit+=8;render();};
  $('profile').onchange = load;
  async function answer(generate) {
    if (!$('askform').reportValidity()) return;
    const target=$('answer');
    target.textContent=generate?'Qwen готовит ответ по найденным фрагментам…':'Идёт поиск…';
    const buttons=$('askform').querySelectorAll('button');
    buttons.forEach(b=>b.disabled=true);
    try {
      const data=await api(generate?'/ask':'/search','POST',{text:$('question').value});
      const sources=generate?data.sources:data;
      target.innerHTML=(generate?'<article><div class="meta">Qwen2.5 · '+data.seconds+' с</div><h3>'+
          escape(data.answer)+'</h3></article>':'')+
        (sources.length?sources.map((p,i)=>'<article><h3>['+(i+1)+'] '+escape(p.title)+
         '</h3><p>'+escape(p.passage)+'</p>'+readActions(p.id)+'</article>').join(''):'Нет достаточно близких фрагментов.');
    } catch(e) {target.textContent=e.message;}
    finally {buttons.forEach(b=>b.disabled=false);}
  }
  $('askform').onsubmit=e=>{e.preventDefault();answer(true);};
  $('find').onclick=()=>answer(false);
  await load();
})().catch(err=>{document.getElementById('intro').textContent=err.message;});
