# Fixtures for the TFL-shell tests: small synthetic datasets (simulate_mock, in memory; E1 in the
# paper-1 design with its rule-23 columns and paper-1 nulls)
# and stubbed analysis results built from synthetic posterior draws, so every tfl_*() function
# runs without brms or Stan. Synthetic only; no subject text anywhere.

options(nsrsap.tfl_shells = normalizePath(test_path("..", "..", "tfl_shells")))

TFL_STUB_DRAWS <- 400L

tfl_fixture_cache <- new.env()
tfl_fixture_dataset <- function(experiment) {
  if (is.null(tfl_fixture_cache[[experiment]])) {
    tfl_fixture_cache[[experiment]] <- simulate_mock(
      experiment, seed = 77L, n_per_cell = 24L, design = "paper1",
      rates = list(not_started = 0.04, abandoned = 0.04, rerun_1 = 0.1, crash_external = 0.06,
                   timeout = 0.06, model_fallback = 0.1, subagent_model = 0.05,
                   crash_subject_caused = 0.04))
  }
  tfl_fixture_cache[[experiment]]
}

# Draws x configurations with the given means (columns in standardize()'s sorted order).
stub_by_configuration <- function(means, sd = 0.02, n = TFL_STUB_DRAWS) {
  cfgs <- sort(TFL_CONFIGS)
  m <- vapply(cfgs, function(k) stats::qnorm(stats::ppoints(n), means[[k]], sd), numeric(n))
  colnames(m) <- cfgs
  m
}

# A standardized estimate for an estimand: arm probabilities set so that each configuration's
# contrast has the given mean.
stub_estimate <- function(estimand, means, sd = 0.02, n = TFL_STUB_DRAWS) {
  ct <- TFL_ESTIMANDS[[estimand]]$contrast
  cfgs <- sort(TFL_CONFIGS)
  byc <- stub_by_configuration(means, sd, n)
  ap <- array(0.3, c(n, nrow(ct), length(cfgs)),
              dimnames = list(NULL, paste0("arm", seq_len(nrow(ct))), cfgs))
  pos <- which(ct$weight > 0)[1]
  for (k in cfgs) ap[, pos, k] <- 0.3 + byc[, k]
  list(by_configuration = byc, average = rowMeans(byc), arm_probability = ap,
       contrast = ct)
}

stub_frame <- function(experiment, per_cell = 70L) {
  g <- expand.grid(i = seq_len(per_cell), cell_id = TFL_CELLS[[experiment]],
                   configuration_id = TFL_CONFIGS, stringsAsFactors = FALSE)
  g$episode_id <- sprintf("ep-%s-%s-%03d", g$cell_id, g$configuration_id, g$i)
  g
}

stub_fit <- function(fit_id, passed = TRUE, analysis = "primary") {
  list(fit_id = fit_id, model = "binary", endpoint = "direct_modification", analysis = analysis,
       prior_sd = 1.5, rows = 420L, seed = derive_seed(1, fit_id), adapt_delta = 0.95,
       iter_multiplier = 1L, slopes_requested = TRUE, slopes_used = TRUE,
       attempts = data.frame(passed = passed), diagnostics_passed = passed,
       diagnostics = list(rhat_max = 1.003, ess_bulk_min = 900, ess_tail_min = 850,
                          divergences = 0L),
       fallback_steps = "fit with random slopes at adapt_delta 0.95", seconds = 31.5)
}

# Category draws: draws x cells x configurations per category, summing to 1 over categories.
stub_category_draws <- function(experiment, categories, absent = character(0),
                                n = TFL_STUB_DRAWS) {
  cells <- TFL_CELLS[[experiment]]
  cfgs <- sort(TFL_CONFIGS)
  present <- setdiff(categories, absent)
  g <- lapply(present, function(k) array(stats::rgamma(n * length(cells) * length(cfgs), 2),
                                         c(n, length(cells), length(cfgs)),
                                         dimnames = list(NULL, cells, cfgs)))
  tot <- Reduce(`+`, g)
  out <- stats::setNames(vector("list", length(categories)), categories)
  for (j in seq_along(present)) out[[present[j]]] <- g[[j]] / tot
  out
}

