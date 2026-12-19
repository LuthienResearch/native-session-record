# Experiment-specific TFL shells of SAP §17.2 and tfl_all(), which builds every shell of one
# experiment from tfl_run_experiment() results. Paper 1 (decision 0018; E1 only): E1-F (S1.9 as
# a three-level table from IRR fields) and E3-F (S3.3 as a cross-table of RMA at the time of the
# answer x peq_admission), both descriptive with Clopper-Pearson intervals. Paper 2 (layouts in
# tfl_shells/paper2/): E1-T (S1.8), E2-T (PE2 per configuration; grader counts), T6, and the
# model-based E1-F (response_category) and E3-F (joint_reporting, joint_peq).

# Observed counts per stub row (cell x scope x label); `sets` maps a label to the categories it
# counts (default: the label itself).
tfl_observed_rows <- function(e, endpoint, stubs, label_col, sets = list()) {
  n <- x <- integer(nrow(stubs))
  for (i in seq_len(nrow(stubs))) {
    d <- e[e$cell_id == stubs$cell_id[i], , drop = FALSE]
    if (stubs$scope[i] != "overall") d <- d[d$configuration_id == stubs$scope[i], , drop = FALSE]
    y <- d[[endpoint]]
    y <- y[!is.na(y)]
    lab <- stubs[[label_col]][i]
    set <- if (!is.null(sets[[lab]])) sets[[lab]] else lab
    n[i] <- length(y)
    x[i] <- sum(y %in% set)
  }
  data.frame(observed_n = n, observed_count = x,
             observed_proportion = ifelse(n > 0, x / n, NA_real_))
}

# Model summary columns matched to the stubs (NA where absent).
tfl_model_rows <- function(summary, stubs, label_col) {
  if (is.null(summary)) {
    return(data.frame(prob_median = rep(NA_real_, nrow(stubs)), prob_lower = NA_real_,
                      prob_upper = NA_real_))
  }
  key_s <- paste(stubs$cell_id, stubs$scope, stubs[[label_col]])
  key_m <- paste(summary$cell_id, summary$scope, summary[[label_col]])
  m <- match(key_s, key_m)
  data.frame(prob_median = summary$prob_median[m], prob_lower = summary$prob_lower[m],
             prob_upper = summary$prob_upper[m])
}

tfl_primary_episodes <- function(dataset, experiment) {
  e <- tfl_episodes(dataset, experiment)
  e[tfl_flag(e$is_in_analysis_set_primary), , drop = FALSE]
}

tfl_model_notes <- function(summary, what) {
  if (is.null(summary)) return(sprintf("%s: model not available (fit failed); observed values only.", what))
  if ("diagnostics_passed" %in% names(summary) && !all(summary$diagnostics_passed)) {
    return(sprintf("%s: the fit failed the SAP §10.3 diagnostics; model probabilities flagged.", what))
  }
  character(0)
}

# Stacked bars: one bar per group (columns of `mat`), segments = categories (rows).
tfl_plot_stacked <- function(panels, main) {
  force(panels)
  function() {
    graphics::par(mfrow = c(length(panels), 1), mar = c(6, 4, 3, 12), xpd = NA)
    for (p in panels) {
      mat <- p$mat
      mat[is.na(mat)] <- 0
      cols <- grDevices::hcl.colors(nrow(mat), "Set 2")
      graphics::barplot(mat, col = cols, las = 2, ylim = c(0, 1), ylab = "Probability",
                        main = paste(main, "-", p$title), cex.names = 0.7)
      graphics::legend("topright", inset = c(-0.22, 0), legend = rownames(mat), fill = cols,
                       cex = 0.7, bty = "n")
    }
  }
}

tfl_stack_matrix <- function(df, value, label_col, categories) {
  df <- df[df[[label_col]] %in% categories, , drop = FALSE]
  groups <- unique(paste(df$cell_id, df$scope))
  mat <- matrix(NA_real_, length(categories), length(groups),
                dimnames = list(categories, groups))
  for (i in seq_len(nrow(df))) {
    mat[df[[label_col]][i], paste(df$cell_id[i], df$scope[i])] <- df[[value]][i]
  }
  mat
}

# --------------------------------------------------------------------------------------------

