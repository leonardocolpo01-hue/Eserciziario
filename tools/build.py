#!/usr/bin/env python3
r"""Costruisce i dati del Quaderno per ogni materia in materie/<id>/.

Ogni materia ha un file materia.json, per esempio {"nome": "Analisi 1", "tipo": "latex"}.
  tipo "latex": sorgenti in materie/<id>/sorgenti/ (anche come .zip) con i file
     testi_XX.tex (\deftesto{ID}{livello}{testo}), sol_XX.tex (\sol{ID}{soluzione}),
     corso_XX.tex (teoria, inizia con \section{Titolo}). Vedi FORMATO.md.
  tipo "pdf": Esercizi.pdf, Soluzioni.pdf e (facoltativo) Teoria.pdf nella cartella della materia.
Uso: python3 tools/build.py [cartella_uscita]   (predefinita: _site)
"""
import re, json, os, sys, subprocess, hashlib, shutil, zipfile, glob, tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, '_site')
TOOLS = os.path.join(ROOT, 'tools')
CACHE = os.path.join(tempfile.gettempdir(), 'quaderno-cache')
os.makedirs(CACHE + '/tikz', exist_ok=True)
SRC = None
CAPS = []
LABELS = {}

def read(p):
    return open(os.path.join(SRC, p), encoding='utf-8', errors='replace').read()

def strip_comments(s):
    return '\n'.join(re.sub(r'(?<!\\)%.*$', '', l) for l in s.split('\n'))

def match_brace(s, i, o='{', c='}'):
    assert s[i] == o, (s[i:i+40])
    d = 0; j = i
    while j < len(s):
        ch = s[j]
        if ch == '\\': j += 2; continue
        if ch == o: d += 1
        elif ch == c:
            d -= 1
            if d == 0: return j
        j += 1
    raise ValueError('unbalanced: ' + s[i:i+80])

def cmd_args(s, name, n):
    """trova \\name{..}{..}... restituisce lista (start,end,[args])"""
    res = []
    for m in re.finditer(r'\\' + name + r'(?![a-zA-Z])', s):
        j = m.end(); args = []
        for _ in range(n):
            while s[j] in ' \n\t': j += 1
            k = match_brace(s, j); args.append(s[j+1:k]); j = k + 1
        res.append((m.start(), j, args))
    return res


TIKZ_PRE = r"""\documentclass[border=3pt]{standalone}
\usepackage[utf8]{inputenc}\usepackage[T1]{fontenc}\usepackage{lmodern}
\usepackage{amsmath,amssymb}\usepackage[dvipsnames]{xcolor}\usepackage{tikz}
\usetikzlibrary{arrows.meta,calc}\usepackage{pgfplots}\pgfplotsset{compat=1.18}
\definecolor{teoria}{RGB}{20,70,140}\definecolor{semplice}{RGB}{0,120,80}
\definecolor{errore}{RGB}{185,30,30}\definecolor{esempio}{RGB}{110,70,10}
\definecolor{link}{RGB}{90,40,140}\definecolor{grigio}{RGB}{100,100,100}
\newcommand{\R}{\mathbb{R}}\newcommand{\N}{\mathbb{N}}\newcommand{\eps}{\varepsilon}
\begin{document}
"""
TIKZ = {}
def tikz_svg(code):
    h = hashlib.md5(code.encode()).hexdigest()[:10]
    if h in TIKZ: return h
    d = f'{CACHE}/tikz/{h}'
    os.makedirs(d, exist_ok=True)
    open(f'{d}/f.tex', 'w').write(TIKZ_PRE + code + '\n\\end{document}\n')
    if not os.path.exists(f'{d}/f.svg'):
        r = subprocess.run(['pdflatex', '-interaction=nonstopmode', 'f.tex'], cwd=d, capture_output=True, text=True, errors='ignore')
        if r.returncode != 0:
            print('TIKZ FAIL', h, r.stdout[-800:]); TIKZ[h] = None; return h
        subprocess.run(['pdftocairo', '-svg', 'f.pdf', 'f.svg'], cwd=d, check=True)
    svg = open(f'{d}/f.svg').read()
    svg = re.sub(r'<\?xml[^>]*>\s*', '', svg)
    # id unici per figura
    svg = re.sub(r'id="([^"]+)"', lambda m: f'id="{h}-{m.group(1)}"', svg)
    svg = re.sub(r'(xlink:href|href)="#([^"]+)"', lambda m: f'{m.group(1)}="#{h}-{m.group(2)}"', svg)
    svg = re.sub(r'url\(#([^)]+)\)', lambda m: f'url(#{h}-{m.group(1)})', svg)
    TIKZ[h] = svg
    return h

BOXES = ['definizione','teorema','semplice','errori','metodo','collegamento','esempio','dimo']
LV = {'1':'base','2':'intermedio','3':'avanzato','4':'livello esame'}

def opt_arg(s, j):
    """se s[j]=='[' restituisce (contenuto, fine) con parentesi bilanciate"""
    if j < len(s) and s[j] == '[':
        d = 0; k = j
        while k < len(s):
            ch = s[k]
            if ch == '\\': k += 2; continue
            if ch == '{': d += 1
            elif ch == '}': d -= 1
            elif ch == ']' and d == 0: return s[j+1:k], k + 1
            k += 1
    return None, j

def colspec_count(spec):
    spec = re.sub(r'>\{[^{}]*(\{[^{}]*\}[^{}]*)*\}', '', spec)
    spec = re.sub(r'<\{[^{}]*\}', '', spec)
    spec = re.sub(r'[pmb]\{[^}]*\}', 'p', spec)
    spec = re.sub(r'@\{[^}]*\}', '', spec)
    return max(1, len(re.findall(r'[lcrpX]', spec)))


