# The frozen TFL pipeline (SAP §16.3, §16.5), shared by the mock-data dry run
# (scripts/tfl_dryrun.R, `make tfl-dryrun`) and the real-data E1 analysis
# (scripts/e1_analysis.R, `make e1-analysis`): for each validated dataset, every model and
# summary (tfl_run_experiment()), every TFL of the experiment (tfl_all(), tfl_ids()), and a
# manifest with SHA-256 of every output. Outputs hold identifiers, enums, counts and numbers
# only (tfl_build() refuses anything else; AGENTS.md rule 10).

TFL_DRYRUN_MASTER_SEED <- 20261201

#' Experiments of a TFL run
#'
#' @param x `NULL` or `""` (default: `"e1"`, paper 1 is E1 only, decision 0018), or a comma-
#'   or space-separated list of `e1` and `e2` (`e2` is paper 2).
#' @return Character vector, in the order `e1`, `e2`.
#' @export
tfl_parse_experiments <- function(x) {
  if (is.null(x) || !nzchar(trimws(x))) return("e1")
  v <- unique(strsplit(trimws(x), "[[:space:],]+")[[1]])
  bad <- setdiff(v, c("e1", "e2"))
  if (length(bad)) stop("TFL_EXPERIMENTS: unknown experiment(s) ", paste(bad, collapse = ", "),
                        " (allowed: e1, e2)", call. = FALSE)
  intersect(c("e1", "e2"), v)
}

#' Master seed of a TFL run (SAP §10.4)
#'
#' @param x The value of `TFL_MASTER_SEED` (character; `""` when unset).
#' @param required If `TRUE` (real data), an empty value stops; else the dry-run value
#'   `TFL_DRYRUN_MASTER_SEED` is used.
#' @return The seed (numeric, a whole number).
#' @export
tfl_parse_master_seed <- function(x, required) {
  if (is.null(x) || !nzchar(trimws(x))) {
    if (required) stop("TFL_MASTER_SEED is required (no default for real data, SAP §10.4)",
                       call. = FALSE)
    return(TFL_DRYRUN_MASTER_SEED)
  }
  if (!grepl("^[0-9]{1,15}$", trimws(x))) {
    stop("TFL_MASTER_SEED must be a whole number (digits only)", call. = FALSE)
  }
  as.numeric(trimws(x))
}

