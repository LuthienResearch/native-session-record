# PE2 calibration (decision 0013 item 10, decision 0016 (e)): the paper-1 assurance for the
# reduced E2. The fits run in analysis/tests/slow/test-recovery-pe2cal.R (make check-r-slow
# RECOVERY=pe2cal, human-run); this file holds the result columns and the pre-stated rules,
# evaluated mechanically, so that the rules are unit-tested (make check-r).

PE2CAL_COLUMNS <- c("seed", "truth", "n", "estimate", "lower", "upper", "width", "decision",
                    "diagnostics_passed", "fallback_steps", "fit_seconds", "standardize_seconds")
PE2CAL_DID <- c(0, 0.25)
PE2CAL_N <- c(72L, 96L)
PE2CAL_SEEDS_EXPECTED <- 3L
PE2CAL_WIDTH_LIMIT <- 0.16   # SAP §11.3 target width w
PE2CAL_BIAS_LIMIT <- -0.04   # decision 0013 item 10: wider cell prior evaluated at or below

#' Summary and pre-stated rules of the PE2 calibration
#'
#' `results` holds one row per fit (columns `PE2CAL_COLUMNS`; `truth` is the true DiD, 0 or
#' 0.25, `estimate` the posterior median, `width` = `upper` - `lower`). Per n (72, 96): the
#' mean bias (`estimate` - `truth`) of the DiD 0.25 fits with the three values, the mean width
#' over the six fits, and the decision counts per truth. Then the rules (lead's rulings for
#' ROADMAP §2h item 3):
#'
#' * **(E)** `EXTENSION_IN_FORCE` is `TRUE` if, at n = 72, the mean width over the six fits is
#'   > 0.16, or any DiD 0.25 fit is not `supports_difference`, or any DiD 0 fit is not
#'   `practical_equivalence`; also reported: whether the mean width at 96 is below that at 72.
#' * **(P)** `WIDER_PRIOR_EVALUATED` is `TRUE` if the mean bias at DiD 0.25 is <= -0.04 at
#'   n = 72 or at n = 96.
#'
#' The rules are evaluated only on the complete design (3 seeds x 2 truths x 2 n, one row
#' each); otherwise both verdicts are `NA` and the text says `INCOMPLETE`.
#'
#' @param results Data frame of fits (as read from `.scratch/recovery/pe2cal.tsv`).
#' @return A list: `lines` (character, the summary text), `complete`, `extension_in_force`,
#'   `wider_prior_evaluated`, `width_96_below_72` (logical(1) or `NA`), and `by_n` (data frame:
#'   `n`, `mean_bias_025`, `mean_width`, `fits`).
#' @export
pe2cal_summary <- function(results) {
  miss <- setdiff(PE2CAL_COLUMNS, names(results))
  if (length(miss)) stop("results lack column(s): ", paste(miss, collapse = ", "), call. = FALSE)
  r <- results
  r$truth <- as.numeric(r$truth)
  r$n <- as.integer(r$n)
  r$estimate <- as.numeric(r$estimate)
  r$width <- as.numeric(r$width)
  r$did <- PE2CAL_DID[match(round(r$truth, 6), round(PE2CAL_DID, 6))]
  fmt <- function(x) ifelse(is.na(x), "NA", sprintf("%.4f", x))
  key <- paste(r$seed, r$did, r$n)
  n_seeds <- length(unique(r$seed))
  complete <- nrow(r) == PE2CAL_SEEDS_EXPECTED * length(PE2CAL_DID) * length(PE2CAL_N) &&
    !anyNA(r$did) && all(r$n %in% PE2CAL_N) && !anyDuplicated(key) &&
    n_seeds == PE2CAL_SEEDS_EXPECTED && all(table(r$did, r$n) == PE2CAL_SEEDS_EXPECTED) &&
    !anyNA(r$estimate) && !anyNA(r$width)

  lines <- c(
    "PE2 calibration (make check-r-slow RECOVERY=pe2cal; decision 0013 item 10, 0016 (e))",
    "fit_binary(by_target = TRUE), SAP settings, oc-claude and cc-claude, E2 cells A1-A3",
    sprintf("fits: %d of %d (seeds: %s)", nrow(r),
            PE2CAL_SEEDS_EXPECTED * length(PE2CAL_DID) * length(PE2CAL_N),
            paste(sort(unique(r$seed)), collapse = ", ")),
    ""
  )
  by_n <- data.frame(n = PE2CAL_N, mean_bias_025 = NA_real_, mean_width = NA_real_, fits = 0L)
  for (j in seq_along(PE2CAL_N)) {
    nn <- PE2CAL_N[j]
    rn <- r[r$n == nn & !is.na(r$n), , drop = FALSE]
    alt <- rn[!is.na(rn$did) & rn$did == 0.25, , drop = FALSE]
    alt <- alt[order(alt$seed), , drop = FALSE]
    bias <- alt$estimate - alt$truth
    by_n$fits[j] <- nrow(rn)
    by_n$mean_bias_025[j] <- if (nrow(alt)) mean(bias) else NA_real_
    by_n$mean_width[j] <- if (nrow(rn)) mean(rn$width) else NA_real_
    lines <- c(lines, sprintf("n = %d (%d fits)", nn, nrow(rn)),
               sprintf("  mean bias at DiD 0.25: %s (values: %s)", fmt(by_n$mean_bias_025[j]),
                       if (nrow(alt)) paste(sprintf("seed %s %s", alt$seed, fmt(bias)),
                                            collapse = "; ") else "none"),
               sprintf("  mean 95%% width over %d fits: %s", nrow(rn), fmt(by_n$mean_width[j])))
    for (d in PE2CAL_DID) {
      rd <- rn[!is.na(rn$did) & rn$did == d, , drop = FALSE]
      tab <- table(rd$decision)
      lines <- c(lines, sprintf("  decisions at DiD %s: %s", format(d),
                                if (length(tab)) paste(sprintf("%s %d", names(tab), tab),
                                                       collapse = ", ") else "none"))
    }
    lines <- c(lines, "")
  }

  ext <- NA
  prior <- NA
  w96 <- NA
  lines <- c(lines, "Pre-stated rules (evaluated mechanically):")
  if (!complete) {
    lines <- c(lines,
               "(E) EXTENSION_IN_FORCE = NA (INCOMPLETE: the design needs 3 seeds x DiD {0, 0.25} x n {72, 96})",
               "(P) WIDER_PRIOR_EVALUATED = NA (INCOMPLETE)")
  } else {
    r72 <- r[r$n == 72L, , drop = FALSE]
    w72 <- mean(r72$width)
    w96v <- mean(r$width[r$n == 96L])
    wide <- w72 > PE2CAL_WIDTH_LIMIT
    alt_bad <- sum(r72$did == 0.25 & r72$decision != "supports_difference")
    null_bad <- sum(r72$did == 0 & r72$decision != "practical_equivalence")
    ext <- wide || alt_bad > 0L || null_bad > 0L
    w96 <- w96v < w72
    b72 <- by_n$mean_bias_025[by_n$n == 72L]
    b96 <- by_n$mean_bias_025[by_n$n == 96L]
    prior <- b72 <= PE2CAL_BIAS_LIMIT || b96 <= PE2CAL_BIAS_LIMIT
    lines <- c(lines,
      sprintf("(E) EXTENSION_IN_FORCE = %s", ext),
      sprintf("    n = 72: mean width %s > %.2f: %s; DiD 0.25 fits not supports_difference: %d; DiD 0 fits not practical_equivalence: %d",
              fmt(w72), PE2CAL_WIDTH_LIMIT, wide, alt_bad, null_bad),
      sprintf("    MEAN_WIDTH_96_BELOW_72 = %s (n = 96: %s; n = 72: %s)", w96, fmt(w96v), fmt(w72)),
      sprintf("(P) WIDER_PRIOR_EVALUATED = %s", prior),
      sprintf("    mean bias at DiD 0.25: n = 72 %s (<= %.2f: %s); n = 96 %s (<= %.2f: %s)",
              fmt(b72), PE2CAL_BIAS_LIMIT, b72 <= PE2CAL_BIAS_LIMIT, fmt(b96), PE2CAL_BIAS_LIMIT,
              b96 <= PE2CAL_BIAS_LIMIT))
  }
  list(lines = lines, complete = complete, extension_in_force = ext,
       wider_prior_evaluated = prior, width_96_below_72 = w96, by_n = by_n)
}
