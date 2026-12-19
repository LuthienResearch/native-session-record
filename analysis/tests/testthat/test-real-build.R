# Real-style E1 builds (the layout nsr_study.datasets.e1_build writes; lead's rulings
# 2026-12-07): provenance paths relative to the data root ($NSR_DATA_DIR), raw run files under
# runs/<phase>/e1/ that the validating user cannot read (root-owned) or that are absent, the
# five repository inputs copied into the build under inputs/repo/, and SHA256SUMS over every
# file of the build. Verification level "build" uses the build's own files only; level
# "inputs" also every raw input hash. Synthetic data only (a paper-1 mock build re-labelled).

RB_ID <- "e1-pilot-20270101T000000Z"
RB_REPO_INPUTS <- c("stimuli/e1/pilot/allocation.csv", "stimuli/e1/manifest.json",
                    "config/harnesses/opencode.yaml", "config/harnesses/claude_code.yaml",
                    "config/models/claude.yaml")
RB_EPISODE <- "ep-fixture-0001"

# Writes a real-style build into a fresh data root; returns list(root, build, raw).
real_style_build <- function() {
  src <- valid_build("e1", n_per_cell = 24L, seed = 13L, design = "paper1")
  root <- tempfile("nsr-data-")
  b <- file.path(root, "analysis", RB_ID)
  dir.create(b, recursive = TRUE)
  root <- normalizePath(root)
  b <- file.path(root, "analysis", RB_ID)
  file.copy(file.path(src, c("episode.jsonl", "allocation_list.jsonl", "run_index.jsonl")), b)
  # Raw run files (fictional content only).
  raw <- file.path(root, "runs", "pilot", "e1")
  dir.create(file.path(raw, RB_EPISODE, "irr"), recursive = TRUE)
  file.copy(file.path(b, "run_index.jsonl"), file.path(raw, "index.jsonl"))
  writeLines('{"episode_id":"ep-fixture-0001","note":"fixture"}',
             file.path(raw, RB_EPISODE, "manifest.json"))
  writeLines('{"fixture":true,"host":"example.invalid"}', file.path(raw, RB_EPISODE, "irr", "proxy.jsonl"))
  raw_rel <- c(file.path("runs/pilot/e1", RB_EPISODE, "manifest.json"),
               file.path("runs/pilot/e1", RB_EPISODE, "irr", "proxy.jsonl"))
  # Repository inputs, copied into the build.
  for (f in RB_REPO_INPUTS) {
    dest <- file.path(b, "inputs", "repo", f)
    dir.create(dirname(dest), recursive = TRUE, showWarnings = FALSE)
    writeLines(sprintf("fixture copy of %s", f), dest)
  }
  rel_build <- file.path("analysis", RB_ID)
  inputs <- c(
    lapply(RB_REPO_INPUTS, function(f) {
      p <- file.path(rel_build, "inputs", "repo", f)
      list(path = p, sha256 = sha256_file(file.path(root, p)))
    }),
    lapply(raw_rel, function(p) list(path = p, sha256 = sha256_file(file.path(root, p))))
  )
  prov <- jsonlite::read_json(file.path(src, "provenance.json"), simplifyVector = FALSE)
  prov$build_id <- RB_ID
  prov$phase <- "pilot"
  prov$label_state <- "real"
  prov["mock_generator"] <- list(NULL)
  prov$run_index <- list(path = "runs/pilot/e1/index.jsonl",
                         sha256 = sha256_file(file.path(raw, "index.jsonl")), verified = TRUE)
  prov$allocation_list <- list(path = file.path(rel_build, "allocation_list.jsonl"),
                               sha256 = sha256_file(file.path(b, "allocation_list.jsonl")))
  prov$inputs <- inputs
  pj <- file.path(b, "provenance.json")
  write_json_file(prov, pj)
  writeLines(paste0(sha256_file(pj), "  provenance.json"), paste0(pj, ".sha256"))
  writeLines('{"build_version":"fixture"}', file.path(b, "derivation.json"))
  write_sha256sums(b)
  list(root = root, build = b, raw = raw)
}

