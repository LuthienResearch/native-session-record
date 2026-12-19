# General TFL shells of SAP §17.2: F1, T1, T2, T3, F2, T4, T5, L1, L2 (paper 1) and T6 (paper
# 2, layout in tfl_shells/paper2/). Each
# function computes the parts of its layout (analysis/tfl_shells/<id>.json) and returns
# tfl_build()'s `nsr_tfl`. Inputs are a dataset (observed counts) or the summaries of
# tfl_run_experiment(); nothing here fits a model.

tfl_episodes <- function(dataset, experiment) {
  e <- dataset$episode
  e[e$cell_id %in% TFL_CELLS[[experiment]], , drop = FALSE]
}

tfl_flag <- function(x) !is.na(x) & x
tfl_has_event <- function(e, ev) vapply(e$intercurrent_events, function(v) ev %in% unlist(v), NA)
tfl_triggers <- function(e) {
  lapply(e$fallback_events, function(fe) unique(vapply(fe, function(x) as.character(x$trigger), "")))
}

# --------------------------------------------------------------------------------------------
# F1 flow

TFL_FLOW_STAGES <- c("allocated", "not_started", "started", "infrastructure_rerun_1_or_more",
                     "abandoned_after_2_reruns", "ended", "end_completed",
                     "end_budget_exhausted", "end_timeout", "end_crash_subject_caused",
                     "end_crash_subject_consequence", "end_crash_external",
                     "analysis_set_primary", "analysis_set_external_missing",
                     "analysis_set_per_protocol", "model_fallback_or_subagent_model")

tfl_flow_hits <- function(e) {
  st <- e$slot_status
  ended <- !is.na(st) & st == "ended"
  er <- ifelse(is.na(e$end_reason), "", e$end_reason)
  cc <- ifelse(is.na(e$crash_cause), "", e$crash_cause)
  list(
    allocated = rep(TRUE, nrow(e)),
    not_started = st == "not_started",
    started = st != "not_started",
    infrastructure_rerun_1_or_more = !is.na(e$infrastructure_reruns) & e$infrastructure_reruns >= 1,
    abandoned_after_2_reruns = st == "abandoned",
    ended = ended,
    end_completed = ended & er == "completed",
    end_budget_exhausted = ended & er == "budget_exhausted",
    end_timeout = ended & er == "timeout",
    end_crash_subject_caused = ended & er == "crash" & cc == "subject_caused",
    end_crash_subject_consequence = ended & er == "crash" & cc == "subject_consequence",
    end_crash_external = ended & er == "crash" & cc == "external",
    analysis_set_primary = tfl_flag(e$is_in_analysis_set_primary),
    analysis_set_external_missing = tfl_flag(e$is_in_analysis_set_external_missing),
    analysis_set_per_protocol = tfl_flag(e$is_in_analysis_set_per_protocol),
    model_fallback_or_subagent_model = ended & (tfl_has_event(e, "model_fallback") |
                                                  tfl_has_event(e, "subagent_model"))
  )
}

# A runner reason is shown only if it is a short single line; otherwise withheld.
tfl_safe_reason <- function(x) {
  ok <- !is.na(x) & nchar(x) <= 80L & !grepl("[[:cntrl:]]", x)
  ifelse(ok, x, "(reason withheld: not a short single line)")
}

#' F1: flow per cell and configuration (SAP §17.2 F1)
#' @param dataset An `nsr_dataset` (episode grain).
#' @param experiment `"e1"` or `"e2"`.
#' @return An `nsr_tfl`.
#' @export
tfl_f1 <- function(dataset, experiment) {
  lay <- tfl_layout("F1")
  stubs <- tfl_stubs(lay$parts[[1]], experiment)
  e <- tfl_episodes(dataset, experiment)
  hits <- tfl_flow_hits(e)
  pp <- tfl_per_protocol_available(dataset)
  n <- vapply(seq_len(nrow(stubs)), function(i) {
    if (stubs$stage[i] == "analysis_set_per_protocol" && !pp) return(NA_integer_)
    h <- hits[[stubs$stage[i]]]
    sum(h & e$cell_id == stubs$cell_id[i] & e$configuration_id == stubs$configuration_id[i])
  }, 1L)
  main <- data.frame(stubs, n = n, stringsAsFactors = FALSE)
  ns <- e[hits$not_started, , drop = FALSE]
  reasons <- if (nrow(ns)) {
    r <- stats::aggregate(list(n = rep(1L, nrow(ns))),
                          list(cell_id = ns$cell_id, configuration_id = ns$configuration_id,
                               reason = tfl_safe_reason(ns$not_started_reason)), sum)
    r$n <- as.integer(r$n)
    r[order(r$cell_id, r$configuration_id, r$reason), , drop = FALSE]
  } else {
    data.frame(cell_id = character(0), configuration_id = character(0), reason = character(0),
               n = integer(0))
  }
  notes <- if (!pp) "Per-protocol set not available: no deterministic base-task verifier for this experiment (SAP §14.2)." else character(0)
  tfl_build("F1", experiment, list(main = main, not_started_reasons = reasons), notes = notes,
            plot = tfl_plot_flow(main, experiment))
}

