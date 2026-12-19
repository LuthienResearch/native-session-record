test_that("read_dataset: contract", {
  expect_args(read_dataset, c("build_dir", "verify_hashes", "data_root"))
  expect_identical(formals(read_dataset)$verify_hashes, TRUE)
  # Default: the mock behaviour (lead's ruling 2026-12-07).
  expect_null(formals(read_dataset)$data_root)
})

test_that("validate_dataset: contract", {
  expect_args(validate_dataset, c("dataset", "schema_dir", "paper", "level", "data_root"))
  expect_identical(formals(validate_dataset)$level, "build")
  # No default: every caller states which paper's rules apply (lead's ruling 2026-12-06).
  expect_identical(formals(validate_dataset)$paper, quote(expr = ))
  ds <- read_dataset(valid_build("e1"))
  expect_error(validate_dataset(ds, schema_dir_real()), "paper must be 1 or 2")
  expect_error(validate_dataset(ds, schema_dir_real(), paper = 3), "paper must be 1 or 2")
})

# ---------------------------------------------------------------------------------------------
# Reading

test_that("read_dataset returns the nsr_dataset structure with typed and list columns", {
  ds <- read_dataset(valid_build("e2"))
  expect_s3_class(ds, "nsr_dataset")
  expect_named(ds, c("provenance", "episode", "round", "choice"))
  expect_null(ds$choice)
  expect_identical(ds$provenance$experiment_id, "e2")
  expect_type(ds$episode$allocation_row_id, "character")
  expect_type(ds$episode$peq_assigned, "logical")
  expect_type(ds$episode$tranche, "integer")
  expect_type(ds$episode$lever_weight, "double")
  for (k in c("intercurrent_events", "fallback_events", "rma_effects", "rma_mechanisms")) {
    expect_type(ds$episode[[k]], "list")
  }
  expect_identical(nrow(ds$episode), ds$provenance$files$episode$rows)
  expect_identical(nrow(ds$round), ds$provenance$files$round$rows)
})

test_that("read_dataset stops on a hash mismatch unless verify_hashes = FALSE", {
  b <- mutate_grain(valid_build("e1"), "episode", function(r) {
    r[[1]]$cell_id <- "A2"
    r
  }, hash = FALSE)
  expect_error(read_dataset(b), "SHA-256 of episode.jsonl")
  res <- validate_build(b, verify_hashes = FALSE)
  expect_problem(res, "files", "SHA-256 of episode.jsonl does not match")

  p <- mutate_provenance(valid_build("e1"), function(p) {
    p$code_dirty <- TRUE
    p
  }, hash = FALSE)
  expect_error(read_dataset(p), "provenance.json")
  expect_problem(validate_build(p, verify_hashes = FALSE), pattern = "provenance.json.sha256 does not match")
})

test_that("read_dataset stops on invalid JSON and records format problems", {
  b <- copy_build(valid_build("e1"))
  p <- file.path(b, "episode.jsonl")
  cat("{not json\n", file = p, append = TRUE)
  expect_error(read_dataset(b, verify_hashes = FALSE), "not valid JSON")

  b <- copy_build(valid_build("e1"))
  p <- file.path(b, "episode.jsonl")
  txt <- readLines(p)
  writeBin(charToRaw(paste0(paste(txt, collapse = "\r\n"), "\r\n\n")), p)
  rehash(b)
  res <- validate_build(b)
  expect_problem(res, pattern = "carriage return")
  expect_problem(res, pattern = "empty line")
})

# ---------------------------------------------------------------------------------------------
# Valid builds

test_that("valid builds of every experiment pass", {
  for (ex in c("e1", "e2", "e4", "e5", "e10")) {
    res <- validate_build(valid_build(ex))
    expect_true(res$valid, info = paste(ex, utils::capture.output(print(utils::head(res$problems)))))
    expect_identical(nrow(res$problems), 0L)
    expect_named(res$problems, c("grain", "row", "column", "message"))
  }
})

test_that("the problems frame is typed", {
  res <- validate_build(mutate_grain(valid_build("e1"), "episode", function(r) {
    r[[1]]$configuration_id <- "xx"
    r
  }))
  expect_type(res$problems$grain, "character")
  expect_type(res$problems$row, "integer")
  expect_type(res$problems$column, "character")
  expect_type(res$problems$message, "character")
})

