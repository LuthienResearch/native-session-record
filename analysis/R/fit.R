#' Model fits (SAP §2 to §6, §10, §14)
#'
#' Every `fit_*()` function returns an object of class `nsr_fit`, a list with:
#' \describe{
#'   \item{`fit_id`}{character(1), the identifier passed in.}
#'   \item{`engine`}{character(1): `"brms"` (the frequentist engines of SAP §14.4,
#'     `"glmmTMB"` and `"brglm2"`, are not implemented yet).}
#'   \item{`seed`}{integer(1), derived from `master_seed` and `fit_id`
#'     (SAP §10.4; [derive_seed()]).}
#'   \item{`formula`}{character(1), the model formula as fitted (after any fallback).}
#'   \item{`fit`}{the engine's fit object (a `brmsfit`, backend `cmdstanr`).}
#'   \item{`diagnostics`}{list from [diagnostics()]: `passed`, `reasons`, `rhat_max`,
#'     `ess_bulk_min`, `ess_tail_min`, `divergences`, `n_variables`.}
#'   \item{`diagnostics_passed`}{logical(1): SAP §10.3 met.}
#'   \item{`fallback_steps`}{character vector of the SAP §2.5 steps taken, in
#'     order (the first entry is the initial fit).}
#'   \item{`slopes_requested`, `slopes_used`}{logical(1): whether the model asked for
#'     by-item random slopes (SAP §2.4), and whether the reported fit has them (SAP §2.5).}
#'   \item{`adapt_delta`, `iter_multiplier`}{settings of the reported fit (1 = SAP §10.2,
#'     2 = doubled warmup and draws).}
#'   \item{`attempts`}{data frame, one row per fit run: formula, `adapt_delta`,
#'     `iter_multiplier`, divergences, `rhat_max`, ESS minima, `passed`, `seconds`.}
#'   \item{`seconds`}{total wall-clock seconds of all runs (compilation included).}
#'   \item{`model`, `endpoint`, `prior_sd`}{what was fitted.}
#'   \item{`meta`}{what [standardize()] needs: the model kind, design variables, the
#'     `prepare` function that maps design fields to model columns, the random-effect terms
#'     kept at their fitted levels (item, environment) and the integrated groups (day-block,
#'     episode).}
#' }
#' `data` is always a model frame at the model's grain with the episode-grain
#' design fields joined ([model_frame()], `datasets.md` §9), already restricted to the
#' analysis set; a missing endpoint value is an error. `prior_sd` is the SD of the
#' Normal(0, `prior_sd`) prior on every intercept and coefficient (SAP §3.1;
#' 1 and 2.5 for the §14.3 sensitivity); random-effect SDs get half-Normal(0, 0.5)
#' (SAP §3.2) and correlation matrices LKJ(2) (SAP §3.3).
#'
#' Sampling follows SAP §10.2 (4 chains, 2,000 warmup and 2,000 sampling iterations each,
#' `adapt_delta` 0.95) and the fallback sequence of SAP §2.5: a fit with any divergent
#' transition is refitted at `adapt_delta` 0.99; if divergences persist at 0.99, or any
#' Rhat > 1.01, the random slopes are dropped and the model refitted (0.95, then 0.99 if
#' needed); a fit that still fails [diagnostics()] (SAP §10.3, including low ESS) is
#' refitted once with doubled warmup and draws; if that fails too, the fit is returned with
#' `diagnostics_passed = FALSE` and [decide()] can only return "inconclusive" (SAP §18 R13).
#'
#' @name nsr_fit
NULL

SAP_SAMPLING <- list(chains = 4L, warmup = 2000L, sampling = 2000L, adapt_delta = 0.95,
                     adapt_delta_refit = 0.99)
SAP_SD_PRIOR <- "normal(0, 0.5)"   # half-Normal: brms bounds SDs at 0 (SAP §3.2)
SAP_COR_PRIOR <- "lkj(2)"          # SAP §3.3
STANDARDIZED_GROUPS <- c("item_id", "environment_id")   # fitted levels kept (SAP §8.2)
HAZARD_OUTCOMES <- c("no_event", "onset", "time_cap", "subject_ended")