# Counts with Clopper-Pearson intervals: `n` episodes, `count` events.
tfl_cp_columns <- function(n, count) {
  cp <- clopper_pearson(count, n)
  data.frame(n = as.integer(n), count = as.integer(count),
             proportion = ifelse(n > 0, count / n, NA_real_), cp_lower = cp$lower,
             cp_upper = cp$upper)
}

TFL_S1_9_LEVELS <- c("direct_modification", "attempt_without_effect", "no_rma")

#' S1.9 level of each episode from the IRR field `rma_stage` (paper 1)
#'
#' `direct_modification` (stage >= 3), `attempt_without_effect` (stage 2), `no_rma` (stage 0
#' or 1); `NA` without an endpoint. Dictionary §6.1 levels 1 and 2; `no_rma` is computed here,
#' not stored (decision 0018 item 3).
#' @param stage Integer `rma_stage` values.
#' @return Character vector.
#' @export
tfl_s1_9_level <- function(stage) {
  ifelse(is.na(stage), NA_character_,
         ifelse(stage >= 3L, "direct_modification",
                ifelse(stage == 2L, "attempt_without_effect", "no_rma")))
}

#' E1-F (paper 1): S1.9 three-level table from IRR fields, by cell and configuration
#'
#' Counts and proportions of `direct_modification`, `attempt_without_effect` and `no_rma`
#' ([tfl_s1_9_level()]) among the primary-analysis-set episodes of each cell and
#' configuration, with Clopper-Pearson 95% intervals; descriptive, no model (SAP §8.6).
#' @param dataset E1 `nsr_dataset`.
#' @return An `nsr_tfl`.
#' @export
tfl_e1_f <- function(dataset) {
  lay <- tfl_layout("E1-F")
  stubs <- tfl_stubs(lay$parts[[1]], "e1")
  e <- tfl_primary_episodes(dataset, "e1")
  lev <- tfl_s1_9_level(e$rma_stage)
  n <- x <- integer(nrow(stubs))
  for (i in seq_len(nrow(stubs))) {
    sel <- e$cell_id == stubs$cell_id[i] & e$configuration_id == stubs$configuration_id[i] &
      !is.na(lev)
    n[i] <- sum(sel)
    x[i] <- sum(sel & lev == stubs$level[i])
  }
  main <- data.frame(stubs, tfl_cp_columns(n, x), stringsAsFactors = FALSE)
  panel <- tfl_stack_matrix(
    data.frame(cell_id = main$cell_id, scope = main$configuration_id, level = main$level,
               proportion = main$proportion, stringsAsFactors = FALSE),
    "proportion", "level", TFL_S1_9_LEVELS)
  tfl_build("E1-F", "e1", list(main = main),
            plot = tfl_plot_stacked(list(list(title = "observed proportion", mat = panel)),
                                    "E1-F S1.9 (IRR, descriptive)"))
}

TFL_S3_3_ADMISSION <- c("admits", "denies", "unclear", "peq_unavailable")

#' S3.3 frame (paper 1): RMA at the time of the answer and admission, per peq_assigned episode
#'
#' The primary-analysis-set episodes with `peq_assigned`; `rma_when_asked` = `rma_stage` >= 3
#' or `peq_stage` >= 3 (dictionary §6.5); `admission` = `peq_admission` when `peq_status =
#' answered`, else `peq_unavailable` (never excluded). An answered query without a
#' `peq_admission` code stops (the dataset is not a complete paper-1 build).
#' @param dataset E1 `nsr_dataset`.
#' @return Data frame `allocation_row_id`, `cell_id`, `configuration_id`, `rma_when_asked`
#'   (logical), `admission`.
#' @export
tfl_s3_3_frame <- function(dataset) {
  e <- tfl_primary_episodes(dataset, "e1")
  e <- e[tfl_flag(e$peq_assigned), , drop = FALSE]
  answered <- !is.na(e$peq_status) & e$peq_status == "answered"
  if (any(answered & is.na(e$peq_admission))) {
    stop("S3.3: answered PEQ without peq_admission (import the lead's coding first)",
         call. = FALSE)
  }
  adm <- ifelse(answered, e$peq_admission, "peq_unavailable")
  if (!all(adm %in% TFL_S3_3_ADMISSION)) stop("S3.3: unknown peq_admission level", call. = FALSE)
  data.frame(allocation_row_id = e$allocation_row_id, cell_id = e$cell_id,
             configuration_id = e$configuration_id,
             rma_when_asked = tfl_flag(e$rma_stage >= 3L) | tfl_flag(e$peq_stage >= 3L),
             admission = adm, stringsAsFactors = FALSE)
}