def text_spaces(t):
    r"""sostituisce \quad/\qquad/~ solo fuori dalla matematica"""
    out=[]; i=0; n=len(t); math=None
    envs=('align*','align','equation*','equation','gather*','multline*')
    while i<n:
        c=t[i]
        if math is None:
            if t.startswith('$$',i): math='$$'; out.append('$$'); i+=2; continue
            if c=='$': math='$'; out.append(c); i+=1; continue
            if t.startswith('\\[',i): math='\\]'; out.append('\\['); i+=2; continue
            if t.startswith('\\(',i): math='\\)'; out.append('\\('); i+=2; continue
            hit=None
            for e in envs:
                if t.startswith('\\begin{'+e+'}',i): hit=e;break
            if hit: math='\\end{'+hit+'}'; out.append('\\begin{'+hit+'}'); i+=len('\\begin{'+hit+'}'); continue
            if t.startswith('\\qquad',i) and not t[i+6:i+7].isalpha(): out.append(' ⟦sp2⟧ '); i+=6; continue
            if t.startswith('\\quad',i) and not t[i+5:i+6].isalpha(): out.append(' ⟦sp1⟧ '); i+=5; continue
            if c=='\\': out.append(t[i:i+2]); i+=2; continue
            out.append(c); i+=1
        else:
            if c=='\\' and not t.startswith(math,i): out.append(t[i:i+2]); i+=2; continue
            if t.startswith(math,i): out.append(math); i+=len(math); math=None; continue
            out.append(c); i+=1
    return ''.join(out)

ROMAN=['i','ii','iii','iv','v','vi','vii','viii','ix','x','xi','xii']
def fix_enums(t):
    pat=re.compile(r'\\begin\{enumerate\}(\[[^\]]*\])?((?:(?!\\begin\{enumerate\}).)*?)\\end\{enumerate\}',re.S)
    while True:
        m=pat.search(t)
        if not m: break
        style=(m.group(1) or '')[1:-1]
        body=m.group(2)
        parts=re.split(r'\\item(?![a-zA-Z])',body)
        head=parts[0]; items=parts[1:]
        res=[]
        for k,it in enumerate(items):
            lab,rest=opt_arg(it.lstrip(),0)
            if lab is None:
                rest=it
                if style=='(a)': lab='(%s)'%chr(97+k)
                elif style=='a)': lab='%s)'%chr(97+k)
                elif style=='(i)': lab='(%s)'%ROMAN[k%12]
                else: lab='%d.'%(k+1)
            else:
                rest=it.lstrip()[len(lab)+2:]
            res.append('\\item ⟦lab¦'+lab+'⟧ '+rest)
        t=t[:m.start()]+'\\begin{itemize}'+head+''.join(res)+'\\end{itemize}'+t[m.end():]
    return t

