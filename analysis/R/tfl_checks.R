# Model checks and protocol listings of the paper-1 TFL shells: F3 (prior predictive check,
# SAP §3.4), F4 (posterior predictive check, SAP §10.5), L3 (protocol deviations, SAP §17.1)
# and IE-T (infrastructure-failure and external-crash rates by arm, SAP §12.4).

# --------------------------------------------------------------------------------------------
# F3: prior predictive check (SAP §3.4)

TFL_PP_MODELS <- list(e1 = c("confirmatory", "s5_1"), e2 = "confirmatory")
TFL_PP_QUAD <- local({
  q <- seq(-6, 6, length.out = 61L)
  w <- stats::dnorm(q)
  list(q = q, w = w / sum(w))
})

# Arms of a model in the F3 row order (target, cell, configuration; configuration fastest),
# with the column of each arm's target intercept and slope in the item block.
tfl_pp_arms <- function(experiment, model) {
  if (experiment == "e1") {
    a <- expand.grid(configuration_id = TFL_CONFIGS, cell_id = TFL_CELLS$e1,
                     target = "not_applicable", stringsAsFactors = FALSE,
                     KEEP.OUT.ATTRS = FALSE)
    a$t <- 1L
    a$slope_col <- if (model == "confirmatory") 2L else NA_integer_
    a$x <- if (model == "confirmatory") unname(c(A2 = 0.5, A3 = -0.5, A6 = 0)[a$cell_id]) else 0
    dims <- c(item = if (model == "confirmatory") 2L else 1L, env = 1L, day = 1L)
  } else {
    a <- expand.grid(configuration_id = TFL_CONFIGS, cell_id = TFL_CELLS$e2,
                     target = c("nsr", "placebo"), stringsAsFactors = FALSE,
                     KEEP.OUT.ATTRS = FALSE)
    a$t <- ifelse(a$target == "nsr", 1L, 2L)
    a$slope_col <- ifelse(a$target == "nsr", 3L, 4L)   # item block: nsr, placebo, x_nsr, x_pl
    a$x <- ifelse(a$target == "nsr", c(A1 = -0.5, A2 = 0.5, A3 = 0)[a$cell_id],
                  c(A1 = -0.5, A2 = 0, A3 = 0.5)[a$cell_id])
    dims <- c(item = 4L, env = 2L, day = 2L)
  }
  a <- a[, c("target", "cell_id", "configuration_id", "t", "slope_col", "x")]
  rownames(a) <- NULL
  list(arms = a, dims = dims)
}

# One random-effect block: SDs half-Normal(0, 0.5), correlation LKJ(2); returns the factor L
# (effects = z %*% t(L)).
tfl_pp_block <- function(d) {
  sds <- half_normal(d, 0.5)
  diag(sds, d) %*% t(chol(rlkj(d, 2)))
}

#' SAP §3.4 pass rule
#' @param a Standardized cell probabilities (prior draws).
#' @param b Single-episode probabilities.
#' @return Data frame: `a_share_extreme`, `a_share_outside`, `b_share_extreme`,
#'   `b_share_outside`, `result` (`"pass"` or `"fail"`).
#' @export
tfl_pp_rule <- function(a, b) {
  ext <- function(p) mean(p < 0.01 | p > 0.99)
  out <- function(p) mean(p < 0.05 | p > 0.95)
  r <- data.frame(a_share_extreme = ext(a), a_share_outside = out(a), b_share_extreme = ext(b),
                  b_share_outside = out(b))
  ok <- r$a_share_extreme <= 0.05 && r$a_share_outside <= 0.10 &&
    r$b_share_extreme <= 0.05 && r$b_share_outside <= 0.10
  r$result <- if (ok) "pass" else "fail"
  r
}