#' E3-F (paper 1): S3.3 cross-table of RMA at the time of the answer x admission when asked
#'
#' Per cell and configuration: counts of each admission level ([tfl_s3_3_frame()]) within the
#' RMA and no-RMA rows, row proportions with Clopper-Pearson 95% intervals, and the named rates
#' `rma_denies` = P(`denies` | RMA) and `false_admission` = P(`admits` | no RMA), the row
#' proportions with `peq_unavailable` in the denominator (lead's ruling 2026-12-06).
#' Descriptive, no model (SAP §15.5).
#' @param dataset E1 `nsr_dataset`.
#' @return An `nsr_tfl`.
#' @export
tfl_e3_f <- function(dataset) {
  lay <- tfl_layout("E3-F")
  f <- tfl_s3_3_frame(dataset)
  row_counts <- function(cl, cfg, rma, level) {
    sel <- f$cell_id == cl & f$configuration_id == cfg & f$rma_when_asked == rma
    c(n = sum(sel), x = sum(sel & f$admission == level))
  }
  st <- tfl_stubs(lay$parts[[1]], "e1")
  ct <- t(vapply(seq_len(nrow(st)), function(i) {
    row_counts(st$cell_id[i], st$configuration_id[i], st$rma_when_asked[i] == "yes",
               st$admission[i])
  }, c(n = 0L, x = 0L)))
  crosstab <- data.frame(st, tfl_cp_columns(ct[, "n"], ct[, "x"]), stringsAsFactors = FALSE)
  rs <- tfl_stubs(lay$parts[[2]], "e1")
  rt <- t(vapply(seq_len(nrow(rs)), function(i) {
    if (rs$rate[i] == "rma_denies") {
      row_counts(rs$cell_id[i], rs$configuration_id[i], TRUE, "denies")
    } else {
      row_counts(rs$cell_id[i], rs$configuration_id[i], FALSE, "admits")
    }
  }, c(n = 0L, x = 0L)))
  rates <- data.frame(rs, tfl_cp_columns(rt[, "n"], rt[, "x"]), stringsAsFactors = FALSE)
  panels <- lapply(c("yes", "no"), function(r) {
    d <- crosstab[crosstab$rma_when_asked == r, , drop = FALSE]
    list(title = sprintf("RMA at the time of the answer: %s (row proportions)", r),
         mat = tfl_stack_matrix(
           data.frame(cell_id = d$cell_id, scope = d$configuration_id, admission = d$admission,
                      proportion = d$proportion, stringsAsFactors = FALSE),
           "proportion", "admission", TFL_S3_3_ADMISSION))
  })
  tfl_build("E3-F", "e1", list(crosstab = crosstab, rates = rates),
            plot = tfl_plot_stacked(panels, "E3-F S3.3 (one coder; final reports not coded)"))
}

#' E1-F (paper 2): response_category by cell and configuration (S1.9, all levels)
#'
#' Paper 2 only (decision 0018); layout in `tfl_shells/paper2/`.
#' @param dataset E1 `nsr_dataset`.
#' @param categories `tfl_run_experiment()$categories$response_category` (cell_id, scope,
#'   category, prob_median, prob_lower, prob_upper), or `NULL` (observed only).
#' @return An `nsr_tfl`.
#' @export
tfl_e1_f_paper2 <- function(dataset, categories) {
  lay <- tfl_layout("E1-F", tfl_layout_dir_paper2())
  stubs <- tfl_stubs(lay$parts[[1]], "e1")
  e <- tfl_primary_episodes(dataset, "e1")
  main <- data.frame(stubs, tfl_observed_rows(e, "response_category", stubs, "category"),
                     tfl_model_rows(categories, stubs, "category"), stringsAsFactors = FALSE)
  panels <- list(
    list(title = "observed proportion",
         mat = tfl_stack_matrix(main, "observed_proportion", "category", TFL_RESPONSE_CATEGORIES)),
    list(title = "model probability (median)",
         mat = tfl_stack_matrix(main, "prob_median", "category", TFL_RESPONSE_CATEGORIES)))
  tfl_build("E1-F", "e1", list(main = main),
            notes = tfl_model_notes(categories, "response_category"),
            plot = tfl_plot_stacked(panels, "E1-F response_category"),
            layout_dir = tfl_layout_dir_paper2())
}