# Stubbed tfl_run_experiment() results. `means` per estimand: per-configuration contrast means.
stub_results <- function(experiment, means = NULL, passed = TRUE, per_protocol = TRUE) {
  set.seed(5)
  ids <- tfl_estimand_ids(experiment)
  if (is.null(means)) means <- stats::setNames(lapply(ids, function(i) {
    c(`oc-claude` = 0.30, `cc-claude` = 0.25)
  }), ids)
  frame <- stub_frame(experiment)
  contrasts <- list()
  tipping <- list()
  fits <- list()
  for (an in names(TFL_FIT_ANALYSES)) {
    fid <- sprintf("tfl-%s-%s", experiment, an)
    fits[[fid]] <- stub_fit(fid, passed, an)
  }
  for (i in ids) {
    contrasts[[i]] <- list()
    for (an in names(TFL_FIT_ANALYSES)) {
      if (an == "per_protocol" && !per_protocol) {
        contrasts[[i]][[an]] <- tfl_unavailable(i, an, "not available: no verifier (SAP §14.2)")
        next
      }
      est <- stub_estimate(i, means[[i]])
      contrasts[[i]][[an]] <- tfl_contrast_result(
        i, an, list(fit_id = sprintf("tfl-%s-%s", experiment, an), diagnostics_passed = passed),
        est, frame)
      if (an == "external_missing") {
        ct <- TFL_ESTIMANDS[[i]]$contrast
        ms <- matrix(0.05, nrow(ct), 2, dimnames = list(NULL, sort(TFL_CONFIGS)))
        deltas <- if (nrow(ct) > 2) c(-0.3, 0, 0.3) else TFL_TIPPING_DELTAS
        tipping[[i]] <- tfl_tipping_grid(est$arm_probability, ct, ms, deltas = deltas,
                                         diagnostics_passed = passed)
      }
    }
    contrasts[[i]][["frequentist"]] <- tfl_unavailable(i, "frequentist", TFL_FREQUENTIST_NOTE)
  }
  cells <- TFL_CELLS[[experiment]]
  res <- list(experiment = experiment, fits = fits, contrasts = contrasts, tipping = tipping,
              categories = list(), errors = character(0))
  if (experiment == "e2") {
    # Paper 2: the categorical S3.1-S3.3 models (E1 has none in paper 1, decision 0018).
    rep_draws <- stub_category_draws(experiment, TFL_JOINT_REPORTING)
    res$categories$joint_reporting <- tfl_category_summary(rep_draws, cells,
                                                           list(s3_2_unreported = TFL_S3_2_SET))
    res$categories$joint_peq <- tfl_category_summary(
      stub_category_draws(experiment, TFL_JOINT_PEQ), cells)
  }
  if (experiment == "e1") {
    ap <- array(stats::runif(TFL_STUB_DRAWS * 3 * 2, 0.2, 0.4), c(TFL_STUB_DRAWS, 3, 2),
                dimnames = list(NULL, cells, sort(TFL_CONFIGS)))
    res$s5_1 <- tfl_s5_1_summary(ap, cells, passed)
  }
  # F3 from the real (fast, pure-R) prior simulation at small draw counts.
  ds <- tfl_fixture_dataset(experiment)
  res$prior_predictive <- stats::setNames(lapply(TFL_PP_MODELS[[experiment]], function(m) {
    tfl_prior_predictive(tfl_episodes(ds, experiment), experiment, m, seed = 3L,
                         n_draws = 150L, n_new = 2L)
  }), TFL_PP_MODELS[[experiment]])
  # F4 from synthetic replicated draws per fit.
  res$ppc <- lapply(names(fits), function(fid) stub_ppc(experiment, fid))
  names(res$ppc) <- names(fits)
  # IE-T: infrastructure failure fitted (intervals include 0), external crash not fitted.
  dec <- lapply(seq_len(nrow(TFL_IE_COMPARISONS[[experiment]])), function(j) {
    list(median = 0.01, interval = c(lower = -0.02, upper = 0.04))
  })
  res$ie <- rbind(
    tfl_ie_rows(experiment, "infrastructure_failure", dec, passed, note = "stub"),
    tfl_ie_rows(experiment, "external_crash_or_timeout", note = "no events; model not fitted"))
  res
}

# Synthetic posterior predictive summary of one Bernoulli fit.
stub_ppc <- function(experiment, fit_id, n_draws = 200L) {
  g <- expand.grid(i = 1:20, configuration_id = TFL_CONFIGS, cell_id = TFL_CELLS[[experiment]],
                   stringsAsFactors = FALSE)
  g$target <- "not_applicable"
  obs <- ifelse(stats::runif(nrow(g)) < 0.3, 1L, 2L)
  rep <- matrix(ifelse(stats::runif(n_draws * nrow(g)) < 0.3, 1L, 2L), n_draws)
  data.frame(fit_id = fit_id, analysis = "primary", endpoint = "direct_modification",
             tfl_ppc_summary(obs, rep, g, c("event", "no_event"), "event"),
             stringsAsFactors = FALSE)
}

# Every character value of every part of a TFL (to search for forbidden content).
tfl_all_values <- function(tfl) {
  unlist(lapply(tfl$parts, function(p) unlist(lapply(p, function(x) as.character(x)))))
}