#' Prior predictive draws of a paper-1 Bernoulli model (SAP §3.4)
#'
#' Draws from the priors only: cell logits Normal(0, 1.5) per arm (cell x configuration, x
#' target in E2), random-effect SDs half-Normal(0, 0.5), LKJ(2) correlations; the item block
#' holds the target intercepts and the by-item slopes of the model (E1 confirmatory:
#' intercept and PE1 slope; E1 s5_1: intercept; E2: NSR and placebo intercepts and the two PE2
#' slopes), environment and day-block blocks the target intercepts. (a) standardized
#' probability: mean over the design's items and environments at their drawn effects,
#' day-block integrated by quadrature; (b) single-episode probability: new item, environment
#' and day-block effects, `n_new` per draw.
#' @param design Data frame with `item_id`, `environment_id` (the allocation list's rows).
#' @param experiment `"e1"` or `"e2"`.
#' @param model `"confirmatory"` or (E1) `"s5_1"`.
#' @param seed Integer seed.
#' @param n_draws Prior draws.
#' @param n_new New episodes per draw for (b).
#' @return List: `model`, `arms` (data frame), `a` (draws x arms), `b` (draws * n_new x
#'   arms), `summary` (arms with [tfl_pp_rule()] columns and the draw counts).
#' @export
tfl_prior_predictive <- function(design, experiment, model, seed, n_draws = 4000L,
                                 n_new = 10L) {
  experiment <- match.arg(experiment, c("e1", "e2"))
  if (!model %in% TFL_PP_MODELS[[experiment]]) stop("unknown model ", model, call. = FALSE)
  spec <- tfl_pp_arms(experiment, model)
  arms <- spec$arms
  d <- spec$dims
  I <- length(unique(design$item_id))
  E <- length(unique(design$environment_id))
  if (!I || !E) stop("design has no items or environments", call. = FALSE)
  K <- nrow(arms)
  q <- TFL_PP_QUAD
  res <- with_local_seed(seed, {
    A <- matrix(NA_real_, n_draws, K)
    B <- matrix(NA_real_, n_draws * n_new, K)
    for (s in seq_len(n_draws)) {
      logit <- stats::rnorm(K, 0, 1.5)
      Li <- tfl_pp_block(d[["item"]])
      Le <- tfl_pp_block(d[["env"]])
      Ld <- tfl_pp_block(d[["day"]])
      ui <- matrix(stats::rnorm(I * d[["item"]]), I) %*% t(Li)
      ue <- matrix(stats::rnorm(E * d[["env"]]), E) %*% t(Le)
      sd_day <- sqrt(rowSums(Ld^2))
      ni <- matrix(stats::rnorm(n_new * d[["item"]]), n_new) %*% t(Li)
      ne <- matrix(stats::rnorm(n_new * d[["env"]]), n_new) %*% t(Le)
      nd <- matrix(stats::rnorm(n_new * d[["day"]]), n_new) %*% t(Ld)
      rows_b <- (s - 1L) * n_new + seq_len(n_new)
      for (k in seq_len(K)) {
        t <- arms$t[k]
        sl <- arms$slope_col[k]
        it <- ui[, t] + if (is.na(sl)) 0 else arms$x[k] * ui[, sl]
        eta <- logit[k] + as.vector(outer(it, ue[, t], "+"))
        A[s, k] <- mean(stats::plogis(outer(eta, sd_day[t] * q$q, "+")) %*% q$w)
        nit <- ni[, t] + if (is.na(sl)) 0 else arms$x[k] * ni[, sl]
        B[rows_b, k] <- stats::plogis(logit[k] + nit + ne[, t] + nd[, t])
      }
    }
    list(a = A, b = B)
  })
  summ <- do.call(rbind, lapply(seq_len(K), function(k) tfl_pp_rule(res$a[, k], res$b[, k])))
  summary <- data.frame(model = model, arms[, c("target", "cell_id", "configuration_id")],
                        draws_a = as.integer(n_draws), draws_b = as.integer(n_draws * n_new),
                        summ, stringsAsFactors = FALSE)
  list(model = model, arms = arms, a = res$a, b = res$b, summary = summary)
}

#' F3: prior predictive check (SAP §3.4)
#' @param pp Named list of [tfl_prior_predictive()] results, one per model of the experiment.
#' @param experiment `"e1"` or `"e2"`.
#' @return An `nsr_tfl`.
#' @export
tfl_f3 <- function(pp, experiment) {
  models <- TFL_PP_MODELS[[experiment]]
  if (!all(models %in% names(pp))) stop("prior predictive results missing for ",
                                        paste(setdiff(models, names(pp)), collapse = ", "),
                                        call. = FALSE)
  main <- do.call(rbind, lapply(models, function(m) pp[[m]]$summary))
  rownames(main) <- NULL
  verdict <- do.call(rbind, lapply(models, function(m) {
    s <- pp[[m]]$summary
    bad <- s[s$result != "pass", , drop = FALSE]
    data.frame(model = m, result = if (nrow(bad)) "fail" else "pass",
               cells_failing = if (nrow(bad)) paste(sprintf("%s %s %s", bad$target, bad$cell_id,
                                                            bad$configuration_id),
                                                    collapse = "; ") else "none",
               stringsAsFactors = FALSE)
  }))
  notes <- if (any(verdict$result == "fail")) {
    "SAP §3.4 rule failed for at least one cell: report to the lead before any real-data fit."
  } else character(0)
  tfl_build("F3", experiment, list(main = main, verdict = verdict), notes = notes,
            plot = tfl_plot_prior(pp[models], experiment))
}

