'use strict';
const topics = {
  ml: 'Машинное обучение', nlp: 'Обработка текстов', graphs: 'Теория графов',
  optim: 'Оптимизация', numerical: 'Численные методы', algebra: 'Алгебра'
};
const stop = new Set('это что как для при или над без его под они так она был все где том также этом этой между статьи статье работа работе показано рассматривается'.split(' '));
const norm = s => s.toLowerCase().replaceAll('ё', 'е');
function tokens(text) {
  return (norm(text).match(/[а-яa-z]{3,}/g) || []).filter(w => !stop.has(w));
}
function grams(word) {
  if (word.length <= 4) return [word];
  return Array.from({length: word.length - 3}, (_, i) => word.slice(i, i + 4));
}
function vectorize(documents) {
  const df = new Map();
  const vectors = documents.map(doc => {
    const v = new Map();
    for (const t of doc) v.set(t, (v.get(t) || 0) + 1);
    for (const t of v.keys()) df.set(t, (df.get(t) || 0) + 1);
    return v;
  });
  for (const v of vectors) {
    let square = 0;
    for (const [t, tf] of v) {
      const idf = 1 + Math.log((1 + vectors.length) / (1 + df.get(t)));
      const value = (1 + Math.log(tf)) * idf;
      v.set(t, value);
      square += value ** 2;
    }
    for (const [t, x] of v) v.set(t, x / Math.sqrt(square));
  }
  return vectors;
}
function cosine(a, b) {
  if (a.size > b.size) return cosine(b, a);
  let s = 0;
  for (const [key, x] of a) s += x * (b.get(key) || 0);
  return s;
}
function indexPapers(papers) {
  const docs = papers.map(p => tokens([p.title,p.title,p.abstract].join(' ')));
  const words = vectorize(docs);
  const fragments = vectorize(docs.map(doc => doc.flatMap(grams)));
  const byId = new Map(papers.map((p,i) => [p.id,i]));
  const cache = new Map();
  function similarity(i,j,mode = 'mix') {
    const key = Math.min(i,j) * papers.length + Math.max(i,j);
    if (!cache.has(key)) {
      const word = cosine(words[i],words[j]);
      const gram = cosine(fragments[i],fragments[j]);
      cache.set(key, {word,gram,mix: (word + gram) / 2});
    }
    return cache.get(key)[mode];
  }
  function rank({ratings = {}, weights = {}, mode = 'mix', explain = true} = {}) {
    const history = Object.entries(ratings)
      .filter(([id,v]) => byId.has(id) && [1,-1].includes(v))
      .map(([id,v]) => [byId.get(id),v]);
    const likes = history.filter(([,v]) => v === 1).length;
    const dislikes = history.length - likes;
    const rows = [];
    papers.forEach((p,i) => {
      if (ratings[p.id]) return;
      let plus = 0, minus = 0, best = 0, ref = null;
      if (mode !== 'year') {
        for (const [j,sign] of history) {
          const sim = similarity(i,j,mode);
          if (sign > 0) {
            plus += sim;
            if (sim > best) { best = sim; ref = j; }
          } else minus += sim;
        }
      }
      const positive = plus / (likes || 1);
      const penalty = 0.5 * minus / (dislikes || 1);
      const bonus = 0.05 * (weights[p.topic] || 0);
      const score = mode === 'year' ? 0 : positive - penalty + bonus;
      const row = {p,score,positive,penalty,bonus};
      if (explain && ref !== null) {
        row.source = papers[ref];
        row.common = [...words[i]].filter(([t]) => words[ref].has(t))
          .sort(([t,a],[u,b]) => b*words[ref].get(u) - a*words[ref].get(t))
          .slice(0,4).map(([t]) => t);
      }
      rows.push(row);
    });
    return rows.sort((a,b) => b.score-a.score || b.p.year-a.p.year ||
      (a.p.id < b.p.id ? -1 : a.p.id === b.p.id ? 0 : 1));
  }
  return {rank, similarity, words, fragments};
}
function matches(p,query,topic,year) {
  if ((topic && topic !== p.topic) || p.year < Number(year)) return false;
  const text = norm([p.title,p.abstract,p.authors,p.keywords,p.journal].join(' '));
  return norm(query).trim().split(/\s+/).every(w => text.includes(w));
}
const api = {topics, tokens, grams, vectorize, cosine, indexPapers, matches};
if (typeof module !== 'undefined') module.exports = api;
else globalThis.IndexEngine = api;

