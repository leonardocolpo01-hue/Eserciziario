#!/usr/bin/env python3
"""Indici accurati e collegamenti Studio ↔ pagine per i PDF del corso.

Uso:  python3 tools/pdfidx.py <materia> <file.pdf> <nome .enc>
Scrive in materie/<materia>/pdf/index.json, accanto al file cifrato:
  toc   – indice: capitoli → argomenti → pagina (solo titoli e numeri di pagina, niente testo del PDF)
  links – sezioni delle dispense dell'app e schede → pagina del PDF che ne parla
Il PDF non viene copiato: serve solo leggerlo qui per costruire l'indice.
"""
import json, math, os, re, subprocess, sys, unicodedata, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STOP = set('''alla alle allo agli dalla dalle dallo dagli della delle dello degli nella nelle nello negli sulla sulle sullo sugli
con per tra fra che chi cui non come dove quando quanto anche sono essere viene vengono stato stata stati state questo questa
questi queste quello quella quelli quelle loro dopo prima sotto sopra ogni tutto tutti tutte tale tali dove ovvero oppure
invece molto poco piu meno cosi quindi pero dunque ancora solo sempre mai alcuni alcune altro altra altri altre fino senza
verso circa entro presso timelli leghe metalliche meccatronica anno ingegneria figura fig tabella esempio caso casi '''.split())

def pages_text(pdf):
    t = subprocess.run(['pdftotext', '-layout', pdf, '-'], capture_output=True, text=True).stdout.split('\f')
    return t[:-1] if t and not t[-1].strip() else t

def norm(s):
    s = unicodedata.normalize('NFKD', s.lower())
    return ''.join(c for c in s if not unicodedata.combining(c))

def toks(s):
    out = []
    for w in re.findall(r'[a-z0-9]+', norm(s)):
        if len(w) < 3 or w in STOP or w.isdigit(): continue
        out.append(w[:7])                        # radice grezza: "dislocazioni" ≈ "dislocazione"
    return out

class Index:
    def __init__(self, texts):
        self.docs = [collections.Counter(toks(t)) for t in texts]
        df = collections.Counter(w for d in self.docs for w in d)
        n = len(self.docs); self.idf = {w: math.log((n + 1) / (c + 0.5)) for w, c in df.items()}
        self.vec = [self._v(d) for d in self.docs]
    def _v(self, c):
        v = {w: (1 + math.log(k)) * self.idf.get(w, 0) for w, k in c.items()}
        nrm = math.sqrt(sum(x * x for x in v.values())) or 1
        return {w: x / nrm for w, x in v.items()}
    def best(self, q, lo=1, hi=None, k=1):
        qv = self._v(collections.Counter(toks(q)))
        hi = hi or len(self.vec)
        sc = sorted(((sum(x * self.vec[i].get(w, 0) for w, x in qv.items()), i + 1) for i in range(lo - 1, hi)), reverse=True)
        return sc[:k]

def sentence(s):
    s = re.sub(r'\s+', ' ', s).strip(' -–:')
    if sum(c.isupper() for c in s) > 0.6 * max(1, sum(c.isalpha() for c in s)):
        s = s.lower(); s = s[:1].upper() + s[1:]
        for a in ['Fick', 'Hall-Petch', 'Charpy', 'Brinell', 'Rockwell', 'Vickers', 'Fe-C', 'Fe', 'CCC', 'CFC', 'SDAS', 'Cu']:
            s = re.sub(r'\b' + re.escape(a.lower()) + r'\b', a, s)
    return s

def is_caps(l):
    let = [c for c in l if c.isalpha()]
    return len(let) >= 4 and sum(c.isupper() for c in let) / len(let) > 0.85