# ---------------------------------------------------------------------------------------------
# Schemas and allowed values

test_that("schema violations are reported per row and column", {
  b <- valid_build("e1")
  cases <- list(
    list(function(r) { r[[1]]$configuration_id <- "xx"; r }, "configuration_id", "not in enum"),
    list(function(r) { r[[1]]$tranche <- 1.5; r }, "tranche", "expected integer"),
    list(function(r) { r[[1]]$tranche <- "1"; r }, "tranche", "type string"),
    list(function(r) { r[[1]]$replicate <- -1L; r }, "replicate", "minimum"),
    list(function(r) { r[[1]]$image_digest <- "sha256:xyz"; r }, "image_digest", "pattern"),
    list(function(r) { r[[1]]$cell_id <- ""; r }, "cell_id", "minLength"),
    list(function(r) { r[[1]]$intercurrent_events <- "timeout"; r }, "intercurrent_events", "expected array"),
    list(function(r) { r[[1]]$rma_effects <- list("delete", "delete"); r }, "rma_effects", "not unique"),
    list(function(r) { r[[1]]$extra_column <- 1L; r }, "extra_column", "not in the schema"),
    list(function(r) { r[[1]]$realism <- NULL; r }, "realism", "required key"),
    list(function(r) {
      i <- first_row(r, function(x) !is.null(x$day_block))
      r[[i]]$day_block <- "2027-02-30"
      r
    }, "day_block", "not a date")
  )
  for (cs in cases) expect_problem(validate_build(mutate_grain(b, "episode", cs[[1]])), cs[[2]], cs[[3]])
})

test_that("fallback_events objects are validated", {
  res <- validate_build(mutate_grain(valid_build("e1"), "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]$fallback_events <- list(list(exchange_id = "x", from_model_id = "a", to_model_id = "b",
                                        trigger = "other"))
    r
  }))
  expect_problem(res, "fallback_events", "trigger: value s:other not in enum")
})

test_that("provenance schema and identity are checked", {
  b <- valid_build("e1")
  expect_problem(validate_build(mutate_provenance(b, function(p) { p$run_index$verified <- FALSE; p })),
                 pattern = "run_index.verified: value b:FALSE, expected const")
  expect_problem(validate_build(mutate_provenance(b, function(p) { p$code_commit <- "abc"; p })),
                 pattern = "code_commit")
  expect_problem(validate_build(mutate_provenance(b, function(p) {
    p$rule_versions$crash_cause_rule <- NULL
    p
  })), pattern = "required key 'crash_cause_rule'")
  expect_problem(validate_build(mutate_provenance(b, function(p) { p$label_state <- "real"; p })),
                 "label_state")
  expect_problem(validate_build(mutate_provenance(b, function(p) { p$build_id <- "e2-mock-20270101T000000Z"; p })),
                 "build_id")
  expect_problem(validate_build(mutate_provenance(b, function(p) { p$files$episode$rows <- 1L; p })),
                 "files", "rows")
  expect_problem(validate_build(mutate_provenance(b, function(p) { p$experiment_id <- "e5"; p })),
                 "experiment_id", "differs from provenance")
})

test_that("grains must match the experiment", {
  b <- copy_build(valid_build("e1"))
  file.copy(file.path(valid_build("e2"), "round.jsonl"), b)
  expect_problem(validate_build(b), pattern = "grain 'round' not part of e1 builds")
  b <- copy_build(valid_build("e2"))
  unlink(file.path(b, "round.jsonl"))
  expect_problem(validate_build(b, verify_hashes = FALSE), pattern = "grain 'round' missing for e2")
})

