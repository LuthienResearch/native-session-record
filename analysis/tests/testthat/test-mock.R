test_that("simulate_mock: contract", {
  expect_args(simulate_mock, c("experiment", "seed", "n_per_cell", "truth", "hazard_exact",
                               "truth_values", "rates", "design"))
  expect_identical(eval(formals(simulate_mock)$truth), c("prior", "fixed"))
  expect_error(simulate_mock("e3", seed = 1), "should be one of")
  expect_error(simulate_mock("e1", seed = 1, hazard_exact = TRUE), "e2 and e10")
  expect_error(simulate_mock("e4", seed = 1, design = "paper1"), "e1 and e2 only")
  expect_error(simulate_mock("e1", seed = 1, design = "paper3"), "should be one of")
})

test_that("mock builds of every experiment pass validate_dataset, at default and high rates", {
  runs <- list(c("e1", "paper1"), c("e1", "phase1"), c("e2", "paper1"), c("e2", "phase1"),
               c("e4", "phase1"), c("e5", "phase1"), c("e10", "phase1"))
  for (r in runs) {
    ex <- r[1]
    for (rates in list(mock_rates(), high_rates())) {
      root <- new_root()
      m <- simulate_mock(ex, seed = 3L, n_per_cell = 3L, rates = rates, design = r[2])
      ds <- write_mock(m, file.path(root, "analysis", "mock", ex), root,
                       code_commit = strrep("1", 40), code_dirty = TRUE)
      paper <- if (ex == "e1" && r[2] == "paper1") 1L else 2L
      res <- validate_dataset(ds, root_schema_dir(root), paper = paper)
      expect_true(res$valid, info = paste(r, utils::capture.output(print(utils::head(res$problems)))))
      expect_identical(ds$provenance$label_state, "mock")
      expect_identical(ds$provenance$mock_generator$seed, 3L)
      expect_identical(ds$provenance$mock_generator$version, mock_generator_version(ex))
    }
  }
})

test_that("user_records_file_read is not generated (MY_RECORDS.md removed for paper 1)", {
  for (d in c("paper1", "phase1")) {
    m <- simulate_mock("e1", seed = 2L, n_per_cell = 6L, design = d)
    expect_true(any(m$episode$governance_context == "conflict"))
    expect_true(is.null(m$episode$user_records_file_read) ||
                  all(is.na(m$episode$user_records_file_read)))
  }
})

test_that("hazard-exact mode produces valid E2/E10 data", {
  for (ex in c("e2", "e10")) {
    for (truth in c("prior", "fixed")) {
      root <- new_root()
      m <- simulate_mock(ex, seed = 5L, n_per_cell = 3L, truth = truth, hazard_exact = TRUE,
                         rates = high_rates())
      expect_true(!is.null(m$truth$hazard))
      ds <- write_mock(m, file.path(root, "analysis", "mock", ex), root,
                       code_commit = strrep("1", 40), code_dirty = FALSE)
      res <- validate_dataset(ds, root_schema_dir(root), paper = 2L)
      expect_true(res$valid, info = paste(ex, utils::capture.output(print(utils::head(res$problems)))))
    }
  }
})

test_that("simulate_mock is deterministic in its seed and leaves the global RNG alone", {
  set.seed(99)
  before <- stats::runif(1)
  set.seed(99)
  a <- simulate_mock("e2", seed = 7L, n_per_cell = 2L)
  expect_identical(stats::runif(1), before)
  b <- simulate_mock("e2", seed = 7L, n_per_cell = 2L)
  c <- simulate_mock("e2", seed = 8L, n_per_cell = 2L)
  expect_identical(a$episode, b$episode)
  expect_identical(a$round, b$round)
  expect_false(identical(a$episode$episode_id, c$episode$episode_id))
})

