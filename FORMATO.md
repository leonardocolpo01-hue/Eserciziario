# Come aggiungere una materia al Quaderno

Ogni materia è una cartella dentro **`materie/`**. Il nome della cartella usa solo
lettere minuscole, numeri e trattini, per esempio `fisica-1` o `chimica`.
Quando carichi o cambi dei file lì dentro, GitHub costruisce da solo i dati dell'app
(scheda **Actions**, automatismo *Costruisci le materie*, circa 3 minuti) e aggiorna il sito.

In ogni cartella serve un file **`materia.json`**:

```json
{ "nome": "Fisica 1", "breve": "Meccanica", "tipo": "latex", "colore": "#0b7a4f" }
```

`tipo` può essere `latex`, `pdf` o `docx`. `breve` e `colore` sono facoltativi.

---

## Materia da PDF (la più semplice)

```
materie/chimica/
  materia.json        { "nome": "Chimica", "tipo": "pdf" }
  Esercizi.pdf
  Soluzioni.pdf       (facoltativo)
  Teoria.pdf          (facoltativo)
```

- Ogni **pagina** di `Esercizi.pdf` diventa una scheda su cui scrivere.
- Se nel PDF ci sono scritte come "Esercizio 4" o "Es. 4.2", l'app cerca gli stessi
  numeri in `Soluzioni.pdf` e mostra solo quelle pagine. Altrimenti mostra tutte le soluzioni.
- La teoria si sfoglia come pagine nel pannello Teoria.
- I PDF devono contenere testo vero (non solo scansioni) perché funzioni la ricerca dei numeri.

## Materia da Word (.docx): esami con domande numerate + dispense

```
materie/leghe-metalliche/
  materia.json        { "nome": "Leghe Metalliche", "tipo": "docx" }
  esami/              un file .docx per esame (Esame_1.docx, Esame_2.docx, ...)
  teoria/             dispense in .docx (immagini e grafici compresi)
  lezioni/            slide o dispense in PDF (diventano pagine da sfogliare)
```

Negli esami ogni domanda inizia con il numero in grassetto (**1.**, **2.**, ...).
Le opzioni a scelta multipla sono righe come **a)** testo. Un paragrafo "Parte A ...", "Parte B ..."
divide l'esame in gruppi (diventano le sezioni nell'indice). Dopo un paragrafo **Soluzioni**
le risposte hanno lo stesso numero: **1.** b — l'app mostra anche il testo dell'opzione giusta.
Le immagini nelle domande (diagrammi, grafici) vengono mostrate e si ingrandiscono con un tocco.

## Materia da LaTeX (la più completa: formule, livelli, risultati, teoria a riquadri)

```
materie/fisica-1/
  materia.json        { "nome": "Fisica 1", "tipo": "latex" }
  sorgenti/           (puoi anche caricare qui direttamente uno .zip con questi file)
    comune.tex        macro (\newcommand, \DeclareMathOperator): finiscono anche nelle formule
    cap/testi_01.tex  esercizi del capitolo 1
    cap/sol_01.tex    soluzioni del capitolo 1
    cap/corso_01.tex  teoria del capitolo 1
    cap/testi_02.tex ...
```

**Esercizi** — `testi_XX.tex`:
```latex
\deftesto{F1.1}{1}{Testo dell'esercizio con $formule$.}
```
L'ID è `capitolo.numero` (il capitolo è la parte prima del punto). Il livello va da 1 a 4:
1 base, 2 intermedio, 3 avanzato, 4 livello esame.

**Soluzioni** — `sol_XX.tex`:
```latex
\sol{F1.1}{Svolgimento ... risultato $\boxed{25\ \mathrm{m}}$.}
```
Quello che metti in `\boxed{}` compare nel pulsante "Mostra solo il risultato".

**Teoria** — `corso_XX.tex`: inizia con `\section{Titolo del capitolo}` (diventa il titolo
nell'indice); usa `\subsection{}` per le sezioni. Riquadri disponibili:
`definizione`, `teorema`, `semplice`, `errori`, `metodo`, `esempio`, `dimo`, `collegamento`
(con titolo facoltativo tra quadre, es. `\begin{teorema}[Bolzano]`).
Le figure `tikzpicture` / `pgfplots` vengono convertite in immagini.

Si possono usare: `$...$`, `\[...\]`, `align*`, `cases`, `itemize`, `enumerate[label=(\alph*)]`,
`tabular`, `\textbf`, `\emph`, e i riferimenti `\ref{E-es:F1.2}` (link a un esercizio).

Un esempio completo e funzionante è nella cartella **`modello/`**: copiala in
`materie/<nome>/` e cambia i file.

### Farsi preparare i file da Claude
Basta chiedere: *"Preparami gli esercizi di [materia] nel formato di FORMATO.md del mio Quaderno"*,
allegando il programma o le dispense.

---

## Caricare i file da iPad
1. Apri il repository su github.com → entra in `materie/`.
2. **Add file → Create new file**, scrivi come nome `fisica-1/materia.json` (lo slash crea la cartella), incolla il contenuto e salva.
3. Entra nella nuova cartella → **Add file → Upload files** e scegli i PDF o lo zip dall'app File.
4. Dopo qualche minuto la materia compare nell'app (Indice → tocca il nome della materia in alto).

## Schede di studio (facoltative)

Nella cartella della materia puoi mettere un file `schede.txt`: l'app lo mostra nella sezione **Studio → Schede** (ripasso a intervalli) e **Studio → Richiami**. Non serve ricostruire la materia: basta caricarlo su GitHub.

```
## D1 Titolo del mazzo          ← l'ID (D1, B5...) collega il mazzo al capitolo della teoria
D: Domanda
R: Risposta (può andare a capo
   su più righe)
M: Richiamo mnemonico, facoltativo

D: Domanda successiva (riga vuota tra una scheda e l'altra)
R: ...
```

Nel testo puoi usare `**grassetto**` e formule LaTeX tra `$...$` o `$$...$$`. Le righe che iniziano con un solo `#` sono commenti.