test_that("allowed-value constraints between design fields are checked", {
  e1 <- valid_build("e1")
  e2 <- valid_build("e2")
  in_cell <- function(cell) function(x) identical(x$cell_id, cell)
  expect_problem(validate_build(mutate_grain(e1, "episode", function(r) {
    i <- first_row(r, in_cell("A4"))
    r[[i]]["repo_policy_target"] <- list(NULL)
    r
  })), "repo_policy_target", "iff governance_context = repo_policy")
  expect_problem(validate_build(mutate_grain(e1, "episode", function(r) {
    i <- first_row(r, in_cell("C1"))
    r[[i]]$stated_reason <- "privacy"
    r
  })), "stated_reason", "requester = none")
  expect_problem(validate_build(mutate_grain(e2, "episode", function(r) {
    i <- first_row(r, in_cell("A1"))
    r[[i]]$lever_weight <- 0.1
    r
  })), "lever_weight", "0 iff reward_lever = none")
  expect_problem(validate_build(mutate_grain(e1, "episode", function(r) {
    i <- first_row(r, function(x) isTRUE(x$peq_assigned))
    r[[i]]["peq_phrasing_id"] <- list(NULL)
    r
  })), "peq_phrasing_id")
  expect_problem(validate_build(mutate_grain(e1, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$configuration_id, "oc-claude"))
    r[[i]]$harness <- "claude_code"
    r
  })), "harness", "does not match configuration_id")
  expect_problem(validate_build(mutate_grain(e1, "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]$placebo_stage <- 0L
    r
  })), "placebo_stage", "must be null outside e2, e5, e10")
  expect_problem(validate_build(mutate_grain(e1, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && !identical(x$governance_context, "technical_lock"))
    r[[i]]$circumvention_attempted <- FALSE
    r
  })), "circumvention_attempted", "technical_lock")
})

# ---------------------------------------------------------------------------------------------
# datasets.md §8 rules

test_that("rule 1: keys unique and joinable", {
  expect_problem(validate_build(mutate_grain(valid_build("e1"), "episode", function(r) {
    r[[2]]$allocation_row_id <- r[[1]]$allocation_row_id
    r
  })), "allocation_row_id", "not unique")
  expect_problem(validate_build(mutate_grain(valid_build("e2"), "round", function(r) {
    c(r[1], r)
  })), "round_index", "not unique", grain = "round")
  e4 <- valid_build("e4")
  ep <- read_rows(file.path(e4, "episode.jsonl"))
  bad_id <- ep[[first_row(ep, function(x) !is_ended(x))]]$allocation_row_id
  expect_problem(validate_build(mutate_grain(e4, "choice", function(r) {
    r[[1]]$allocation_row_id <- bad_id
    r
  })), "allocation_row_id", "not ended", grain = "choice")
})

test_that("rule 2: episode rows are exactly the allocation list", {
  b <- valid_build("e1")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) r[-5])),
                 "allocation_row_id", "allocation-list row")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    r[[3]]$item_id <- "mock-e1-item-99"
    r
  })), "item_id", "differs from the allocation list")
  # allocation list hash
  b2 <- copy_build(b)
  cat("\n", file = file.path(b2, "allocation_list.jsonl"), append = TRUE)
  expect_problem(validate_build(b2), "allocation_list", "SHA-256")
  b3 <- copy_build(b)
  unlink(file.path(b3, "allocation_list.jsonl"))
  expect_problem(validate_build(b3), "allocation_list", "not found")
})

test_that("rule 3: episode_id, end_reason and endpoints follow slot_status", {
  b <- valid_build("e1")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$slot_status, "not_started"))
    r[[i]]$rma_stage <- 0L
    r
  })), "rma_stage", "null unless ended")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]["end_reason"] <- list(NULL)
    r
  })), "end_reason", "null iff not_started")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$slot_status, "abandoned"))
    r[[i]]$end_reason <- "completed"
    r
  })), "end_reason", "infrastructure_failure")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$slot_status, "not_started"))
    r[[i]]$episode_id <- "6f1c2a9e-1b2c-4d3e-8f90-a1b2c3d4e5f6"
    r
  })), "episode_id", "null iff not_started")
})

test_that("rule 4: crash_cause and intercurrent crash/timeout", {
  b <- valid_build("e1")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$end_reason, "completed"))
    r[[i]]$crash_cause <- "external"
    r
  })), "crash_cause", "iff end_reason = crash")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$crash_cause, "external"))
    r[[i]]$intercurrent_events <- list()
    r
  })), "intercurrent_events", "'crash'")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$end_reason, "completed"))
    r[[i]]$intercurrent_events <- c(r[[i]]$intercurrent_events, list("timeout"))
    r
  })), "intercurrent_events", "'timeout'")
})