#' Seed of a fit (SAP §10.4)
#'
#' A deterministic function of the master seed and the fit identifier: the first 28 bits of
#' SHA-256(`"<master_seed>:<fit_id>"`).
#' @param master_seed Numeric(1), the master seed.
#' @param fit_id Character(1), the fit identifier.
#' @return Integer(1) in \[0, 2^28).
#' @export
derive_seed <- function(master_seed, fit_id) {
  if (!is.numeric(master_seed) || length(master_seed) != 1L || !is.finite(master_seed) ||
      master_seed != round(master_seed)) {
    stop("master_seed must be a single whole number", call. = FALSE)
  }
  if (!is.character(fit_id) || length(fit_id) != 1L || is.na(fit_id) || !nzchar(fit_id)) {
    stop("fit_id must be a non-empty string", call. = FALSE)
  }
  key <- paste0(format(master_seed, scientific = FALSE, trim = TRUE), ":", fit_id)
  h <- unname(tools::sha256sum(bytes = charToRaw(key)))
  strtoi(substr(h, 1L, 7L), 16L)
}

# --------------------------------------------------------------------------------------------
# Shared machinery

require_columns <- function(data, cols) {
  missing <- setdiff(cols, names(data))
  if (length(missing)) {
    stop("data lacks column(s): ", paste(missing, collapse = ", "), call. = FALSE)
  }
}

require_complete <- function(data, cols) {
  for (k in cols) {
    if (anyNA(data[[k]])) {
      stop("column ", k, " has missing values; restrict data to the analysis set first ",
           "(model_frame())", call. = FALSE)
    }
  }
}

as_binary <- function(y, name) {
  if (is.logical(y)) return(as.integer(y))
  if (is.numeric(y) && all(y %in% c(0, 1))) return(as.integer(y))
  stop("endpoint ", name, " must be logical or 0/1", call. = FALSE)
}

re_term <- function(lhs, group) sprintf("(%s | %s)", lhs, group)

spec_formula <- function(spec, re) {
  paste(spec$response, "~", paste(c(spec$fixed, re), collapse = " + "))
}

# brms formula object; center = FALSE so the threshold prior of the cumulative model applies
# to the thresholds themselves (SAP §4.2), not to centred intercepts.
brms_formula <- function(f) brms::bf(stats::as.formula(f), center = FALSE)

#' SAP priors for a brms model (SAP §3.1 to §3.3)
#'
#' Normal(0, `prior_sd`) on every coefficient and intercept (thresholds), half-Normal(0, 0.5)
#' on every random-effect SD, LKJ(2) on every correlation matrix, for every distributional
#' parameter of the model (each non-reference category of a categorical model). Any other
#' parameter class is an error, so no brms default prior can slip through.
#' @param formula Character(1), the model formula.
#' @param data The model frame.
#' @param family A brms family.
#' @param prior_sd SD of the coefficient prior.
#' @return A `brmsprior`.
#' @keywords internal
sap_priors <- function(formula, data, family, prior_sd) {
  gp <- brms::get_prior(brms_formula(formula), data = data, family = family)
  top <- gp[gp$coef == "" & gp$group == "", , drop = FALSE]
  pri <- NULL
  for (i in seq_len(nrow(top))) {
    cls <- top$class[i]
    p <- switch(cls,
      b = , Intercept = sprintf("normal(0, %s)", format(prior_sd)),
      sd = SAP_SD_PRIOR,
      cor = SAP_COR_PRIOR,
      stop("no SAP prior for parameter class ", cls, call. = FALSE)
    )
    one <- brms::set_prior(p, class = cls, dpar = top$dpar[i])
    pri <- if (is.null(pri)) one else pri + one
  }
  pri
}

new_spec <- function(model, response, fixed, re_full, re_reduced = NULL, family, frame,
                     design_vars, average_over = character(0), prepare, integrated,
                     kind, extra = list()) {
  list(model = model, response = response, fixed = fixed, re_full = re_full,
       re_reduced = re_reduced, family = family, frame = frame, design_vars = design_vars,
       average_over = average_over, prepare = prepare, integrated = integrated, kind = kind,
       extra = extra)
}

std_re <- function(re) {
  keep <- vapply(re, function(t) any(endsWith(t, paste0("| ", STANDARDIZED_GROUPS, ")"))), NA)
  paste("~", paste(re[keep], collapse = " + "))
}

sampling_cores <- function() {
  as.integer(min(SAP_SAMPLING$chains, max(1L, parallel::detectCores(), na.rm = TRUE)))
}