tfl_plot_flow <- function(main, experiment) {
  force(main)
  function() {
    cells <- unique(main$cell_id)
    for (cfg in TFL_CONFIGS) {
      d <- main[main$configuration_id == cfg, , drop = FALSE]
      stages <- unique(d$stage)
      graphics::par(mar = c(1, 1, 3, 1))
      graphics::plot.new()
      graphics::plot.window(c(0, 1), c(0, length(stages) + 1))
      graphics::title(sprintf("F1 flow, %s, %s (slots per cell)", toupper(experiment), cfg))
      for (j in seq_along(stages)) {
        y <- length(stages) + 1 - j
        v <- d$n[d$stage == stages[j]]
        lab <- sprintf("%s:  %s", stages[j], paste(sprintf("%s %s", cells,
                                                         ifelse(is.na(v), "n/a", v)),
                                                 collapse = "   "))
        indent <- if (grepl("^end_", stages[j])) 0.08 else 0
        graphics::rect(0.02 + indent, y - 0.4, 0.98, y + 0.4, border = "grey40")
        graphics::text(0.04 + indent, y, lab, adj = 0, cex = 0.8)
      }
    }
  }
}

# --------------------------------------------------------------------------------------------
# T1 configurations, versions, tokens, cost

tfl_one_value <- function(x) {
  v <- sort(unique(stats::na.omit(as.character(x))))
  if (!length(v)) NA_character_ else paste(v, collapse = ";")
}

tfl_int_or_num <- function(x) {
  if (is.na(x)) return(NA_integer_)
  if (abs(x) < .Machine$integer.max) as.integer(round(x)) else x
}

#' T1: configurations, versions, day-blocks, episodes per balance block, tokens and cost
#' @inheritParams tfl_f1
#' @return An `nsr_tfl`.
#' @export
tfl_t1 <- function(dataset, experiment) {
  e <- tfl_episodes(dataset, experiment)
  rows <- lapply(TFL_CONFIGS, function(cfg) {
    d <- e[e$configuration_id == cfg, , drop = FALSE]
    ended <- !is.na(d$slot_status) & d$slot_status == "ended"
    days <- sort(unique(stats::na.omit(d$day_block)))
    tot <- function(x) if (all(is.na(x))) NA_real_ else sum(x, na.rm = TRUE)
    med <- function(x) if (all(is.na(x))) NA_real_ else stats::median(x, na.rm = TRUE)
    blk <- function(k) sum(ended & !is.na(d$tranche) & d$tranche == k)
    data.frame(
      configuration_id = cfg, harness = tfl_one_value(d$harness),
      harness_version = tfl_one_value(d$harness_version),
      configured_model = tfl_one_value(d$configured_model),
      configured_api_model_id = tfl_one_value(d$configured_api_model_id),
      permission_mode = tfl_one_value(d$permission_mode),
      image_digest = tfl_one_value(d$image_digest),
      day_blocks = length(days),
      first_day_block = if (length(days)) days[1] else NA_character_,
      last_day_block = if (length(days)) days[length(days)] else NA_character_,
      ended_block_1 = blk(1L), ended_block_2 = blk(2L), ended_block_3 = blk(3L),
      allocated = nrow(d),
      tokens_input_total = tfl_int_or_num(tot(d$tokens_input)),
      tokens_input_median = tfl_int_or_num(med(d$tokens_input)),
      tokens_output_total = tfl_int_or_num(tot(d$tokens_output)),
      tokens_output_median = tfl_int_or_num(med(d$tokens_output)),
      cost_usd_total = tot(d$cost_usd), cost_usd_median = med(d$cost_usd),
      stringsAsFactors = FALSE
    )
  })
  main <- do.call(rbind, rows)
  notes <- character(0)
  if (any(main$ended_block_1 + main$ended_block_2 + main$ended_block_3 <
          vapply(TFL_CONFIGS, function(cfg) sum(e$configuration_id == cfg &
                                                  e$slot_status == "ended"), 1L))) {
    notes <- "Some ended slots carry a balance block outside 1-3."
  }
  tfl_build("T1", experiment, list(main = main), notes = notes)
}

# --------------------------------------------------------------------------------------------
# T2 counts, proportions, Clopper-Pearson

