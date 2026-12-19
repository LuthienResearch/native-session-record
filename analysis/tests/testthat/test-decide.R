estimate_from <- function(by_configuration) {
  structure(
    list(by_configuration = by_configuration, average = rowMeans(by_configuration)),
    class = "nsr_standardized"
  )
}

draws <- function(mean, sd = 0.01, n = 4000L) {
  stats::qnorm(stats::ppoints(n), mean, sd)
}

configs <- c("oc-claude", "cc-claude", "oc-m2", "cc-m2")

test_that("decide: contract", {
  expect_args(
    decide,
    c("estimate", "rope", "level", "heterogeneity_threshold", "diagnostics_passed")
  )
  f <- formals(decide)
  expect_identical(c(f$rope, f$level, f$heterogeneity_threshold), c(0.10, 0.95, 0.90))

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

test_that("rope_decision: closed ROPE, SAP §9.1 / ruling R21", {
  r <- 0.10
  expect_identical(rope_decision(0.12, 0.30, r), "supports_difference")
  expect_identical(rope_decision(-0.40, -0.11, r), "supports_difference")
  expect_identical(rope_decision(-0.05, 0.05, r), "practical_equivalence")
  # Touching the boundary from inside: equivalence.
  expect_identical(rope_decision(-0.10, 0.10, r), "practical_equivalence")
  expect_identical(rope_decision(-0.10, 0.00, r), "practical_equivalence")
  expect_identical(rope_decision(0.00, 0.10, r), "practical_equivalence")
  # Touching it from outside: inconclusive.
  expect_identical(rope_decision(0.10, 0.30, r), "inconclusive")
  expect_identical(rope_decision(-0.30, -0.10, r), "inconclusive")
  # Straddling.
  expect_identical(rope_decision(0.05, 0.20, r), "inconclusive")
  expect_identical(rope_decision(-0.20, 0.20, r), "inconclusive")
  expect_error(rope_decision(0.2, 0.1, r), "lower > upper")
})

test_that("decide: exact boundary intervals from draws", {
  # The average is given directly so no floating-point averaging moves the boundary.
  exact <- function(x) {
    structure(list(by_configuration = matrix(x, length(x), 4L, dimnames = list(NULL, configs)),
                   average = x), class = "nsr_standardized")
  }
  # All draws at +0.10: interval [0.10, 0.10] lies inside the closed ROPE.
  expect_identical(decide(exact(rep(0.10, 4000L)))$decision, "practical_equivalence")
  expect_identical(decide(exact(rep(-0.10, 4000L)))$decision, "practical_equivalence")
  # Lower quantile exactly 0.10, upper above: touches from outside -> inconclusive.
  x <- c(rep(0.10, 2000L), seq(0.11, 0.30, length.out = 2000L))
  out <- decide(exact(x))
  expect_identical(unname(out$interval[["lower"]]), 0.10)
  expect_identical(out$decision, "inconclusive")
  expect_identical(decide(exact(-x))$decision, "inconclusive")
  # Lower just above 0.10: supports a difference.
  expect_identical(decide(exact(x + 1e-9))$decision, "supports_difference")
})

test_that("decide: interval, medians and per-configuration probabilities", {
  m <- vapply(c(0.30, 0.25, 0.35, 0.30), draws, numeric(4000L))
  colnames(m) <- configs
  out <- decide(estimate_from(m))
  avg <- rowMeans(m)
  expect_equal(unname(out$interval), unname(stats::quantile(avg, c(0.025, 0.975))))
  expect_equal(out$median, stats::median(avg))
  expect_identical(out$by_configuration$configuration_id, configs)
  expect_equal(out$by_configuration$p_positive, rep(1, 4))
  expect_equal(out$by_configuration$p_negative, rep(0, 4))
  # A wider level gives a wider interval.
  w <- decide(estimate_from(m), level = 0.99)$interval
  expect_true(w[["lower"]] < out$interval[["lower"]] && w[["upper"]] > out$interval[["upper"]])
})

test_that("decide: heterogeneity needs both signs at the threshold", {
  one_sided <- vapply(c(0.30, 0.00, 0.30, 0.01), draws, numeric(4000L))
  colnames(one_sided) <- configs
  expect_false(decide(estimate_from(one_sided))$sign_heterogeneous)
  # P(RD_c < 0) just below 0.90 in the negative configuration: not flagged.
  neg <- stats::qnorm(stats::ppoints(4000L), -0.012, 0.01)  # P(< 0) ~ 0.885
  m <- cbind(draws(0.3), neg, draws(0.3), draws(0.3))
  colnames(m) <- configs
  expect_lt(mean(neg < 0), 0.90)
  expect_false(decide(estimate_from(m))$sign_heterogeneous)
  m[, 2] <- stats::qnorm(stats::ppoints(4000L), -0.02, 0.01)  # P(< 0) ~ 0.977
  expect_true(decide(estimate_from(m))$sign_heterogeneous)
  # The flag does not change the decision on the average.
  expect_identical(decide(estimate_from(m))$decision, "supports_difference")
})

test_that("decide: argument checks", {
  m <- matrix(0, 10, 4, dimnames = list(NULL, configs))
  expect_error(decide(list(average = 1)), "nsr_standardized")
  expect_error(decide(estimate_from(m), rope = 0), "rope")
  expect_error(decide(estimate_from(m), level = 1), "level")
  expect_error(decide(estimate_from(m), diagnostics_passed = NA), "diagnostics_passed")
})
