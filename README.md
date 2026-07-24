# SignalScope

**Drug safety signal detection from FDA/FAERS data.**

Type a drug name and SignalScope queries **openFDA / FAERS** in real time, builds
the contingency tables, computes pharmacovigilance disproportionality measures
(**PRR, ROR, χ²** and the **Information Component**) with **95 % confidence
intervals**, flags potential safety signals (Evans / van Puijenbroek criteria),
and can summarise and classify them with a **local LLM** (Ollama) and export a
branded **Word / PDF** report — analysing only that drug, nothing else.

> ⚕️ **Not medical advice.** SignalScope is a **research and educational**
> signal-screening tool. It is **not a medical device**, is not validated for
> clinical or regulatory decision-making, and must not be used as the sole basis
> for any safety conclusion. A safety *signal* is a statistical hint of
> disproportionate reporting — it does **not** prove causality or quantify real
> risk. All outputs require expert review.
> See **[Methodology & Limitations](docs/METHODOLOGY_AND_LIMITATIONS.md)** for
> what the tool measures, what it deliberately does **not**, and its known biases.

> Portfolio project by **Miriam Martínez Santos** · PhD Life Sciences · AI applied to health.

**License:** MIT · **Python:** 3.11+ · **Tests:** 72 passing

📄 **[See a sample report](docs/sample_report.pdf)** — an example of the Word/PDF intelligence report the tool generates.

---

## What it does

SignalScope revolves around **one active drug**: the one you just searched. You
type a drug, it pulls that drug's adverse-event reports from openFDA/FAERS live,
and the whole screen is built from those results — you never see data from a
previous search mixed in.

For the searched drug it:

1. Fetches its top adverse reactions from FAERS.
2. Builds the 2×2 contingency table for each reaction.
3. Computes **PRR, ROR, χ²** and the **Information Component (IC)**, each with a
   **95 % confidence interval**.
4. Flags potential signals using the **Evans (2001)** and **van Puijenbroek
   (2002)** criteria.
5. (Optional) Summarises and classifies the findings with a **local LLM**
   (Ollama) — no data leaves your machine.
6. Exports a branded **Word / PDF** intelligence report.

---

## How it works

```
        You type a drug
               │
               ▼
   openFDA / FAERS  ──►  contingency tables  ──►  PRR · ROR · χ² · IC (95 % CI)
   (live HTTP query)                                       │
                                                           ▼
                                              Evans / van Puijenbroek  ──►  signal?
                                                           │
                                    ┌──────────────────────┴───────────────────┐
                                    ▼                                           ▼
                        Local LLM (Ollama)                          Word / PDF report
                    summarise + classify (optional)                    (branded)
```

The dashboard has a search box always visible at the top, and three tabs, all
driven by the active drug:

- **Safety signals** — table + bar chart of PRR with 95 % CI error bars, and an
  expander with the raw 2×2 contingency counts (full transparency).
- **AI analysis** — on demand, classifies relevance + therapeutic area and
  summarises the signals in plain language with the local LLM.
- **Report** — generates a downloadable Word or PDF intelligence report.

---

## Data source

The **live** app connects to **openFDA / FAERS only** (the U.S. FDA Adverse Event
Reporting System). The repo also ships a small EMA sample CSV
(`data/ema_medicines_sample.csv`) used by the ingestion modules and tests, but
the live dashboard does not depend on it. All sources are **free and public**.

---

## Installation

```bash
# 1. Enter the project folder
cd regulatory-radar

# 2. (Recommended) Create an isolated virtual environment
python3 -m venv venv
source venv/bin/activate           # Windows: venv\Scripts\activate

# 3. Install the dependencies
pip install -r requirements.txt

# 4. (Optional) Configure your free openFDA API key
cp .env.example .env
# Edit .env and paste your key after "OPENFDA_API_KEY=".
# Without a key it still works (1,000 requests/day); with a key, 120,000/day.
# Get one free at https://open.fda.gov/apis/authentication/

# 5. (Optional) Install Ollama for the local-AI features
#    Download from https://ollama.com, then:
ollama pull llama3.1:8b            # ~4.9 GB, one-time download
```

Ollama is **optional**: the signal detection works without it. If Ollama is not
running, the AI-analysis tab degrades gracefully with a friendly warning instead
of crashing.

---

## Usage

```bash
# Launch the dashboard (this is the main entry point)
streamlit run dashboard.py
# It opens in your browser at http://localhost:8501

# (Optional) Seed the local SQLite database with real openFDA data
python3 populate_db.py
```

Individual modules can also be run on their own to see them in action:

```bash
python3 -m src.processing.database          # create the SQLite tables
python3 -m src.ingestion.openfda_client     # live query to the FDA
python3 -m src.intelligence.llm_client      # test the local-AI connection
```

---

## Tests

```bash
pytest -m "not network and not llm"   # fast, no internet or AI needed (day-to-day)
pytest -m network                     # real calls to the FDA (needs a connection)
pytest -m llm                         # real calls to Ollama (needs the model running)
pytest                                # everything
```

The fast suite is **72 tests**. The `network` and `llm` tests are opt-in because
they need internet and a running Ollama, respectively.

---

## Project structure

```
regulatory-radar/
├── dashboard.py           # Streamlit dashboard (main entry point)
├── populate_db.py         # Seed the SQLite database with real openFDA data
├── requirements.txt       # Dependencies
├── .env.example           # Template for the optional openFDA API key
├── src/
│   ├── ingestion/         # Data download (openFDA, FDA RSS, DailyMed, EMA)
│   ├── processing/        # Cleaning, SQLite storage, drug matching, dedup
│   ├── analysis/          # Signals (PRR/ROR/χ²/IC), label diffs, trends, ATC map
│   ├── intelligence/      # Local AI (Ollama): summarise, classify, explain
│   └── output/            # Dashboard read-layer + Word/PDF reporting
├── data/                  # SQLite DB (generated) + EMA sample CSV
├── docs/                  # Methodology & limitations
└── tests/                 # Automated tests (pytest)
```

---

## Methodology & limitations

The disproportionality measures, the signal criteria, and — just as importantly —
the **biases and things this tool deliberately does not do** (no causality, no
denominator, EBGM/MGPS not computable from the public API, etc.) are documented
in **[docs/METHODOLOGY_AND_LIMITATIONS.md](docs/METHODOLOGY_AND_LIMITATIONS.md)**,
with citable references (Evans 2001, van Puijenbroek 2002, Bate 1998, DuMouchel
1999, WHO-UMC).

---

## Tech stack

Python 3.11+ · SQLite · requests · feedparser · lxml · pandas · Streamlit ·
Plotly · python-docx · reportlab · Ollama (llama3.1:8b).

---

## License

Released under the **MIT License** — see [LICENSE](LICENSE). You are free to use,
modify and distribute this software, provided the copyright notice is kept.
