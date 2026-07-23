# SignalScope — Methodology & Limitations

> A pharmacovigilance signal-detection tool that queries the U.S. FDA's openFDA/FAERS
> API in real time and computes disproportionality measures for a single drug.
>
> **This document exists on purpose.** A tool that screens drug-safety data is only
> trustworthy if its author can state precisely what it measures, what it does *not*
> measure, and where it can be wrong. The sections below do exactly that.

---

## 1. What the tool does

You type a drug name. SignalScope:

1. Queries **openFDA/FAERS** live for that drug's most-reported adverse reactions.
2. Builds a 2×2 contingency table per reaction and computes disproportionality
   measures (PRR, ROR, χ², Information Component) with **95% confidence intervals**.
3. Flags potential **signals** using the Evans (2001) criterion and a conservative
   ROR lower-bound criterion (van Puijenbroek, 2002).
4. Optionally summarises and classifies the findings with a **local LLM** (Ollama),
   and exports a branded Word/PDF report.

It is a **screening / hypothesis-generating** tool, not a risk-quantification or
causality-assessment tool.

---

## 2. Data source

| Property | Value |
|---|---|
| Source | **openFDA** — `drug/event` endpoint (FAERS) |
| Provider | U.S. Food and Drug Administration |
| Data type | **Spontaneous** adverse-event reports |
| Geography | Primarily United States |
| Update cadence | FAERS is refreshed **quarterly** (not real time) |
| EMA / EudraVigilance | **Not used** in the live tool (see §6) |

FAERS contains voluntary reports from healthcare professionals, consumers and
manufacturers. A report is an *association in a report*, **not** a confirmed
adverse drug reaction.

---

## 3. Methodology

### 3.1 The 2×2 contingency table

For a given **drug X** and **reaction Y**, every metric derives from four counts of
FAERS reports:

|                | Reaction Y | Not reaction Y |
|----------------|:----------:|:--------------:|
| **Drug X**     | a          | b              |
| **Other drugs**| c          | d              |

These four counts are obtained from four openFDA count queries.

### 3.2 Disproportionality measures