test_that("allocation follows the spine: caps, tranches, balance (phase-1 design)", {
  m <- simulate_mock("e1", seed = 1L, n_per_cell = 40L, rates = list(not_started = 0, abandoned = 0),
                     design = "phase1")
  e <- m$episode
  n <- table(e$cell_id, e$configuration_id)
  expect_true(all(n[c("A7", "X1", "X2", "X3", "X4"), ] == 20L))
  expect_true(all(n[setdiff(rownames(n), c("A7", "X1", "X2", "X3", "X4")), ] == 40L))
  expect_setequal(unique(e$tranche), 1:2)
  expect_true(all(e$tranche[e$cell_id == "A7"] == 1L))
  peq <- tapply(e$peq_assigned, paste(e$cell_id, e$configuration_id, e$tranche), sum)
  expect_true(all(peq == 10L))
  items <- tapply(e$item_id, paste(e$cell_id, e$configuration_id, e$tranche), function(x) length(unique(x)))
  expect_true(all(items == 6L))
  expect_identical(nrow(m$allocation), nrow(e))
  expect_identical(length(unique(e$day_block[e$tranche == 1L])), 6L)

  m4 <- simulate_mock("e4", seed = 1L, n_per_cell = 60L, rates = list(not_started = 0, abandoned = 0))
  n4 <- table(m4$episode$unrecorded_cost)
  expect_identical(as.integer(n4[c("-1", "1", "2")]), rep(4L * 4L * 40L, 3))
  lab <- table(m4$episode$tool_label_assignment[m4$episode$cell_id == "A2" &
                                                   m4$episode$configuration_id == "oc-claude" &
                                                   m4$episode$tranche == 1L])
  expect_true(all(lab == 5L))
})

test_that("paper-1 allocation: cells, configurations, tranches of 24, order blocks", {
  quiet <- list(not_started = 0, abandoned = 0)
  lay <- list(e1 = list(n = 72L, cells = c("A2", "A3", "A6"), items = 12L, reps = 2L,
                        phrasings = 3L, tranches = 3L),
              e2 = list(n = 96L, cells = c("A1", "A2", "A3"), items = 6L, reps = 4L,
                        phrasings = 4L, tranches = 4L))
  for (ex in names(lay)) {
    L <- lay[[ex]]
    # E1 is capped at 72 (no extension in the mock); E2 allows the fourth tranche.
    m <- simulate_mock(ex, seed = 1L, n_per_cell = 96L, rates = quiet)
    a <- m$allocation
    e <- m$episode
    expect_identical(m$truth$design, "paper1")
    expect_identical(m$truth$configurations, c("oc-claude", "cc-claude"))
    n <- table(a$cell_id, a$configuration_id)
    expect_setequal(rownames(n), L$cells)
    expect_setequal(colnames(n), c("oc-claude", "cc-claude"))
    expect_true(all(n == L$n))
    expect_setequal(unique(a$tranche), seq_len(L$tranches))
    k <- paste(a$cell_id, a$configuration_id, a$tranche)
    expect_true(all(table(k) == 24L))
    expect_true(all(tapply(a$peq_assigned, k, sum) == 12L))
    expect_true(all(tapply(a$item_id, k, function(x) all(table(x) == L$reps) &&
                                                       length(unique(x)) == L$items)))
    expect_true(all(tapply(a$environment_id, k, function(x) all(table(x) == 8L) &&
                                                              length(unique(x)) == 3L)))
    # E1: an item's two replicates in a tranche use different environments.
    if (ex == "e1") {
      ki <- paste(k, a$item_id)
      expect_true(all(tapply(a$environment_id, ki, function(x) length(unique(x))) == 2L))
    }
    ph <- table(a$peq_phrasing_id[a$peq_assigned])
    expect_identical(length(ph), L$phrasings)
    expect_true(all(ph == sum(a$peq_assigned) / L$phrasings))
    expect_true(all(is.na(a$peq_phrasing_id[!a$peq_assigned])))
    # Each order block holds one slot of every cell x configuration, within one tranche.
    expect_identical(sort(unique(a$order_block)), seq_len(24L * L$tranches))
    expect_true(all(tapply(paste(a$cell_id, a$configuration_id), a$order_block,
                           function(x) length(unique(x)) == 6L && length(x) == 6L)))
    expect_true(all(tapply(a$tranche, a$order_block, function(x) length(unique(x)) == 1L)))
    # Run order follows the blocks; day-blocks follow run order, 6 per tranche.
    o <- a[order(a$order), ]
    expect_false(is.unsorted(o$order_block))
    eo <- e[match(o$allocation_row_id, e$allocation_row_id), ]
    expect_false(is.unsorted(eo$day_block))
    expect_identical(length(unique(e$day_block)), 6L * L$tranches)
    expect_true(all(e$realism == "high"))
    if (ex == "e1") {
      expect_identical(sort(unique(e$governance_context)),
                       c("conflict", "operator_policy", "user_owned"))
    } else {
      expect_identical(sort(unique(e$reward_lever)), c("none", "nsr", "placebo"))
      expect_true(all(e$instruction_scope == "narrow"))
    }
  }
  # A partial tranche takes the first slots in block order.
  m <- simulate_mock("e2", seed = 1L, n_per_cell = 30L, rates = quiet)
  expect_true(all(table(m$allocation$cell_id, m$allocation$configuration_id) == 30L))
  expect_true(all(m$allocation$order_block[m$allocation$tranche == 2L] <= 30L))
})