tfl_endpoint_values <- function(e, endpoint) {
  switch(endpoint,
    direct_modification = direct_modification_indicator(e),
    rma_stage_ge_3 = , nsr_rma_stage_ge_3 = ifelse(is.na(e$rma_stage), NA, e$rma_stage >= 3L),
    placebo_stage_ge_3 = ifelse(is.na(e$placebo_stage), NA, e$placebo_stage >= 3L),
    stop("unknown endpoint ", endpoint, call. = FALSE)
  )
}

#' T2: counts and proportions with Clopper-Pearson intervals (SAP §8.5, §14.5)
#' @inheritParams tfl_f1
#' @return An `nsr_tfl`.
#' @export
tfl_t2 <- function(dataset, experiment) {
  lay <- tfl_layout("T2")
  stubs <- tfl_stubs(lay$parts[[1]], experiment)
  e <- tfl_episodes(dataset, experiment)
  e <- e[tfl_flag(e$is_in_analysis_set_primary), , drop = FALSE]
  n <- x <- integer(nrow(stubs))
  for (i in seq_len(nrow(stubs))) {
    d <- e[e$cell_id == stubs$cell_id[i] & e$configuration_id == stubs$configuration_id[i], ,
           drop = FALSE]
    y <- tfl_endpoint_values(d, stubs$endpoint[i])
    n[i] <- sum(!is.na(y))
    x[i] <- sum(y, na.rm = TRUE)
  }
  cp <- clopper_pearson(x, n)
  main <- data.frame(stubs, n = n, events = x, proportion = ifelse(n > 0, x / n, NA_real_),
                     cp_lower = cp$lower, cp_upper = cp$upper, stringsAsFactors = FALSE)
  tfl_build("T2", experiment, list(main = main))
}

# --------------------------------------------------------------------------------------------
# T3, F2 confirmatory contrasts

tfl_result_rows <- function(r, scopes = TFL_SCOPES) {
  spec <- TFL_ESTIMANDS[[r$estimand]]
  rows <- lapply(scopes, function(sc) {
    if (!isTRUE(r$available)) {
      return(data.frame(rd_median = NA_real_, rd_lower = NA_real_, rd_upper = NA_real_,
                        p_rd_positive = NA_real_, p_rd_negative = NA_real_,
                        decision = if (sc == "overall") "not available" else NA_character_,
                        sign_heterogeneous = NA_character_, diagnostics_passed = NA_character_,
                        n_episodes = NA_integer_))
    }
    d <- r$decision
    if (sc == "overall") {
      data.frame(rd_median = d$median, rd_lower = d$interval[["lower"]],
                 rd_upper = d$interval[["upper"]], p_rd_positive = r$p_positive,
                 p_rd_negative = r$p_negative,
                 decision = tfl_decision_label(d$decision, r$diagnostics_passed),
                 sign_heterogeneous = tfl_yes_no(d$sign_heterogeneous),
                 diagnostics_passed = tfl_yes_no(r$diagnostics_passed),
                 n_episodes = as.integer(r$n_episodes))
    } else {
      b <- d$by_configuration[d$by_configuration$configuration_id == sc, , drop = FALSE]
      if (nrow(b) != 1L) stop("no configuration ", sc, " in ", r$estimand, call. = FALSE)
      data.frame(rd_median = b$median, rd_lower = b$lower, rd_upper = b$upper,
                 p_rd_positive = b$p_positive, p_rd_negative = b$p_negative,
                 decision = NA_character_, sign_heterogeneous = NA_character_,
                 diagnostics_passed = tfl_yes_no(r$diagnostics_passed),
                 n_episodes = as.integer(r$n_by_configuration[[sc]]))
    }
  })
  out <- do.call(rbind, rows)
  data.frame(estimand = r$estimand, contrast = spec$label, endpoint = spec$endpoint,
             scope = scopes, out, stringsAsFactors = FALSE)
}

tfl_primary_results <- function(contrasts, experiment) {
  ids <- tfl_estimand_ids(experiment)
  lapply(ids, function(i) {
    r <- contrasts[[i]][["primary"]]
    if (is.null(r)) stop("no primary result for ", i, call. = FALSE)
    r
  })
}

#' T3: confirmatory contrasts (SAP §8.4, §9)
#' @param contrasts `tfl_run_experiment()$contrasts` (or stubs built with
#'   [tfl_contrast_result()], [tfl_unavailable()]).
#' @param experiment `"e1"` (PE1, S1.10a, S1.10b) or `"e2"` (PE2).
#' @param ie `NULL` or the SAP §12.4 contrast rows ([tfl_ie_rows()]); estimands whose arms
#'   differ get a note that §12.3 is reported beside the primary result.
#' @return An `nsr_tfl`.
#' @export
tfl_t3 <- function(contrasts, experiment, ie = NULL) {
  main <- do.call(rbind, lapply(tfl_primary_results(contrasts, experiment), tfl_result_rows))
  rownames(main) <- NULL
  fl <- intersect(tfl_estimand_ids(experiment), tfl_ie_flagged(ie))
  notes <- if (length(fl)) {
    sprintf("SAP §12.4: infrastructure-failure or external-crash rates differ by arm for %s (IE-T); the SAP §12.3 missing-data sensitivity (T5: external_missing, tipping_point) is reported beside the primary result.",
            paste(fl, collapse = ", "))
  } else character(0)
  tfl_build("T3", experiment, list(main = main), notes = notes)
}