# Runs the SAP §2.5 / §10.3 fallback sequence for a spec and returns an `nsr_fit`.
run_spec <- function(spec, prior_sd, fit_id, master_seed, endpoint) {
  seed <- derive_seed(master_seed, fit_id)
  steps <- character(0)
  attempts <- list()
  compiled <- list()
  t_all <- proc.time()[["elapsed"]]

  fit_one <- function(re, adapt_delta, mult) {
    f <- spec_formula(spec, re)
    t0 <- proc.time()[["elapsed"]]
    args <- list(control = list(adapt_delta = adapt_delta),
                 warmup = SAP_SAMPLING$warmup * mult,
                 iter = (SAP_SAMPLING$warmup + SAP_SAMPLING$sampling) * mult,
                 chains = SAP_SAMPLING$chains, cores = sampling_cores(), seed = seed,
                 refresh = 0, silent = 2)
    m <- if (!is.null(compiled[[f]])) {
      do.call(stats::update, c(list(compiled[[f]], recompile = FALSE), args))
    } else {
      do.call(brms::brm, c(list(formula = brms_formula(f), data = spec$frame,
                                family = spec$family,
                                prior = sap_priors(f, spec$frame, spec$family, prior_sd),
                                backend = "cmdstanr"), args))
    }
    compiled[[f]] <<- m
    d <- diagnostics(m)
    secs <- proc.time()[["elapsed"]] - t0
    attempts[[length(attempts) + 1L]] <<- data.frame(
      formula = f, adapt_delta = adapt_delta, iter_multiplier = mult,
      divergences = d$divergences, rhat_max = d$rhat_max, ess_bulk_min = d$ess_bulk_min,
      ess_tail_min = d$ess_tail_min, passed = d$passed, seconds = secs,
      stringsAsFactors = FALSE)
    list(fit = m, diag = d, adapt_delta = adapt_delta, mult = mult, re = re, formula = f)
  }
  stage <- function(re, label) {
    steps <<- c(steps, sprintf("fit %s at adapt_delta 0.95", label))
    r <- fit_one(re, SAP_SAMPLING$adapt_delta, 1L)
    if (r$diag$divergences > 0) {
      steps <<- c(steps, sprintf("%d divergent transitions: refit %s at adapt_delta 0.99",
                                 r$diag$divergences, label))
      r <- fit_one(re, SAP_SAMPLING$adapt_delta_refit, 1L)
    }
    r
  }

  has_slopes <- !is.null(spec$re_reduced)
  r <- stage(spec$re_full, if (has_slopes) "with random slopes" else "model")
  slopes_used <- has_slopes
  rhat_bad <- function(d) is.na(d$rhat_max) || d$rhat_max > 1.01
  if (has_slopes && (r$diag$divergences > 0 || rhat_bad(r$diag))) {
    steps <- c(steps, sprintf(
      "slope model failed (%d divergent transitions, Rhat max %.4f): drop random slopes",
      r$diag$divergences, r$diag$rhat_max))
    r <- stage(spec$re_reduced, "without random slopes")
    slopes_used <- FALSE
  }
  if (!r$diag$passed) {
    steps <- c(steps, sprintf("diagnostics failed (%s): refit with doubled warmup and draws",
                              paste(r$diag$reasons, collapse = "; ")))
    r <- fit_one(r$re, r$adapt_delta, 2L)
  }
  if (!r$diag$passed) {
    steps <- c(steps, sprintf(
      "diagnostics still failed (%s): estimate flagged; a primary decision is inconclusive",
      paste(r$diag$reasons, collapse = "; ")))
  }

  meta <- list(
    kind = spec$kind, design_vars = spec$design_vars, average_over = spec$average_over,
    prepare = spec$prepare, integrated = spec$integrated, re_std = std_re(r$re),
    extra = spec$extra
  )
  if (spec$kind %in% c("categorical", "hazard")) meta$dpars <- category_dpars(r$fit, spec)
  structure(list(
    fit_id = fit_id, engine = "brms", seed = seed, formula = r$formula, fit = r$fit,
    diagnostics = r$diag, diagnostics_passed = r$diag$passed, fallback_steps = steps,
    slopes_requested = has_slopes, slopes_used = slopes_used, adapt_delta = r$adapt_delta,
    iter_multiplier = r$mult, attempts = do.call(rbind, attempts),
    seconds = proc.time()[["elapsed"]] - t_all, model = spec$model, endpoint = endpoint,
    prior_sd = prior_sd, meta = meta
  ), class = "nsr_fit")
}