# ---------- indice delle slide (Leghe): capitoli dalle pagine di apertura, argomenti dai titoli delle slide ----------
def toc_slides(texts):
    chapters, chap = [], None
    for i, p in enumerate(texts):
        n = i + 1; lines = [l.strip() for l in p.split('\n') if l.strip()]
        if not lines: continue
        if lines[0].startswith('1° Anno') and len(lines) < 25:
            rest = [l for l in lines[1:] if not re.match(r'^(Leghe Metalliche per la|Meccatronica|G\. ?TIMELLI|F\. ?GROSSELLE|Prof)', l, re.I)]
            title = re.split(r'\s{3,}', rest[0])[0] if rest else 'Capitolo'
            if rest and re.match(r'^[a-zà-ù]', rest[1] if len(rest) > 1 else ''): title += ' ' + re.split(r'\s{3,}', rest[1])[0]
            title = re.sub(r'\s+\d+$', '', title).strip()
            if 'rame' in title.lower(): title = 'Leghe di rame per l’industria elettronica'
            chap = {'t': title, 'p': n, 'c': []}; chapters.append(chap); continue
        if chap is None: continue
        tit = None
        for l in lines[1:14]:
            l = re.sub(r'\bLA\s+(\d)a\s+LEGGE', r'LA \1a LEGGE', l)
            l2 = re.split(r'\s{3,}', l)[0]
            if is_caps(l2) and not re.search(r'TIMELLI|GROSSELLE|LEGHE METALLICHE', l2): tit = l2; break
        if tit is None and 'Dispense del Corso' in p:   # pagine di testo (dispensa allegata): titoli numerati "1  Introduzione", "7.1  ..."
            for l in lines[:40]:
                m = re.match(r'^(\d{1,2}(?:\.\d)?)\s{2,}([A-ZÀ-Ü][a-zà-ù]+(?:\s[\w’\'-]+){1,10})$', l)
                if m and len(re.findall(r'[a-zà-ù]{3,}', m.group(2))) >= 2: tit = 'Dispensa · ' + m.group(1) + ' ' + m.group(2).strip(); break
        if tit is None: continue
        tit = sentence(tit.replace('LA   1a   LEGGE', 'LA 1a LEGGE').replace('LA   2a   LEGGE', 'LA 2a LEGGE'))
        if re.match(r'^(Riferimenti bibliografici|F\. GROSSELLE)$', tit, re.I): continue
        if chap['c'] and chap['c'][-1]['t'] == tit: continue   # stessa slide continuata
        chap['c'].append({'t': tit, 'p': n})
    return chapters

# ---------- indice della dispensa LaTeX (Analisi): segnalibri + teoremi e definizioni con nome ----------
def toc_latex(pdf, texts):
    import pypdf
    r = pypdf.PdfReader(pdf); out = []
    def walk(o, lv, dst):
        for it in o:
            if isinstance(it, list): walk(it, lv + 1, dst[-1]['c'] if dst else dst); continue
            try: p = r.get_destination_page_number(it) + 1
            except Exception: continue
            if lv <= 1: dst.append({'t': it.title, 'p': p, 'c': []})
    walk(r.outline, 0, out)
    # teoremi, definizioni, proposizioni: sotto la sezione che li contiene
    sec = [(s['p'], s) for ch in out for s in ch['c']]
    for i, p in enumerate(texts):
        for l in p.split('\n'):
            m = re.match(r'\s*(Teorema|Definizione|Proposizione|Corollario)\s+(\d+\.\d+)\s*(\(([^)]{2,60})\))?\.?\s*(.*)', l)
            if not m: continue
            kind, num, name, rest = m.group(1), m.group(2), m.group(4), m.group(5)
            name = (name or '').strip()   # senza nome tra parentesi resta solo il numero: le formule estratte dal PDF sarebbero illeggibili
            t = f'{kind} {num}' + (f' · {name}' if name else '')
            target = None
            for sp, s in sec:
                if sp <= i + 1: target = s
            if target is not None and not any(x['t'].startswith(f'{kind} {num}') for x in target['c']):
                target['c'].append({'t': t, 'p': i + 1})
    return out

