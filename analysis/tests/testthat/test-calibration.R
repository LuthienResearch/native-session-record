# The PE2 calibration's pre-stated rules (pe2cal_summary), on hand-made result rows; the fits
# themselves are in tests/slow/test-recovery-pe2cal.R.

pe2cal_rows <- function(est72 = 0.23, est96 = 0.24, width72 = c(0.10, 0.17), width96 = c(0.09, 0.15),
                        dec72 = c("practical_equivalence", "supports_difference"),
                        dec96 = c("practical_equivalence", "supports_difference")) {
  g <- expand.grid(seed = c(4301L, 4302L, 4303L), truth = c(0, 0.25), n = c(72L, 96L))
  is72 <- g$n == 72L
  alt <- g$truth == 0.25
  est <- ifelse(alt, ifelse(is72, est72, est96), 0.01)
  if (length(est72) == 3L) est[is72 & alt] <- est72
  if (length(est96) == 3L) est[!is72 & alt] <- est96
  width <- ifelse(is72, ifelse(alt, width72[2], width72[1]), ifelse(alt, width96[2], width96[1]))
  dec <- ifelse(is72, ifelse(alt, dec72[2], dec72[1]), ifelse(alt, dec96[2], dec96[1]))
  data.frame(seed = g$seed, truth = g$truth, n = g$n, estimate = est, lower = est - width / 2,
             upper = est + width / 2, width = width, decision = dec, diagnostics_passed = TRUE,
             fallback_steps = "fit with random slopes at adapt_delta 0.95", fit_seconds = 30,
             standardize_seconds = 5, stringsAsFactors = FALSE)
}

test_that("pe2cal_summary: contract", {
  expect_args(pe2cal_summary, "results")
  expect_identical(PE2CAL_COLUMNS, c("seed", "truth", "n", "estimate", "lower", "upper", "width",
                                     "decision", "diagnostics_passed", "fallback_steps",
                                     "fit_seconds", "standardize_seconds"))
  expect_error(pe2cal_summary(data.frame(seed = 1)), "lack column")
})

test_that("pe2cal_summary: no extension, no prior question when all rules pass", {
  s <- pe2cal_summary(pe2cal_rows())
  expect_true(s$complete)
  expect_false(s$extension_in_force)
  expect_false(s$wider_prior_evaluated)
  expect_true(s$width_96_below_72)
  expect_equal(s$by_n$mean_bias_025, c(-0.02, -0.01))
  expect_equal(s$by_n$mean_width, c(0.135, 0.12))
  expect_true(any(s$lines == "(E) EXTENSION_IN_FORCE = FALSE"))
  expect_true(any(s$lines == "(P) WIDER_PRIOR_EVALUATED = FALSE"))
  expect_true(any(grepl("^    MEAN_WIDTH_96_BELOW_72 = TRUE", s$lines)))
  expect_true(any(grepl("decisions at DiD 0.25: supports_difference 3", s$lines, fixed = TRUE)))
  expect_true(any(grepl("seed 4301 -0.0200; seed 4302 -0.0200; seed 4303 -0.0200", s$lines,
                        fixed = TRUE)))
})

test_that("pe2cal_summary rule (E): width, alternative and null decisions at n = 72 only", {
  # Mean width over the six n = 72 fits > 0.16.
  expect_true(pe2cal_summary(pe2cal_rows(width72 = c(0.15, 0.18)))$extension_in_force)
  # Mean width 0.155 is not > 0.16.
  expect_false(pe2cal_summary(pe2cal_rows(width72 = c(0.14, 0.17)))$extension_in_force)
  # A DiD 0.25 fit that is not supports_difference.
  r <- pe2cal_rows()
  r$decision[r$n == 72L & r$truth == 0.25 & r$seed == 4302L] <- "inconclusive"
  expect_true(pe2cal_summary(r)$extension_in_force)
  # A DiD 0 fit that is not practical_equivalence.
  r <- pe2cal_rows()
  r$decision[r$n == 72L & r$truth == 0 & r$seed == 4303L] <- "inconclusive"
  expect_true(pe2cal_summary(r)$extension_in_force)
  # The same failures at n = 96 do not trigger (E).
  r <- pe2cal_rows(dec96 = c("inconclusive", "inconclusive"), width96 = c(0.3, 0.3))
  s <- pe2cal_summary(r)
  expect_false(s$extension_in_force)
  expect_false(s$width_96_below_72)
})

test_that("pe2cal_summary rule (P): mean bias at DiD 0.25 <= -0.04 at 72 or 96", {
  expect_true(pe2cal_summary(pe2cal_rows(est72 = 0.205))$wider_prior_evaluated)      # -0.045
  expect_false(pe2cal_summary(pe2cal_rows(est72 = 0.215))$wider_prior_evaluated)     # -0.035
  expect_true(pe2cal_summary(pe2cal_rows(est96 = 0.20))$wider_prior_evaluated)
  # Mean over the three seeds: -0.07, -0.03, -0.01 -> -0.0367: not triggered.
  s <- pe2cal_summary(pe2cal_rows(est72 = c(0.18, 0.22, 0.24)))
  expect_equal(s$by_n$mean_bias_025[1], -0.11 / 3)
  expect_false(s$wider_prior_evaluated)
})

test_that("pe2cal_summary: an incomplete design gives no verdict", {
  r <- pe2cal_rows()
  s <- pe2cal_summary(r[-1, ])
  expect_false(s$complete)
  expect_true(is.na(s$extension_in_force))
  expect_true(is.na(s$wider_prior_evaluated))
  expect_true(any(grepl("EXTENSION_IN_FORCE = NA (INCOMPLETE", s$lines, fixed = TRUE)))
  r2 <- r
  r2$seed[1] <- 4302L
  expect_false(pe2cal_summary(r2)$complete)
  r3 <- r
  r3$estimate[5] <- NA
  expect_false(pe2cal_summary(r3)$complete)
})