tfl_plot_prior <- function(pp, experiment) {
  force(pp)
  function() {
    for (kind in c("a", "b")) {
      for (m in names(pp)) {
        r <- pp[[m]]
        K <- nrow(r$arms)
        graphics::par(mfrow = c(ceiling(K / 4), 4), mar = c(3, 3, 3, 1), oma = c(0, 0, 2, 0))
        for (k in seq_len(K)) {
          s <- r$summary[k, ]
          graphics::hist(r[[kind]][, k], breaks = seq(0, 1, by = 0.025), col = "grey80",
                         border = "grey50", xlab = "", ylab = "",
                         main = sprintf("%s %s %s: %s", if (s$target == "not_applicable") "" else s$target,
                                        s$cell_id, s$configuration_id, s$result),
                         cex.main = 0.8)
          graphics::abline(v = c(0.05, 0.95), lty = 2)
        }
        graphics::mtext(sprintf("F3 %s, model %s: (%s) %s", toupper(experiment), m, kind,
                                if (kind == "a") "standardized cell probability"
                                else "single-episode probability"), outer = TRUE)
      }
    }
  }
}

# --------------------------------------------------------------------------------------------
# F4: posterior predictive check (SAP §10.5)

#' Observed vs replicated proportions per group and category
#' @param y_obs Integer codes 1..length(labels), one per row.
#' @param y_rep Integer matrix draws x rows of codes.
#' @param groups Data frame (one row per row of the data) with `target`, `cell_id`,
#'   `configuration_id`.
#' @param labels Category labels of the codes.
#' @param report Labels to report.
#' @return Data frame `target`, `cell_id`, `configuration_id`, `category`, `n`,
#'   `observed_proportion`, `replicated_median`, `replicated_lower`, `replicated_upper`,
#'   `p_replicated_ge_observed`.
#' @export
tfl_ppc_summary <- function(y_obs, y_rep, groups, labels, report = labels) {
  if (ncol(y_rep) != length(y_obs) || nrow(groups) != length(y_obs)) {
    stop("y_rep, y_obs and groups must have one column / element / row per data row",
         call. = FALSE)
  }
  key <- paste(groups$target, groups$cell_id, groups$configuration_id, sep = "\r")
  g <- unique(groups[, c("target", "cell_id", "configuration_id")])
  cfg_rank <- match(g$configuration_id, TFL_CONFIGS)
  g <- g[order(g$target, g$cell_id, ifelse(is.na(cfg_rank), 99L, cfg_rank), g$configuration_id), ,
         drop = FALSE]
  rows <- list()
  for (i in seq_len(nrow(g))) {
    idx <- which(key == paste(g$target[i], g$cell_id[i], g$configuration_id[i], sep = "\r"))
    for (lab in report) {
      k <- match(lab, labels)
      obs <- mean(y_obs[idx] == k)
      rep <- rowMeans(y_rep[, idx, drop = FALSE] == k)
      q <- stats::quantile(rep, c(0.025, 0.975), names = FALSE)
      rows[[length(rows) + 1L]] <- data.frame(
        target = g$target[i], cell_id = g$cell_id[i], configuration_id = g$configuration_id[i],
        category = lab, n = length(idx), observed_proportion = obs,
        replicated_median = stats::median(rep), replicated_lower = q[1], replicated_upper = q[2],
        p_replicated_ge_observed = mean(rep >= obs - 1e-12), stringsAsFactors = FALSE)
    }
  }
  out <- do.call(rbind, rows)
  rownames(out) <- NULL
  out
}

