# Real-data E1 analysis (SAP §16.5 steps 2 and 5; ROADMAP §2h items 9-11). Run from analysis/
# by the lead (never by a builder: it reads $NSR_DATA_DIR) with
#
#   make e1-analysis DATASET=<build dir> OUT=<output dir> TFL_MASTER_SEED=<seed>
#
# Step 2 runs it on the build with permuted labels (label_state = permuted) to confirm the
# frozen code runs; step 5 runs it once on the build with the real labels (label_state = real).
# The same frozen pipeline as the dry run (tfl_pipeline(); scripts/tfl_dryrun.R), E1 only.
#
# Refuses (e1_analysis_preflight()) unless DATASET, OUT and TFL_MASTER_SEED are given (no
# defaults), OUT is outside the repository, the code is a clean commit, the build's provenance
# hashes check, it is a non-mock E1 build and it passes validate_dataset(paper = 1) at
# verification level "build" (the build's own files; the raw-input hashes are checked by the
# dataset build itself). Provenance paths are relative to NSR_DATA_DIR, passed explicitly as
# the data root. Output: OUT/<UTC stamp>/ (every E1 TFL, manifest.json with the master seed,
# the dataset's identity and the verification level, manifest.tsv with SHA-256 of every
# output). Outputs hold identifiers, enums, counts and numbers only. Inputs (from the
# Makefile): E1_DATASET, E1_OUT, E1_CALLER_DIR (to resolve relative paths), TFL_MASTER_SEED,
# MOCK_CODE_COMMIT, MOCK_CODE_DIRTY, NSR_DATA_DIR.

t_start <- Sys.time()
for (f in sort(list.files("R", pattern = "[.]R$", full.names = TRUE))) sys.source(f, envir = globalenv())
options(nsrsap.tfl_shells = normalizePath("tfl_shells"))
options(nsrsap.cores = max(1L, min(8L, parallel::detectCores() - 4L)))

caller <- Sys.getenv("E1_CALLER_DIR", "..")
resolve <- function(p) {
  if (!nzchar(p)) return(p)
  p <- path.expand(p)
  if (startsWith(p, "/")) p else file.path(caller, p)
}
repo <- normalizePath("..")
pre <- e1_analysis_preflight(
  dataset_dir = resolve(Sys.getenv("E1_DATASET")), out_dir = resolve(Sys.getenv("E1_OUT")),
  master_seed = Sys.getenv("TFL_MASTER_SEED"),
  schema_dir = file.path(repo, "analysis", "sap", "schemas"), repo_root = repo,
  code_commit = Sys.getenv("MOCK_CODE_COMMIT"),
  code_dirty = switch(Sys.getenv("MOCK_CODE_DIRTY"), true = TRUE, false = FALSE, NA),
  data_root = resolve(Sys.getenv("NSR_DATA_DIR")))
prov <- pre$dataset$provenance
stamp <- format(t_start, "%Y%m%dT%H%M%SZ", tz = "UTC")
out <- file.path(pre$out_dir, stamp)
cat(sprintf("e1-analysis: build %s (label_state %s) validates (level %s); master seed %s; output %s\n",
            prov$build_id, prov$label_state, pre$verification_level,
            format(pre$master_seed, scientific = FALSE), out))

tfl_pipeline(
  list(e1 = pre$dataset), out, pre$master_seed, code_commit = Sys.getenv("MOCK_CODE_COMMIT"),
  code_dirty = FALSE,
  run = list(
    task = "E1 frozen analysis on a built dataset (SAP §16.5 steps 2 and 5)", stamp = stamp,
    master_seed_note = "TFL_MASTER_SEED (required; the study master seed, SAP §10.4)",
    dataset = list(dir = pre$dataset_dir, build_id = prov$build_id, label_state = prov$label_state,
                   phase = prov$phase, contract_version = prov$contract_version,
                   provenance_sha256 = sha256_file(file.path(pre$dataset_dir, "provenance.json")),
                   code_commit = prov$code_commit,
                   verification_level = pre$verification_level)),
  deviations = file.path(repo, "protocol", "deviations.md"),
  log = function(line) cat(line, "\n", sep = ""))
cat(sprintf("manifest: %s\n", file.path(out, "manifest.tsv")))