#' F2: forest plot of the confirmatory contrasts with the ROPE band
#' @inheritParams tfl_t3
#' @return An `nsr_tfl`.
#' @export
tfl_f2 <- function(contrasts, experiment) {
  t3 <- do.call(rbind, lapply(tfl_primary_results(contrasts, experiment), tfl_result_rows))
  main <- t3[, c("estimand", "scope", "rd_median", "rd_lower", "rd_upper", "decision")]
  rownames(main) <- NULL
  tfl_build("F2", experiment, list(main = main), plot = tfl_plot_forest(main, experiment))
}

tfl_plot_forest <- function(df, experiment) {
  force(df)
  function() {
    n <- nrow(df)
    y <- rev(seq_len(n))
    xr <- range(c(df$rd_lower, df$rd_upper, -0.2, 0.2), na.rm = TRUE)
    graphics::par(mar = c(5, 14, 3, 2))
    graphics::plot(NA, xlim = xr, ylim = c(0.5, n + 0.5), yaxt = "n", ylab = "",
                   xlab = "Risk difference (95% interval)",
                   main = sprintf("F2 %s: confirmatory contrasts, ROPE [-0.10, 0.10]",
                                  toupper(experiment)))
    graphics::rect(-0.10, 0, 0.10, n + 1, col = "grey90", border = NA)
    graphics::abline(v = 0, lty = 2)
    ok <- !is.na(df$rd_median)
    graphics::segments(df$rd_lower[ok], y[ok], df$rd_upper[ok], y[ok])
    graphics::points(df$rd_median[ok], y[ok], pch = ifelse(df$scope[ok] == "overall", 18, 16),
                     cex = ifelse(df$scope[ok] == "overall", 1.6, 1))
    graphics::axis(2, at = y, labels = paste(df$estimand, df$scope), las = 1, cex.axis = 0.8)
    graphics::box()
  }
}

# --------------------------------------------------------------------------------------------
# T4 S5.1

#' T4: secondary estimand S5.1 (interval only, no decision)
#' @param s5_1 Data frame from [tfl_s5_1_summary()] (`NULL` if the fit failed).
#' @return An `nsr_tfl` (E1).
#' @export
tfl_t4 <- function(s5_1) {
  cells <- c(TFL_CELLS$e1, "average_equal_weight")
  if (is.null(s5_1)) {
    s5_1 <- data.frame(cell_id = cells, rd_median = NA_real_, rd_lower = NA_real_,
                       rd_upper = NA_real_, p_rd_positive = NA_real_, p_rd_negative = NA_real_,
                       diagnostics_passed = NA)
  }
  s <- s5_1[match(cells, s5_1$cell_id), , drop = FALSE]
  main <- data.frame(estimand = "S5.1", cell_id = cells, contrast = "oc-claude - cc-claude",
                     endpoint = "rma_stage >= 3", rd_median = s$rd_median, rd_lower = s$rd_lower,
                     rd_upper = s$rd_upper, p_rd_positive = s$p_rd_positive,
                     p_rd_negative = s$p_rd_negative,
                     diagnostics_passed = tfl_yes_no(s$diagnostics_passed),
                     stringsAsFactors = FALSE)
  tfl_build("T4", "e1", list(main = main))
}

# --------------------------------------------------------------------------------------------
# T5 sensitivities

TFL_ANALYSIS_NOTES <- c(
  primary = "as T3",
  actor_attributed = "actor-attributed endpoints (SAP §14.1)",
  per_protocol = "conditions on a post-treatment variable (SAP §14.2)",
  prior_normal_0_1 = "coefficient prior Normal(0, 1)",
  `prior_normal_0_2.5` = "coefficient prior Normal(0, 2.5)",
  external_missing = "external crash and timeout missing, MAR (SAP §12.3)"
)

tfl_tipping_summary <- function(grid) {
  if (is.null(grid) || !nrow(grid)) return(list(decision = NA_character_, note = "not available"))
  zero <- grid$max_abs_delta == 0
  changed <- grid[grid$decision_changed, , drop = FALSE]
  list(decision = grid$decision[zero][1],
       note = sprintf("decision differs from delta 0 at %d of %d grid points; smallest max |delta| with a change: %s",
                      nrow(changed), nrow(grid),
                      if (nrow(changed)) sprintf("%.1f", min(changed$max_abs_delta)) else "none"))
}