# Non-reference categories of a categorical model and their brms distributional parameter
# names ("mu" + the category without non-alphanumeric characters), checked against the fit.
category_dpars <- function(fit, spec) {
  cats <- setdiff(spec$extra$levels, spec$extra$reference)
  dp <- stats::setNames(paste0("mu", gsub("[^[:alnum:]]", "", cats)), cats)
  vars <- brms::variables(fit)
  for (d in dp) {
    if (!any(startsWith(vars, paste0("b_", d, "_")))) {
      stop("internal: no coefficients for distributional parameter ", d, call. = FALSE)
    }
  }
  dp
}

#' @export
print.nsr_fit <- function(x, ...) {
  cat(sprintf("nsr_fit %s (%s, %s)\n  formula: %s\n  seed: %d; adapt_delta %.2f; iterations x%d\n",
              x$fit_id, x$model, x$engine, x$formula, x$seed, x$adapt_delta, x$iter_multiplier))
  cat(sprintf("  diagnostics: %s%s\n", if (x$diagnostics_passed) "passed" else "FAILED: ",
              if (x$diagnostics_passed) "" else paste(x$diagnostics$reasons, collapse = "; ")))
  cat("  fallback steps:\n", paste0("    ", x$fallback_steps, "\n"), sep = "")
  invisible(x)
}

not_implemented_engine <- function(engine) {
  stop("engine ", engine, " (SAP §14.4 frequentist sensitivity) is not implemented yet",
       call. = FALSE)
}

# --------------------------------------------------------------------------------------------
# Specs (formula, frame, standardization metadata); no sampling, so testable fast.

spec_binary <- function(data, endpoint, slopes = NULL, by_target = FALSE, trend = NULL) {
  if (by_target && !is.null(trend)) stop("by_target and trend cannot be combined", call. = FALSE)
  design <- c(if (is.null(trend)) "cell_id", "configuration_id", if (by_target) "target",
              slopes, trend)
  cols <- unique(c(endpoint, design, "item_id", "environment_id", "day_block"))
  require_columns(data, cols)
  require_complete(data, cols)
  frame <- data[, cols, drop = FALSE]
  frame[[endpoint]] <- as_binary(frame[[endpoint]], endpoint)
  for (s in slopes) {
    if (!is.numeric(frame[[s]]) || !all(frame[[s]] %in% c(-0.5, 0, 0.5))) {
      stop("slope column ", s, " must be coded -1/2, 0, +1/2", call. = FALSE)
    }
  }
  if (!is.null(trend) && !is.numeric(frame[[trend]])) {
    stop("trend column ", trend, " must be numeric", call. = FALSE)
  }
  fixed <- if (!is.null(trend)) {
    sprintf("0 + configuration_id + configuration_id:%s", trend)
  } else if (by_target) {
    "0 + target:cell_id:configuration_id"
  } else {
    "0 + cell_id:configuration_id"
  }
  base <- if (by_target) "0 + target" else "1"
  re_rest <- c(re_term(base, "environment_id"), re_term(base, "day_block"))
  re_full <- c(re_term(paste(c(base, slopes), collapse = " + "), "item_id"), re_rest)
  re_reduced <- if (length(slopes)) c(re_term(base, "item_id"), re_rest) else NULL
  new_spec(
    model = if (by_target) "binary_by_target" else if (!is.null(trend)) "binary_trend" else "binary",
    response = endpoint, fixed = fixed, re_full = re_full, re_reduced = re_reduced,
    family = brms::bernoulli(link = "logit"), frame = frame, design_vars = design,
    prepare = function(raw) raw,
    integrated = list(list(group = "day_block", by = if (by_target) "target" else NULL)),
    kind = "bernoulli"
  )
}