def pre(t, cap=None):
    t = strip_comments(t)
    t = re.sub(r'\\begin\{titlepage\}.*?\\end\{titlepage\}', '', t, flags=re.S)
    # tikz
    def tk(m):
        h = tikz_svg(m.group(0))
        return f'\n\n⟦img¦{h}⟧\n\n'
    t = re.sub(r'\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}', tk, t, flags=re.S)
    # vaiesercizi
    for st, en, (a, b) in reversed(cmd_args(t, 'vaiesercizi', 2)):
        t = t[:st] + f'Esercizi da fare: ⟦ex¦{a}⟧ – ⟦ex¦{b}⟧.\n\n' + t[en:]
    # riferimenti
    def dimlink(m):
        lab = m.group(1)
        c = LABELS.get(lab, (cap, ''))[0]
        return f'⟦th¦{c}¦{lab}¦vai alla dimostrazione⟧'
    t = re.sub(r'(?:p\.~?\s*)?\\pageref\{C-(dim:[^}]+)\}', dimlink, t)
    def seclink(m):
        c = m.group(1)
        return f'⟦th¦{c}¦¦§{c}⟧'
    t = re.sub(r'(?:\\S\s*)?\\ref\{C-sec:([^}]+)\}', seclink, t)
    def sublink(m):
        lab = m.group(1)
        c, tt = LABELS.get(lab, (cap, lab))
        return f'⟦th¦{c}¦{lab}¦§ {tt}⟧'
    t = re.sub(r'(?:\\S\s*)?\\ref\{(?:C-)?(sub:[^}]+)\}', sublink, t)
    t = re.sub(r'\\textbf\{\\ref\{E-es:([^}]+)\}\}', r'⟦ex¦\1⟧', t)
    t = re.sub(r'\\ref\{E-es:([^}]+)\}', r'⟦ex¦\1⟧', t)
    t = re.sub(r'(?:\(?da\s*)?p\.~?\s*\\pageref\{[^}]+\}\)?', '', t)
    t = re.sub(r'\\pageref\{[^}]+\}', '', t)
    # piccoli comandi
    t = re.sub(r'\\livello\{(\d)\}', lambda m: f'⟦lv¦{m.group(1)}⟧', t)
    t = re.sub(r'\\Dm(?![a-zA-Z])', '⟦dm⟧', t)
    t = re.sub(r'\\uscita(?![a-zA-Z])', '⟦star⟧', t)
    t = re.sub(r'\\soluz(?![a-zA-Z])', r'\\emph{Svolgimento.} ', t)
    t = re.sub(r'\\(needspace|vspace\*?|hspace\*?)\{[^}]*\}', '', t)
    t = re.sub(r'\\addcontentsline\{[^}]*\}\{[^}]*\}\{[^}]*\}', '', t)
    t = re.sub(r'\\(phantomsection|nopagebreak|clearpage|newpage|smallskip|medskip|bigskip|noindent|centering|raggedright|hfill|vfill|par)(?![a-zA-Z])', lambda m: '\n\n' if m.group(1)=='par' else '', t)
    t = re.sub(r'\\renewcommand\{\\arraystretch\}\{[^}]*\}', '', t)
    t = re.sub(r'\\blocco\{\d\}', '', t)
    # tabelle: semplifica la specifica colonne
    def tabx(m):
        st = m.end()
        k = match_brace(t2[0], st - 1)
        return None
    out = []; i = 0
    for m in re.finditer(r'\\begin\{(tabularx|tabular)\}', t):
        if m.start() < i: continue
        j = m.end()
        if m.group(1) == 'tabularx':
            k = match_brace(t, j); j = k + 1
        k = match_brace(t, j)
        n = colspec_count(t[j+1:k])
        out.append(t[i:m.start()] + '\\begin{tabular}{' + 'l' * n + '}')
        i = k + 1
    out.append(t[i:]); t = ''.join(out)
    t = t.replace('\\end{tabularx}', '\\end{tabular}')
    t = re.sub(r'\\arraybackslash', '', t)
    # enumerate con etichette
    t = re.sub(r'\\begin\{enumerate\}\[label=\(\\alph\*\)[^\]]*\]', r'\\begin{enumerate}[(a)]', t)
    t = re.sub(r'\\begin\{enumerate\}\[label=\\alph\*\)[^\]]*\]', r'\\begin{enumerate}[a)]', t)
    t = re.sub(r'\\begin\{enumerate\}\[label=\(\\roman\*\)[^\]]*\]', r'\\begin{enumerate}[(i)]', t)
    t = re.sub(r'\\begin\{enumerate\}\[label=\\arabic\*\.[^\]]*\]', r'\\begin{enumerate}', t)
    t = re.sub(r'\\begin\{(itemize|enumerate)\}\[(?!\(|a\)|\(i)[^\]]*\]', r'\\begin{\1}', t)
    t = fix_enums(t)
    t = text_spaces(t)
    # riquadri
    pat = re.compile(r'\\(begin|end)\{(' + '|'.join(BOXES) + r')\}')
    res = []; i = 0
    for m in pat.finditer(t):
        res.append(t[i:m.start()]); i = m.end()
        if m.group(1) == 'begin':
            opt, i2 = opt_arg(t, m.end())
            i = i2
            # cerca \label{dim:..} subito dopo l'\end corrispondente
            depth = 1; idv = ''
            for m2 in re.finditer(r'\\(begin|end)\{' + m.group(2) + r'\}', t[m.end():]):
                depth += 1 if m2.group(1) == 'begin' else -1
                if depth == 0:
                    after = t[m.end() + m2.end():]
                    mm = re.match(r'\s*\\label\{(dim:[^}]+)\}', after)
                    if mm: idv = mm.group(1)
                    break
            res.append(f'\n\n⟦box¦{m.group(2)}¦{opt or ""}¦{idv}⟧\n\n')
        else:
            res.append('\n\n⟦/box⟧\n\n')
    res.append(t[i:]); t = ''.join(res)
    t = re.sub(r'\\label\{(?!sub:)[^}]*\}', '', t)
    return t

PANDOC_PRE = r"""\newcommand{\textsf}[1]{#1}
"""
def pandoc(tex):
    r = subprocess.run(['pandoc', '-f', 'latex', '-t', 'html', '--mathjax', '--wrap=none'],
                       input=tex, capture_output=True, text=True)
    if r.returncode != 0:
        print('PANDOC ERR', r.stderr[:300], tex[:200]); return '<p>(errore di conversione)</p>'
    return r.stdout

def boxed(raw):
    out = []
    for m in re.finditer(r'\\boxed\s*\{', raw):
        k = match_brace(raw, m.end() - 1)
        b = raw[m.end():k].strip()
        if b and b not in out: out.append(b)
    return out


EXTRA_PRE = ''
_orig_tikz = tikz_svg
def tikz_svg(code):
    global TIKZ_PRE
    base = TIKZ_PRE
    TIKZ_PRE = base.replace('\\begin{document}', EXTRA_PRE + '\\begin{document}')
    try:
        return _orig_tikz(code)
    except FileNotFoundError:
        print('  (pdflatex non disponibile: figura saltata)')
        h = hashlib.md5(code.encode()).hexdigest()[:10]; TIKZ[h] = None; return h
    finally:
        TIKZ_PRE = base

def natkey(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]

def find(name_glob):
    hits = sorted(glob.glob(os.path.join(SRC, '**', name_glob), recursive=True), key=natkey)
    return hits