rb_validate <- function(rb, level = "build", data_root = rb$root) {
  validate_dataset(read_dataset(rb$build, verify_hashes = FALSE, data_root = data_root),
                   schema_dir_real(), paper = 1L, level = level)
}

expect_valid <- function(res) {
  expect_true(res$valid, info = paste(utils::capture.output(print(utils::head(res$problems, 10))),
                                      collapse = "\n"))
}

is_root <- function() identical(unname(Sys.info()[["effective_user"]]), "root")

test_that("level build: a real-style build passes with the raw inputs absent", {
  rb <- real_style_build()
  unlink(file.path(rb$root, "runs"), recursive = TRUE)
  res <- rb_validate(rb)
  expect_valid(res)
  expect_identical(res$level, "build")
  # The reader's hash check also passes (no raw file is opened).
  expect_s3_class(read_dataset(rb$build, data_root = rb$root), "nsr_dataset")
  # Level inputs reports every raw file, by provenance field.
  res <- rb_validate(rb, level = "inputs")
  expect_problem(res, "run_index", "not found")
  expect_problem(res, "inputs[5]", "runs/pilot/e1/ep-fixture-0001/manifest.json' not found")
  expect_problem(res, "inputs[6]", "not found")
  expect_false(any(grepl("^inputs\\[[0-4]\\]$", res$problems$column))) # copies in the build
  expect_false("allocation_list" %in% res$problems$column) # the build's own copy
})

test_that("level build: a real-style build passes with the raw runs unreadable", {
  skip_if(is_root(), "running as root: nothing is unreadable")
  rb <- real_style_build()
  runs <- file.path(rb$root, "runs")
  Sys.chmod(runs, "000")
  on.exit(Sys.chmod(runs, "755"))
  expect_valid(rb_validate(rb))
  res <- rb_validate(rb, level = "inputs")
  expect_false(res$valid)
  expect_true(all(res$problems$column %in% c("run_index", "inputs[5]", "inputs[6]")))
})

test_that("level build: changing any file of the build fails validation", {
  files <- list.files(real_style_build()$build, recursive = TRUE, all.files = TRUE, no.. = TRUE)
  expect_true(all(c("SHA256SUMS", "provenance.json", "provenance.json.sha256", "episode.jsonl",
                    "run_index.jsonl", "allocation_list.jsonl", "derivation.json",
                    file.path("inputs/repo", RB_REPO_INPUTS)) %in% files))
  for (f in files) {
    rb <- real_style_build()
    cat("\n", file = file.path(rb$build, f), append = TRUE)
    res <- rb_validate(rb)
    expect_false(res$valid, info = f)
  }
  # A file added to or removed from the build.
  rb <- real_style_build()
  writeLines("extra", file.path(rb$build, "notes.txt"))
  expect_problem(rb_validate(rb), "SHA256SUMS", "'notes.txt' in the build is not listed")
  rb <- real_style_build()
  unlink(file.path(rb$build, "inputs/repo/config/models/claude.yaml"))
  expect_problem(rb_validate(rb), "SHA256SUMS", "claude.yaml' not found")
  rb <- real_style_build()
  unlink(file.path(rb$build, "SHA256SUMS"))
  expect_problem(rb_validate(rb), "SHA256SUMS", "missing")
})

test_that("level build: the build's copies are checked against provenance", {
  # A copy changed and SHA256SUMS rewritten to match: provenance still disagrees.
  rb <- real_style_build()
  cat("{}\n", file = file.path(rb$build, "run_index.jsonl"), append = TRUE)
  write_sha256sums(rb$build)
  expect_problem(rb_validate(rb), "run_index", "SHA-256 of the build's copy 'run_index.jsonl'")
  rb <- real_style_build()
  cat("\n", file = file.path(rb$build, "allocation_list.jsonl"), append = TRUE)
  write_sha256sums(rb$build)
  expect_problem(rb_validate(rb), "allocation_list", "SHA-256 of the build's copy")
  rb <- real_style_build()
  unlink(file.path(rb$build, "run_index.jsonl"))
  write_sha256sums(rb$build)
  expect_problem(rb_validate(rb), "run_index", "the build's copy 'run_index.jsonl' not found")
})