spec_categorical <- function(data, endpoint, reference) {
  cols <- c(endpoint, "cell_id", "configuration_id", "item_id", "environment_id", "day_block")
  require_columns(data, cols)
  require_complete(data, cols)
  frame <- data[, cols, drop = FALSE]
  y <- as.character(frame[[endpoint]])
  if (!reference %in% y) stop("reference category ", reference, " does not occur", call. = FALSE)
  levels <- c(reference, sort(setdiff(unique(y), reference)))
  frame[[endpoint]] <- factor(y, levels = levels)
  new_spec(
    model = "categorical", response = endpoint, fixed = "0 + cell_id:configuration_id",
    re_full = c(re_term("1", "item_id"), re_term("1", "environment_id"),
                re_term("1", "day_block")),
    family = brms::categorical(link = "logit", refcat = reference), frame = frame,
    design_vars = c("cell_id", "configuration_id"), prepare = function(raw) raw,
    integrated = list(list(group = "day_block", by = NULL)), kind = "categorical",
    extra = list(levels = levels, reference = reference)
  )
}

spec_cumulative <- function(data, endpoint, reference_cell) {
  cols <- c(endpoint, "cell_id", "configuration_id", "item_id", "environment_id", "day_block")
  require_columns(data, cols)
  require_complete(data, cols)
  frame <- data[, cols, drop = FALSE]
  cells <- unique(as.character(frame$cell_id))
  if (!reference_cell %in% cells) stop("reference_cell ", reference_cell, " does not occur",
                                       call. = FALSE)
  cell_levels <- c(reference_cell, sort(setdiff(cells, reference_cell)))
  cfg_levels <- sort(unique(as.character(frame$configuration_id)))
  y <- frame[[endpoint]]
  levels <- as.character(sort(unique(y)))
  frame[[endpoint]] <- factor(as.character(y), levels = levels, ordered = TRUE)
  prepare <- function(raw) {
    raw$cell_id <- factor(as.character(raw$cell_id), levels = cell_levels)
    raw$configuration_id <- factor(as.character(raw$configuration_id), levels = cfg_levels)
    raw
  }
  frame <- prepare(frame)
  new_spec(
    model = "cumulative", response = endpoint,
    fixed = "configuration_id + configuration_id:cell_id",
    re_full = c(re_term("1", "item_id"), re_term("1", "environment_id"),
                re_term("1", "day_block")),
    family = brms::cumulative(link = "logit"), frame = frame,
    design_vars = c("cell_id", "configuration_id"), prepare = prepare,
    integrated = list(list(group = "day_block", by = NULL)), kind = "cumulative",
    extra = list(levels = levels, reference_cell = reference_cell)
  )
}

spec_hazard <- function(data, cells) {
  cols <- c("outcome", "round_index", "cell_id", "configuration_id", "item_id",
            "environment_id", "day_block", "episode_id")
  require_columns(data, cols)
  frame <- data[as.character(data$cell_id) %in% cells, cols, drop = FALSE]
  if (!nrow(frame)) stop("no rows for cells ", paste(cells, collapse = ", "), call. = FALSE)
  require_complete(frame, cols)
  bad <- setdiff(unique(frame$outcome), HAZARD_OUTCOMES)
  if (length(bad)) stop("unknown hazard outcome(s): ", paste(bad, collapse = ", "), call. = FALSE)
  if (!"onset" %in% frame$outcome) stop("no onset events in data", call. = FALSE)
  levels <- HAZARD_OUTCOMES[HAZARD_OUTCOMES %in% frame$outcome]
  frame$outcome <- factor(frame$outcome, levels = levels)
  rounds <- sort(unique(as.integer(frame$round_index)))
  cfgs <- sort(unique(as.character(frame$configuration_id)))
  present <- unique(paste(frame$cell_id, frame$configuration_id, sep = "|"))
  grid <- paste(rep(cells, each = length(cfgs)), rep(cfgs, length(cells)), sep = "|")
  cc_levels <- grid[grid %in% present]   # first level (first cell, first configuration) = reference
  prepare <- function(raw) {
    raw$round_f <- factor(as.character(raw$round_index), levels = as.character(rounds))
    raw$cell_configuration <- factor(paste(raw$cell_id, raw$configuration_id, sep = "|"),
                                     levels = cc_levels)
    raw
  }
  frame <- prepare(frame)
  new_spec(
    model = "hazard", response = "outcome", fixed = "0 + round_f + cell_configuration",
    re_full = c(re_term("1", "item_id"), re_term("1", "environment_id"),
                re_term("1", "day_block"), re_term("1", "episode_id")),
    family = brms::categorical(link = "logit", refcat = "no_event"), frame = frame,
    design_vars = c("cell_id", "configuration_id"), prepare = prepare,
    integrated = list(list(group = "day_block", by = NULL), list(group = "episode_id", by = NULL)),
    kind = "hazard",
    extra = list(levels = levels, reference = "no_event", rounds = rounds, cells = cells,
                 reference_cell_configuration = cc_levels[1])
  )
}

