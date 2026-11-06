estimate_from <- function(by_configuration) {
  structure(
    list(by_configuration = by_configuration, average = rowMeans(by_configuration)),
    class = "nsr_standardized"
  )
}

draws <- function(mean, sd = 0.01, n = 4000L) {
  stats::qnorm(stats::ppoints(n), mean, sd)
}

test_that("decide: contract", {
  expect_args(
    decide,
    c("estimate", "rope", "level", "heterogeneity_threshold", "diagnostics_passed")
  )
  f <- formals(decide)
  expect_identical(c(f$rope, f$level, f$heterogeneity_threshold), c(0.10, 0.95, 0.90))

  configs <- c("oc-claude", "cc-claude", "oc-m2", "cc-m2")
  m <- vapply(c(0.30, 0.25, 0.35, 0.30), draws, numeric(4000L))
  colnames(m) <- configs
  out <- or_skip_stub(decide(estimate_from(m)))

  expect_named(
    out,
    c("decision", "median", "interval", "sign_heterogeneous", "by_configuration", "rope", "level"),
    ignore.order = TRUE
  )
  expect_identical(out$decision, "supports_difference")
  expect_named(out$interval, c("lower", "upper"))
  expect_identical(out$sign_heterogeneous, FALSE)
  expect_identical(nrow(out$by_configuration), 4L)
  expect_true(all(
    c("configuration_id", "median", "lower", "upper", "p_positive", "p_negative") %in%
      names(out$by_configuration)
  ))

  inside <- vapply(c(0.01, -0.02, 0.00, 0.02), draws, numeric(4000L))
  colnames(inside) <- configs
  expect_identical(decide(estimate_from(inside))$decision, "practical_equivalence")

  straddle <- vapply(c(0.10, 0.10, 0.10, 0.10), draws, numeric(4000L))
  colnames(straddle) <- configs
  expect_identical(decide(estimate_from(straddle))$decision, "inconclusive")

  expect_identical(
    decide(estimate_from(m), diagnostics_passed = FALSE)$decision,
    "inconclusive"
  )

  split <- vapply(c(0.30, -0.30, 0.30, -0.30), draws, numeric(4000L))
  colnames(split) <- configs
  expect_identical(decide(estimate_from(split))$sign_heterogeneous, TRUE)
})