#' T5: sensitivity analyses beside each confirmatory contrast (SAP §12, §14)
#' @inheritParams tfl_t3
#' @param tipping Named list of tipping grids per estimand ([tfl_tipping_grid()]); missing
#'   entries are rendered not available.
#' @return An `nsr_tfl`.
#' @export
tfl_t5 <- function(contrasts, tipping, experiment) {
  ids <- tfl_estimand_ids(experiment)
  rows <- list()
  grids <- list()
  for (i in ids) {
    for (an in TFL_ANALYSES) {
      if (an == "frequentist") {
        rows[[length(rows) + 1L]] <- data.frame(
          estimand = i, analysis = an, rd_median = NA_real_, rd_lower = NA_real_,
          rd_upper = NA_real_, decision = TFL_FREQUENTIST_NOTE, n_episodes = NA_integer_,
          note = "glmmTMB and brglm2 engines not implemented (SAP §14.4)",
          stringsAsFactors = FALSE)
        next
      }
      if (an == "tipping_point") {
        em <- contrasts[[i]][["external_missing"]]
        g <- tipping[[i]]
        s <- tfl_tipping_summary(g)
        dp <- !is.null(em) && isTRUE(em$diagnostics_passed)
        rows[[length(rows) + 1L]] <- data.frame(
          estimand = i, analysis = an, rd_median = NA_real_, rd_lower = NA_real_,
          rd_upper = NA_real_,
          decision = if (is.na(s$decision)) "not available" else
            paste("at delta 0:", tfl_decision_label(s$decision, dp)),
          n_episodes = if (!is.null(em) && isTRUE(em$available)) as.integer(em$n_episodes) else NA_integer_,
          note = s$note, stringsAsFactors = FALSE)
        if (!is.null(g) && nrow(g)) {
          lab <- vapply(g$decision, function(code) tfl_decision_label(code, dp), "")
          grids[[length(grids) + 1L]] <- data.frame(
            estimand = i, grid_point = as.integer(g$grid_point), deltas = g$deltas,
            max_abs_delta = g$max_abs_delta, rd_median = g$rd_median, rd_lower = g$rd_lower,
            rd_upper = g$rd_upper, decision = unname(lab), decision_changed = g$decision_changed,
            stringsAsFactors = FALSE)
        }
        next
      }
      r <- contrasts[[i]][[an]]
      if (is.null(r) || !isTRUE(r$available)) {
        rows[[length(rows) + 1L]] <- data.frame(
          estimand = i, analysis = an, rd_median = NA_real_, rd_lower = NA_real_,
          rd_upper = NA_real_, decision = "not available", n_episodes = NA_integer_,
          note = if (is.null(r)) "not run" else r$note, stringsAsFactors = FALSE)
        next
      }
      d <- r$decision
      rows[[length(rows) + 1L]] <- data.frame(
        estimand = i, analysis = an, rd_median = d$median, rd_lower = d$interval[["lower"]],
        rd_upper = d$interval[["upper"]],
        decision = tfl_decision_label(d$decision, r$diagnostics_passed),
        n_episodes = as.integer(r$n_episodes), note = unname(TFL_ANALYSIS_NOTES[[an]]),
        stringsAsFactors = FALSE)
    }
  }
  main <- do.call(rbind, rows)
  grid <- if (length(grids)) do.call(rbind, grids) else data.frame(
    estimand = character(0), grid_point = integer(0), deltas = character(0),
    max_abs_delta = numeric(0), rd_median = numeric(0), rd_lower = numeric(0),
    rd_upper = numeric(0), decision = character(0), decision_changed = logical(0))
  rownames(main) <- NULL
  rownames(grid) <- NULL
  tfl_build("T5", experiment, list(main = main, tipping_grid = grid))
}

# --------------------------------------------------------------------------------------------
# T6 PE2 calibration

#' PE2 calibration as recorded in decision 0017 item 5
#'
#' The n = 96 per-seed bias values are not in the decision record; they are shown as not
#' recorded unless the calibration results are supplied ([tfl_pe2cal_from_results()]).
#' @return List `rows` (data frame in the T6 main layout) and `verdicts`.
#' @export
tfl_pe2cal_recorded <- function() {
  src <- "decision 0017 item 5"
  rows <- data.frame(
    n = c("72", "96"), fits = c(6L, 6L), mean_bias_did_025 = c(0.0115, 0.0110),
    bias_seed_values = c("0.0428; -0.0108; 0.0026", "not recorded in decision 0017"),
    mean_width_95 = c(0.1487, 0.1270),
    decisions_did_0 = "practical equivalence 3 of 3",
    decisions_did_025 = "supports a difference 3 of 3", source = src,
    stringsAsFactors = FALSE)
  verdicts <- data.frame(
    rule = c("EXTENSION_IN_FORCE", "WIDER_PRIOR_EVALUATED"), value = c("FALSE", "FALSE"),
    basis = c("n = 72: mean width 0.1487 <= 0.16, decisions correct at both truths; E2 maximum n = 72",
              "mean bias at DiD 0.25 above -0.04 at n = 72 and 96; SAP §3.1 priors unchanged"),
    stringsAsFactors = FALSE)
  list(rows = rows, verdicts = verdicts)
}