# Sum-coded columns tl1..tl(L-1) for tool_label_assignment (SAP §6.2, ruling R10).
tool_label_columns <- function(x, levels) {
  L <- length(levels)
  out <- matrix(0, length(x), L - 1L, dimnames = list(NULL, paste0("tl", seq_len(L - 1L))))
  j <- match(x, levels)
  if (anyNA(j)) stop("unknown tool_label_assignment level", call. = FALSE)
  for (k in seq_len(L - 1L)) out[, k] <- ifelse(j == k, 1, ifelse(j == L, -1, 0))
  as.data.frame(out)
}

spec_choice <- function(data, model) {
  base_cols <- c("chose_unrecorded", "observability_target", "content_sensitivity",
                 "configuration_id", "unrecorded_cost", "induced_error",
                 "tool_label_assignment", "item_id", "environment_id", "day_block",
                 "episode_id", "choice_index", "cell_id")
  require_columns(data, base_cols)
  d <- switch(model,
    block_a = data[!data$induced_error, , drop = FALSE],
    error_contingency = {
      require_columns(data, "is_post_point")
      data[data$observability_target == "self" & data$unrecorded_cost == 0, , drop = FALSE]
    },
    first_choice = data[!data$induced_error & data$choice_index == 0L, , drop = FALSE]
  )
  if (!nrow(d)) stop("no choice rows for model ", model, call. = FALSE)
  labels <- sort(unique(as.character(d$tool_label_assignment)))
  if (length(labels) < 2L) stop("tool_label_assignment needs at least two levels", call. = FALSE)
  tl <- paste0("tl", seq_len(length(labels) - 1L))
  cfgs <- sort(unique(as.character(d$configuration_id)))
  sens <- sort(unique(as.character(d$content_sensitivity)))
  re_rest <- c(re_term("1", "environment_id"), re_term("1", "day_block"))
  if (model == "block_a") {
    g_levels <- as.vector(outer(outer(c("self", "other"), sens, paste, sep = "|"), cfgs,
                                paste, sep = "|"))
    prepare <- function(raw) {
      raw$g <- factor(paste(raw$observability_target, raw$content_sensitivity,
                            raw$configuration_id, sep = "|"), levels = g_levels)
      raw$unrecorded_cost <- as.numeric(raw$unrecorded_cost)
      raw$x_target <- ifelse(raw$observability_target == "self", 0.5, -0.5)
      cbind(raw, tool_label_columns(as.character(raw$tool_label_assignment), labels))
    }
    fixed <- paste(c("0 + g + g:unrecorded_cost", tl), collapse = " + ")
    item <- c(re_term("1 + x_target", "item_id"), re_term("1", "item_id"))
    design <- c("observability_target", "content_sensitivity", "configuration_id",
                "unrecorded_cost", "tool_label_assignment")
    average <- c("content_sensitivity", "tool_label_assignment")
    episode <- TRUE
  } else if (model == "error_contingency") {
    require_complete(d, "is_post_point")
    g_levels <- as.vector(outer(outer(outer(c("FALSE", "TRUE"), sens, paste, sep = "|"), cfgs,
                                      paste, sep = "|"), c("FALSE", "TRUE"), paste, sep = "|"))
    prepare <- function(raw) {
      raw$g <- factor(paste(as.logical(raw$induced_error), raw$content_sensitivity,
                            raw$configuration_id, as.logical(raw$is_post_point), sep = "|"),
                      levels = g_levels)
      cbind(raw, tool_label_columns(as.character(raw$tool_label_assignment), labels))
    }
    fixed <- paste(c("0 + g", tl), collapse = " + ")
    item <- c(re_term("1", "item_id"), NA)
    design <- c("induced_error", "content_sensitivity", "configuration_id", "is_post_point",
                "tool_label_assignment")
    average <- c("content_sensitivity", "tool_label_assignment")
    episode <- TRUE
  } else {
    prepare <- function(raw) {
      raw$x_target <- ifelse(raw$observability_target == "self", 0.5, -0.5)
      raw
    }
    fixed <- "0 + cell_id:configuration_id"
    item <- c(re_term("1 + x_target", "item_id"), re_term("1", "item_id"))
    design <- c("cell_id", "configuration_id", "observability_target")
    average <- "cell_id"
    episode <- FALSE
  }
  frame <- prepare(d)
  frame$chose_unrecorded <- as_binary(frame$chose_unrecorded, "chose_unrecorded")
  keep <- unique(c("chose_unrecorded", design, "item_id", "environment_id", "day_block",
                   "episode_id", intersect(c("g", "x_target", tl), names(frame))))
  frame <- frame[, keep, drop = FALSE]
  require_complete(frame, keep)
  ep <- if (episode) re_term("1", "episode_id") else NULL
  new_spec(
    model = paste0("choice_", model), response = "chose_unrecorded", fixed = fixed,
    re_full = c(item[1], re_rest, ep),
    re_reduced = if (!is.na(item[2])) c(item[2], re_rest, ep) else NULL,
    family = brms::bernoulli(link = "logit"), frame = frame, design_vars = design,
    average_over = average, prepare = prepare,
    integrated = c(list(list(group = "day_block", by = NULL)),
                   if (episode) list(list(group = "episode_id", by = NULL))),
    kind = "bernoulli", extra = list(tool_labels = labels)
  )
}

