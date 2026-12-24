# IURLA GP

Webapp per l'analisi della Formula 1: telemetria, passo gara, gomme, strategie e statistiche della stagione.

## Avvio sul PC

Doppio clic su `start.bat` (serve Python 3.12), poi http://127.0.0.1:8080.

Le credenziali dell'account F1 vanno in `.streamlit/secrets.toml` (escluso da Git) oppure nelle variabili d'ambiente:

    F1_USERNAME = "email"
    F1_PASSWORD = "password"

## Pubblicazione

Il `Dockerfile` contiene tutto. Sul servizio di hosting imposta `F1_USERNAME` e `F1_PASSWORD` come variabili segrete e
collega un disco persistente a `/data`: le sessioni analizzate restano pronte anche dopo un riavvio. Lì i dati grezzi
vengono cancellati dopo ogni analisi (`KEEP_RAW=0`), per non riempire il disco.

Per preparare in anticipo tutte le sessioni di un GP (anno e numero della gara): `python -m webapp.main 2026 23`

## Scaricamento automatico

Finché il server è acceso, dalla fine prevista di ogni sessione controlla ogni minuto se i dati sono stati pubblicati e li
analizza subito. Circa 14 ore dopo li rielabora, per avere i risultati definitivi. Sull'hosting serve quindi un servizio
sempre attivo e un solo processo.

Per provare il sito come se fosse un altro momento: variabile `NOW`, per esempio `NOW=2026-11-28T10:00:00` (ora UTC).

## Test pre-stagionali

Sono nel calendario come gare 91, 92..., con sessioni `FP1`-`FP5` (Giorno 1-5). L'analisi di un giorno arriva a circa
1 GB di memoria: sull'hosting ne servono almeno 2.

## Regolamento della power unit

I limiti di ogni anno (potenza, recupero, energia della batteria) sono in `RULES`, in `webapp/energy.py`: 2026, 2027 e
2028 ci sono già. Le curve di potenza in funzione della velocità dal 2027 non sono pubbliche: da ricontrollare sui primi
dati della stagione.

## Traduzioni

I testi sono in `webapp/static/i18n.js`: la frase inglese è la chiave, seguita da italiano, spagnolo, francese e tedesco.

## Struttura

| File | Contenuto |
|---|---|
| `webapp/data.py` | accesso a FastF1: login, calendario, caricamento |
| `webapp/analysis.py` | calcoli: telemetria, passo, gomme, confronto tra giri |
| `webapp/align.py` | posizione in pista di ogni giro: velocità, GPS e tempi settore |
| `webapp/energy.py` | stima dell'uso e della carica della batteria (dal 2026) |
| `webapp/circuits.py`, `circuits.json` | caratteristiche dei circuiti (voti da 1 a 5) e previsioni meteo (Open-Meteo) |
| `webapp/longruns.py` | prove libere: riconosce i giri a passo gara e ne calcola media e degrado |
| `webapp/preview.py` | pagina prima della sessione: previsioni, strategie, precedenti |
| `webapp/engineer.py` | osservazioni dell'ingegnere, ricavate dai dati |
| `webapp/season.py` | statistiche della stagione |
| `webapp/main.py` | server |
| `webapp/static/` | interfaccia (grafici con Apache ECharts) |
| `iurla_f1/` | versione precedente in Streamlit e immagini dei piloti |
## Licenza
Questo progetto è **chiuso e proprietario**. Tutti i diritti riservati © 2025 Marco Iurlandino.  
Non è consentita la copia, la distribuzione o la modifica del codice senza autorizzazione scritta.
