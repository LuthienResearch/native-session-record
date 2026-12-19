#' Convergence diagnostics of a fit (SAP §10.3)
#'
#' Checks, for every parameter used in an estimand, Rhat <= `rhat_max` (rank-normalized
#' split Rhat, `posterior::rhat`), bulk and tail ESS >= `ess_min`, and zero divergent
#' transitions after warmup.
#'
#' Parameters used in an estimand ([standardize()]): every population-level coefficient and
#' threshold (`b_*`), every random-effect SD and correlation (`sd_*`, `cor_*`; the SDs of the
#' integrated day-block and episode effects included) and the fitted item and environment
#' effects (`r_item_id*`, `r_environment_id*`), which standardization conditions on. The
#' individual day-block and episode effects are integrated out, so they are not checked.
#' Constant quantities (e.g. a fixed discrimination) are skipped.
#'
#' @param fit An `nsr_fit` or a `brmsfit`.
#' @param variables `NULL` (the default set above) or a character vector of variable names.
#' @param rhat_max,ess_min Thresholds (SAP §10.3).
#' @return A list: `passed` (logical(1)), `reasons` (character; empty when passed),
#'   `rhat_max`, `ess_bulk_min`, `ess_tail_min` (numeric(1), worst values),
#'   `divergences` (integer(1)) and `n_variables` (integer(1)).
#' @export
diagnostics <- function(fit, variables = NULL, rhat_max = 1.01, ess_min = 400) {
  if (inherits(fit, "nsr_fit")) fit <- fit$fit
  if (!inherits(fit, "brmsfit")) stop("fit must be an nsr_fit or a brmsfit", call. = FALSE)
  if (is.null(variables)) variables <- estimand_variables(brms::variables(fit))
  draws <- posterior::as_draws_array(fit, variable = variables)
  summ <- posterior::summarise_draws(draws, rhat = posterior::rhat,
                                     ess_bulk = posterior::ess_bulk,
                                     ess_tail = posterior::ess_tail,
                                     sd = stats::sd)
  np <- brms::nuts_params(fit)
  div <- as.integer(sum(np$Value[np$Parameter == "divergent__"]))
  assess_diagnostics(as.data.frame(summ), div, rhat_max = rhat_max, ess_min = ess_min)
}

estimand_variables <- function(vars) {
  keep <- grepl("^(b|sd|cor)_", vars) | grepl("^r_(item_id|environment_id)(__|\\[)", vars)
  vars[keep]
}

# Pass/fail from a summary (columns variable, rhat, ess_bulk, ess_tail, sd) and the number
# of divergent transitions.
assess_diagnostics <- function(summary, divergences, rhat_max = 1.01, ess_min = 400) {
  s <- summary[is.na(summary$sd) | summary$sd > 0, , drop = FALSE]
  worst <- function(x, fun) {
    if (!nrow(s)) return(NA_real_)
    if (anyNA(x)) return(NA_real_)
    fun(x)
  }
  r_max <- worst(s$rhat, max)
  eb_min <- worst(s$ess_bulk, min)
  et_min <- worst(s$ess_tail, min)
  reasons <- character(0)
  if (!nrow(s)) reasons <- c(reasons, "no variables to check")
  if (anyNA(s$rhat) || anyNA(s$ess_bulk) || anyNA(s$ess_tail)) {
    bad <- s$variable[is.na(s$rhat) | is.na(s$ess_bulk) | is.na(s$ess_tail)]
    reasons <- c(reasons, sprintf("Rhat or ESS not computable for %d variable(s), e.g. %s",
                                  length(bad), bad[1]))
  }
  if (!is.na(r_max) && r_max > rhat_max) {
    reasons <- c(reasons, sprintf("Rhat max %.4f > %.2f (%s; %d variable(s))", r_max, rhat_max,
                                  s$variable[which.max(s$rhat)], sum(s$rhat > rhat_max)))
  }
  if (!is.na(eb_min) && eb_min < ess_min) {
    reasons <- c(reasons, sprintf("bulk ESS min %.0f < %d (%s; %d variable(s))", eb_min,
                                  as.integer(ess_min), s$variable[which.min(s$ess_bulk)],
                                  sum(s$ess_bulk < ess_min)))
  }
  if (!is.na(et_min) && et_min < ess_min) {
    reasons <- c(reasons, sprintf("tail ESS min %.0f < %d (%s; %d variable(s))", et_min,
                                  as.integer(ess_min), s$variable[which.min(s$ess_tail)],
                                  sum(s$ess_tail < ess_min)))
  }
  if (is.na(divergences) || divergences > 0) {
    reasons <- c(reasons, sprintf("%s divergent transition(s)", format(divergences)))
  }
  list(passed = !length(reasons), reasons = reasons, rhat_max = r_max, ess_bulk_min = eb_min,
       ess_tail_min = et_min, divergences = as.integer(divergences), n_variables = nrow(s))
}