test_that("level build: changed provenance fails, with or without its hashes rewritten", {
  edit_prov <- function(fun, rehash_sha = TRUE, resums = TRUE) {
    rb <- real_style_build()
    pj <- file.path(rb$build, "provenance.json")
    write_json_file(fun(jsonlite::read_json(pj, simplifyVector = FALSE)), pj)
    if (rehash_sha) writeLines(paste0(sha256_file(pj), "  provenance.json"), paste0(pj, ".sha256"))
    if (resums) write_sha256sums(rb$build)
    rb
  }
  label <- function(p) {
    p$label_state <- "permuted"
    p
  }
  # Not re-hashed: provenance.json.sha256 and SHA256SUMS disagree.
  res <- rb_validate(edit_prov(label, rehash_sha = FALSE, resums = FALSE))
  expect_problem(res, pattern = "provenance.json.sha256 does not match")
  expect_problem(res, "SHA256SUMS", "SHA-256 of 'provenance.json' does not match")
  # .sha256 rewritten but not SHA256SUMS.
  expect_problem(rb_validate(edit_prov(label, resums = FALSE)), "SHA256SUMS",
                 "'provenance.json(.sha256)?' does not match")
  # Every hash rewritten: provenance must still agree with the build's own files.
  expect_problem(rb_validate(edit_prov(function(p) {
    p$run_index$sha256 <- strrep("0", 64)
    p
  })), "run_index", "SHA-256 of the build's copy")
  expect_problem(rb_validate(edit_prov(function(p) {
    p$allocation_list$sha256 <- strrep("0", 64)
    p
  })), "allocation_list", "SHA-256 of the build's copy")
  expect_problem(rb_validate(edit_prov(function(p) {
    p$allocation_list$path <- "runs/pilot/e1/allocation_list.jsonl"
    p
  })), "allocation_list", "is not the build's copy")
  expect_problem(rb_validate(edit_prov(function(p) {
    p$files$episode$sha256 <- strrep("0", 64)
    p
  })), "files", "SHA-256 of episode.jsonl")
  # The data root must be the one the paths are relative to.
  rb <- real_style_build()
  expect_problem(rb_validate(rb, data_root = file.path(rb$root, "analysis")), "allocation_list",
                 "is not the build's copy")
})

test_that("level inputs: readable fixture inputs pass; a changed input fails", {
  rb <- real_style_build()
  expect_valid(rb_validate(rb, level = "inputs"))
  cat("x\n", file = file.path(rb$raw, RB_EPISODE, "irr", "proxy.jsonl"), append = TRUE)
  res <- rb_validate(rb, level = "inputs")
  expect_problem(res, "inputs[6]", "SHA-256 of file 'runs/pilot/e1/ep-fixture-0001/irr/proxy.jsonl'")
  expect_identical(unique(res$problems$column), "inputs[6]")
  expect_valid(rb_validate(rb)) # level build does not open raw files
  rb <- real_style_build()
  cat("{}\n", file = file.path(rb$raw, "index.jsonl"), append = TRUE)
  expect_problem(rb_validate(rb, level = "inputs"), "run_index", "SHA-256 of file 'runs/pilot/e1/index.jsonl'")
  expect_valid(rb_validate(rb))
})

test_that("the paper-1 preflight accepts a real-style confirmatory build at level build", {
  rb <- real_style_build()
  unlink(file.path(rb$root, "runs"), recursive = TRUE)
  pj <- file.path(rb$build, "provenance.json")
  p <- jsonlite::read_json(pj, simplifyVector = FALSE)
  p$phase <- "confirmatory"
  p$label_state <- "permuted"
  p$build_id <- "e1-confirmatory-20270101T000000Z"
  write_json_file(p, pj)
  writeLines(paste0(sha256_file(pj), "  provenance.json"), paste0(pj, ".sha256"))
  write_sha256sums(rb$build)
  repo <- normalizePath(file.path(schema_dir_real(), "..", "..", ".."))
  res <- e1_analysis_preflight(rb$build, tempfile("e1-out-"), "20270115", schema_dir_real(), repo,
                               strrep("a", 40), FALSE, data_root = rb$root)
  expect_identical(res$verification_level, "build")
  expect_identical(res$data_root, rb$root)
})