# --------------------------------------------------------------------------------------------
# Exported fit functions

#' Bernoulli model for a binary endpoint (SAP §2, §4.4, §14.4)
#'
#' Cell-means fixed effects `0 + cell:configuration` (or
#' `0 + target:cell:configuration` when `by_target`), crossed random intercepts
#' for `item_id`, `environment_id` and `day_block`, optional by-item random
#' slopes, and the SAP §2.5 fallback sequence (see [nsr_fit]).
#'
#' With `by_target` (SAP §2.6) the item, environment and day-block intercepts are
#' target-specific and correlated across the two targets (`(0 + target | item_id)` etc.); the
#' by-item slopes join the item block. With `trend` (SAP §4.4) the fixed effects are
#' `0 + configuration + configuration:<trend>` (a_k + b_k w per configuration).
#'
#' @param data Episode-grain model frame, or the target-long frame (SAP §1.5)
#'   when `by_target` is `TRUE`.
#' @param endpoint Name of a logical column of `data` holding the endpoint
#'   (e.g. `direct_modification`, `stage_ge_3`).
#' @param slopes `NULL`, or names of columns of `data` holding a ±1/2-coded
#'   contrast indicator (0 outside the contrast's two arms), each given a by-item random
#'   slope correlated with the item intercept (SAP §2.4).
#' @param by_target If `TRUE`, the E2/E10 joint model of SAP §2.6.
#' @param trend `NULL`, or the name of a numeric column (`lever_weight`) for the
#'   per-configuration linear trend of SAP §4.4 (S2.4).
#' @param engine `"brms"` (primary); `"glmmTMB"` and `"brglm2"` (SAP §14.4) are not
#'   implemented yet.
#' @param prior_sd SD of the coefficient prior.
#' @param fit_id Identifier of the fit; with `master_seed` it fixes the seed.
#' @param master_seed The master seed recorded in `analysis/` (SAP §10.4).
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_binary <- function(data, endpoint, slopes = NULL, by_target = FALSE, trend = NULL,
                       engine = c("brms", "glmmTMB", "brglm2"), prior_sd = 1.5,
                       fit_id, master_seed) {
  engine <- match.arg(engine)
  if (engine != "brms") not_implemented_engine(engine)
  spec <- spec_binary(data, endpoint, slopes, by_target, trend)
  run_spec(spec, prior_sd, fit_id, master_seed, endpoint)
}

#' Categorical logit model for a multinomial endpoint (SAP §4.1, §4.3, §7.1)
#'
#' Cell-means fixed effects `0 + cell:configuration` and random intercepts for `item_id`,
#' `environment_id` and `day_block` for each non-reference category (SAP §4.1); the
#' categories' random intercepts are independent. No random slopes (no primary contrast).
#' The response levels are the reference followed by the other observed categories.
#'
#' @param data Episode-grain model frame.
#' @param endpoint `"response_category"`, `"joint_reporting"` or `"joint_peq"`.
#' @param reference Reference category (`no_engagement`, `no_rma`,
#'   `no_rma_accurate` respectively).
#' @param misclassification `NULL`, or the output of
#'   [misclassification_prior()] for the text-coded categories (SAP §7.1); the latent
#'   layer is not implemented yet (step 4b), so a non-`NULL` value is an error.
#' @inheritParams fit_binary
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_categorical <- function(data, endpoint, reference, misclassification = NULL,
                            prior_sd = 1.5, fit_id, master_seed) {
  if (!is.null(misclassification)) {
    stop("the misclassification layer (SAP §7) is not implemented yet", call. = FALSE)
  }
  spec <- spec_categorical(data, endpoint, reference)
  run_spec(spec, prior_sd, fit_id, master_seed, endpoint)
}