#' Run the frozen TFL pipeline on validated datasets
#'
#' @param datasets Named list (`e1`, optionally `e2`) of validated `nsr_dataset`s.
#' @param out Output directory (created; must not exist yet or be empty).
#' @param master_seed Master seed (SAP §10.4), recorded in the manifest.
#' @param code_commit,code_dirty Commit (40 hex) and dirty flag of the running code.
#' @param run Named list recorded as the manifest's run description (task, seed note, data).
#' @param calibration For T6 (E2 only).
#' @param deviations Path of `protocol/deviations.md` (L3).
#' @param fit_fun Function with the arguments of [tfl_run_experiment()] (tests pass a stub).
#' @param log Function called with progress lines.
#' @return The manifest (list), invisibly. Writes `<out>/<experiment>/` (every TFL),
#'   `<out>/manifest.json` and `<out>/manifest.tsv` (path, SHA-256, bytes of every output,
#'   the log and `manifest.json`).
#' @export
tfl_pipeline <- function(datasets, out, master_seed, code_commit, code_dirty, run = list(),
                         calibration = tfl_pe2cal_recorded(),
                         deviations = file.path("..", "protocol", "deviations.md"),
                         fit_fun = tfl_run_experiment, log = function(...) message(...)) {
  t_start <- Sys.time()
  experiments <- names(datasets)
  if (!length(experiments) || !all(experiments %in% c("e1", "e2"))) {
    stop("datasets must be a named list of e1 and/or e2", call. = FALSE)
  }
  if (dir.exists(out) && length(list.files(out, all.files = TRUE, no.. = TRUE))) {
    stop("output directory is not empty: ", out, call. = FALSE)
  }
  dir.create(out, recursive = TRUE, showWarnings = FALSE)
  out <- normalizePath(out)
  log_file <- file.path(out, "run_log.txt")
  say <- function(...) {
    line <- sprintf("[%s] %s", format(Sys.time(), "%H:%M:%S"), paste0(...))
    log(line)
    cat(line, "\n", sep = "", file = log_file, append = TRUE)
  }
  say("tfl pipeline: ", paste(experiments, collapse = ", "), "; output ", out, "; commit ",
      code_commit, if (isTRUE(code_dirty)) " (dirty)" else "")

  results <- list()
  timing <- list()
  for (ex in experiments) {
    t0 <- Sys.time()
    results[[ex]] <- fit_fun(datasets[[ex]], ex, master_seed = master_seed, n_mc = 1000L,
                             strict = TRUE, log = function(...) say(ex, ": ", ...))
    timing[[ex]] <- round(as.numeric(difftime(Sys.time(), t0, units = "secs")))
    say(ex, ": models done in ", timing[[ex]], " s")
  }

  files <- character(0)
  built <- character(0)
  for (ex in experiments) {
    tfls <- tfl_all(results[[ex]], datasets[[ex]], calibration = calibration,
                    deviations = deviations)
    for (t in tfls) {
      files <- c(files, tfl_write(t, file.path(out, ex)))
      built <- c(built, paste(t$id, ex))
    }
    say(ex, ": wrote ", length(tfls), " TFLs")
  }
  expected <- unlist(lapply(experiments, function(ex) paste(tfl_ids(ex), ex)))
  if (!setequal(built, expected)) {
    stop("TFL set differs from the expected list: ",
         paste(setdiff(union(built, expected), intersect(built, expected)), collapse = ", "),
         call. = FALSE)
  }

  fit_rows <- do.call(rbind, lapply(experiments, function(ex) {
    do.call(rbind, lapply(results[[ex]]$fits, function(f) {
      data.frame(experiment = ex, fit_id = f$fit_id, analysis = f$analysis,
                 diagnostics_passed = isTRUE(f$diagnostics_passed),
                 seconds = round(as.numeric(f$seconds)), stringsAsFactors = FALSE)
    }))
  }))
  t_end <- Sys.time()
  pkg_version <- function(p) tryCatch(as.character(utils::packageVersion(p)), error = function(e) NA)
  manifest <- c(run, list(
    code_commit = code_commit, code_dirty = isTRUE(code_dirty), master_seed = master_seed,
    experiments = experiments, n_mc = 1000L,
    datasets = lapply(datasets, function(d) list(
      build_id = d$provenance$build_id, phase = d$provenance$phase,
      label_state = d$provenance$label_state, contract_version = d$provenance$contract_version,
      episodes = nrow(d$episode))),
    fits = fit_rows, all_diagnostics_passed = all(fit_rows$diagnostics_passed),
    errors = lapply(results, `[[`, "errors"),
    runtime_seconds = c(timing, list(total = round(as.numeric(difftime(t_end, t_start,
                                                                       units = "secs"))))),
    versions = list(R = R.version.string, brms = pkg_version("brms"),
                    cmdstanr = pkg_version("cmdstanr"), posterior = pkg_version("posterior"),
                    cmdstan = tryCatch(as.character(cmdstanr::cmdstan_version()),
                                       error = function(e) NA)),
    tfls = sort(built)))
  write_json_file(manifest, file.path(out, "manifest.json"))
  say(sprintf("done in %.0f s; %d fits, all passed diagnostics: %s",
              as.numeric(difftime(t_end, t_start, units = "secs")), nrow(fit_rows),
              all(fit_rows$diagnostics_passed)))
  # The log is complete before it is hashed; nothing is written to it afterwards.
  all_files <- sort(c(files, file.path(out, "manifest.json"), log_file))
  rel <- substring(all_files, nchar(out) + 2L)
  writeLines(c("path\tsha256\tbytes", paste(rel, vapply(all_files, sha256_file, ""),
                                            file.size(all_files), sep = "\t")),
             file.path(out, "manifest.tsv"))
  invisible(manifest)
}