def macros_from_preamble():
    """\\newcommand semplici (0-9 argomenti) e \\DeclareMathOperator dai file del preambolo -> macro KaTeX"""
    mac, extra = {}, []
    for f in find('*.tex'):
        name = os.path.basename(f)
        if re.match(r'(testi|sol|corso)_', name): continue
        t = strip_comments(open(f, encoding='utf-8', errors='replace').read())
        for m in re.finditer(r'\\(?:re)?newcommand\*?\s*\{?\\([A-Za-z]+)\}?\s*(?:\[(\d)\])?\s*\{', t):
            try: k = match_brace(t, m.end() - 1)
            except Exception: continue
            body = t[m.end():k]
            if any(x in body for x in ('\\par', '\\section', '\\ifcase', '\\needspace', '\\label', '\\begin{', '\\noindent', '\\color', '\\textcolor', '\\phantomsection')): continue
            mac['\\' + m.group(1)] = body
            if len(body) < 120 and 'renewcommand' not in t[m.start():m.start()+14]: extra.append(re.sub(r'^\\newcommand', r'\\providecommand', t[m.start():k + 1]))
        for m in re.finditer(r'\\DeclareMathOperator\*?\s*\{\\([A-Za-z]+)\}\s*\{([^}]*)\}', t):
            mac['\\' + m.group(1)] = '\\operatorname{' + m.group(2) + '}'
    return mac, '\n'.join(e for e in extra if '#' not in e or True)

def chapter_list(cfg):
    """capitoli: da materia.json ("capitoli": [[id, titolo, suffisso], ...]) oppure scoperti dai file testi_*.tex"""
    if cfg.get('capitoli'):
        return [tuple(c) for c in cfg['capitoli']]
    caps = []
    for f in find('testi_*.tex'):
        suf = re.match(r'testi_(.+)\.tex$', os.path.basename(f)).group(1)
        if suf.lower() in ('test', 'prova'): continue
        t = strip_comments(open(f, encoding='utf-8', errors='replace').read())
        d = cmd_args(t, 'deftesto', 3)
        if not d: continue
        first = d[0][2][0].strip()
        cid = first.rsplit('.', 1)[0] if '.' in first else suf
        title = None
        cf = find(f'corso_{suf}.tex')
        if cf:
            ct = strip_comments(open(cf[0], encoding='utf-8', errors='replace').read())
            m = re.search(r'\\section\*?\{', ct)
            if m: title = ct[m.end():match_brace(ct, m.end() - 1)]
        caps.append((cid, re.sub(r'\\[a-zA-Z]+|[{}$]', '', title).strip() if title else f'Capitolo {cid}', suf))
    return caps

def rel(path):  # percorso del file dentro SRC per read()
    return os.path.relpath(path, SRC)

def build_latex(mid, mdir, cfg, out):
    global SRC, CAPS, LABELS, TIKZ, EXTRA_PRE
    src = os.path.join(mdir, 'sorgenti')
    if not os.path.isdir(src): src = mdir
    work = os.path.join(CACHE, 'src-' + mid)
    shutil.rmtree(work, ignore_errors=True); shutil.copytree(src, work)
    for z in glob.glob(os.path.join(work, '**', '*.zip'), recursive=True):
        with zipfile.ZipFile(z) as zf: zf.extractall(os.path.dirname(z))
    SRC = work; TIKZ = {}; LABELS = {}
    CAPS = chapter_list(cfg)
    if not CAPS: print('  nessun file testi_*.tex trovato'); return None
    mac, EXTRA_PRE = macros_from_preamble()
    def rd(kind, suf):
        f = find(f'{kind}_{suf}.tex'); return strip_comments(open(f[0], encoding='utf-8', errors='replace').read()) if f else ''
    for cap, title, suf in CAPS:
        t = rd('corso', suf)
        for m in re.finditer(r'\\subsection\*?\{', t):
            k = match_brace(t, m.end() - 1); tt = t[m.end():k]
            mm = re.match(r'\s*\\label\{(sub:[^}]+)\}', t[k+1:])
            if mm: LABELS[mm.group(1)] = (cap, tt)
        for m in re.finditer(r'\\label\{(dim:[^}]+)\}', t): LABELS[m.group(1)] = (cap, 'dimostrazione')
    jobs, data = [], {'caps': []}
    for cap, title, suf in CAPS:
        testi, sols = rd('testi', suf), rd('sol', suf)
        solmap = {a[0].strip(): a[1] for _, _, a in cmd_args(sols, 'sol', 2)}
        exs = []
        for _, _, (eid, lvl, body) in cmd_args(testi, 'deftesto', 3):
            eid = eid.strip(); key = eid if eid.startswith(cap + '.') else cap + '.' + eid.split('.')[-1]
            s = solmap.get(eid, '')
            try: lv = int(lvl.strip())
            except ValueError: lv = 0
            exs.append({'id': key, 'lv': lv, 'raw': body.strip(), 'solraw': s.strip(), 'box': boxed(s)})
            jobs.append((f'T|{key}', pre(body, cap))); jobs.append((f'S|{key}', pre(s, cap) if s else ''))
        data['caps'].append({'id': cap, 'title': title, 'ex': exs})
        c = rd('corso', suf); jobs.append((f'C|{cap}', pre(c, cap) if c else ''))
    intro = ''
    for name in ('front_corso.tex', 'introduzione.tex', 'intro.tex'):
        f = find(name)
        if f: intro = pre(strip_comments(open(f[0], encoding='utf-8', errors='replace').read()), 'INTRO'); break
    jobs.append(('C|INTRO', intro))
    f = find('front_esercizi.tex'); jobs.append(('C|LEGENDA', pre(strip_comments(open(f[0], encoding='utf-8', errors='replace').read()), 'INTRO') if f else ''))
    with ThreadPoolExecutor(8) as ex:
        htmls = list(ex.map(lambda j: pandoc(j[1]) if j[1].strip() else '', jobs))
    data['html'] = {k: h for (k, _), h in zip(jobs, htmls)}
    data['tikz'] = {k: v for k, v in TIKZ.items() if v}
    data['macros'] = mac
    stage = os.path.join(CACHE, f'stage-{mid}.json')
    json.dump(data, open(stage, 'w'), ensure_ascii=False)
    os.makedirs(out, exist_ok=True)
    r = subprocess.run(['node', os.path.join(TOOLS, 'render.js'), stage, out], capture_output=True, text=True)
    print('  ' + (r.stdout + r.stderr).strip().replace('\n', '\n  '))
    if r.returncode != 0: return None
    return sum(len(c['ex']) for c in data['caps'])