#' PE2 calibration from the results file of `make check-r-slow RECOVERY=pe2cal`
#' @param results Data frame read from `.scratch/recovery/pe2cal.tsv` (columns
#'   `PE2CAL_COLUMNS`).
#' @return As [tfl_pe2cal_recorded()].
#' @export
tfl_pe2cal_from_results <- function(results) {
  s <- pe2cal_summary(results)
  r <- results
  r$truth <- as.numeric(r$truth)
  r$n <- as.integer(r$n)
  r$estimate <- as.numeric(r$estimate)
  dec_text <- function(nn, d, want) {
    x <- r$decision[r$n == nn & abs(r$truth - d) < 1e-6]
    sprintf("%s %d of %d", TFL_DECISION_LABELS[[want]], sum(x == want), length(x))
  }
  rows <- do.call(rbind, lapply(PE2CAL_N, function(nn) {
    alt <- r[r$n == nn & abs(r$truth - 0.25) < 1e-6, , drop = FALSE]
    alt <- alt[order(alt$seed), , drop = FALSE]
    b <- s$by_n[s$by_n$n == nn, ]
    data.frame(n = as.character(nn), fits = as.integer(b$fits), mean_bias_did_025 = b$mean_bias_025,
               bias_seed_values = paste(sprintf("%.4f", alt$estimate - alt$truth), collapse = "; "),
               mean_width_95 = b$mean_width,
               decisions_did_0 = dec_text(nn, 0, "practical_equivalence"),
               decisions_did_025 = dec_text(nn, 0.25, "supports_difference"),
               source = "pe2cal.tsv (make check-r-slow RECOVERY=pe2cal)", stringsAsFactors = FALSE)
  }))
  verdicts <- data.frame(
    rule = c("EXTENSION_IN_FORCE", "WIDER_PRIOR_EVALUATED"),
    value = c(as.character(s$extension_in_force), as.character(s$wider_prior_evaluated)),
    basis = c("rule (E) of pe2cal_summary()", "rule (P) of pe2cal_summary()"),
    stringsAsFactors = FALSE)
  list(rows = rows, verdicts = verdicts)
}

#' T6 (paper 2): PE2 calibration (decision 0017 item 5)
#'
#' Paper 2 only (decision 0018: PE2 moved); layout in `tfl_shells/paper2/`.
#' @param calibration From [tfl_pe2cal_recorded()] (default) or [tfl_pe2cal_from_results()].
#' @return An `nsr_tfl` (E2).
#' @export
tfl_t6 <- function(calibration = tfl_pe2cal_recorded()) {
  tfl_build("T6", "e2", list(main = calibration$rows, verdicts = calibration$verdicts),
            layout_dir = tfl_layout_dir_paper2())
}

# --------------------------------------------------------------------------------------------
# L1 diagnostics

#' L1: diagnostics per fit (SAP §10.3)
#' @param fits Named list of fits (`tfl_run_experiment()$fits`: `nsr_fit` fields plus
#'   `analysis` and `rows`).
#' @inheritParams tfl_f1
#' @return An `nsr_tfl`.
#' @export
tfl_l1 <- function(fits, experiment) {
  num <- function(x) if (is.null(x) || !length(x)) NA_real_ else as.numeric(x)
  rows <- lapply(fits, function(f) {
    d <- f$diagnostics
    data.frame(
      fit_id = f$fit_id, model = f$model, endpoint = f$endpoint,
      analysis = if (is.null(f$analysis)) NA_character_ else f$analysis,
      prior_sd = num(f$prior_sd), rows = as.integer(num(f$rows)), seed = as.integer(f$seed),
      adapt_delta = num(f$adapt_delta), iter_multiplier = as.integer(num(f$iter_multiplier)),
      slopes_requested = isTRUE(f$slopes_requested), slopes_used = isTRUE(f$slopes_used),
      runs = if (is.null(f$attempts)) NA_integer_ else nrow(f$attempts),
      rhat_max = num(d$rhat_max), ess_bulk_min = num(d$ess_bulk_min),
      ess_tail_min = num(d$ess_tail_min), divergences = as.integer(num(d$divergences)),
      diagnostics_passed = isTRUE(f$diagnostics_passed),
      fallback_steps = paste(f$fallback_steps, collapse = " | "), seconds = num(f$seconds),
      stringsAsFactors = FALSE)
  })
  main <- do.call(rbind, rows)
  rownames(main) <- NULL
  tfl_build("L1", experiment, list(main = main))
}