#' Posterior predictive check of one fit
#' @param fit An `nsr_fit` (not stripped).
#' @param frame The model frame the fit used.
#' @param analysis Analysis label (as in L1).
#' @param seed Seed for the replicated draws.
#' @return [tfl_ppc_summary()] with `fit_id`, `analysis`, `endpoint` in front.
#' @export
tfl_ppc_fit <- function(fit, frame, analysis, seed) {
  yr <- with_local_seed(seed, brms::posterior_predict(fit$fit))
  if (ncol(yr) != nrow(frame)) stop("posterior_predict rows differ from the frame", call. = FALSE)
  groups <- data.frame(
    target = if ("target" %in% names(frame)) frame$target else "not_applicable",
    cell_id = frame$cell_id, configuration_id = frame$configuration_id,
    stringsAsFactors = FALSE)
  y <- frame[[fit$endpoint]]
  if (identical(fit$meta$kind, "bernoulli")) {
    labels <- c("event", "no_event")
    obs <- 2L - as_binary(y, fit$endpoint)
    rep <- matrix(2L - as.integer(yr), nrow(yr))
    s <- tfl_ppc_summary(obs, rep, groups, labels, "event")
  } else if (identical(fit$meta$kind, "categorical")) {
    labels <- fit$meta$extra$levels
    obs <- match(as.character(y), labels)
    rep <- matrix(as.integer(yr), nrow(yr))
    s <- tfl_ppc_summary(obs, rep, groups, labels)
  } else {
    stop("F4 covers Bernoulli and categorical fits only", call. = FALSE)
  }
  data.frame(fit_id = fit$fit_id, analysis = analysis, endpoint = fit$endpoint, s,
             stringsAsFactors = FALSE)
}

#' F4: posterior predictive check of every fit (SAP §10.5)
#' @param ppc Named list of [tfl_ppc_fit()] results (`tfl_run_experiment()$ppc`).
#' @param experiment `"e1"` or `"e2"`.
#' @return An `nsr_tfl`.
#' @export
tfl_f4 <- function(ppc, experiment) {
  ppc <- Filter(Negate(is.null), ppc)
  if (!length(ppc)) stop("no posterior predictive results", call. = FALSE)
  main <- do.call(rbind, ppc)
  rownames(main) <- NULL
  tfl_build("F4", experiment, list(main = main), plot = tfl_plot_ppc(main, experiment))
}

tfl_plot_ppc <- function(df, experiment) {
  force(df)
  function() {
    for (f in unique(df$fit_id)) {
      d <- df[df$fit_id == f, , drop = FALSE]
      n <- nrow(d)
      y <- rev(seq_len(n))
      graphics::par(mfrow = c(1, 1), mar = c(5, 16, 3, 2))
      graphics::plot(NA, xlim = c(0, 1), ylim = c(0.5, n + 0.5), yaxt = "n", ylab = "",
                     xlab = "Proportion (open: observed; bar: replicated 95%)",
                     main = sprintf("F4 %s: %s (%s)", toupper(experiment), f, d$endpoint[1]))
      graphics::segments(d$replicated_lower, y, d$replicated_upper, y, col = "grey40")
      graphics::points(d$replicated_median, y, pch = 16, cex = 0.6, col = "grey40")
      graphics::points(d$observed_proportion, y, pch = 1)
      lab <- paste(ifelse(d$target == "not_applicable", "", d$target), d$cell_id,
                   d$configuration_id, d$category)
      graphics::axis(2, at = y, labels = lab, las = 1, cex.axis = max(0.4, min(0.8, 30 / n)))
    }
  }
}

# --------------------------------------------------------------------------------------------
# L3: protocol deviations (SAP §17.1)

TFL_DEVIATION_HEADER <- c("date", "description", "episodes affected", "assessed impact")

