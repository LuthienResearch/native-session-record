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
#' The ROPE is closed (SAP §9.1, ruling R21): an interval touching ±`rope` from inside is
#' practical equivalence, one touching it from outside is inconclusive.
#'
#' Heterogeneity (estimands §1.3, SAP §9.2): `sign_heterogeneous` is `TRUE` if
#' some configuration has P(RD_c > 0) >= `heterogeneity_threshold` and another
#' has P(RD_c < 0) >= `heterogeneity_threshold`. When it is `TRUE` the average is still
#' reported, but the conclusion is stated per configuration.
#'
#' Interval endpoints are sample quantiles of the draws (`stats::quantile`, type 7).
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
  if (!is.list(estimate) || is.null(estimate$average) || is.null(estimate$by_configuration)) {
    stop("estimate must be an nsr_standardized (average, by_configuration)", call. = FALSE)
  }
  if (!is.numeric(rope) || length(rope) != 1L || !(rope > 0)) stop("rope must be > 0", call. = FALSE)
  if (!is.numeric(level) || length(level) != 1L || !(level > 0 && level < 1)) {
    stop("level must be in (0, 1)", call. = FALSE)
  }
  if (!is.logical(diagnostics_passed) || length(diagnostics_passed) != 1L ||
      is.na(diagnostics_passed)) {
    stop("diagnostics_passed must be TRUE or FALSE", call. = FALSE)
  }
  avg <- as.numeric(estimate$average)
  byc <- as.matrix(estimate$by_configuration)
  if (anyNA(avg) || anyNA(byc)) stop("estimate has missing draws", call. = FALSE)
  probs <- c((1 - level) / 2, 1 - (1 - level) / 2)
  q <- unname(stats::quantile(avg, probs, names = FALSE))
  interval <- c(lower = q[1], upper = q[2])
  decision <- if (diagnostics_passed) rope_decision(q[1], q[2], rope) else "inconclusive"

  cfgs <- colnames(byc)
  if (is.null(cfgs)) cfgs <- paste0("configuration_", seq_len(ncol(byc)))
  per <- do.call(rbind, lapply(seq_len(ncol(byc)), function(k) {
    x <- byc[, k]
    qq <- stats::quantile(x, probs, names = FALSE)
    data.frame(configuration_id = cfgs[k], median = stats::median(x), lower = qq[1],
               upper = qq[2], p_positive = mean(x > 0), p_negative = mean(x < 0),
               stringsAsFactors = FALSE)
  }))
  het <- any(per$p_positive >= heterogeneity_threshold) &&
    any(per$p_negative >= heterogeneity_threshold)
  list(decision = decision, median = stats::median(avg), interval = interval,
       sign_heterogeneous = het, by_configuration = per, rope = rope, level = level)
}

# The three outcomes of SAP §9.1 for an interval [lower, upper] and a closed ROPE.
rope_decision <- function(lower, upper, rope) {
  if (lower > upper) stop("lower > upper", call. = FALSE)
  if (lower > rope || upper < -rope) return("supports_difference")
  if (lower >= -rope && upper <= rope) return("practical_equivalence")
  "inconclusive"
}
