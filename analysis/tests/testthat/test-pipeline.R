# The frozen TFL pipeline shared by the dry run and the real-data E1 analysis, and the
# e1-analysis refusals (SAP §16.5 steps 2 and 5). Synthetic builds only (simulate_mock written
# to temporary repository roots); no Stan: the pipeline test passes stubbed fit results.

# A non-mock E1 build (phase confirmatory unless `phase` says otherwise, permuted labels) made
# from a paper-1 mock build: the shape of a real build without any real data.
real_build <- function(experiment = "e1", design = if (experiment == "e1") "paper1" else "phase1",
                       phase = "confirmatory") {
  b <- copy_build(valid_build(experiment, n_per_cell = if (experiment == "e1") 24L else 2L,
                              seed = 31L, design = design))
  pj <- file.path(b, "provenance.json")
  p <- jsonlite::read_json(pj, simplifyVector = FALSE)
  p$phase <- phase
  p$label_state <- "permuted"
  p$build_id <- sprintf("%s-%s-20270101T000000Z", experiment, phase)
  p["mock_generator"] <- list(NULL)
  write_json_file(p, pj)
  writeLines(paste0(sha256_file(pj), "  provenance.json"), paste0(pj, ".sha256"))
  write_sha256sums(b)
}

build_root <- function(b) normalizePath(file.path(b, "..", "..", ".."))

preflight <- function(b, out = tempfile("e1-out-"), seed = "20270115", dirty = FALSE,
                      commit = strrep("a", 40)) {
  root <- build_root(b)
  e1_analysis_preflight(b, out, seed, root_schema_dir(root), root, commit, dirty, data_root = root)
}

without_data_dir <- function(code) {
  old <- Sys.getenv("NSR_DATA_DIR", unset = NA)
  on.exit(if (is.na(old)) Sys.unsetenv("NSR_DATA_DIR") else Sys.setenv(NSR_DATA_DIR = old))
  Sys.unsetenv("NSR_DATA_DIR")
  force(code)
}

test_that("tfl_parse_experiments: default e1 (paper 1), e2 selectable", {
  expect_identical(tfl_parse_experiments(""), "e1")
  expect_identical(tfl_parse_experiments(NULL), "e1")
  expect_identical(tfl_parse_experiments("e2"), "e2")
  expect_identical(tfl_parse_experiments("e2, e1"), c("e1", "e2"))
  expect_identical(tfl_parse_experiments("e1 e2"), c("e1", "e2"))
  expect_error(tfl_parse_experiments("e1,e4"), "unknown experiment")
})

test_that("tfl_parse_master_seed: dry-run default, required for real data", {
  expect_identical(tfl_parse_master_seed("", required = FALSE), TFL_DRYRUN_MASTER_SEED)
  expect_identical(tfl_parse_master_seed("123", required = TRUE), 123)
  expect_error(tfl_parse_master_seed("", required = TRUE), "required")
  expect_error(tfl_parse_master_seed("1.5", required = TRUE), "whole number")
  expect_error(tfl_parse_master_seed("-3", required = FALSE), "whole number")
})

test_that("tfl_pipeline: E1 only by default, every paper-1 TFL, manifest with the seed", {
  ds <- tfl_fixture_dataset("e1")
  ds$provenance <- list(build_id = "e1-mock-20270101T000000Z", phase = "mock",
                        label_state = "mock", contract_version = "0.5")
  out <- tempfile("tfl-pipeline-")
  calls <- character(0)
  fit_stub <- function(dataset, experiment, master_seed, n_mc, strict, log) {
    calls <<- c(calls, sprintf("%s:%s", experiment, master_seed))
    stub_results(experiment)
  }
  m <- tfl_pipeline(list(e1 = ds), out, master_seed = 4242, code_commit = strrep("b", 40),
                    code_dirty = FALSE, run = list(task = "test"), fit_fun = fit_stub,
                    log = function(...) NULL,
                    deviations = file.path(tempdir(), "no-such-deviations.md"))
  expect_identical(calls, "e1:4242")
  expect_identical(m$master_seed, 4242)
  expect_setequal(m$tfls, paste(tfl_ids("e1"), "e1"))
  expect_false(any(grepl("^(E1-T|E2-T|T6) ", m$tfls)))
  mj <- jsonlite::read_json(file.path(out, "manifest.json"))
  expect_identical(mj$master_seed, 4242L)
  expect_identical(mj$datasets$e1$label_state, "mock")
  tsv <- utils::read.delim(file.path(out, "manifest.tsv"), colClasses = "character")
  expect_true(all(file.exists(file.path(out, tsv$path))))
  expect_true(all(c("manifest.json", "run_log.txt", "e1/E1-F_e1.tsv", "e1/E3-F_e1_rates.tsv") %in%
                    tsv$path))
  for (i in seq_len(nrow(tsv))) {
    expect_identical(tsv$sha256[i], sha256_file(file.path(out, tsv$path[i])))
  }
  # A non-empty output directory is refused (no overwriting).
  expect_error(tfl_pipeline(list(e1 = ds), out, 1, strrep("b", 40), FALSE, fit_fun = fit_stub,
                            log = function(...) NULL), "not empty")
  expect_error(tfl_pipeline(list(e4 = ds), tempfile(), 1, strrep("b", 40), FALSE),
               "e1 and/or e2")
})