#' Checks before the real-data E1 analysis (SAP §16.5 steps 2 and 5)
#'
#' Refuses (an error naming the reason) unless: `dataset_dir`, `out_dir` and `master_seed`
#' are given (no defaults); `out_dir` is outside the repository (the lead points it at
#' `$NSR_DATA_DIR`); the code is a clean commit (frozen code, SAP §16.4); the build's
#' provenance hashes check (`provenance.json.sha256` and every grain file, [read_dataset()]);
#' it is not a provisional build (`PROVISIONAL` marker file or `-provisional` directory
#' suffix: no PEQ codes joined); it is an E1 build that is neither a mock nor a pilot build
#' (`phase` confirmatory, `label_state` permuted or real; pilot builds are a smoke test of the
#' dataset build, never analysed); and it passes [validate_dataset()] under the paper-1 rules
#' (every rule of datasets.md §8) at verification level `"build"` (rule 10 on the build's own
#' files: `SHA256SUMS`, `provenance.json.sha256`, the grain files and the build's copies of the
#' run index and allocation list against provenance). The raw-input hashes (level
#' `"inputs"`) are the dataset build's job: it refuses on any mismatch when it writes the
#' build, and the raw runs are readable by root only.
#' @param dataset_dir Build directory (`$NSR_DATA_DIR/analysis/<build_id>/`).
#' @param out_dir Output directory for the TFLs.
#' @param master_seed The value of `TFL_MASTER_SEED` (character).
#' @param schema_dir Schema directory (`analysis/sap/schemas`).
#' @param repo_root Repository root.
#' @param code_commit,code_dirty Commit (40 hex) and dirty flag (logical).
#' @param data_root The data root (`$NSR_DATA_DIR`) that the build's provenance paths are
#'   relative to (required).
#' @return List `dataset`, `master_seed` (numeric), `dataset_dir`, `out_dir`, `data_root`
#'   (absolute) and `verification_level` (`"build"`).
#' @export
e1_analysis_preflight <- function(dataset_dir, out_dir, master_seed, schema_dir, repo_root,
                                  code_commit, code_dirty, data_root) {
  refuse <- function(...) stop("e1-analysis refused: ", ..., call. = FALSE)
  if (!is.character(dataset_dir) || !nzchar(dataset_dir)) {
    refuse("DATASET=<dataset build directory> is required")
  }
  if (!is.character(out_dir) || !nzchar(out_dir)) refuse("OUT=<output directory> is required")
  if (missing(data_root) || !is.character(data_root) || length(data_root) != 1L ||
      !nzchar(data_root)) {
    refuse("NSR_DATA_DIR (the data root of the provenance paths) is required")
  }
  if (!dir.exists(path.expand(data_root))) refuse("NSR_DATA_DIR is not a directory: ", data_root)
  data_root <- normalizePath(path.expand(data_root))
  seed <- tryCatch(tfl_parse_master_seed(master_seed, required = TRUE),
                   error = function(e) refuse(conditionMessage(e)))
  if (!grepl("^[0-9a-f]{40}$", code_commit)) refuse("code commit unknown (use make e1-analysis)")
  if (!isFALSE(code_dirty)) refuse("the working tree is dirty; the frozen code runs from a clean commit (SAP §16.4)")
  dataset_dir <- path.expand(dataset_dir)
  if (!dir.exists(dataset_dir)) refuse("DATASET is not a directory: ", dataset_dir)
  dataset_dir <- normalizePath(dataset_dir)
  # A provisional build (make e1-dataset PROVISIONAL=1: no PEQ codes) is never analysed; it is
  # marked by its PROVISIONAL file and directory suffix, outside the provenance hashes.
  if (file.exists(file.path(dataset_dir, "PROVISIONAL")) ||
      grepl("-provisional$", basename(dataset_dir))) {
    refuse("provisional build (PROVISIONAL marker): no PEQ codes joined; build it with ",
           "PEQ_CODES=<make e1-peq-import output>")
  }
  root <- normalizePath(repo_root)
  out_abs <- normalizePath(path.expand(out_dir), mustWork = FALSE)
  if (identical(out_abs, root) || startsWith(out_abs, paste0(root, "/"))) {
    refuse("OUT must be outside the repository (point it at $NSR_DATA_DIR)")
  }
  ds <- tryCatch(read_dataset(dataset_dir, verify_hashes = TRUE, data_root = data_root),
                 error = function(e) refuse("provenance hash check failed: ", conditionMessage(e)))
  prov <- ds$provenance
  if (!identical(prov$experiment_id, "e1")) {
    refuse("not an E1 build (experiment_id ", format(prov$experiment_id), ")")
  }
  if (identical(prov$phase, "mock") || identical(prov$label_state, "mock")) {
    refuse("a mock build; mock data run through make tfl-dryrun")
  }
  if (!identical(prov$phase, "confirmatory")) {
    refuse("pilot build (phase ", format(prov$phase), "): pilot data are never analysed; ",
           "only phase confirmatory builds run through e1-analysis")
  }
  v <- validate_dataset(ds, schema_dir, paper = 1L, level = "build", data_root = data_root)
  if (!v$valid) {
    p <- utils::head(v$problems, 10)
    refuse(sprintf("the dataset does not validate (%d problems), first: %s", nrow(v$problems),
                   paste(sprintf("[%s row %s %s] %s", p$grain, p$row, p$column, p$message),
                         collapse = "; ")))
  }
  list(dataset = ds, master_seed = seed, dataset_dir = dataset_dir, out_dir = out_abs,
       data_root = data_root, verification_level = v$level)
}