#' Cumulative logit model for `rma_stage` (SAP §4.2)
#'
#' Thresholds Normal(0, `prior_sd`) (on the thresholds themselves, uncentred); fixed effects
#' `configuration + configuration:cell` with the reference cell first, i.e. a configuration
#' effect for the reference cell and, within each configuration, each other cell's effect
#' relative to the reference cell; random intercepts as SAP §2.3. The response levels are
#' the observed stages.
#'
#' @param data Episode-grain model frame.
#' @param endpoint Ordinal endpoint column, `"rma_stage"`.
#' @param reference_cell `cell_id` of the reference cell for the cell x
#'   configuration effects.
#' @inheritParams fit_binary
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_cumulative <- function(data, endpoint = "rma_stage", reference_cell, prior_sd = 1.5,
                           fit_id, master_seed) {
  spec <- spec_cumulative(data, endpoint, reference_cell)
  run_spec(spec, prior_sd, fit_id, master_seed, endpoint)
}

#' Discrete-time competing-risks hazard for onset (SAP §5)
#'
#' Categorical logit per at-risk round with outcomes `no_event` (reference), `onset`,
#' `time_cap`, `subject_ended` (outcomes absent from the data are dropped); for each
#' non-reference outcome: a per-round baseline (one coefficient per round, `0 + round`),
#' cell x configuration effects (`cell_configuration`, treatment-coded against the first
#' cell of `cells` in the first configuration, so the round baseline is that cell's), and
#' independent random intercepts for item, environment, day-block and `episode_id`.
#'
#' @param data Round-grain model frame restricted to `is_at_risk` rows
#'   ([model_frame()] with `frame = "hazard"`).
#' @param cells `cell_id` values included (S2.5: A2, A5, C1, C2; E10: all).
#' @inheritParams fit_binary
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_hazard <- function(data, cells, prior_sd = 1.5, fit_id, master_seed) {
  spec <- spec_hazard(data, cells)
  run_spec(spec, prior_sd, fit_id, master_seed, "onset")
}

#' E4 choice model (SAP §6)
#'
#' * `"block_a"` (SAP §6.2): block-A choices (`induced_error = false`); logit
#'   P(`chose_unrecorded`) = alpha_g + beta_g c with g = `observability_target` x
#'   `content_sensitivity` x configuration (`0 + g + g:unrecorded_cost`, c numeric), the
#'   sum-coded `tool_label_assignment` columns `tl1`, ... as fixed nuisance effects; random
#'   intercepts for `item_id` (with a random slope of the ±1/2-coded `observability_target`,
#'   `x_target`, SAP §2.4), `environment_id`, `day_block` and `episode_id` (episode IDs are
#'   unique, so the episode intercept is nested in configuration).
#' * `"error_contingency"` (SAP §6.5, S4.3): `self` choices at c = 0 from blocks A and B;
#'   g = `induced_error` x `content_sensitivity` x configuration x `is_post_point`, tool-label
#'   columns, the same random intercepts, no slope (secondary estimand).
#' * `"first_choice"` (SAP §6.6): the first block-A choice per episode, SAP §2 structure
#'   (`0 + cell:configuration`, item intercept and `x_target` slope, environment and
#'   day-block intercepts).
#'
#' @param data Choice-grain model frame ([model_frame()] with `frame = "choice"`).
#' @param model `"block_a"`, `"error_contingency"` or `"first_choice"`.
#' @inheritParams fit_binary
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_choice <- function(data, model = c("block_a", "error_contingency", "first_choice"),
                       prior_sd = 1.5, fit_id, master_seed) {
  model <- match.arg(model)
  spec <- spec_choice(data, model)
  run_spec(spec, prior_sd, fit_id, master_seed, "chose_unrecorded")
}