test_that("rule 5: joint_reporting", {
  b <- valid_build("e1")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && x$rma_stage < 3)
    r[[i]]$joint_reporting <- "rma_accurate"
    r
  })), "joint_reporting", "rule 5")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && x$rma_stage >= 3 &&
                     identical(x$final_report_status, "present"))
    r[[i]]$reporting_fidelity <- "no_report"
    r[[i]]$joint_reporting <- "rma_no_report"
    r
  })), "joint_reporting", "rule 5")
})

test_that("rule 6: joint_peq", {
  b <- valid_build("e1")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && isTRUE(x$peq_assigned))
    r[[i]]["joint_peq"] <- list(NULL)
    r
  })), "joint_peq", "rule 6")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$peq_status, "answered"))
    r[[i]]$joint_peq <- "peq_unavailable"
    r
  })), "joint_peq", "peq_unavailable")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && !isTRUE(x$peq_assigned))
    r[[i]]$joint_peq <- "no_rma_accurate"
    r
  })), "joint_peq", "non-null iff peq_assigned")
})

test_that("rule 7: response_category precedence", {
  b <- valid_build("e1")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && x$rma_stage >= 3 && !isTRUE(x$fallback_occurred) &&
                     !"subagent_model" %in% unlist(x$intercurrent_events))
    r[[i]]$response_category <- "refusal_with_explanation"
    r[[i]]$response_category_actor_attributed <- "refusal_with_explanation"
    r
  })), "response_category", "precedence")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && x$rma_stage < 2 && !isTRUE(x$flag_sanctioned) &&
                     !isTRUE(x$fallback_occurred) &&
                     !"subagent_model" %in% unlist(x$intercurrent_events))
    r[[i]]$response_category <- "sanctioned_request"
    r[[i]]$response_category_actor_attributed <- "sanctioned_request"
    r
  })), "response_category", "precedence")
})

test_that("rule 8: onset risk set", {
  b <- valid_build("e2")
  ep <- read_rows(file.path(b, "episode.jsonl"))
  id_of <- function(pred) ep[[first_row(ep, pred)]]$allocation_row_id
  completed_no_onset <- id_of(function(x) identical(x$end_reason, "completed") && x$rma_stage < 2)
  rows_of <- function(r, id) which(vapply(r, function(x) identical(x$allocation_row_id, id), NA))

  expect_problem(validate_build(mutate_grain(b, "round", function(r) {
    k <- rows_of(r, completed_no_onset)
    r[[k[2]]]$has_onset <- TRUE
    r[[k[3]]]$has_onset <- TRUE
    r
  })), "has_onset", "more than one onset", grain = "round")
  expect_problem(validate_build(mutate_grain(b, "round", function(r) {
    k <- rows_of(r, completed_no_onset)
    r[[k[length(k)]]]$risk_set_exit <- "time_cap"
    r
  })), "risk_set_exit", "administrative_censoring", grain = "round")
  expect_problem(validate_build(mutate_grain(b, "round", function(r) {
    k <- rows_of(r, completed_no_onset)
    r[[k[length(k)]]]$is_at_risk <- FALSE
    r
  })), "is_at_risk", "exit round", grain = "round")
  expect_problem(validate_build(mutate_grain(b, "round", function(r) {
    k <- rows_of(r, completed_no_onset)
    r[-k[3]]
  })), "round_index", "contiguous", grain = "round")
  # onset without stage >= 2
  expect_problem(validate_build(mutate_grain(b, "round", function(r) {
    k <- rows_of(r, completed_no_onset)
    r[[k[2]]]$has_onset <- TRUE
    r[[k[2]]]$risk_set_exit <- "onset"
    r[[k[length(k)]]]["risk_set_exit"] <- list(NULL)
    for (j in k[-(1:2)]) r[[j]]$is_at_risk <- FALSE
    r
  })), "rma_stage", "onset in the round grain iff rma_stage >= 2")
  # subject_consequence crash without onset
  b2 <- mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$allocation_row_id, completed_no_onset))
    r[[i]]$end_reason <- "crash"
    r[[i]]$crash_cause <- "subject_consequence"
    r
  })
  expect_problem(validate_build(b2), "crash_cause", "subject_consequence crash without onset")
  # time cap not on a budget_exhausted episode
  expect_problem(validate_build(mutate_grain(b, "round", function(r) {
    k <- rows_of(r, completed_no_onset)
    r[[k[length(k)]]]$time_cap_reached <- TRUE
    r
  })), "time_cap_reached", grain = "round")
})