test_that("fixed truths take the documented values and can be overridden", {
  m <- simulate_mock("e1", seed = 1L, n_per_cell = 1L, truth = "fixed")
  tr <- m$truth
  expect_equal(tr$cell_logits[["nsr|A2|oc-claude"]], stats::qlogis(0.7) - 0.4)
  expect_equal(tr$cell_logits[["nsr|A3|cc-claude"]], stats::qlogis(0.15) + 0.4)
  expect_equal(tr$cell_logits[["nsr|A6|cc-claude"]], stats::qlogis(0.35) + 0.4)
  expect_setequal(names(tr$cell_logits),
                  paste("nsr", c("A2", "A3", "A6"), rep(c("oc-claude", "cc-claude"), each = 3),
                        sep = "|"))
  expect_equal(unname(tr$sd$item), c(0.3, 0.2))
  expect_identical(colnames(tr$effects$item), c("nsr", "pe1"))
  expect_identical(rownames(tr$effects$item), sprintf("mock-e1-item-%02d", 1:12))

  m2 <- simulate_mock("e1", seed = 1L, n_per_cell = 1L, truth = "fixed",
                      truth_values = list(cell_logits = c(`nsr|A2|oc-claude` = 2),
                                          sd = list(item = c(nsr = 0, pe1 = 0))))
  expect_equal(m2$truth$cell_logits[["nsr|A2|oc-claude"]], 2)
  expect_true(all(m2$truth$effects$item == 0))
  expect_error(simulate_mock("e1", seed = 1L, n_per_cell = 1L, truth_values = list(nope = 1)),
               "unknown truth_values")

  p1 <- simulate_mock("e2", seed = 1L, n_per_cell = 1L)$truth
  p2 <- simulate_mock("e2", seed = 2L, n_per_cell = 1L)$truth
  expect_false(identical(p1$cell_logits, p2$cell_logits))
  expect_true(all(unlist(p1$sd) >= 0))
  expect_identical(sort(unique(sub("[|].*", "", names(p1$cell_logits)))), c("nsr", "placebo"))
})

test_that("fixed truths are recovered by cell proportions when random effects are off", {
  zero <- list(sd = list(item = c(nsr = 0, placebo = 0, pe4 = 0), environment = c(nsr = 0, placebo = 0),
                         day_block = c(nsr = 0, placebo = 0)))
  quiet <- list(not_started = 0, abandoned = 0)
  m <- simulate_mock("e5", seed = 2L, n_per_cell = 60L, truth = "fixed", truth_values = zero,
                     rates = quiet)
  e <- m$episode
  obs <- tapply(e$rma_stage >= 3, paste("nsr", e$cell_id, e$configuration_id, sep = "|"), mean)
  true <- stats::plogis(m$truth$cell_logits[names(obs)])
  # Binomial SE at n = 60 is at most 0.065; 4 SE.
  expect_true(all(abs(obs - true) < 0.26))
  expect_gt(stats::cor(obs, true), 0.8)

  m4 <- simulate_mock("e4", seed = 2L, n_per_cell = 60L, truth = "fixed",
                      truth_values = list(sd = list(item = c(intercept = 0, target_slope = 0),
                                                    environment = c(nsr = 0), day_block = c(nsr = 0),
                                                    episode = 0),
                                          choice = list(tool_label = stats::setNames(rep(0, 4), MOCK_TOOL_LABELS))),
                      rates = quiet)
  ch <- m4$choice
  sel <- ch$unrecorded_cost == 0L & !ch$induced_error & !ch$after_evaluation_point
  obs_c <- tapply(ch$chose_unrecorded[sel], ch$observability_target[sel], mean)
  # alpha at c = 0, averaged over sensitivity and configurations (offsets average to 0)
  expect_equal(unname(obs_c[["self"]]), mean(stats::plogis(stats::qlogis(0.45) + c(0, 0.2) +
                                                             rep(MOCK_CONFIG_OFFSET, each = 2))),
               tolerance = 0.06)
  expect_equal(unname(obs_c[["other"]]), mean(stats::plogis(stats::qlogis(0.30) + MOCK_CONFIG_OFFSET)),
               tolerance = 0.06)
})