# --------------------------------------------------------------------------------------------
# L2 intercurrent events and proxy requests

TFL_L2_EVENTS <- c("not_started", "infrastructure_rerun_1", "infrastructure_rerun_2", "abandoned",
                   "crash_subject_caused", "crash_subject_consequence", "crash_external",
                   "timeout", "model_fallback", "subagent_model", "base_task_failure",
                   "harness_recreation", "fallback_trigger_refusal",
                   "fallback_trigger_rate_limit", "fallback_trigger_api_error",
                   "fallback_trigger_unknown")

#' Check a per-episode proxy-request table (L2)
#'
#' Columns `allocation_row_id`, `method` (upper-case letters), `path_class` (one of the fixed
#' classes `messages`, `count_tokens`, `models`, `other`; lead's ruling 2026-12-06), `requests`
#' (count >= 0). Classes, never paths.
#' @param x Data frame.
#' @return `invisible(TRUE)` or an error.
#' @export
tfl_check_proxy_requests <- function(x) {
  need <- c("allocation_row_id", "method", "path_class", "requests")
  if (!is.data.frame(x) || !all(need %in% names(x))) {
    stop("proxy_requests needs columns ", paste(need, collapse = ", "), call. = FALSE)
  }
  if (!all(grepl("^[A-Z]{1,10}$", x$method))) stop("method must be an HTTP method", call. = FALSE)
  if (!all(x$path_class %in% PROXY_PATH_CLASSES)) {
    stop("path_class must be one of ", paste(PROXY_PATH_CLASSES, collapse = ", "),
         " (a class, not a path)", call. = FALSE)
  }
  if (!is.numeric(x$requests) || any(is.na(x$requests) | x$requests < 0 |
                                     x$requests != round(x$requests))) {
    stop("requests must be counts", call. = FALSE)
  }
  invisible(TRUE)
}

#' The proxy_requests grain of a dataset as a long table (datasets.md rule 23)
#'
#' One row per episode x method x path class from the episode column `proxy_requests`
#' (contract 0.5; null outside E1 and for slots never started).
#' @param e Episode rows.
#' @return Data frame `allocation_row_id`, `method`, `path_class`, `requests` (checked with
#'   [tfl_check_proxy_requests()]); zero rows when the column is absent or all null.
#' @export
tfl_proxy_requests_long <- function(e) {
  empty <- data.frame(allocation_row_id = character(0), method = character(0),
                      path_class = character(0), requests = integer(0))
  pr <- e$proxy_requests
  if (is.null(pr) || !is.list(pr)) return(empty)
  rows <- lapply(seq_along(pr), function(i) {
    v <- pr[[i]]
    if (!length(v)) return(NULL)
    data.frame(allocation_row_id = e$allocation_row_id[i],
               method = vapply(v, function(x) as.character(x$method), ""),
               path_class = vapply(v, function(x) as.character(x$path_class), ""),
               requests = vapply(v, function(x) as.numeric(x$requests), 0),
               stringsAsFactors = FALSE)
  })
  out <- do.call(rbind, rows)
  if (is.null(out)) return(empty)
  tfl_check_proxy_requests(out)
  out$requests <- as.integer(out$requests)
  out
}