def main():
    mat, pdf, enc = sys.argv[1], sys.argv[2], sys.argv[3]
    texts = pages_text(pdf)
    IX = Index(texts)
    toc = toc_slides(texts) if mat == 'leghe-metalliche' else toc_latex(pdf, texts)
    # range di pagine per capitolo, per cercare i collegamenti solo nel posto giusto
    flat = [(ch['p'], ch['t']) for ch in toc] + [(len(texts) + 1, '')]
    def rng(words):
        out = []
        for (p, t), (q, _) in zip(flat, flat[1:]):
            if any(w in norm(t) for w in words): out.append((p, q - 1))
        return out
    if mat == 'leghe-metalliche':
        CH = {'D1': ['trazione', 'durezza', 'resilienza'], 'D2': ['stato solido', 'difetti'], 'D3': ['soluzioni solide', 'diffusione'],
              'D4': ['solidificazione', 'rafforzamento'], 'D5': ['diagrammi di stato', 'fe-c'], 'D6': ['fe-c'], 'D9': ['fe-c'], 'D7': ['rame'], 'D8': [''], 'D10': ['stato solido']}
    else:
        CH = {'B1': ['insiemi e numeri'], 'B2': ['funzioni'], 'B3': ['successioni'], 'B4': ['limiti di funzioni'], 'B5': ['derivate'],
              'B6': ['serie'], 'B7': ['integrali'], 'B8': ['equazioni differenziali']}
    data = os.path.join(ROOT, 'materie', mat, 'data')
    links = {'sec': {}, 'cards': {}, 'decks': {}}
    def find(q, ranges, minsc):
        best = None
        for lo, hi in ranges or [(1, len(texts))]:
            for sc, p in IX.best(q, lo, hi, 1):
                if best is None or sc > best[0]: best = (sc, p)
        return best[1] if best and best[0] >= minsc else None
    # sezioni delle dispense dell'app (h2) → pagina
    for cid, words in CH.items():
        f = os.path.join(data, cid + '.json')
        if not os.path.exists(f): continue
        d = json.load(open(f)); html = d['th']; ranges = rng(words)
        if ranges: links['decks'][cid] = ranges[0][0]
        heads = list(re.finditer(r'<h[12][^>]*id="([^"]+)"[^>]*>(.*?)</h[12]>', html, re.S))
        for k, m in enumerate(heads):
            body = html[m.end(): heads[k + 1].start() if k + 1 < len(heads) else len(html)]
            txt = re.sub(r'<[^>]+>', ' ', m.group(2)) + ' ' + re.sub(r'<[^>]+>', ' ', m.group(2)) + ' ' + re.sub(r'<[^>]+>', ' ', body)[:1500]
            p = find(txt, ranges, 0.12)
            if p: links['sec'][m.group(1)] = p
    # schede → pagina (chiave = mazzo + hash della domanda, come nell'app)
    sch = os.path.join(ROOT, 'materie', mat, 'schede.txt')
    if os.path.exists(sch):
        dk = None; card = None; cards = []
        def flush():
            if card and card.get('d') and card.get('r'): cards.append((dk, card))
        for ln in open(sch).read().split('\n'):
            if ln.startswith('## '): flush(); card = None; dk = ln[3:].split()[0]; continue
            if ln.startswith('#') or dk is None: continue
            if not ln.strip(): flush(); card = None; continue
            m = re.match(r'^([DRM]):\s?(.*)$', ln)
            if m:
                if m.group(1) == 'D': flush(); card = {'d': m.group(2), 'r': '', 'm': ''}
                elif card is not None: card[m.group(1).lower()] = m.group(2)
                last = m.group(1).lower()
            elif card is not None: card[last] += '\n' + ln
        flush()
        def jshash(s):
            h = 5381
            for ch in s.encode('utf-16-le').decode('utf-16-le'):
                for u in ([ord(ch)] if ord(ch) < 0x10000 else [0xD800 + ((ord(ch) - 0x10000) >> 10), 0xDC00 + ((ord(ch) - 0x10000) & 0x3FF)]):
                    h = (h * 33 + u) & 0xFFFFFFFF
            n, out = h, ''
            while True:
                n, r = divmod(n, 36); out = '0123456789abcdefghijklmnopqrstuvwxyz'[r] + out
                if not n: return out
        leaves = []   # voci dell'indice con un nome riconoscibile (teoremi con nome, titoli delle slide)
        def collect(n, depth):
            nm = n['t'].split(' · ', 1)[1] if ' · ' in n['t'] else n['t']
            tk = [w for w in toks(re.sub(r'^(Teorema|Definizione|Proposizione|Corollario|Dispensa)\b', '', nm)) if IX.idf.get(w, 0) > 2.2]
            if depth > 0 and tk: leaves.append((n['p'], set(tk)))
            for ch in n.get('c', []): collect(ch, depth + 1)
        for ch in toc: collect(ch, 0)
        for dk, c in cards:
            if dk not in CH: continue                 # es. il ripasso della Parte A non è nella dispensa
            ranges = rng(CH.get(dk, ['']))
            qt = set(toks(c['d']))
            hits = [(len(tk), p) for p, tk in leaves if tk <= qt and any(lo <= p <= hi for lo, hi in ranges)]
            if hits: links['cards'][dk + ':' + jshash(c['d'])] = max(hits)[1]; continue
            if dk in ('D6', 'D9', 'D8'): continue   # trattamenti termici e CCT non sono nelle slide: solo collegamenti per nome
            q = (c['d'] + ' ') * 3 + re.sub(r'\$[^$]*\$', ' ', c['r'])
            p = find(q, ranges, 0.30 if dk in ('D6', 'D9', 'D8') else 0.22 if mat == 'analisi-1' else 0.13)   # trattamenti termici e CCT non sono nelle slide: collego solo se è proprio quella
            if p: links['cards'][dk + ':' + jshash(c['d'])] = p
    ix_path = os.path.join(ROOT, 'materie', mat, 'pdf', 'index.json')
    ix = json.load(open(ix_path))
    for f in ix['files']:
        if f['f'] == enc: f['toc'] = toc; f['links'] = links; f['pages'] = len(texts)
    json.dump(ix, open(ix_path, 'w'), ensure_ascii=False, indent=1)
    n_items = sum(len(c['c']) for c in toc)
    print(mat, 'capitoli', len(toc), 'voci', n_items, 'sezioni collegate', len(links['sec']), 'schede collegate', len(links['cards']))

if __name__ == '__main__':
    main()
