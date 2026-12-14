'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const items = globalThis.PAPERS;
  const {topics,indexPapers,matches} = globalThis.IndexEngine;
  const engine = indexPapers(items);
  const defaults = {personal:{}, science:{nlp:5,ml:3}, math:{algebra:4,numerical:5}};
  let state, view = 'feed', limit = 8, persistent = true;
  const memory = {};
  const key = () => 'paper-index:v1:' + $('profile').value;
  const escape = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const fixed = x => x.toFixed(3).replace('.',',');
  const nav = [...document.querySelectorAll('nav button')];
  for (const [k,v] of Object.entries(topics)) $('topic').add(new Option(v,k));
  for (let y=2021;y>=2008;y--) $('year').add(new Option('С '+y,y));

  function save() {
    memory[key()] = state;
    try { localStorage.setItem(key(),JSON.stringify(state)); }
    catch { persistent = false; }
    render();
  }
  function load() {
    let saved;
    try { saved = JSON.parse(localStorage.getItem(key())); }
    catch { persistent = false; }
    state = memory[key()] || saved || {
      weights:{...defaults[$('profile').value]},ratings:{},saved:[],mode:'mix'
    };
    $('mode').value = state.mode;
    sliders();
    switchView('feed');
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
    limit = 8;
    render();
  }
  function reason(r,full) {
    if (view!=='feed' || state.mode==='year') return '';
    const parts = [];
    if (r.bonus) parts.push('Вес темы '+state.weights[r.p.topic]+' из 5');
    if (r.source) parts.push('По вашей оценке «'+escape(r.source.title)+'»');
    if (r.common?.length) parts.push('Общие слова: '+escape(r.common.join(', ')));
    if (r.penalty) parts.push('Учтена отрицательная оценка');
    if (full && parts.length) parts.push('Расчёт: '+fixed(r.positive)+' − '+fixed(r.penalty)+
      ' + '+fixed(r.bonus)+' = '+fixed(r.score)+' (с округлением)');
    return parts.length ? '<div class="why">'+parts.join(' · ')+'</div>' : '';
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
      (full && p.keywords ? '<p><b>Ключевые слова</b> · '+escape(p.keywords)+'</p>':'')+reason(r,full)+
      '<div class="actions">'+btn('like',mark===1?'Интересно ✓':'Интересно',mark===1)+
      btn('dislike',mark===-1?'Не подходит ✓':'Не подходит',mark===-1)+
      btn('save',saved?'В сохранённых':'Сохранить',saved)+'</div>';
  }
  let rows = [];
  function render() {
    const n = Object.keys(state.ratings).length;
    const weighted = Object.values(state.weights).some(Boolean);
    $('heading').textContent = nav.find(b=>b.dataset.view===view).textContent;
    $('info').textContent = 'Оценок: '+n+' · Сохранено: '+state.saved.length+
      (persistent?'':'. Хранение доступно только до закрытия страницы.');
    $('intro').textContent = {
      feed: state.mode==='year' ? 'Сначала новые публикации. Веса и оценки не влияют на порядок.' :
        n || weighted ? 'Подборка по интересам. Откройте статью, чтобы увидеть расчёт балла.' :
        'Пока статьи отсортированы по году. Выберите тему слева или оцените публикацию.',
      all:'Поиск по 144 публикациям. Оцените работу, чтобы уточнить рекомендации.',
      history:'Повторное нажатие снимает оценку и возвращает статью в подборку.',
      saved:'В файл RIS попадут все сохранённые статьи этого профиля.'
    }[view];
    $('export').hidden = view!=='saved' || !state.saved.length;
    rows = (view==='feed' ? engine.rank(state) : engine.rank({mode:'year'}))
      .filter(({p})=>view==='saved' ? state.saved.includes(p.id) : view!=='history' || state.ratings[p.id])
      .filter(({p})=>matches(p,$('query').value,$('topic').value,$('year').value));
    $('count').textContent = 'Найдено: '+rows.length+'   /   Показано: '+Math.min(rows.length,limit);
    $('list').innerHTML = rows.slice(0,limit).map(r=>'<article>'+card(r)+'</article>').join('') ||
      '<article>Здесь пока нет публикаций. Измените условия или откройте каталог.</article>';
    $('more').hidden = rows.length<=limit;
  }
  document.addEventListener('click',e=>{
    const {action,id} = e.target.dataset;
    if (!action) return;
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
  for (const id of ['query','year','topic']) $(id).oninput = ()=>{limit=8;render();};
  $('mode').onchange = ()=>{state.mode=$('mode').value;save();};
  $('reset').onclick = ()=>{state.weights={};sliders();save();};
  $('more').onclick = ()=>{limit+=8;render();};
  $('profile').onchange = load;
  load();
})();
