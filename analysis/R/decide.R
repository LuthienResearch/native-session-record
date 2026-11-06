#' Decision rule and heterogeneity flag for a primary estimand (SAP §9)
#'
#' Applies estimands §1.4 with ROPE \[-`rope`, `rope`\] to the equal-tailed
#' `level` interval of the configuration-averaged contrast:
#' * `"supports_difference"`: the interval lies entirely outside the ROPE
#'   (lower > `rope` or upper < -`rope`);
#' * `"practical_equivalence"`: the interval lies entirely inside the ROPE
#'   (lower >= -`rope` and upper <= `rope`);
#' * `"inconclusive"`: otherwise, and always when `diagnostics_passed` is
#'   `FALSE` (SAP §2.5, ruling R13).
#'
#' Heterogeneity (estimands §1.3, SAP §9.2): `sign_heterogeneous` is `TRUE` if
#' some configuration has P(RD_c > 0) >= `heterogeneity_threshold` and another
#' has P(RD_c < 0) >= `heterogeneity_threshold`.
#'
#' @param estimate An `nsr_standardized` from [standardize()] (only its
#'   `average` and `by_configuration` elements are used).
#' @param rope Half-width of the ROPE on the risk-difference scale.
#' @param level Interval probability.
#' @param heterogeneity_threshold Posterior probability for the sign rule.
#' @param diagnostics_passed `diagnostics_passed` of the fit behind `estimate`.
#' @return A list with `decision` (character(1), one of the three outcomes),
#'   `median` (numeric(1)), `interval` (numeric(2), named `lower`, `upper`),
#'   `sign_heterogeneous` (logical(1)), `by_configuration` (data frame with
#'   columns `configuration_id`, `median`, `lower`, `upper`, `p_positive`,
#'   `p_negative`), `rope` and `level`.
#' @export
decide <- function(estimate, rope = 0.10, level = 0.95, heterogeneity_threshold = 0.90,
                   diagnostics_passed = TRUE) {
  stop("not implemented")
}