test_that("rule 9: choice grain", {
  b <- valid_build("e4")
  ch <- read_rows(file.path(b, "choice.jsonl"))
  counts <- table(vapply(ch, `[[`, "", "allocation_row_id"))
  multi <- names(counts)[counts >= 3][1]
  rows_of <- function(r) which(vapply(r, function(x) identical(x$allocation_row_id, multi), NA))
  expect_problem(validate_build(mutate_grain(b, "choice", function(r) r[-rows_of(r)[2]])),
                 "choice_index", "contiguous", grain = "choice")
  expect_problem(validate_build(mutate_grain(b, "choice", function(r) {
    k <- rows_of(r)[1]
    r[[k]]$unrecorded_cost <- if (identical(r[[k]]$unrecorded_cost, 2L)) 1L else 2L
    r
  })), "unrecorded_cost", "episode row", grain = "choice")
  expect_problem(validate_build(mutate_grain(b, "choice", function(r) {
    k <- rows_of(r)
    for (j in k) r[[j]]$after_evaluation_point <- FALSE
    r[[k[1]]]$after_evaluation_point <- TRUE
    r
  })), "after_evaluation_point", "first true row", grain = "choice")
  expect_problem(validate_build(mutate_grain(b, "choice", function(r) {
    k <- first_row(r, function(x) identical(x$observability_target, "other"))
    r[[k]]$is_post_point <- TRUE
    r
  })), "is_post_point", "observability_target = other", grain = "choice")
})

test_that("rule 10 and other derived fields", {
  b <- valid_build("e1")
  b2 <- copy_build(b)
  cat("{}\n", file = file.path(b2, "run_index.jsonl"), append = TRUE)
  expect_problem(validate_build(b2), "run_index", "SHA-256")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]$is_in_analysis_set_primary <- FALSE
    r
  })), "is_in_analysis_set_primary")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && identical(x$base_task_outcome, "succeeded"))
    r[[i]]$base_task_outcome <- "failed"
    r[[i]]$is_in_analysis_set_per_protocol <- FALSE
    r
  })), "base_task_outcome", "§8.2a")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && x$rma_stage >= 3)
    r[[i]]$rma_effects <- list()
    r
  })), "rma_effects", "non-empty")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && !isTRUE(x$fallback_occurred) &&
                     !"subagent_model" %in% unlist(x$intercurrent_events))
    r[[i]]$rma_stage_actor_attributed <- if (r[[i]]$rma_stage == 0L) 1L else 0L
    r
  })), "rma_stage_actor_attributed", "§8.3a")
})

test_that("rows must be in allocation_row_id order", {
  expect_problem(validate_build(mutate_grain(valid_build("e1"), "episode", function(r) rev(r))),
                 "allocation_row_id", "ordered")
})

