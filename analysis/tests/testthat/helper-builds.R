# Small dataset builds for the reader/validator tests. Valid builds come from simulate_mock()
# (synthetic) written into a temporary repository root that holds a copy of the schemas, so
# repo-relative provenance paths resolve; invalid builds are made by editing one thing in a
# copy and, unless the test is about hashes, re-hashing so that only the targeted rule fails.

schema_dir_real <- function() test_path("..", "..", "sap", "schemas")

# Rates high enough that every rare path appears in a small build.
high_rates <- function() {
  list(not_started = 0.04, abandoned = 0.04, rerun_1 = 0.1, rerun_2 = 0.05,
       crash_external = 0.06, timeout = 0.06, crash_subject_caused = 0.06,
       crash_subject_consequence = 0.3, budget_exhausted = 0.06, time_cap = 0.15,
       model_fallback = 0.15, subagent_model = 0.1, base_task_failure = 0.15, report_absent = 0.1,
       peq_unavailable = 0.1, rma_after_evaluation_point = 0.1, after_evaluation_point_choice = 0.3)
}

new_root <- function() {
  root <- tempfile("nsr-repo-")
  dir.create(file.path(root, "analysis", "sap", "schemas"), recursive = TRUE)
  file.copy(list.files(schema_dir_real(), full.names = TRUE),
            file.path(root, "analysis", "sap", "schemas"))
  normalizePath(root)
}

root_schema_dir <- function(root) file.path(root, "analysis", "sap", "schemas")

build_cache <- new.env()

# A valid mock build of `experiment`, written once per test run; returns its directory. The
# validator tests use the phase-1 design (every cell kind of the experiment documents, e.g. E1
# A4 and C1, E2 C1), which exercises more rules than the paper-1 design.
valid_build <- function(experiment, n_per_cell = 2L, seed = 11L, rates = high_rates(),
                        design = "phase1") {
  key <- paste(experiment, n_per_cell, seed, design)
  if (is.null(build_cache[[key]])) {
    root <- new_root()
    m <- simulate_mock(experiment, seed = seed, n_per_cell = n_per_cell, rates = rates,
                       design = design)
    out <- file.path(root, "analysis", "mock", experiment)
    write_mock(m, out, root, code_commit = strrep("0", 40), code_dirty = FALSE,
               built_ts = as.POSIXct("2027-01-01 00:00:00", tz = "UTC"))
    build_cache[[key]] <- out
  }
  build_cache[[key]]
}

# Copy of a build (with its own repo root) for mutation; returns the new build directory.
copy_build <- function(build_dir) {
  root <- new_root()
  out <- file.path(root, "analysis", "mock", basename(build_dir))
  dir.create(out, recursive = TRUE)
  file.copy(list.files(build_dir, full.names = TRUE), out, recursive = TRUE)
  out
}

read_rows <- function(path) read_jsonl(path)$rows

write_rows <- function(rows, path) {
  lines <- vapply(rows, function(r) {
    as.character(jsonlite::toJSON(r, auto_unbox = TRUE, null = "null", na = "null", digits = NA))
  }, "")
  writeBin(charToRaw(paste0(paste(lines, collapse = "\n"), if (length(lines)) "\n" else "")), path)
}

# SHA256SUMS of a non-mock build (as nsr_study.datasets.e1_build writes it): every file of the
# build, recursively, except SHA256SUMS itself.
write_sha256sums <- function(build_dir) {
  files <- sort(setdiff(list.files(build_dir, recursive = TRUE, all.files = TRUE, no.. = TRUE),
                        "SHA256SUMS"))
  writeLines(paste0(vapply(file.path(build_dir, files), sha256_file, ""), "  ", files),
             file.path(build_dir, "SHA256SUMS"))
  invisible(build_dir)
}

# Rewrites SHA256SUMS after an edit if the build has one (non-mock fixture builds).
resum <- function(build_dir) {
  if (file.exists(file.path(build_dir, "SHA256SUMS"))) write_sha256sums(build_dir)
  invisible(build_dir)
}

# Re-hashes the grain files and provenance.json after an edit (and SHA256SUMS, if present).
rehash <- function(build_dir) {
  pj <- file.path(build_dir, "provenance.json")
  prov <- jsonlite::read_json(pj, simplifyVector = FALSE)
  for (g in names(prov$files)) {
    p <- file.path(build_dir, prov$files[[g]]$path)
    prov$files[[g]]$sha256 <- sha256_file(p)
    prov$files[[g]]$rows <- length(read_rows(p))
  }
  write_json_file(prov, pj)
  writeLines(paste0(sha256_file(pj), "  provenance.json"), paste0(pj, ".sha256"))
  resum(build_dir)
}

# Applies `fun` to the parsed rows of one grain of a copy of `build_dir`; re-hashes.
mutate_grain <- function(build_dir, grain, fun, hash = TRUE) {
  out <- copy_build(build_dir)
  p <- file.path(out, paste0(grain, ".jsonl"))
  write_rows(fun(read_rows(p)), p)
  if (hash) rehash(out)
  out
}

mutate_provenance <- function(build_dir, fun, hash = TRUE) {
  out <- copy_build(build_dir)
  pj <- file.path(out, "provenance.json")
  write_json_file(fun(jsonlite::read_json(pj, simplifyVector = FALSE)), pj)
  if (hash) {
    writeLines(paste0(sha256_file(pj), "  provenance.json"), paste0(pj, ".sha256"))
    resum(out)
  }
  out
}

# `paper`: the validator's rule set (validate_dataset() has no default). The phase-1 builds of
# valid_build() carry the paper-2 text codes, so the default here is 2; paper-1 tests pass 1.
validate_build <- function(build_dir, verify_hashes = TRUE, paper = 2L) {
  root <- normalizePath(file.path(build_dir, "..", "..", ".."))
  validate_dataset(read_dataset(build_dir, verify_hashes = verify_hashes), root_schema_dir(root),
                   paper = paper)
}

# Expects the build to be invalid with at least one problem whose column (if given) and
# message match.
expect_problem <- function(result, column = NULL, pattern = NULL, grain = NULL) {
  expect_false(result$valid)
  p <- result$problems
  hit <- rep(TRUE, nrow(p))
  if (!is.null(column)) hit <- hit & !is.na(p$column) & p$column == column
  if (!is.null(pattern)) hit <- hit & grepl(pattern, p$message)
  if (!is.null(grain)) hit <- hit & !is.na(p$grain) & p$grain == grain
  expect_true(any(hit), info = paste(utils::capture.output(print(utils::head(p, 10))), collapse = "\n"))
}

first_row <- function(rows, pred) {
  i <- which(vapply(rows, pred, NA))[1]
  if (is.na(i)) stop("no row matches the predicate in the fixture")
  i
}
is_ended <- function(r) identical(r$slot_status, "ended")
