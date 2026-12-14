'use strict';
require('./data/papers.js');
const {topics,indexPapers} = require('./core.js');
const fs = require('node:fs');
const papers = globalThis.PAPERS;
const engine = indexPapers(papers);
const groups = Object.keys(topics).map(t => papers.filter(p => p.topic===t)
  .sort((a,b) => a.id < b.id ? -1 : 1));
const rows = [];
const mean = xs => xs.reduce((a,b)=>a+b,0)/xs.length;
const dcg = xs => xs.reduce((s,v,i)=>s+v/Math.log2(i+2),0);
for (const [g,group] of groups.entries()) {
  for (let i=0;i<group.length;i++) {
    for (const n of [1,3,5]) {
      const seed = Array.from({length:n},(_,k)=>group[(i+k)%group.length]);
      const ratings = Object.fromEntries(seed.map(p=>[p.id,1]));
      for (const mode of ['year','word','gram','mix']) {
        const ranked = engine.rank({ratings,mode,explain:false});
        const found = ranked.slice(0,10).map(r=>Number(r.p.topic===group[0].topic));
        rows.push({topic:group[0].topic,first:seed[0].id,n,mode,
          p5:mean(found.slice(0,5)),p10:mean(found),
          ndcg10:dcg(found)/dcg(found.map(()=>1)),
          top:ranked.slice(0,10).map(x=>x.p.id).join(' ')});
      }
    }
  }
}
function summary(xs) {
  return Object.fromEntries(['p5','p10','ndcg10'].map(k=>[k,+mean(xs.map(x=>x[k])).toFixed(5)]));
}
const totals = [];
for (const n of [1,3,5]) for (const mode of ['year','word','gram','mix']) {
  const xs = rows.filter(r=>r.n===n && r.mode===mode);
  totals.push({n,mode,...summary(xs)});
}
const breakdown = groups.map(([p]) => ({topic:p.topic,...Object.fromEntries(
  ['year','word','gram','mix'].map(mode=>[mode,summary(rows.filter(
    x=>x.n===3 && x.mode===mode && x.topic===p.topic)).p5]))}));
const paired = rows.filter(x=>x.mode==='mix' && x.n===3).map(x=>x.p5-
  rows.find(y=>y.mode==='year' && y.n===3 && y.first===x.first).p5);
const result = {totals,breakdown,wins:paired.filter(x=>x>0).length,
  ties:paired.filter(x=>x===0).length,losses:paired.filter(x=>x<0).length};
fs.writeFileSync('results/summary.json', JSON.stringify(result,null,2)+'\n');
fs.writeFileSync('results/rankings.csv',[Object.keys(rows[0]),...rows.map(Object.values)]
  .map(r=>r.join(',')).join('\n')+'\n');
console.table(totals);
console.table(breakdown);
console.log(result.wins,result.ties,result.losses);