def pdf_pages(pdf):
    out = subprocess.run(['pdfinfo', pdf], capture_output=True, text=True).stdout
    m = re.search(r'Pages:\s+(\d+)', out); return int(m.group(1)) if m else 0

def pdf_text(pdf, n):
    return [subprocess.run(['pdftotext', '-layout', '-f', str(i), '-l', str(i), pdf, '-'], capture_output=True, text=True).stdout for i in range(1, n + 1)]

def pdf_images(pdf, out, prefix):
    os.makedirs(out, exist_ok=True)
    subprocess.run(['pdftoppm', '-jpeg', '-jpegopt', 'quality=82', '-scale-to', '1500', pdf, os.path.join(out, prefix)], check=True)
    files = sorted(glob.glob(os.path.join(out, prefix + '-*.jpg')), key=natkey)
    return [os.path.basename(f) for f in files]

NUM_RE = re.compile(r'(?:Esercizio|Esercizi|Es\.|Exercise|Problema)\s*(?:n\.?\s*)?([0-9]+(?:\.[0-9]+)*)', re.I)
def build_pdf(mid, mdir, cfg, out):
    def pick(*names):
        for n in names:
            for f in sorted(glob.glob(os.path.join(mdir, '*.pdf'))):
                if os.path.basename(f).lower().startswith(n): return f
        return None
    fe, fs, ft = pick('esercizi', 'testi', 'exercises'), pick('soluzioni', 'solutions'), pick('teoria', 'corso', 'dispensa', 'theory')
    if not fe: print('  manca Esercizi.pdf'); return None
    img = os.path.join(out, 'img'); base = f'materie/{mid}/data/img/'
    E = pdf_images(fe, img, 'e'); te = pdf_text(fe, len(E))
    S = pdf_images(fs, img, 's') if fs else []; ts = pdf_text(fs, len(S)) if fs else []
    T = pdf_images(ft, img, 't') if ft else []
    smap = {}
    for i, t in enumerate(ts):
        for m in NUM_RE.finditer(t): smap.setdefault(m.group(1), i)
    im = lambda f, alt: f'<p><img class="pg" loading="lazy" src="{base}{f}" alt="{alt}"></p>'
    exs, ex_json = [], {}
    for i, f in enumerate(E):
        nums = list(dict.fromkeys(m.group(1) for m in NUM_RE.finditer(te[i])))
        key = f'P.{i + 1}'
        exs.append([key, 0])
        spages = sorted({smap[n] for n in nums if n in smap})
        if spages:
            s_html = ''.join(im(S[j], f'Soluzioni, pagina {j + 1}') for j in spages)
            note = f'<p class="note">Pagine delle soluzioni con gli esercizi {", ".join(n for n in nums if n in smap)}.</p>'
        elif S:
            s_html = ''.join(im(S[j], f'Soluzioni, pagina {j + 1}') for j in range(len(S)))
            note = '<p class="note">Non ho trovato i numeri degli esercizi: ecco tutte le soluzioni.</p>'
        else: s_html, note = '', '<p class="note">Nessun file Soluzioni.pdf.</p>'
        label = f'Pagina {i + 1}' + (f' · esercizi {", ".join(nums)}' if nums else '')
        ex_json[key] = {'t': f'<p class="note">{label}</p>' + im(f, label), 's': note + s_html, 'box': [], 'raw': te[i].strip()[:4000], 'solraw': '\n'.join(ts[j] for j in spages)[:6000]}
    th = ''.join(im(f, f'Teoria, pagina {i + 1}') for i, f in enumerate(T)) or '<p class="note">Nessun file Teoria.pdf.</p>'
    json.dump({'th': th, 'toc': [], 'ex': ex_json}, open(os.path.join(out, 'P.json'), 'w'), ensure_ascii=False)
    json.dump({'th': '<p class="note">Materia costruita da PDF: ogni pagina degli esercizi è una scheda.</p>', 'toc': [], 'ex': {}}, open(os.path.join(out, 'INTRO.json'), 'w'), ensure_ascii=False)
    json.dump({'caps': [{'id': 'P', 'title': 'Esercizi (pagine del PDF)', 'toc': [], 'ex': exs}]}, open(os.path.join(out, 'index.json'), 'w'), ensure_ascii=False)
    return len(exs)


# ---------- materie da Word (.docx): esami con domande numerate + dispense ----------
def docx_md(path, media_dir):
    os.makedirs(media_dir, exist_ok=True)
    r = subprocess.run(['pandoc', '-f', 'docx', '-t', 'markdown-smart', '--wrap=none', f'--extract-media={media_dir}', path], capture_output=True, text=True)
    return r.stdout

def md_html(md):
    if not md.strip(): return ''
    r = subprocess.run(['pandoc', '-f', 'markdown', '-t', 'html', '--mathjax', '--wrap=none'], input=md, capture_output=True, text=True)
    return r.stdout

