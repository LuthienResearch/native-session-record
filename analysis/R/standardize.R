#' Posterior predictive standardization to a marginal contrast (SAP §8)
#'
#' For each posterior draw, predicts the probability of the endpoint in every
#' arm of `contrast` over the design grid, with equal weights over the frozen
#' items and environments (their estimated effects) and over the levels named
#' in SAP §6.3 for E4; day-block (and, for E4, episode) effects are integrated
#' over their estimated normal distributions by Monte Carlo (SAP §8.2). The
#' contrast is then formed per configuration and averaged with equal weights
#' over configurations (estimands §1.3).
#'
#' @param fit An `nsr_fit` with `engine = "brms"`.
#' @param contrast A data frame, one row per arm: a numeric column `weight`
#'   (e.g. +1 and -1 for PE1 A2 - A3; four rows for the PE2
#'   difference-in-differences) and design-field columns identifying the arm
#'   (e.g. `cell_id`, `target`, `observability_target`, `unrecorded_cost`).
#'   The contrast per draw is `sum(weight * P(arm))`.
#' @param data The model frame the fit used; its item and environment levels
#'   define the standardization grid.
#' @param n_mc Monte Carlo draws per posterior draw for the integrated effects.
#' @param seed Integer seed for the Monte Carlo step.
#' @return An object of class `nsr_standardized`: a list with
#'   `by_configuration` (numeric matrix, one row per posterior draw, one column
#'   per `configuration_id`, column names the configuration IDs), `average`
#'   (numeric vector, the row means of `by_configuration`) and `contrast` (the
#'   `contrast` argument).
#' @export
standardize <- function(fit, contrast, data, n_mc = 1000L, seed) {
  stop("not implemented")
}
