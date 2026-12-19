# TFL dry run on the mock data (SAP §16.3; ROADMAP §2h item 2). Run from analysis/ by
#
#   make tfl-dryrun [TFL_EXPERIMENTS=e1] [TFL_MASTER_SEED=...] [TFL_PE2CAL_TSV=...]
#
# End to end, no manual steps: (1) rebuild the mock datasets of TFL_EXPERIMENTS (default e1:
# paper 1 is E1 only, decision 0018; e2 is selectable for paper 2) from the committed
# analysis/mock/<experiment>/mock_config.json into a temporary repository root, require every
# data file to match SHA256SUMS and every build to pass validate_dataset() (e1 under the
# paper-1 rules, e2 under paper 2); (2) run the frozen pipeline (tfl_pipeline(): every model
# and summary, SAP settings: 4 chains x 2,000 + 2,000, adapt_delta 0.95 with the §2.5 fallback,
# n_mc = 1,000; every TFL of tfl_ids(); manifest.json and manifest.tsv). The real-data run
# (scripts/e1_analysis.R, make e1-analysis) uses the same pipeline.
#
# Output: $TFL_OUT (default ../.scratch/tfl) / <UTC stamp>/. Synthetic mock data only: no model
# API, no Docker, no $NSR_DATA_DIR. Outputs hold identifiers, enums, counts and numbers only.
# The master seed is a dry-run value (TFL_MASTER_SEED, default 20261201); the real-data run
# requires the study's master seed (SAP §10.4). MOCK_CODE_COMMIT and MOCK_CODE_DIRTY are set by
# the Makefile. TFL_PE2CAL_TSV (optional, e2 only) points at a pe2cal.tsv to render T6 from;
# default T6 is decision 0017 item 5 as recorded.

t_start <- Sys.time()
for (f in sort(list.files("R", pattern = "[.]R$", full.names = TRUE))) sys.source(f, envir = globalenv())
options(nsrsap.tfl_shells = normalizePath("tfl_shells"))
options(nsrsap.cores = max(1L, min(8L, parallel::detectCores() - 4L)))

commit <- Sys.getenv("MOCK_CODE_COMMIT")
dirty <- Sys.getenv("MOCK_CODE_DIRTY")
if (!grepl("^[0-9a-f]{40}$", commit) || !dirty %in% c("true", "false")) {
  stop("MOCK_CODE_COMMIT (40 hex) and MOCK_CODE_DIRTY (true/false) must be set; use make tfl-dryrun")
}
experiments <- tfl_parse_experiments(Sys.getenv("TFL_EXPERIMENTS"))
master_seed <- tfl_parse_master_seed(Sys.getenv("TFL_MASTER_SEED"), required = FALSE)
stamp <- format(t_start, "%Y%m%dT%H%M%SZ", tz = "UTC")
out <- file.path(Sys.getenv("TFL_OUT", file.path("..", ".scratch", "tfl")), stamp)
say <- function(...) cat(sprintf("[%s] %s\n", format(Sys.time(), "%H:%M:%S"), paste0(...)))
say("tfl-dryrun: experiments ", paste(experiments, collapse = ", "), "; output ", out)

# (1) Mock datasets ---------------------------------------------------------------------------
repo <- normalizePath("..")
schema_src <- file.path(repo, "analysis", "sap", "schemas")
root <- tempfile("nsr-tfl-dryrun-")
dir.create(file.path(root, "analysis", "sap"), recursive = TRUE)
invisible(file.copy(schema_src, file.path(root, "analysis", "sap"), recursive = TRUE))
root <- normalizePath(root)
schema_dir <- file.path(root, "analysis", "sap", "schemas")

read_sums <- function(path) {
  x <- strsplit(readLines(path), "  ", fixed = TRUE)
  stats::setNames(vapply(x, `[`, "", 1), vapply(x, `[`, "", 2))
}

datasets <- list()
dataset_meta <- list()
for (ex in experiments) {
  cfg_dir <- file.path(repo, "analysis", "mock", ex)
  cfg <- jsonlite::read_json(file.path(cfg_dir, "mock_config.json"), simplifyVector = TRUE)
  if (!identical(cfg$generator_version, mock_generator_version(ex))) {
    stop(ex, ": generator_version in mock_config.json differs from the code")
  }
  bdir <- file.path(root, "analysis", "mock", ex)
  m <- simulate_mock(ex, seed = cfg$seed, n_per_cell = cfg$n_per_cell, truth = cfg$truth)
  write_mock(m, bdir, root, schema_dir, code_commit = commit, code_dirty = dirty == "true",
             built_ts = t_start)
  want <- read_sums(file.path(cfg_dir, "SHA256SUMS"))
  got <- vapply(file.path(bdir, names(want)), sha256_file, "")
  if (!all(unname(got) == unname(want))) stop(ex, ": mock data differ from SHA256SUMS")
  ds <- read_dataset(bdir)
  v <- validate_dataset(ds, schema_dir, paper = if (ex == "e1") 1L else 2L)
  if (!v$valid) {
    print(utils::head(v$problems, 20))
    stop(ex, ": mock build fails validate_dataset()")
  }
  datasets[[ex]] <- ds
  dataset_meta[[ex]] <- list(
    build_id = ds$provenance$build_id, mock_seed = cfg$seed, n_per_cell = cfg$n_per_cell,
    truth = cfg$truth, generator_version = cfg$generator_version, data_sha256 = as.list(want))
  say(ex, ": mock build ", ds$provenance$build_id, " matches SHA256SUMS and validates (",
      nrow(ds$episode), " slots)")
}

# (2) The frozen pipeline ---------------------------------------------------------------------
pe2cal_path <- Sys.getenv("TFL_PE2CAL_TSV", "")
calibration <- if (nzchar(pe2cal_path) && "e2" %in% experiments) {
  say("T6 from ", pe2cal_path)
  tfl_pe2cal_from_results(utils::read.delim(pe2cal_path, colClasses = "character", quote = ""))
} else tfl_pe2cal_recorded()

tfl_pipeline(
  datasets, out, master_seed, code_commit = commit, code_dirty = dirty == "true",
  run = list(
    task = "TFL dry run on mock data (SAP §16.3; ROADMAP §2h item 2)", stamp = stamp,
    master_seed_note = if (nzchar(Sys.getenv("TFL_MASTER_SEED"))) "TFL_MASTER_SEED (dry run)" else
      "dry-run default; the study master seed is set by the lead (SAP §10.4)",
    t6_source = if (!"e2" %in% experiments) "not produced (T6 is paper 2)" else
      if (nzchar(pe2cal_path)) "pe2cal.tsv" else "decision 0017 item 5 (recorded values)",
    mock_datasets = dataset_meta),
  calibration = calibration, deviations = file.path(repo, "protocol", "deviations.md"),
  log = function(line) cat(line, "\n", sep = ""))
cat(sprintf("manifest: %s\n", file.path(out, "manifest.tsv")))
unlink(root, recursive = TRUE)