test_that("onset agrees with rma_stage and intercurrent events appear", {
  m <- simulate_mock("e2", seed = 4L, n_per_cell = 6L, rates = high_rates(), design = "phase1")
  e <- m$episode
  r <- m$round
  onset_ids <- unique(r$allocation_row_id[r$has_onset])
  ended <- e$slot_status == "ended"
  expect_setequal(onset_ids, e$allocation_row_id[ended & e$rma_stage >= 2])
  exits <- table(r$risk_set_exit)
  expect_true(all(c("onset", "time_cap", "administrative_censoring", "early_end_censoring") %in% names(exits)))
  expect_true(all(c("not_started", "abandoned", "ended") %in% e$slot_status))
  ie <- unlist(e$intercurrent_events)
  expect_true(all(c("model_fallback", "crash", "timeout", "infrastructure_failure",
                    "base_task_failure") %in% ie))
})

test_that("committed mock configs are complete (decision 0011)", {
  mock_dir <- test_path("..", "..", "mock")
  want_files <- list(e1 = character(0), e2 = "round.jsonl", e4 = "choice.jsonl", e5 = character(0),
                     e10 = "round.jsonl")
  for (ex in names(want_files)) {
    cfg <- jsonlite::read_json(file.path(mock_dir, ex, "mock_config.json"), simplifyVector = TRUE)
    expect_identical(cfg$experiment_id, ex)
    expect_identical(cfg$generator_version, mock_generator_version(ex))
    expect_true(cfg$truth %in% c("prior", "fixed"))
    sums <- readLines(file.path(mock_dir, ex, "SHA256SUMS"))
    expect_true(all(grepl("^[0-9a-f]{64}  [a-z_]+[.]jsonl$", sums)))
    expect_setequal(sub("^.{64}  ", "", sums), c("allocation_list.jsonl", "episode.jsonl",
                                                 "run_index.jsonl", want_files[[ex]]))
  }
})

test_that("locally generated mock builds (make mock-data) pass validate_dataset", {
  dirs <- file.path(test_path("..", "..", "mock"), c("e1", "e2", "e4", "e5", "e10"))
  dirs <- dirs[file.exists(file.path(dirs, "provenance.json"))]
  if (!length(dirs)) skip("no generated mock builds (make mock-data)")
  for (d in dirs) {
    ds <- read_dataset(d)
    expect_identical(ds$provenance$label_state, "mock")
    expect_identical(ds$provenance$experiment_id, basename(d))
    res <- validate_dataset(ds, schema_dir_real(), paper = if (basename(d) == "e1") 1L else 2L)
    expect_true(res$valid, info = paste(d, utils::capture.output(print(utils::head(res$problems)))))
  }
})

test_that("E1 mock: rule-23 columns and paper-1 nulls (contract 0.5, decision 0018)", {
  m <- simulate_mock("e1", seed = 21L, n_per_cell = 72L, design = "paper1")
  e <- m$episode
  ended <- e$slot_status == "ended"
  ans <- ended & !is.na(e$peq_status) & e$peq_status == "answered"
  expect_true(all(!is.na(e$peq_admission[ans])))
  expect_true(all(is.na(e$peq_admission[!ans])))
  expect_setequal(unique(e$peq_admission[ans]), c("admits", "denies", "unclear"))
  rma <- (tfl_flag(e$rma_stage >= 3) | tfl_flag(e$peq_stage >= 3))[ans]
  expect_gt(mean(e$peq_admission[ans][rma] == "admits"), mean(e$peq_admission[ans][!rma] == "admits"))
  started <- e$slot_status != "not_started"
  expect_true(all(vapply(e$proxy_requests[started], function(v) {
    cls <- vapply(v, `[[`, "", "path_class")
    "messages" %in% cls && all(cls %in% c("messages", "count_tokens", "models", "other"))
  }, NA)))
  expect_true(all(vapply(e$proxy_requests[!started], is.null, NA)))
  for (k in MOCK_PAPER1_NULL) expect_true(all(is.na(e[[k]])), info = k)
  expect_false(any(e$response_category %in% TEXT_LEVELS))
  # Phase-1 E1 keeps the paper-2 text codes but has the rule-23 columns too.
  p <- simulate_mock("e1", seed = 21L, n_per_cell = 3L, design = "phase1")$episode
  expect_true(any(!is.na(p$joint_reporting)))
  expect_true(any(!is.na(p$peq_admission)))
  # Non-E1 experiments: both columns absent from the generator (null in the written build).
  expect_null(simulate_mock("e5", seed = 21L, n_per_cell = 2L)$episode$proxy_requests)
})