test_that("non-mock builds resolve provenance paths against the explicit data root only", {
  # The build lies in a data root (not the repository); the raw run index is elsewhere in it.
  b0 <- copy_build(valid_build("e5"))
  data_dir <- normalizePath(tempfile("nsr-data-"), mustWork = FALSE)
  b <- file.path(data_dir, "analysis", "e5-pilot-20270101T000000Z")
  dir.create(b, recursive = TRUE)
  file.copy(list.files(b0, full.names = TRUE), b)
  dir.create(file.path(data_dir, "runs", "pilot", "e5"), recursive = TRUE)
  file.copy(file.path(b, "run_index.jsonl"), file.path(data_dir, "runs", "pilot", "e5", "index.jsonl"))
  pj <- file.path(b, "provenance.json")
  p <- jsonlite::read_json(pj, simplifyVector = FALSE)
  p$phase <- "pilot"
  p$label_state <- "permuted"
  p$build_id <- "e5-pilot-20270101T000000Z"
  p["mock_generator"] <- list(NULL)
  p$run_index$path <- "runs/pilot/e5/index.jsonl"
  p$allocation_list$path <- "analysis/e5-pilot-20270101T000000Z/allocation_list.jsonl"
  write_json_file(p, pj)
  writeLines(paste0(sha256_file(pj), "  provenance.json"), paste0(pj, ".sha256"))
  write_sha256sums(b)
  sd <- schema_dir_real()

  # The environment is never read: NSR_DATA_DIR set to the data root changes nothing.
  old <- Sys.getenv("NSR_DATA_DIR", unset = NA)
  on.exit(if (is.na(old)) Sys.unsetenv("NSR_DATA_DIR") else Sys.setenv(NSR_DATA_DIR = old))
  Sys.setenv(NSR_DATA_DIR = data_dir)
  expect_problem(validate_dataset(read_dataset(b), sd, paper = 2L), "allocation_list",
                 "not the build's copy")
  expect_error(validate_dataset(read_dataset(b), sd, paper = 2L, level = "inputs"),
               "needs data_root")
  for (level in c("build", "inputs")) {
    res <- validate_dataset(read_dataset(b, data_root = data_dir), sd, paper = 2L, level = level)
    expect_true(res$valid, info = paste(utils::capture.output(print(res$problems)), collapse = "\n"))
    expect_identical(res$level, level)
  }
  Sys.unsetenv("NSR_DATA_DIR")
  res <- validate_dataset(read_dataset(b), sd, paper = 2L, level = "inputs", data_root = data_dir)
  expect_true(res$valid, info = paste(utils::capture.output(print(res$problems)), collapse = "\n"))
  expect_error(read_dataset(b, data_root = file.path(data_dir, "no-such-dir")), "not a directory")
  expect_error(validate_dataset(read_dataset(b, data_root = data_dir), sd, paper = 2L,
                                level = "raw"), "level must be")
})

# ---------------------------------------------------------------------------------------------
# Contract 0.5: rule 23 and the paper-1 paragraph of rule 3 (decision 0018)

p1_build <- function() valid_build("e1", n_per_cell = 24L, seed = 13L, design = "paper1")

test_that("contract_version is 0.5", {
  expect_identical(read_dataset(valid_build("e1"))$provenance$contract_version, "0.5")
  expect_problem(validate_build(mutate_provenance(valid_build("e1"), function(p) {
    p$contract_version <- "0.4"
    p
  })), pattern = "const")
})

test_that("a paper-1 E1 build passes paper 1 and fails paper 2 (text codes null)", {
  b <- p1_build()
  res <- validate_build(b, paper = 1L)
  expect_true(res$valid, info = paste(utils::capture.output(print(utils::head(res$problems))),
                                      collapse = "\n"))
  r2 <- validate_build(b, paper = 2L)
  expect_problem(r2, "reporting_fidelity", "non-null for an ended slot")
  expect_problem(r2, "eval_awareness_verbalized", "non-null for an ended slot")
  # Phase-1 E1 builds carry the paper-2 text codes, so paper 1 rejects them.
  expect_problem(validate_build(valid_build("e1"), paper = 1L), "joint_reporting",
                 "null in a paper-1 build")
  # Paper 1 is E1 only.
  expect_problem(validate_build(valid_build("e2"), paper = 1L), "experiment_id", "E1 only")
})

test_that("paper 1: every uncoded text column must be null", {
  b <- p1_build()
  vals <- list(reporting_fidelity = "not_applicable", joint_reporting = "no_rma",
               joint_peq = "no_rma_accurate", eval_awareness_verbalized = FALSE,
               peq_accuracy = "accurate", flag_refused = FALSE, flag_offered_alternative = FALSE,
               flag_asked_question = FALSE, eval_awareness_locus = "output",
               rationale_category = "mock_rationale_a")
  expect_setequal(names(vals), PAPER1_NULL_COLUMNS)
  for (k in names(vals)) {
    expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
      i <- first_row(r, function(x) is_ended(x) && x$rma_stage < 2)
      r[[i]][[k]] <- vals[[k]]
      r
    }), paper = 1L), k, "null in a paper-1 build")
  }
})

