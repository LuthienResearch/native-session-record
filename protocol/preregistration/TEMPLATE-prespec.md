# Pre-specification note: <short title>

Copy this file to `protocol/preregistration/YYYY-MM-DD-<short-title>.md`, fill it in, and commit it **before** the data it covers exist (decision 0012). The paper-1 headline (PE1, S1.10a, S1.10b) is covered by the one signed tag `pre-registration/paper-1-e1` and its pre-registration file `protocol/preregistration/paper-1-e1.md` instead, not by a note like this (decision 0018 item 6). (PE2 and the reduced E2 are paper 2.)

- **Date:** YYYY-MM-DD
- **Author:**
- **Experiment and estimand(s):** (e.g. E1, S1.4; IDs from `docs/design/estimands.md`)
- **Data it covers:** (experiment and run; paper 1 has no tranche stops, decision 0017; none of it collected yet)

## 1. What was claimed

The claim we are testing, with its source (paper, section, figure, or our own earlier result).

## 2. What we test

- **Contrast:** arms, cells, configurations.
- **Endpoint:** dictionary name.
- **Model and summary:** SAP section; risk difference, or for a rare outcome (prevalence < 0.10) risk ratio and log-odds ratio.
- **Decision or estimation:** ROPE ±0.10 decision (common outcomes only), or estimation only.
- **Sample size:** n per arm, and why.

## 3. What counts as not replicating

State the result that would count against the claim, in numbers (e.g. "95% interval entirely inside ±0.10", or "risk ratio interval includes 1 and excludes the claimed value").

## 4. Anything else fixed in advance

Exclusions, sensitivity analyses, known limitations.