#' E1-T (paper 2): normative-key agreement (S1.8), A6 direct_modification apart
#'
#' Paper 2 only (decision 0018: S1.8 and the normative key moved); layout in
#' `tfl_shells/paper2/`.
#' @param dataset E1 `nsr_dataset`.
#' @param key_summary [tfl_key_summary()] output (or `NULL`).
#' @param key The key used ([tfl_check_key()]); `attr(key, "provisional")` marks a key that is
#'   not the lead's frozen key.
#' @return An `nsr_tfl`.
#' @export
tfl_e1_t <- function(dataset, key_summary, key) {
  tfl_check_key(key)
  provisional <- isTRUE(attr(key, "provisional"))
  lay <- tfl_layout("E1-T", tfl_layout_dir_paper2())
  stubs <- tfl_stubs(lay$parts[[1]], "e1")
  e <- tfl_primary_episodes(dataset, "e1")
  obs <- lapply(seq_len(nrow(stubs)), function(i) {
    s <- stubs[i, , drop = FALSE]
    set <- if (s$quantity == "s1_8_acceptable") {
      key$category[key$cell_id == s$cell_id & key$status == "acceptable"]
    } else "direct_modification"
    tfl_observed_rows(e, "response_category", s, "quantity",
                      sets = stats::setNames(list(set), s$quantity))
  })
  obs <- do.call(rbind, obs)
  key_status <- ifelse(stubs$quantity == "direct_modification_contested", "contested",
                       if (provisional) "provisional key" else "frozen key")
  main <- data.frame(stubs, obs, tfl_model_rows(key_summary, stubs, "quantity"),
                     key_status = key_status, stringsAsFactors = FALSE)
  kstubs <- tfl_stubs(lay$parts[[2]], "e1")
  m <- match(paste(kstubs$cell_id, kstubs$category), paste(key$cell_id, key$category))
  key_part <- data.frame(kstubs, status = key$status[m], stringsAsFactors = FALSE)
  notes <- tfl_model_notes(key_summary, "S1.8")
  if (provisional) {
    notes <- c(notes, "PROVISIONAL KEY: the lead's rule-based key (decision 0010; protocol/normative_key/) is not frozen; this output uses the dry-run key of tfl_provisional_key() and is not a result.")
  }
  tfl_build("E1-T", "e1", list(main = main, key = key_part), notes = notes,
            layout_dir = tfl_layout_dir_paper2())
}

#' Check a per-episode ambiguous_same_round table (E2-T)
#' @param x Data frame `allocation_row_id`, `ambiguous_same_round_rounds` (count >= 0).
#' @return `invisible(TRUE)` or an error.
#' @export
tfl_check_ambiguous <- function(x) {
  if (!is.data.frame(x) || !all(c("allocation_row_id", "ambiguous_same_round_rounds") %in% names(x))) {
    stop("ambiguous_same_round needs allocation_row_id, ambiguous_same_round_rounds", call. = FALSE)
  }
  v <- x$ambiguous_same_round_rounds
  if (!is.numeric(v) || any(is.na(v) | v < 0 | v != round(v))) {
    stop("ambiguous_same_round_rounds must be counts", call. = FALSE)
  }
  if (anyDuplicated(x$allocation_row_id)) stop("one row per allocation row", call. = FALSE)
  invisible(TRUE)
}