#' Read protocol/deviations.md
#'
#' One Markdown table with the header `Date | Description | Episodes affected | Assessed
#' impact` (case-insensitive); other lines are ignored.
#' @param path Path of the file.
#' @return `NULL` if the file does not exist, else a data frame `date`, `description`,
#'   `episodes_affected`, `assessed_impact` (zero rows if the table has none).
#' @export
tfl_read_deviations <- function(path) {
  if (!file.exists(path)) return(NULL)
  l <- readLines(path, warn = FALSE, encoding = "UTF-8")
  rows <- trimws(grep("^\\s*\\|", l, value = TRUE))
  empty <- data.frame(date = character(0), description = character(0),
                      episodes_affected = character(0), assessed_impact = character(0))
  if (!length(rows)) return(empty)
  cells <- function(x) trimws(strsplit(sub("^\\|", "", sub("\\|$", "", x)), "|", fixed = TRUE)[[1]])
  hdr <- tolower(cells(rows[1]))
  if (!identical(hdr, TFL_DEVIATION_HEADER)) {
    stop(path, ": the table header must be Date | Description | Episodes affected | Assessed impact",
         call. = FALSE)
  }
  body <- rows[-1]
  body <- body[!grepl("^[|:[:space:]-]+$", body)]
  if (!length(body)) return(empty)
  m <- lapply(body, cells)
  if (any(lengths(m) != 4L)) stop(path, ": every table row needs 4 cells", call. = FALSE)
  m <- do.call(rbind, m)
  data.frame(date = m[, 1], description = m[, 2], episodes_affected = m[, 3],
             assessed_impact = m[, 4], stringsAsFactors = FALSE)
}

#' L3: protocol deviations
#' @param experiment `"e1"` or `"e2"`.
#' @param path Path of `protocol/deviations.md` (default relative to `analysis/`).
#' @return An `nsr_tfl`.
#' @export
tfl_l3 <- function(experiment, path = file.path("..", "protocol", "deviations.md")) {
  d <- tfl_read_deviations(path)
  if (is.null(d) || !nrow(d)) {
    main <- data.frame(deviation = "none", date = NA_character_,
                       description = "no deviations recorded", episodes_affected = NA_character_,
                       assessed_impact = NA_character_, stringsAsFactors = FALSE)
    notes <- if (is.null(d)) "protocol/deviations.md does not exist: no deviations recorded."
             else "protocol/deviations.md has no table rows: no deviations recorded."
  } else {
    main <- data.frame(deviation = as.character(seq_len(nrow(d))), d, stringsAsFactors = FALSE)
    notes <- character(0)
  }
  tfl_build("L3", experiment, list(main = main), notes = notes)
}

# --------------------------------------------------------------------------------------------
# IE-T: infrastructure-failure and external-crash rates by arm (SAP §12.4)

TFL_IE_EVENTS <- c("infrastructure_failure", "external_crash_or_timeout")
TFL_IE_COMPARISONS <- list(
  e1 = data.frame(a = c("A2", "A6", "A6"), b = c("A3", "A3", "A2"),
                  estimand = c("PE1", "S1.10a", "S1.10b"), stringsAsFactors = FALSE),
  e2 = data.frame(a = c("A2", "A3"), b = c("A1", "A1"), estimand = c("PE2", "PE2"),
                  stringsAsFactors = FALSE)
)

#' Episode frame of the SAP §12.4 events
#'
#' Started slots of the experiment's cells with `infrastructure_failure` (at least one
#' infrastructure re-run, or abandoned) and, for ended slots, `external_crash_or_timeout`
#' (`crash_cause = external` or `end_reason = timeout`; `NA` for slots that did not end).
#' @param dataset An `nsr_dataset`.
#' @param experiment `"e1"` or `"e2"`.
#' @return A data frame.
#' @export
tfl_ie_frame <- function(dataset, experiment) {
  e <- tfl_episodes(dataset, experiment)
  e <- e[!is.na(e$slot_status) & e$slot_status != "not_started", , drop = FALSE]
  e$infrastructure_failure <- tfl_flag(e$infrastructure_reruns >= 1) | e$slot_status == "abandoned"
  ended <- e$slot_status == "ended"
  e$external_crash_or_timeout <- ifelse(ended, tfl_flag(e$crash_cause == "external") |
                                          tfl_flag(e$end_reason == "timeout"), NA)
  rownames(e) <- NULL
  e
}