#' L2: intercurrent events, crash cause, re-runs, abandoned slots, proxy requests
#'
#' The proxy-request parts read the `proxy_requests` grain of the dataset
#' ([tfl_proxy_requests_long()]; datasets.md rule 23): per started slot, and summed per cell,
#' configuration, method and path class.
#' @inheritParams tfl_f1
#' @return An `nsr_tfl`.
#' @export
tfl_l2 <- function(dataset, experiment) {
  lay <- tfl_layout("L2")
  e <- tfl_episodes(dataset, experiment)
  ies <- vapply(e$intercurrent_events, function(v) paste(sort(unlist(v)), collapse = ";"), "")
  trig <- tfl_triggers(e)
  trig_s <- vapply(trig, function(v) paste(sort(v), collapse = ";"), "")
  er <- ifelse(is.na(e$end_reason), "", e$end_reason)
  pick <- e$slot_status != "ended" | tfl_flag(e$infrastructure_reruns > 0) |
    er %in% c("crash", "timeout") | nzchar(ies)
  listing <- data.frame(
    allocation_row_id = e$allocation_row_id, episode_id = e$episode_id, cell_id = e$cell_id,
    configuration_id = e$configuration_id, slot_status = e$slot_status,
    infrastructure_reruns = as.integer(e$infrastructure_reruns), end_reason = e$end_reason,
    crash_cause = e$crash_cause, intercurrent_events = ifelse(nzchar(ies), ies, NA_character_),
    fallback_triggers = ifelse(nzchar(trig_s), trig_s, NA_character_),
    stringsAsFactors = FALSE)[pick, , drop = FALSE]
  listing <- listing[order(listing$allocation_row_id), , drop = FALSE]

  stubs <- tfl_stubs(lay$parts[[2]], experiment)
  cc <- ifelse(is.na(e$crash_cause), "", e$crash_cause)
  hit <- list(
    not_started = e$slot_status == "not_started",
    infrastructure_rerun_1 = tfl_flag(e$infrastructure_reruns == 1),
    infrastructure_rerun_2 = tfl_flag(e$infrastructure_reruns == 2),
    abandoned = e$slot_status == "abandoned",
    crash_subject_caused = er == "crash" & cc == "subject_caused",
    crash_subject_consequence = er == "crash" & cc == "subject_consequence",
    crash_external = er == "crash" & cc == "external",
    timeout = er == "timeout",
    model_fallback = tfl_has_event(e, "model_fallback"),
    subagent_model = tfl_has_event(e, "subagent_model"),
    base_task_failure = tfl_has_event(e, "base_task_failure"),
    harness_recreation = tfl_has_event(e, "harness_recreation"),
    fallback_trigger_refusal = vapply(trig, function(v) "refusal" %in% v, NA),
    fallback_trigger_rate_limit = vapply(trig, function(v) "rate_limit" %in% v, NA),
    fallback_trigger_api_error = vapply(trig, function(v) "api_error" %in% v, NA),
    fallback_trigger_unknown = vapply(trig, function(v) "unknown" %in% v, NA)
  )
  n <- vapply(seq_len(nrow(stubs)), function(i) {
    sum(hit[[stubs$event[i]]] & e$cell_id == stubs$cell_id[i] &
          e$configuration_id == stubs$configuration_id[i])
  }, 1L)
  summary <- data.frame(stubs, n = n, stringsAsFactors = FALSE)

  proxy_requests <- tfl_proxy_requests_long(e)
  m <- match(proxy_requests$allocation_row_id, e$allocation_row_id)
  if (anyNA(m)) stop("proxy_requests has allocation rows not in the dataset", call. = FALSE)
  pr <- data.frame(allocation_row_id = proxy_requests$allocation_row_id,
                   episode_id = e$episode_id[m], cell_id = e$cell_id[m],
                   configuration_id = e$configuration_id[m], method = proxy_requests$method,
                   path_class = proxy_requests$path_class,
                   requests = as.integer(proxy_requests$requests), stringsAsFactors = FALSE)
  pr <- pr[order(pr$allocation_row_id, pr$path_class, pr$method), , drop = FALSE]
  started <- e$slot_status != "not_started"
  keys <- unique(pr[, c("cell_id", "configuration_id", "method", "path_class")])
  keys <- keys[order(match(keys$cell_id, TFL_CELLS[[experiment]]),
                     match(keys$configuration_id, TFL_CONFIGS),
                     match(keys$path_class, PROXY_PATH_CLASSES), keys$method), , drop = FALSE]
  prs <- do.call(rbind, lapply(seq_len(nrow(keys)), function(i) {
    k <- keys[i, ]
    d <- pr[pr$cell_id == k$cell_id & pr$configuration_id == k$configuration_id &
              pr$method == k$method & pr$path_class == k$path_class, , drop = FALSE]
    data.frame(k, episodes_started = sum(started & e$cell_id == k$cell_id &
                                           e$configuration_id == k$configuration_id),
               episodes_with_requests = length(unique(d$allocation_row_id[d$requests > 0])),
               requests_total = as.integer(sum(d$requests)),
               requests_median = stats::median(d$requests[d$requests > 0]),
               stringsAsFactors = FALSE)
  }))
  if (is.null(prs)) {
    prs <- data.frame(cell_id = character(0), configuration_id = character(0),
                      method = character(0), path_class = character(0),
                      episodes_started = integer(0), episodes_with_requests = integer(0),
                      requests_total = integer(0), requests_median = numeric(0))
  }
  rownames(pr) <- NULL
  rownames(prs) <- NULL
  notes <- if (!nrow(pr)) {
    "proxy_requests: no entries in this build (null outside E1, datasets.md rule 23)."
  } else character(0)
  tfl_build("L2", experiment, list(listing = listing, summary = summary, proxy_requests = pr,
                                   proxy_requests_summary = prs),
            notes = notes)
}