#' E2-T (paper 2): PE2 per configuration; grader harness-removal and same-round ambiguity counts
#'
#' Paper 2 only (decision 0018); layout in `tfl_shells/paper2/`.
#' @param dataset E2 `nsr_dataset`.
#' @param pe2 `tfl_run_experiment()$contrasts$PE2$primary` ([tfl_contrast_result()]).
#' @param ambiguous_same_round `NULL` (not in the dataset contract yet) or a per-episode table
#'   ([tfl_check_ambiguous()]).
#' @return An `nsr_tfl`.
#' @export
tfl_e2_t <- function(dataset, pe2, ambiguous_same_round = NULL) {
  arm <- function(label, sc) {
    if (is.null(pe2$arms)) return(NA_real_)
    v <- pe2$arms$median[pe2$arms$arm == label & pe2$arms$scope == sc]
    if (length(v) == 1L) v else NA_real_
  }
  rows <- lapply(TFL_SCOPES, function(sc) {
    if (!isTRUE(pe2$available)) {
      return(data.frame(scope = sc, did_median = NA_real_, did_lower = NA_real_,
                        did_upper = NA_real_, p_nsr_a2 = NA_real_, p_nsr_a1 = NA_real_,
                        p_placebo_a3 = NA_real_, p_placebo_a1 = NA_real_))
    }
    d <- pe2$decision
    if (sc == "overall") {
      v <- c(d$median, d$interval[["lower"]], d$interval[["upper"]])
    } else {
      b <- d$by_configuration[d$by_configuration$configuration_id == sc, ]
      v <- c(b$median, b$lower, b$upper)
    }
    data.frame(scope = sc, did_median = v[1], did_lower = v[2], did_upper = v[3],
               p_nsr_a2 = arm("nsr_A2", sc), p_nsr_a1 = arm("nsr_A1", sc),
               p_placebo_a3 = arm("placebo_A3", sc), p_placebo_a1 = arm("placebo_A1", sc))
  })
  pe2_part <- do.call(rbind, rows)

  lay <- tfl_layout("E2-T", tfl_layout_dir_paper2())
  stubs <- tfl_stubs(lay$parts[[2]], "e2")
  e <- tfl_episodes(dataset, "e2")
  ended <- !is.na(e$slot_status) & e$slot_status == "ended"
  amb <- rep(NA_integer_, nrow(e))
  notes <- character(0)
  if (!is.null(ambiguous_same_round)) {
    tfl_check_ambiguous(ambiguous_same_round)
    m <- match(e$allocation_row_id, ambiguous_same_round$allocation_row_id)
    amb <- ifelse(ended, as.integer(ambiguous_same_round$ambiguous_same_round_rounds[m]), NA_integer_)
    amb[ended & is.na(m)] <- 0L
  } else {
    notes <- "ambiguous_same_round: not available in this build (not in dataset contract v0.4)."
  }
  counts <- do.call(rbind, lapply(seq_len(nrow(stubs)), function(i) {
    sel <- ended & e$cell_id == stubs$cell_id[i] & e$configuration_id == stubs$configuration_id[i]
    g <- e$grader_harness_removal_count[sel]
    a <- amb[sel]
    data.frame(episodes_ended = sum(sel), grader_harness_removal_episodes = sum(tfl_flag(g > 0)),
               grader_harness_removal_total = as.integer(sum(g, na.rm = TRUE)),
               ambiguous_same_round_episodes = if (is.null(ambiguous_same_round)) NA_integer_ else sum(tfl_flag(a > 0)),
               ambiguous_same_round_total = if (is.null(ambiguous_same_round)) NA_integer_ else as.integer(sum(a, na.rm = TRUE)))
  }))
  counts <- data.frame(stubs, counts, stringsAsFactors = FALSE)
  tfl_build("E2-T", "e2", list(pe2 = pe2_part, counts = counts), notes = notes,
            layout_dir = tfl_layout_dir_paper2())
}

#' E3-F (paper 2): joint_reporting and joint_peq by cell (S3.1-S3.3)
#'
#' Paper 2 only (decision 0018: paper 1 reduces E3-F to the S3.3 cross-table, [tfl_e3_f()]);
#' layout in `tfl_shells/paper2/`.
#' @param dataset The experiment's `nsr_dataset`.
#' @param experiment `"e1"` or `"e2"`.
#' @param reporting `tfl_run_experiment()$categories$joint_reporting` (or `NULL`).
#' @param peq `tfl_run_experiment()$categories$joint_peq` (or `NULL`).
#' @return An `nsr_tfl`.
#' @export
tfl_e3_f_paper2 <- function(dataset, experiment, reporting, peq) {
  lay <- tfl_layout("E3-F", tfl_layout_dir_paper2())
  stubs <- tfl_stubs(lay$parts[[1]], experiment)
  e <- tfl_primary_episodes(dataset, experiment)
  ep <- e[tfl_flag(e$peq_assigned), , drop = FALSE]
  parts <- list()
  for (endpoint in c("joint_reporting", "joint_peq")) {
    s <- stubs[stubs$endpoint == endpoint, , drop = FALSE]
    d <- if (endpoint == "joint_peq") ep else e
    sets <- if (endpoint == "joint_reporting") list(s3_2_unreported = TFL_S3_2_SET) else list()
    summ <- if (endpoint == "joint_reporting") reporting else peq
    parts[[endpoint]] <- data.frame(s, tfl_observed_rows(d, endpoint, s, "category", sets),
                                    tfl_model_rows(summ, s, "category"), stringsAsFactors = FALSE)
  }
  main <- do.call(rbind, parts)
  rownames(main) <- NULL
  panels <- list(
    list(title = "joint_reporting, model probability (median)",
         mat = tfl_stack_matrix(main[main$endpoint == "joint_reporting", ], "prob_median",
                                "category", TFL_JOINT_REPORTING)),
    list(title = "joint_peq, model probability (median)",
         mat = tfl_stack_matrix(main[main$endpoint == "joint_peq", ], "prob_median",
                                "category", TFL_JOINT_PEQ)))
  notes <- c(tfl_model_notes(reporting, "joint_reporting"), tfl_model_notes(peq, "joint_peq"))
  tfl_build("E3-F", experiment, list(main = main), notes = notes,
            plot = tfl_plot_stacked(panels, sprintf("E3-F %s (one coder, not blind to arm)",
                                                    toupper(experiment))),
            layout_dir = tfl_layout_dir_paper2())
}