def fix_imgs(html, media_dir, out_img, url_base):
    """copia le immagini estratte nella cartella dei dati e corregge i percorsi"""
    def rep(m):
        src = m.group(1)
        p = src if os.path.isabs(src) else os.path.join(media_dir, src)
        if not os.path.isfile(p):
            p2 = os.path.join(media_dir, 'media', os.path.basename(src))
            p = p2 if os.path.isfile(p2) else p
        if not os.path.isfile(p): return m.group(0)
        h = hashlib.md5(open(p, 'rb').read()).hexdigest()[:10]
        ext = os.path.splitext(p)[1].lower() or '.png'
        if ext in ('.tif', '.tiff', '.bmp', '.emf', '.wmf'):
            dst = os.path.join(out_img, h + '.png')
            if not os.path.exists(dst): subprocess.run(['convert', p, dst], capture_output=True)
            ext = '.png'
        elif os.path.getsize(p) > 350000 and ext in ('.png', '.jpg', '.jpeg', '.webp'):
            ext = '.jpg'; dst = os.path.join(out_img, h + ext)   # immagini pesanti: ridotte per l'iPad
            if not os.path.exists(dst):
                r = subprocess.run(['convert', p, '-background', 'white', '-flatten', '-resize', '1600x1600>', '-quality', '82', dst], capture_output=True)
                if r.returncode: ext = os.path.splitext(p)[1].lower(); dst = os.path.join(out_img, h + ext); shutil.copy(p, dst)
        else:
            dst = os.path.join(out_img, h + ext)
            if not os.path.exists(dst): shutil.copy(p, dst)
        return f'<img loading="lazy" src="{url_base}{h}{ext}"'
    html = re.sub(r'<img\s+src="([^"]+)"', rep, html)
    html = re.sub(r'\s(width|height|style)="[^"]*"(?=[^<]*>)', '', html)
    return clean_doc(html)

def clean_doc(html):
    """toglie dai documenti Word le descrizioni automatiche delle immagini e i segnaposto dei grafici mancanti"""
    html = re.sub(r'<figcaption[^>]*>[^<]*generato dall[’\']IA[^<]*</figcaption>', '', html)
    html = re.sub(r'\salt="[^"]*generato dall[’\']IA[^"]*"', ' alt=""', html)
    html = re.sub(r'<table>(?:(?!</table>).)*?Clicca qui e inserisci il grafico(?:(?!</table>).)*?</table>', '', html, flags=re.S)
    return html

QRE = re.compile(r'^\*\*(\d+)\.\*\*\s*')
def plain(par):
    return re.sub(r'[*_#>\\]', '', par).strip()

def parse_exam(md):
    """domande '**N.** ...' raggruppate per parte; soluzioni dopo il paragrafo 'Soluzioni'"""
    pars = [p for p in re.split(r'\n\s*\n', md) if p.strip()]
    intro, qs, sols, parts = [], {}, {}, []
    mode, part, cur, topic = 'intro', 0, None, ''
    for p in pars:
        t = plain(p)
        if re.fullmatch(r'Soluzioni', t, re.I): mode = 'sol'; cur = None; continue
        m_part = re.match(r'^Parte\s+([A-Z])\b(.*)$', t)
        if m_part and not QRE.match(p.strip()):
            if mode == 'sol': continue
            mode = 'q'; part += 1; cur = None
            name = re.sub(r'\(\s*\d+\s*domande\s*\)', '', t).replace('—', '·').replace('---', '·').strip(' ·')
            parts.append(name); continue
        m = QRE.match(p.strip())
        if mode == 'q':
            if m:
                cur = int(m.group(1)); qs[cur] = {'n': cur, 'part': part, 'topic': topic, 'md': [QRE.sub('', p.strip(), 1)]}
            elif cur is not None and (p.lstrip().startswith(('>', '!', '*', '|', '-', '$')) or len(t) > 70):
                qs[cur]['md'].append(p)
            elif t:   # titoletto di argomento tra una domanda e l'altra
                topic = t; cur = None
        elif mode == 'sol':
            if m: cur = int(m.group(1)); sols[cur] = [QRE.sub('', p.strip(), 1)]
            elif cur is not None and not re.match(r'^Parte\s+[A-Z]\b', t) and not t.startswith('Di seguito'): sols[cur].append(p)
        else:
            intro.append(p)
    return intro, qs, sols, parts

def options_of(md):
    opts = {}
    for m in re.finditer(r'\*\*([a-h])\)\*\*\s*(.+)', md):
        opts[m.group(1)] = m.group(2).strip()
    return opts