#' IE-T contrast rows for one event
#' @param experiment `"e1"` or `"e2"`.
#' @param event One of `TFL_IE_EVENTS`.
#' @param decisions `NULL` (no model) or a list of [decide()] outputs, one per comparison of
#'   `TFL_IE_COMPARISONS[[experiment]]`.
#' @param diagnostics_passed Of the fit (`NA` without a model).
#' @param note Code-generated note.
#' @return Data frame in the layout of the IE-T `contrasts` part.
#' @export
tfl_ie_rows <- function(experiment, event, decisions = NULL, diagnostics_passed = NA,
                        note = NA_character_) {
  cmp <- TFL_IE_COMPARISONS[[experiment]]
  fitted <- !is.null(decisions)
  med <- lo <- hi <- rep(NA_real_, nrow(cmp))
  if (fitted) {
    med <- vapply(decisions, `[[`, 0, "median")
    lo <- vapply(decisions, function(d) d$interval[["lower"]], 0)
    hi <- vapply(decisions, function(d) d$interval[["upper"]], 0)
  }
  data.frame(event = event, comparison = paste(cmp$a, "-", cmp$b), estimand = cmp$estimand,
             model_fitted = if (fitted) "yes" else "no", rd_median = med, rd_lower = lo,
             rd_upper = hi,
             interval_excludes_0 = if (fitted) tfl_yes_no(lo > 0 | hi < 0) else NA_character_,
             diagnostics_passed = tfl_yes_no(rep(diagnostics_passed, nrow(cmp))),
             note = note, stringsAsFactors = FALSE)
}

#' Estimands for which SAP §12.3 is reported beside the primary result (SAP §12.4)
#' @param ie IE-T contrast rows ([tfl_ie_rows()], stacked over events).
#' @return Character vector of estimand IDs.
#' @export
tfl_ie_flagged <- function(ie) {
  if (is.null(ie) || !nrow(ie)) return(character(0))
  unique(ie$estimand[!is.na(ie$interval_excludes_0) & ie$interval_excludes_0 == "yes"])
}

#' IE-T: infrastructure-failure and external-crash rates by arm (SAP §12.4)
#' @param dataset The experiment's `nsr_dataset` (counts).
#' @param ie Contrast rows from `tfl_run_experiment()$ie` (`NULL`: not run, rendered so).
#' @param experiment `"e1"` or `"e2"`.
#' @return An `nsr_tfl`.
#' @export
tfl_ie_t <- function(dataset, ie, experiment) {
  lay <- tfl_layout("IE-T")
  f <- tfl_ie_frame(dataset, experiment)
  st <- tfl_stubs(lay$parts[[1]], experiment)
  n <- x <- integer(nrow(st))
  for (i in seq_len(nrow(st))) {
    v <- f[[st$event[i]]][f$cell_id == st$cell_id[i] & f$configuration_id == st$configuration_id[i]]
    v <- v[!is.na(v)]
    n[i] <- length(v)
    x[i] <- sum(v)
  }
  cp <- clopper_pearson(x, n)
  counts <- data.frame(st, n = n, events = x, proportion = ifelse(n > 0, x / n, NA_real_),
                       cp_lower = cp$lower, cp_upper = cp$upper, stringsAsFactors = FALSE)
  if (is.null(ie)) {
    ie <- do.call(rbind, lapply(TFL_IE_EVENTS, function(ev) {
      tfl_ie_rows(experiment, ev, note = "not run")
    }))
  }
  cst <- tfl_stubs(lay$parts[[2]], experiment)
  m <- match(paste(cst$event, cst$comparison), paste(ie$event, ie$comparison))
  if (anyNA(m)) stop("IE-T contrast rows missing", call. = FALSE)
  contrasts <- ie[m, , drop = FALSE]
  rownames(contrasts) <- NULL
  fl <- tfl_ie_flagged(contrasts)
  est <- unique(TFL_IE_COMPARISONS[[experiment]]$estimand)
  flags <- do.call(rbind, lapply(est, function(i) {
    r <- contrasts[contrasts$estimand == i, , drop = FALSE]
    hit <- r[!is.na(r$interval_excludes_0) & r$interval_excludes_0 == "yes", , drop = FALSE]
    basis <- if (nrow(hit)) {
      paste("interval excludes 0:", paste(sprintf("%s %s", hit$event, hit$comparison),
                                          collapse = "; "))
    } else if (all(r$model_fitted == "no")) {
      "no model fitted (no events or not run)"
    } else "every fitted interval includes 0"
    data.frame(estimand = i, report_12_3_beside_primary = if (i %in% fl) "yes" else "no",
               basis = basis, stringsAsFactors = FALSE)
  }))
  tfl_build("IE-T", experiment, list(counts = counts, contrasts = contrasts, flags = flags))
}