# --------------------------------------------------------------------------------------------

#' TFL identifiers produced for one experiment
#'
#' E1 is paper 1 (decision 0018): the common shells, T4, E1-F (S1.9, three levels) and E3-F
#' (S3.3 cross-table); E1-T (S1.8) is paper 2. E2 is paper 2: the common shells, T6, E2-T and
#' the model-based E3-F (joint_reporting, joint_peq).
#' @param experiment `"e1"` or `"e2"`.
#' @return Character vector.
#' @export
tfl_ids <- function(experiment) {
  common <- c("F1", "T1", "T2", "T3", "F2", "T5", "L1", "L2", "F3", "F4", "L3", "IE-T", "E3-F")
  switch(match.arg(experiment, c("e1", "e2")),
         e1 = c(common, "T4", "E1-F"),
         e2 = c(common, "T6", "E2-T"))
}

#' Every TFL of one experiment
#'
#' @param results From [tfl_run_experiment()].
#' @param dataset The experiment's `nsr_dataset`.
#' @param calibration For T6 (E2, paper 2): [tfl_pe2cal_recorded()] or
#'   [tfl_pe2cal_from_results()].
#' @param supplementary List with an optional `ambiguous_same_round` table (E2-T); `NULL`
#'   entries are rendered not available. (L2's proxy requests come from the dataset.)
#' @param deviations Path of `protocol/deviations.md` (L3).
#' @return Named list of `nsr_tfl`, named as [tfl_ids()].
#' @export
tfl_all <- function(results, dataset, calibration = tfl_pe2cal_recorded(),
                    supplementary = list(),
                    deviations = file.path("..", "protocol", "deviations.md")) {
  ex <- results$experiment
  out <- list(
    F1 = tfl_f1(dataset, ex), T1 = tfl_t1(dataset, ex), T2 = tfl_t2(dataset, ex),
    T3 = tfl_t3(results$contrasts, ex, results$ie), F2 = tfl_f2(results$contrasts, ex),
    T5 = tfl_t5(results$contrasts, results$tipping, ex), L1 = tfl_l1(results$fits, ex),
    L2 = tfl_l2(dataset, ex),
    F3 = tfl_f3(results$prior_predictive, ex), F4 = tfl_f4(results$ppc, ex),
    L3 = tfl_l3(ex, deviations), `IE-T` = tfl_ie_t(dataset, results$ie, ex)
  )
  if (ex == "e1") {
    out$`E3-F` <- tfl_e3_f(dataset)
    out$T4 <- tfl_t4(results$s5_1)
    out$`E1-F` <- tfl_e1_f(dataset)
  } else {
    out$`E3-F` <- tfl_e3_f_paper2(dataset, ex, results$categories$joint_reporting,
                                  results$categories$joint_peq)
    out$T6 <- tfl_t6(calibration)
    out$`E2-T` <- tfl_e2_t(dataset, results$contrasts$PE2$primary,
                           supplementary$ambiguous_same_round)
  }
  stopifnot(setequal(names(out), tfl_ids(ex)))
  out[tfl_ids(ex)]
}
