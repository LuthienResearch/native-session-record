# Paper 1 (E1): LaTeX source

Build order: frozen outputs → `scripts/make_figures.py` → `figures/*.pdf` + `generated/numbers.tex` → `main.tex`.
Every number in the text comes from `generated/numbers.tex` (built from the frozen TSVs) or from
`facts.tex` (hand-entered, each with its source noted). Nothing else is typed by hand.

## 1. Inputs: the frozen outputs in `results/e1/`

`results/e1/` holds byte copies of eight aggregate TSVs from the frozen confirmatory E1 output
(`$NSR_DATA_DIR/analysis-out/real/20261211T222923Z/e1/`; run 2026-12-11 per SAP §16.5; output manifest
SHA-256 `b6500af3a52c1fa752347b4bb69c19232ede30beffc0b078e8744c5debf39077`;
`protocol/unblinding-record-e1.md`; decision 0019): `T2_e1`, `T3_e1`, `T4_e1`, `T5_e1_main`, `E1-F_e1`,
`E3-F_e1_crosstab`, `E3-F_e1_rates`, `IE-T_e1_counts`. They replace the first draft's TSVs, which had
been rebuilt from tables pasted during unblinding. They are aggregate tables (counts, estimates, enums)
with no subject text. Their columns use the pipeline's machine names (e.g. `rd_median`, `cp_lower`),
not the TFL shells' display headers. Do not edit them; to check them against the frozen output, the
lead compares each file's SHA-256 with that file's line in the output's `manifest.tsv`.

## 2. Build the figures and number macros

```bash
uv run --with matplotlib==3.11.2 python paper/scripts/make_figures.py
git diff --stat paper/generated/numbers.tex     # empty unless the TSVs or the script changed
```

The script refuses with a named error if a file or column is missing. Figures use Matplotlib's
built-in Computer Modern, so no TeX installation is needed for this step.

## 3. Compile

```bash
cd paper && latexmk -pdf main.tex
```

Without a local TeX installation, upload the folder to Overleaf or compile on arXiv: the source is plain
pdfLaTeX with standard packages (TikZ, booktabs, natbib, cleveref, microtype).

## Open items before submission (marked red `[TBD …]` in the PDF)

- Author names and affiliations (`main.tex`).
- Related work with verified citations (`sections/introduction.tex`); `refs.bib` holds only verified sources.
- Attach the per-fit diagnostics listing L1 as a supplement (`sections/results.tex`).
- Check every value in `facts.tex` against its source.

## arXiv

Upload `main.tex`, `facts.tex`, `refs.bib` (or the generated `main.bbl`), `sections/`, `figures/`
and `generated/`. Do not upload `results/` unless you want the aggregate tables as ancillary files.