- **PRR** (Proportional Reporting Ratio) = `[a/(a+b)] / [c/(c+d)]`
- **ROR** (Reporting Odds Ratio) = `(a·d) / (b·c)`
- **χ²** (without Yates' correction) = `N·(ad − bc)² / [(a+b)(c+d)(a+c)(b+d)]`
- **IC** (Information Component) = `log₂(observed / expected)`, where
  `expected = (a+b)(a+c) / N`. IC > 0 means "reported more than expected".

### 3.3 Uncertainty — 95% confidence intervals

Point estimates hide sample size. A PRR of 12 from **3 reports** is noise; the same
PRR from **300 reports** is robust. We therefore report 95% CIs
(van Puijenbroek et al., 2002), computed on the log scale and exponentiated:

- `SE(ln PRR) = √(1/a − 1/(a+b) + 1/c − 1/(c+d))`
- `SE(ln ROR) = √(1/a + 1/b + 1/c + 1/d)`

The dashboard renders these intervals as **error bars**, so a wide (fragile)
interval is visually obvious.

### 3.4 Signal criteria

| Criterion | Rule | Reference |
|---|---|---|
| Evans (primary) | PRR ≥ 2 **and** χ² ≥ 4 **and** a ≥ 3 | Evans et al., 2001 |
| ROR lower bound (conservative) | lower 95% CI of ROR > 1 **and** a ≥ 3 | van Puijenbroek et al., 2002 |
| IC025 (indicator) | lower bound of IC > 0 | adapted from WHO-UMC |

A reaction flagged "signal" in the UI meets the **Evans** criterion. The ROR
lower-bound flag and IC025 are shown as additional, more conservative evidence.

---

## 4. What a "signal" means — and does not

A signal is a **statistical indication of disproportionate reporting**. It means
"this association is reported more often than expected and merits review."

It is **NOT**:

- ❌ Proof of **causality** (a drug *causing* the reaction).
- ❌ A measure of **risk, incidence or frequency** in patients.
- ❌ Evidence that the drug is unsafe.

There is **no exposure denominator** in spontaneous reporting: we know how many
*reports* exist, not how many *patients took the drug*. Disproportionality ≠ risk.

---

## 5. Limitations & known biases

### 5.1 Data / pharmacovigilance biases (FAERS)

| Bias | Effect | How we handle it |
|---|---|---|
| **No denominator** | Cannot infer incidence or risk | Explicit disclaimers; we never say "risk" |
| **Under-reporting** | Most real events are never reported | Acknowledged; inherent to the data |
| **Notoriety / Weber effect** | Media attention inflates reporting → PRR rises without any real change | Documented; trend view is roadmap |
| **Duplicate reports** | Same case reported by patient + physician + manufacturer | Partial; relies on FAERS de-duplication |
| **Confounding by indication / co-medication / comorbidity** | The disease or another drug may cause the event | Inherent; flagged, not resolved |
| **Small counts** | Unstable estimates (PRR of 12 on 3 reports) | **95% confidence intervals** + lower-bound criteria |
| **Competition / masking bias** | A drug with many reports of an event masks others | Documented limitation of PRR |
| **Drug-name matching** | `medicinalproduct` is free text; brand vs generic vs combination products are not unified (KEYTRUDA = pembrolizumab) | Input sanitisation; full RxNorm mapping is roadmap |
| **MedDRA granularity** | One clinical event splits across several Preferred Terms | Reported at PT level; HLT/SOC aggregation is roadmap |
| **Latency** | FAERS updates quarterly, not live | Provenance/date stamping is roadmap |

**A note on mechanism (agonists/antagonists):** the tool is *name-based*. It does
not model pharmacology — it does not know that two drugs share a target or act in
opposite directions. Mechanistic interpretation is left to the human expert. The
tool does not claim mechanism-aware analysis.

### 5.2 AI / LLM biases

The optional AI layer uses a **local 8B model via Ollama**.

- **Hallucination.** Small models invent plausible-sounding text. Observed examples:
  translating "PRR" as *"Prior Risk Ratio"* and "NSCLC" as *"celioma"*.
  **Mitigation — the key design rule:** all numbers (PRR, ROR, counts) are computed
  in code and only *passed to* the model. The LLM **rephrases verified numbers; it
  never generates them.** Prompts forbid invention and any introduction.
- **Reproducibility.** `temperature > 0` means the same input can yield slightly
  different prose. Acceptable for narrative summaries; not used for any number.
- **No evaluation set yet.** The therapeutic-area classifier uses a *controlled
  vocabulary* (21 areas + `other`) but its assignments are not yet measured against
  a labelled gold set. (Roadmap.)
- **Model ceiling.** An 8B local model trades capability for **privacy and zero
  cost**. A stronger hosted model would improve quality at the cost of sending data
  off-device — a deliberate, documented trade-off.

### 5.3 Software limitations

- No audit log of queries (relevant for regulatory traceability) — roadmap.
- Network layer is covered by tests via mocks, but no live integration tests.
- Some external URLs (FDA RSS feeds) are stale and pending migration to config.

---

## 6. What we deliberately did NOT do (and why)

Honesty about scope is part of the methodology.

- **EBGM / MGPS (the FDA's Bayesian shrinkage method).** EBGM requires fitting a
  Gamma-Poisson mixture over the **entire** FAERS database. It **cannot** be
  computed from the per-query counts the public API returns. We therefore use
  frequentist confidence intervals plus an approximate IC025 instead, and say so.
- **IC025 is an approximation.** Our IC025 uses a simple normal-Poisson
  approximation (observed count ~ Poisson, expected fixed). The rigorous WHO-UMC
  version is the Bayesian **BCPNN** posterior (Bate et al., 1998), which again needs
  the full database. Labelled as approximate in code and UI.
- **EMA / EudraVigilance is not integrated.** A sample loader exists for
  development, but the live tool queries **FDA/FAERS only**. The UI says so.

---

## 7. Engineering practices

- **Layered architecture:** ingestion → processing → analysis → intelligence → output.
- **Graceful degradation:** the app runs without the database, without the network
  for cached drugs, and without Ollama (AI features simply disable).
- **Input sanitisation:** drug names are stripped of quotes/backslashes before being
  interpolated into openFDA queries.
- **Resilience:** retries with backoff on HTTP 429/5xx/timeout, honouring `Retry-After`.
- **Caching:** repeated searches of the same drug are served from cache (kinder to
  the API rate limit).
- **Tested:** 69 fast unit tests (pure logic, no network), plus network- and
  LLM-tagged tests run on demand.

---

## 8. Disclaimer

SignalScope is a **research and educational** signal-screening tool. It is
**not a medical device**, not validated for clinical or regulatory decision-making,
and must not be used as the sole basis for any safety conclusion. All outputs
require expert review.

---

## 9. References

- Evans SJW, Waller PC, Davis S. *Use of proportional reporting ratios (PRRs) for
  signal generation from spontaneous adverse drug reaction reports.*
  Pharmacoepidemiol Drug Saf. 2001.
- van Puijenbroek EP, et al. *A comparison of measures of disproportionality for
  signal detection in spontaneous reporting systems.*
  Pharmacoepidemiol Drug Saf. 2002.
- Bate A, et al. *A Bayesian neural network method for adverse drug reaction signal
  generation (BCPNN).* Eur J Clin Pharmacol. 1998.
- DuMouchel W. *Bayesian data mining in large frequency tables (MGPS/EBGM).*
  The American Statistician. 1999.
- WHO Uppsala Monitoring Centre — Information Component (IC) methodology.
- openFDA — https://open.fda.gov/apis/drug/event/

---

*SignalScope · Miriam Martínez Santos — AI + Health · Built from scratch in Python
(requests · SQLite · Streamlit · Plotly · Ollama).*