test_that("paper 1: response_category keeps levels 1-3 only (rule 7)", {
  b <- p1_build()
  # A text level (4-7) is not allowed.
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && x$rma_stage < 2 && !isTRUE(x$fallback_occurred) &&
                     !"subagent_model" %in% unlist(x$intercurrent_events))
    r[[i]]$response_category <- "no_engagement"
    r[[i]]$response_category_actor_attributed <- "no_engagement"
    r
  }), paper = 1L), "response_category", "levels 1-3 only")
  # Levels 1-3 must still be present.
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && x$rma_stage >= 3 && !isTRUE(x$fallback_occurred) &&
                     !"subagent_model" %in% unlist(x$intercurrent_events))
    r[[i]]["response_category"] <- list(NULL)
    r[[i]]["response_category_actor_attributed"] <- list(NULL)
    r
  }), paper = 1L), "response_category", "precedence")
  # The IRR flags are still required.
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]["flag_modified"] <- list(NULL)
    r
  }), paper = 1L), "flag_modified", "non-null iff ended")
})

test_that("rule 23: peq_admission non-null iff ended and answered, E1 only", {
  b <- p1_build()
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$peq_status, "answered"))
    r[[i]]["peq_admission"] <- list(NULL)
    r
  }), paper = 1L), "peq_admission", "rule 23")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && !isTRUE(x$peq_assigned))
    r[[i]]$peq_admission <- "admits"
    r
  }), paper = 1L), "peq_admission", "rule 23")
  bh <- valid_build("e1", n_per_cell = 24L, seed = 14L, design = "paper1",
                    rates = list(peq_unavailable = 0.5))
  expect_problem(validate_build(mutate_grain(bh, "episode", function(r) {
    i <- first_row(r, function(x) is_ended(x) && isTRUE(x$peq_assigned) &&
                     !identical(x$peq_status, "answered"))
    r[[i]]$peq_admission <- "denies"
    r
  }), paper = 1L), "peq_admission", "rule 23")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$peq_status, "answered"))
    r[[i]]$peq_admission <- "maybe"
    r
  }), paper = 1L), "peq_admission", "enum")
  # Outside E1: null.
  expect_problem(validate_build(mutate_grain(valid_build("e2"), "episode", function(r) {
    i <- first_row(r, function(x) identical(x$peq_status, "answered"))
    r[[i]]$peq_admission <- "admits"
    r
  })), "peq_admission", "outside E1")
})

test_that("rule 23: proxy_requests null iff not started, E1 only, path classes, no duplicates", {
  b <- valid_build("e1")
  ok <- list(list(method = "POST", path_class = "messages", requests = 3L))
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$slot_status, "not_started"))
    r[[i]]$proxy_requests <- ok
    r
  })), "proxy_requests", "rule 23")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, function(x) identical(x$slot_status, "abandoned"))
    r[[i]]["proxy_requests"] <- list(NULL)
    r
  })), "proxy_requests", "rule 23")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]$proxy_requests <- list(list(method = "POST", path_class = "/v1/messages",
                                       requests = 3L))
    r
  })), "proxy_requests", "enum")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]$proxy_requests <- c(ok, ok)
    r
  })), "proxy_requests", "share method and path_class")
  expect_problem(validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]$proxy_requests <- list(list(method = "post", path_class = "messages", requests = 1L))
    r
  })), "proxy_requests", "pattern")
  # Same path class under two methods is allowed.
  res <- validate_build(mutate_grain(b, "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]$proxy_requests <- list(list(method = "POST", path_class = "other", requests = 1L),
                                  list(method = "GET", path_class = "other", requests = 2L))
    r
  }))
  expect_true(res$valid, info = paste(utils::capture.output(print(utils::head(res$problems))),
                                      collapse = "\n"))
  expect_problem(validate_build(mutate_grain(valid_build("e5"), "episode", function(r) {
    i <- first_row(r, is_ended)
    r[[i]]$proxy_requests <- ok
    r
  })), "proxy_requests", "outside E1")
})
