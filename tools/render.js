// KaTeX + marker -> file JSON finali per l'app
const fs = require('fs');
const katex = require('katex');
const [, , STAGE, OUT] = process.argv;
const d = JSON.parse(fs.readFileSync(STAGE, 'utf8'));
fs.mkdirSync(OUT, { recursive: true });

const macros = {
  '\\N': '\\mathbb{N}', '\\Z': '\\mathbb{Z}', '\\Q': '\\mathbb{Q}', '\\R': '\\mathbb{R}', '\\C': '\\mathbb{C}',
  '\\eps': '\\varepsilon', '\\dom': '\\operatorname{dom}', '\\sgn': '\\operatorname{sgn}',
  '\\settsh': '\\operatorname{SettSh}', '\\settch': '\\operatorname{SettCh}', '\\settth': '\\operatorname{SettTh}',
  '\\ds': '\\displaystyle',
  '\\aint': '\\left]#1,#2\\right[', '\\cint': '\\left[#1,#2\\right]',
  '\\lint': '\\left[#1,#2\\right[', '\\rint': '\\left]#1,#2\\right]',
};
// macro della materia (dal preambolo LaTeX): le prove una per una e tengo solo quelle che KaTeX capisce
for (const [k, v] of Object.entries(d.macros || {})) {
  if (macros[k]) continue;
  try { katex.renderToString(k + (v.includes('#2') ? '{a}{b}' : v.includes('#1') ? '{a}' : ''), { macros: { ...macros, [k]: v }, throwOnError: true }); macros[k] = v; } catch (e) {}
}
let errs = [];
const unesc = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
function tex(src, display, where) {
  try {
    return katex.renderToString(src, { displayMode: display, macros: { ...macros }, throwOnError: true, strict: 'ignore', output: 'html' });
  } catch (e) {
    errs.push([where, src.slice(0, 80), String(e.message).slice(0, 120)]);
    return katex.renderToString(src, { displayMode: display, macros: { ...macros }, throwOnError: false, strict: 'ignore', output: 'html' });
  }
}
const LVN = { 1: 'base', 2: 'intermedio', 3: 'avanzato', 4: 'livello esame' };
const LVD = { 1: '●', 2: '●●', 3: '●●●', 4: '★' };
const BT = { definizione: 'Definizione', teorema: 'Teorema / Proprietà', semplice: 'In parole semplici', errori: 'Errori tipici',
  metodo: 'Metodo', collegamento: 'Ora allenati', esempio: 'Esempio', dimo: 'Dimostrazione' };

function conv(html, where, cap) {
  if (!html) return '';
  html = html.replace(/<span class="math (inline|display)">\\[(\[]([\s\S]*?)\\[)\]]<\/span>/g,
    (_, k, s) => tex(unesc(s), k === 'display', where));
  html = html.replace(/(<p>)?⟦box¦(\w+)¦([\s\S]*?)¦([^¦⟧]*)⟧(<\/p>)?/g, (_, a, env, opt, id) => {
    let t = BT[env] || env;
    if (opt) t += env === 'metodo' ? ': ' + opt : (env === 'dimo' ? ' ' + opt : ' (' + opt + ')');
    const ida = id ? ` id="${cap}--${id}"` : '';
    return `<div class="box b-${env}"${ida}><div class="bt">${t}</div>`;
  });
  html = html.replace(/(<p>)?⟦\/box⟧(<\/p>)?/g, '</div>');
  html = html.replace(/(<p>)?⟦img¦(\w+)⟧(<\/p>)?/g, (_, a, h) => `<figure class="tz">${d.tikz[h] || ''}</figure>`);
  html = html.replace(/⟦ex¦([^⟧]+)⟧/g, (_, e) => `<a class="go" data-ex="${e.trim()}">${e.trim()}</a>`);
  html = html.replace(/⟦th¦([^¦]*)¦([^¦]*)¦([^⟧]*)⟧/g, (_, c, lab, t) =>
    `<a class="go" data-th="${c}"${lab ? ` data-anc="${c}--${lab}"` : ''}>${t}</a>`);
  html = html.replace(/⟦lv¦(\d)⟧/g, (_, n) => `<span class="lv lv${n}">${LVD[n]} ${LVN[n]}</span>`);
  html = html.replace(/⟦dm⟧/g, '<span class="dm" title="dimostrazione richiesta">(D)</span>');
  html = html.replace(/⟦star⟧/g, '<span class="star" title="uscito all\'esame">★</span>');
  html = html.replace(/<li>(<p>)?⟦lab¦([^⟧]*)⟧\s*/g, (_, p, l) => `<li class="lb">${p || ''}<b class="lab">${l}</b> `);
  html = html.replace(/ ?⟦sp2⟧ ?/g, '&emsp;&emsp;').replace(/ ?⟦sp1⟧ ?/g, '&emsp;');
  if (/⟦/.test(html)) errs.push([where, 'marker rimasto', (html.match(/⟦[^⟧]{0,40}/) || [''])[0]]);
  return html;
}
function theory(cap, html) {
  html = conv(html, 'C|' + cap, cap);
  html = html.replace(/<(h[1-4]) id="([^"]+)"/g, (_, h, id) => `<${h} id="${cap}--${id}"`);
  const toc = [];
  html.replace(/<h2 id="([^"]+)"[^>]*>([\s\S]*?)<\/h2>/g, (_, id, t) => { toc.push([id, t.replace(/<[^>]+>/g, '').trim()]); });
  return { html, toc };
}

const index = { caps: [], livelli: d.livelli || {} };
let total = 0;
for (const c of d.caps) {
  const th = theory(c.id, d.html['C|' + c.id] || '');
  const ex = {};
  for (const e of c.ex) {
    ex[e.id] = {
      t: conv(d.html['T|' + e.id], 'T|' + e.id, c.id),
      s: conv(d.html['S|' + e.id], 'S|' + e.id, c.id),
      box: e.box.map(b => tex('\\displaystyle ' + b, false, 'B|' + e.id)),
      raw: e.raw, solraw: e.solraw,
      ...(e.mc ? { mc: e.mc } : {}),
    };
  }
  fs.writeFileSync(`${OUT}/${c.id}.json`, JSON.stringify({ th: th.html, toc: th.toc, ex }));
  index.caps.push({ id: c.id, title: c.title, toc: th.toc, ex: c.ex.map(e => [e.id, e.lv]) });
  total += c.ex.length;
}
const intro = theory('INTRO', d.html['C|INTRO'] || '');
const leg = conv(d.html['C|LEGENDA'] || '', 'LEG', 'INTRO');
fs.writeFileSync(`${OUT}/INTRO.json`, JSON.stringify({ th: intro.html + leg, toc: intro.toc, ex: {} }));
fs.writeFileSync(`${OUT}/index.json`, JSON.stringify(index));
console.log('esercizi: ' + total + ', formule con problemi: ' + errs.length);
for (const e of errs.slice(0, 15)) console.log('  ' + e.join(' | '));
