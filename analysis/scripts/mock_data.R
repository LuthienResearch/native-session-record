# Mock analysis datasets (SAP §16.2; decision 0011). Run from analysis/ (renv project) by
#
#   make mock-data     Rscript scripts/mock_data.R write    -> analysis/mock/<experiment_id>/
#   make mock-verify   Rscript scripts/mock_data.R verify   -> a temporary directory
#
# Per experiment, analysis/mock/<experiment_id>/mock_config.json (committed) fixes the seed,
# n_per_cell and truth mode (E1 and E2 use simulate_mock()'s paper-1 design, the others the
# phase-1 design), and SHA256SUMS (committed) the SHA-256 of every generated data
# file (all files except provenance.json and its .sha256, which record the build time and the
# current commit). The generated files are gitignored. `write` regenerates and validates each
# build and reports whether its data files match SHA256SUMS; with MOCK_UPDATE_SUMS=1 it
# rewrites SHA256SUMS instead (only when the generator is changed on purpose). `verify`
# regenerates into a temporary repository root and fails unless every data file matches
# SHA256SUMS byte for byte and every build passes validate_dataset().
# MOCK_CODE_COMMIT and MOCK_CODE_DIRTY are set by the Makefile. Synthetic data only.

for (f in sort(list.files("R", pattern = "[.]R$", full.names = TRUE))) sys.source(f, envir = globalenv())

mode <- commandArgs(TRUE)[1]
if (!mode %in% c("write", "verify")) stop("usage: Rscript scripts/mock_data.R write|verify")
commit <- Sys.getenv("MOCK_CODE_COMMIT")
dirty <- Sys.getenv("MOCK_CODE_DIRTY")
if (!grepl("^[0-9a-f]{40}$", commit) || !dirty %in% c("true", "false")) {
  stop("MOCK_CODE_COMMIT (40 hex) and MOCK_CODE_DIRTY (true/false) must be set; use make")
}
update_sums <- identical(Sys.getenv("MOCK_UPDATE_SUMS"), "1")

repo <- normalizePath("..")
schema_dir <- file.path(repo, "analysis", "sap", "schemas")
config_dirs <- sort(list.dirs(file.path(repo, "analysis", "mock"), recursive = FALSE))
config_dirs <- config_dirs[file.exists(file.path(config_dirs, "mock_config.json"))]
if (!length(config_dirs)) stop("no analysis/mock/<experiment_id>/mock_config.json found")

if (mode == "verify") {
  root <- tempfile("nsr-mock-verify-")
  dir.create(file.path(root, "analysis", "sap"), recursive = TRUE)
  file.copy(schema_dir, file.path(root, "analysis", "sap"), recursive = TRUE)
  root <- normalizePath(root)
} else {
  root <- repo
}

read_sums <- function(path) {
  if (!file.exists(path)) return(character(0))
  x <- strsplit(readLines(path), "  ", fixed = TRUE)
  stats::setNames(vapply(x, `[`, "", 1), vapply(x, `[`, "", 2))
}

built <- Sys.time()
failed <- FALSE
for (cfg_dir in config_dirs) {
  cfg <- jsonlite::read_json(file.path(cfg_dir, "mock_config.json"), simplifyVector = TRUE)
  ex <- cfg$experiment_id
  if (!identical(basename(cfg_dir), ex)) stop(cfg_dir, ": experiment_id does not match directory")
  if (!identical(cfg$generator_version, mock_generator_version(ex))) {
    cat(sprintf("%-4s generator_version %s in mock_config.json, code has %s\n", ex,
                cfg$generator_version, mock_generator_version(ex)))
    failed <- TRUE
  }
  out <- file.path(root, "analysis", "mock", ex)
  m <- simulate_mock(ex, seed = cfg$seed, n_per_cell = cfg$n_per_cell, truth = cfg$truth)
  ds <- write_mock(m, out, root, file.path(root, "analysis", "sap", "schemas"),
                   code_commit = commit, code_dirty = dirty == "true", built_ts = built)
  # Paper 1 is E1 only (decision 0018): the e1 build is validated under the paper-1 rules, the
  # paper-2 mocks (e2, e4, e5, e10) under paper 2.
  res <- validate_dataset(ds, file.path(root, "analysis", "sap", "schemas"),
                          paper = if (ex == "e1") 1L else 2L)
  data_files <- sort(setdiff(list.files(out), c("provenance.json", "provenance.json.sha256",
                                                 "mock_config.json", "SHA256SUMS")))
  got <- stats::setNames(vapply(file.path(out, data_files), sha256_file, ""), data_files)
  sums_path <- file.path(cfg_dir, "SHA256SUMS")
  if (update_sums && mode == "write") {
    writeLines(paste0(got, "  ", names(got)), sums_path)
    match_msg <- "SHA256SUMS rewritten"
  } else {
    want <- read_sums(sums_path)
    same <- setequal(names(want), names(got)) && all(want[names(got)] == got)
    match_msg <- if (same) "matches SHA256SUMS" else {
      bad <- union(setdiff(union(names(want), names(got)), intersect(names(want), names(got))),
                   names(got)[!is.na(want[names(got)]) & want[names(got)] != got])
      sprintf("DIFFERS from SHA256SUMS (%s)", paste(bad, collapse = ", "))
    }
    if (!same && mode == "verify") failed <- TRUE
  }
  cat(sprintf("%-4s seed %d: %5d episode, %5d round, %5d choice rows; %s; %s\n", ex, cfg$seed,
              nrow(ds$episode), if (is.null(ds$round)) 0L else nrow(ds$round),
              if (is.null(ds$choice)) 0L else nrow(ds$choice),
              if (res$valid) "valid" else sprintf("INVALID (%d problems)", nrow(res$problems)),
              match_msg))
  if (!res$valid) {
    print(utils::head(res$problems, 20))
    failed <- TRUE
  }
}
if (mode == "verify") unlink(root, recursive = TRUE)
if (failed) quit(status = 1)