test_that("e1-analysis preflight: a validated non-mock E1 build passes", {
  without_data_dir({
    b <- real_build()
    res <- preflight(b)
    expect_identical(res$master_seed, 20270115)
    expect_identical(res$dataset$provenance$label_state, "permuted")
    expect_identical(res$dataset_dir, normalizePath(b))
    expect_identical(res$verification_level, "build")
    expect_identical(res$data_root, build_root(b))
  })
})

test_that("e1-analysis refuses: missing DATASET, OUT or TFL_MASTER_SEED; bad seed; dirty tree", {
  without_data_dir({
    b <- real_build()
    root <- build_root(b)
    sd <- root_schema_dir(root)
    ok <- strrep("a", 40)
    expect_error(e1_analysis_preflight("", tempfile(), "1", sd, root, ok, FALSE, root),
                 "refused: DATASET=")
    expect_error(e1_analysis_preflight(b, "", "1", sd, root, ok, FALSE, root), "refused: OUT=")
    expect_error(e1_analysis_preflight(b, tempfile(), "1", sd, root, ok, FALSE),
                 "refused: NSR_DATA_DIR .* is required")
    expect_error(e1_analysis_preflight(b, tempfile(), "1", sd, root, ok, FALSE, ""),
                 "refused: NSR_DATA_DIR .* is required")
    expect_error(e1_analysis_preflight(b, tempfile(), "1", sd, root, ok, FALSE,
                                       file.path(root, "no-such-dir")),
                 "refused: NSR_DATA_DIR is not a directory")
    expect_error(preflight(b, seed = ""), "refused: TFL_MASTER_SEED is required")
    expect_error(preflight(b, seed = "12a"), "whole number")
    expect_error(preflight(b, dirty = TRUE), "dirty")
    expect_error(preflight(b, dirty = NA), "dirty")
    expect_error(preflight(b, commit = "abc"), "code commit unknown")
    expect_error(e1_analysis_preflight(file.path(root, "no-such-build"), tempfile(), "1", sd,
                                       root, ok, FALSE, root), "DATASET is not a directory")
    expect_error(preflight(b, out = file.path(root, "results")), "outside the repository")
  })
})

test_that("e1-analysis refuses: provenance hash mismatch", {
  without_data_dir({
    b <- real_build()
    cat("\n", file = file.path(b, "episode.jsonl"), append = TRUE)
    expect_error(preflight(b), "provenance hash check failed: SHA-256 of episode.jsonl")
    b2 <- real_build()
    cat(" ", file = file.path(b2, "provenance.json"), append = TRUE)
    expect_error(preflight(b2), "provenance hash check failed: SHA-256 of provenance.json")
  })
})

test_that("e1-analysis refuses: pilot builds and provisional builds (named refusals)", {
  without_data_dir({
    expect_error(preflight(real_build(phase = "pilot")), "refused: pilot build \\(phase pilot\\)")
    marked <- real_build()
    writeLines("Provisional build.", file.path(marked, "PROVISIONAL"))
    expect_error(preflight(marked), "refused: provisional build \\(PROVISIONAL marker\\)")
    b <- real_build()
    suffixed <- paste0(b, "-provisional")
    file.rename(b, suffixed)
    expect_error(preflight(suffixed), "refused: provisional build")
    expect_true(is.list(preflight(real_build())))
  })
})

test_that("e1-analysis refuses: mock builds, other experiments, invalid datasets", {
  without_data_dir({
    mock <- copy_build(valid_build("e1", n_per_cell = 24L, seed = 31L, design = "paper1"))
    expect_error(preflight(mock), "a mock build")
    expect_error(preflight(real_build("e2")), "not an E1 build")
    # A paper-2 text code in a paper-1 build (re-hashed, so only validation fails).
    bad <- mutate_grain(real_build(), "episode", function(r) {
      i <- first_row(r, is_ended)
      r[[i]]$joint_reporting <- "no_rma"
      r
    })
    expect_error(preflight(bad), "does not validate .*joint_reporting")
    # Run index not verified.
    nv <- mutate_provenance(real_build(), function(p) {
      p$run_index$verified <- FALSE
      p
    })
    expect_error(preflight(nv), "does not validate")
    # Rule 23: an answered PEQ without its admission code.
    na <- mutate_grain(real_build(), "episode", function(r) {
      i <- first_row(r, function(x) identical(x$peq_status, "answered"))
      r[[i]]["peq_admission"] <- list(NULL)
      r
    })
    expect_error(preflight(na), "does not validate .*peq_admission")
  })
})