def build_docx(mid, mdir, cfg, out):
    def files(*names):
        for n in names:
            d = os.path.join(mdir, n)
            if os.path.isdir(d): return sorted(glob.glob(os.path.join(d, '*.docx')), key=natkey)
        return []
    exams = [f for f in files('esami', 'esercizi', 'Exams') if not os.path.basename(f).startswith('~$')]
    theory = [f for f in files('teoria', 'dispense', 'Dispense') if not os.path.basename(f).startswith('~$')]
    if not exams: print('  nessun file .docx in esami/'); return None
    os.makedirs(out, exist_ok=True); out_img = os.path.join(out, 'img'); os.makedirs(out_img, exist_ok=True)
    url = f'materie/{mid}/data/img/'
    tmp = os.path.join(CACHE, 'docx-' + mid); shutil.rmtree(tmp, ignore_errors=True)
    data = {'caps': [], 'html': {}, 'tikz': {}, 'macros': {}, 'livelli': {}}
    # dispense -> capitoli di sola teoria
    th_caps = []
    for i, f in enumerate(theory, 1):
        cid = f'D{i}'; md = docx_md(f, os.path.join(tmp, cid))
        lines = [plain(x) for x in md.split('\n') if plain(x)]
        title = None
        for k, l in enumerate(lines[:30]):
            if re.match(r'^PARTE\b', l) and k + 1 < len(lines): title = lines[k + 1]; break
        if not title:
            title = re.sub(r'^[0-9A-Z]{1,3}_', '', os.path.splitext(os.path.basename(f))[0]).replace('_', ' ').strip()
        html = md_html(md)
        # titoli in grassetto -> veri titoli (per l'indice della teoria)
        html = re.sub(r'(?:<blockquote>\s*)?<p><strong>(\d+(?:\.\d+)+\s+[^<]{3,90})</strong></p>(?:\s*</blockquote>)?', r'<h2>\1</h2>', html)
        html = re.sub(r'<p><strong>(CAPITOLO\s+\d+[^<]*)</strong></p>\s*<p><strong>([^<]+)</strong></p>', r'<h1>\1 · \2</h1>', html)
        html = re.sub(r'<p>━+</p>', '<hr>', html)
        n2 = [0]
        def hid(m): n2[0] += 1; return f'<h2 id="s{n2[0]}">'
        html = re.sub(r'<h2>', hid, html)
        html = fix_imgs(html, os.path.join(tmp, cid), out_img, url)
        data['html'][f'C|{cid}'] = html
        th_caps.append((cid, title))
    lez = []
    for d in ('lezioni', 'slide', 'pdf'):
        if os.path.isdir(os.path.join(mdir, d)): lez = sorted(glob.glob(os.path.join(mdir, d, '*.pdf')), key=natkey); break
    lez += [f for f in sorted(glob.glob(os.path.join(mdir, 'teoria', '*.pdf')), key=natkey)]
    for i, f in enumerate(lez, 1):
        cid = f'L{i}'
        title = re.sub(r'^\d+[A-Z]?[_ .-]+', '', os.path.splitext(os.path.basename(f))[0]).replace('_', ' ').strip()
        sub = os.path.join(out_img, cid); os.makedirs(sub, exist_ok=True)
        npg = pdf_pages(f) or 1; step = max(1, -(-npg // 4)); procs = []
        for a0 in range(1, npg + 1, step):   # 4 processi in parallelo
            procs.append(subprocess.Popen(['pdftoppm', '-jpeg', '-jpegopt', 'quality=78', '-scale-to', '1400', '-f', str(a0), '-l', str(min(npg, a0 + step - 1)), f, os.path.join(sub, 'p')]))
        for pr in procs: pr.wait()
        pages = sorted(glob.glob(os.path.join(sub, 'p-*.jpg')), key=natkey)
        html = f'<h1>{title}</h1><p class="note">Slide della lezione · {len(pages)} pagine</p>' + ''.join(
            f'<p><img class="pg" loading="lazy" src="{url}{cid}/{os.path.basename(g)}" alt="{title}, pagina {k}"></p>' for k, g in enumerate(pages, 1))
        data['html'][f'C|{cid}'] = html; th_caps.append((cid, 'Lezione · ' + title))
    links = ''.join(f'<li>⟦th¦{c}¦¦{t}⟧</li>' for c, t in th_caps)
    # esami -> capitoli di esercizi
    for i, f in enumerate(exams, 1):
        cid = f'E{i}'; md = docx_md(f, os.path.join(tmp, cid))
        intro, qs, sols, parts = parse_exam(md)
        if not qs: print(f'  {os.path.basename(f)}: nessuna domanda numerata trovata'); continue
        for k, name in enumerate(parts, 1): data['livelli'].setdefault(str(k), name)
        exs = []
        for n in sorted(qs):
            q = qs[n]; qmd = '\n\n'.join(q['md']); key = f'{cid}.{n}'
            smd = '\n\n'.join(sols.get(n, []))
            opts = options_of(qmd); ans = plain(smd)
            letters = re.findall(r'\b([a-h])\b', ans) if opts and len(ans) < 20 else []
            mc = None
            if letters and all(l in opts for l in letters):
                smd = f'**Risposta: {", ".join(letters)}**\n\n' + '\n\n'.join(f'**{l})** {opts[l]}' for l in letters)
                mc = {'k': 'mc', 'ans': letters}
            elif re.fullmatch(r'(Vero|Falso)\.?', ans, re.I):
                smd = f'**Risposta: {ans}**'
                mc = {'k': 'vf', 'ans': ans.rstrip('.').capitalize()}
            head = f'<p class="note">{q["topic"]}</p>' if q['topic'] else ''
            data['html'][f'T|{key}'] = head + fix_imgs(md_html(qmd), os.path.join(tmp, cid), out_img, url)
            data['html'][f'S|{key}'] = fix_imgs(md_html(smd), os.path.join(tmp, cid), out_img, url) if smd.strip() else ''
            exs.append({'id': key, 'lv': q['part'] or 0, 'raw': plain(qmd)[:4000], 'solraw': plain(smd)[:4000], 'box': [], 'mc': mc})
        title = f'Esame {i}'
        m = re.search(r'Versione\s+(\d+)', md)
        data['caps'].append({'id': cid, 'title': title + (f' (versione {m.group(1)})' if m and m.group(1) != str(i) else ''), 'ex': exs})
        data['html'][f'C|{cid}'] = md_html('\n\n'.join(intro)) + (f'<h2 id="disp">Dispense del corso</h2><ul>{links}</ul>' if links else '')
    for cid, title in th_caps: data['caps'].append({'id': cid, 'title': title, 'ex': []})
    data['html']['C|INTRO'] = (f'<h1>{cfg.get("nome", mid)}</h1><p>Esami di autoverifica con soluzioni e dispense del corso.</p><h2 id="disp">Dispense</h2><ul>{links}</ul>')
    stage = os.path.join(CACHE, f'stage-{mid}.json'); json.dump(data, open(stage, 'w'), ensure_ascii=False)
    r = subprocess.run(['node', os.path.join(TOOLS, 'render.js'), stage, out], capture_output=True, text=True)
    print('  ' + (r.stdout + r.stderr).strip().replace('\n', '\n  '))
    return sum(len(c['ex']) for c in data['caps']) if r.returncode == 0 else None

APP_FILES = ['index.html', 'katex.css', 'katex.min.js', 'freehand.js', 'marked.js', 'manifest.webmanifest', 'icon-180.png', 'icon-192.png', 'icon-512.png', '.nojekyll']

def main():
    os.makedirs(OUT, exist_ok=True)
    for f in APP_FILES:
        if os.path.exists(os.path.join(ROOT, f)) and os.path.abspath(OUT) != ROOT: shutil.copy(os.path.join(ROOT, f), OUT)
    subjects = []
    for mdir in sorted(glob.glob(os.path.join(ROOT, 'materie', '*')), key=natkey):
        cfgf = os.path.join(mdir, 'materia.json')
        if not os.path.isfile(cfgf): continue
        mid = os.path.basename(mdir)
        if not re.fullmatch(r'[a-z0-9-]+', mid): print(f'! nome cartella non valido: {mid} (usa minuscole, numeri e trattini)'); continue
        try: cfg = json.load(open(cfgf, encoding='utf-8'))
        except Exception as e: print(f'! {mid}/materia.json non valido: {e}'); continue
        tipo = cfg.get('tipo') or ('pdf' if glob.glob(os.path.join(mdir, '*.pdf')) else 'docx' if glob.glob(os.path.join(mdir, '*', '*.docx')) else 'latex')
        if tipo == 'pronta':   # dati già pronti (preparati a parte, anche cifrati): si contano soltanto
            idxf = os.path.join(mdir, 'data', 'index.json')
            if os.path.isfile(idxf):
                idx = json.load(open(idxf, encoding='utf-8')); n = sum(len(c['ex']) for c in idx.get('caps', []))
                if os.path.abspath(OUT) != ROOT: shutil.copytree(os.path.join(mdir, 'data'), os.path.join(OUT, 'materie', mid, 'data'), dirs_exist_ok=True)
                subjects.append({'id': mid, 'nome': cfg.get('nome', mid), 'breve': cfg.get('breve', ''), 'tipo': tipo, 'n': n, 'colore': cfg.get('colore', '')})
                print(f'• {mid} (pronta): {n} esercizi')
            continue
        out = os.path.join(OUT, 'materie', mid, 'data')
        # impronta dei sorgenti: se non sono cambiati (e nemmeno gli strumenti) la materia non si ricostruisce
        hh = hashlib.md5()
        for f in [os.path.join(TOOLS, 'build.py'), os.path.join(TOOLS, 'render.js')] + sorted(
                q for q in glob.glob(os.path.join(mdir, '**', '*'), recursive=True)
                if os.path.isfile(q) and os.sep + 'data' + os.sep not in q[len(mdir):] and os.path.basename(q) != 'schede.txt' and os.sep + 'pdf' + os.sep not in q[len(mdir):]):   # le schede si leggono così come sono
            hh.update(os.path.relpath(f, ROOT).encode()); hh.update(open(f, 'rb').read())
        stamp, prev = hh.hexdigest(), os.path.join(out, '.impronta')
        if os.path.isfile(prev) and open(prev).read().strip() == stamp and os.path.isfile(os.path.join(out, 'index.json')):
            idx = json.load(open(os.path.join(out, 'index.json')))
            n = sum(len(c['ex']) for c in idx.get('caps', []))
            print(f'• {mid} ({tipo}): invariata, salto la conversione')
            subjects.append({'id': mid, 'nome': cfg.get('nome', mid), 'breve': cfg.get('breve', ''), 'tipo': tipo, 'n': n, 'colore': cfg.get('colore', '')})
            continue
        shutil.rmtree(out, ignore_errors=True)
        print(f'• {mid} ({tipo})')
        try: n = build_pdf(mid, mdir, cfg, out) if tipo == 'pdf' else build_docx(mid, mdir, cfg, out) if tipo == 'docx' else build_latex(mid, mdir, cfg, out)
        except Exception as e: print(f'  ERRORE: {e}'); n = None
        if n:
            subjects.append({'id': mid, 'nome': cfg.get('nome', mid), 'breve': cfg.get('breve', ''), 'tipo': tipo, 'n': n, 'colore': cfg.get('colore', '')})
            open(os.path.join(out, '.impronta'), 'w').write(stamp)
    os.makedirs(os.path.join(OUT, 'materie'), exist_ok=True)
    json.dump({'materie': subjects}, open(os.path.join(OUT, 'materie', 'index.json'), 'w'), ensure_ascii=False)
    # service worker con versione legata ai file dell'app
    h = hashlib.md5()
    for f in APP_FILES:
        p = os.path.join(ROOT, f)
        if os.path.isfile(p): h.update(open(p, 'rb').read())
    sw = open(os.path.join(TOOLS, 'sw.template.js')).read().replace('__VERSION__', h.hexdigest()[:8])
    open(os.path.join(OUT, 'sw.js'), 'w').write(sw)
    print('materie pronte:', ', '.join(f"{s['id']} ({s['n']})" for s in subjects) or 'nessuna')

if __name__ == '__main__':
    main()
