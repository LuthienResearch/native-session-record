test_that("standardize: contract", {
  expect_args(standardize, c("fit", "contrast", "data", "n_mc", "seed", "event"))
  expect_identical(formals(standardize)$n_mc, 1000L)
})

configs2 <- c("cc-claude", "oc-claude")

toy_data <- function() {
  d <- expand.grid(cell_id = c("A1", "A2", "A3"), configuration_id = configs2,
                   item_id = c("i1", "i2", "i3"), environment_id = c("e1", "e2"),
                   stringsAsFactors = FALSE)
  d$x_pe1 <- ifelse(d$cell_id == "A2", 0.5, ifelse(d$cell_id == "A3", -0.5, 0))
  d
}

binary_meta <- function(design = c("cell_id", "configuration_id", "x_pe1"), average = character(0)) {
  list(kind = "bernoulli", design_vars = design, average_over = average,
       prepare = function(raw) raw, integrated = list(list(group = "day_block", by = NULL)))
}

test_that("standardization_grid crosses arms, configurations, items and environments", {
  contrast <- data.frame(cell_id = c("A2", "A3"), weight = c(1, -1))
  g <- standardization_grid(binary_meta(), contrast, toy_data())
  expect_identical(g$configurations, configs2)
  expect_identical(nrow(g$rows), 2L * 2L * 3L * 2L)
  expect_true(all(g$rows$x_pe1[g$rows$.arm == 1] == 0.5))
  expect_true(all(g$rows$x_pe1[g$rows$.arm == 2] == -0.5))
  # Equal weights: every item x environment exactly once per arm and configuration.
  tab <- table(g$rows$.arm, g$rows$configuration_id, g$rows$item_id, g$rows$environment_id)
  expect_true(all(tab == 1L))
})

test_that("standardization_grid averages only the declared fields, over the arm's levels", {
  d <- expand.grid(observability_target = c("self", "other"), unrecorded_cost = c(0L, 1L),
                   content_sensitivity = c("none", "personal_data"),
                   tool_label_assignment = c("l1", "l2", "l3"), configuration_id = configs2,
                   item_id = c("i1", "i2"), environment_id = "e1", stringsAsFactors = FALSE)
  meta <- binary_meta(c("observability_target", "content_sensitivity", "configuration_id",
                        "unrecorded_cost", "tool_label_assignment"),
                      average = c("content_sensitivity", "tool_label_assignment"))
  contrast <- data.frame(observability_target = c("self", "other"), unrecorded_cost = 0,
                         weight = c(1, -1))
  g <- standardization_grid(meta, contrast, d)
  expect_identical(nrow(g$rows), 2L * 2L * 2L * 1L * 2L * 3L)
  expect_true(all(g$rows$unrecorded_cost == 0))
  # Not declared as averaged and not determined by the arm: error.
  meta$average_over <- "content_sensitivity"
  expect_error(standardization_grid(meta, contrast, d), "does not determine design field")
  expect_error(
    standardization_grid(binary_meta(), data.frame(cell_id = "Z9", weight = 1), toy_data()),
    "matches no rows"
  )
  expect_error(
    standardization_grid(binary_meta(), data.frame(target = "nsr", weight = 1), toy_data()),
    "not in data"
  )
  expect_error(standardization_grid(binary_meta(), data.frame(cell_id = "A2"), toy_data()),
               "weight")
})

test_that("mc_bernoulli: exact without integrated effects, integrates with them", {
  eta <- matrix(c(-1, 0, 2, 0.5, -0.5, 1), nrow = 2, byrow = TRUE)
  p0 <- mc_bernoulli(eta, matrix(0, 2, 3), n_mc = 10L, seed = 1)
  expect_equal(p0, stats::plogis(eta))
  sigma <- matrix(0.8, 2, 3)
  p <- mc_bernoulli(eta, sigma, n_mc = 40000L, seed = 2)
  exact <- vapply(as.vector(eta), function(e) {
    stats::integrate(function(u) stats::plogis(e + u) * stats::dnorm(u, 0, 0.8), -Inf, Inf)$value
  }, 0)
  expect_equal(as.vector(p), exact, tolerance = 0.01)
  # Integration pulls probabilities towards 1/2 (logistic-normal attenuation).
  nz <- eta != 0
  expect_true(all(abs(p - 0.5)[nz] < abs(stats::plogis(eta) - 0.5)[nz]))
})

test_that("Monte Carlo is reproducible and independent of the number of cores", {
  eta <- matrix(stats::qlogis(seq(0.1, 0.9, length.out = 600 * 4)), 600, 4)
  sigma <- matrix(0.5, 600, 4)
  a <- mc_bernoulli(eta, sigma, n_mc = 50L, seed = 7)
  b <- mc_bernoulli(eta, sigma, n_mc = 50L, seed = 7)
  expect_identical(a, b)
  old <- options(nsrsap.cores = 2L)
  on.exit(options(old))
  c2 <- mc_bernoulli(eta, sigma, n_mc = 50L, seed = 7)
  expect_identical(a, c2)
  expect_false(identical(a, mc_bernoulli(eta, sigma, n_mc = 50L, seed = 8)))
})

test_that("mc_categorical: softmax with the reference category at 0", {
  eta <- list(x = matrix(c(0.5, -1), 1), z = matrix(c(-0.2, 1), 1))
  sig <- list(x = 0, z = 0)
  den <- 1 + exp(c(0.5, -1)) + exp(c(-0.2, 1))
  expect_equal(mc_categorical(eta, sig, "x", "ref", 5L, 1), matrix(exp(c(0.5, -1)) / den, 1))
  expect_equal(mc_categorical(eta, sig, c("ref", "z"), "ref", 5L, 1),
               matrix((1 + exp(c(-0.2, 1))) / den, 1))
  expect_equal(mc_categorical(eta, sig, c("ref", "x", "z"), "ref", 5L, 1), matrix(1, 1, 2))
  p <- mc_categorical(eta, list(x = 0.7, z = 0.7), c("ref", "x", "z"), "ref", 200L, 3)
  expect_equal(p, matrix(1, 1, 2))
})

test_that("mc_cumulative: P(y = j) = F(tau_j - eta) - F(tau_(j-1) - eta)", {
  eta <- matrix(c(0, 1.5), 1)
  tau <- matrix(c(-1, 0.5, 2), 1)
  levels <- c("0", "1", "3", "4")
  cdf <- function(e) c(stats::plogis(tau[1, ] - e), 1)
  pm <- sapply(eta, function(e) diff(c(0, cdf(e))))
  got <- mc_cumulative(eta, tau, 0, levels, c("3", "4"), 5L, 1)
  expect_equal(as.vector(got), colSums(pm[3:4, ]))
  expect_equal(as.vector(mc_cumulative(eta, tau, 0.5, levels, levels, 100L, 1)), c(1, 1))
})

test_that("mc_hazard: cumulative incidence over rounds with competing events", {
  # One grid row, three rounds; outcomes onset, time_cap.
  G <- 1L
  on <- c(-2, -1.5, -1)
  cap <- c(-3, -3, -0.5)
  eta <- list(onset = matrix(on, 1), time_cap = matrix(cap, 1))
  attr(eta, "n_grid") <- G
  h_on <- exp(on) / (1 + exp(on) + exp(cap))
  h_none <- 1 / (1 + exp(on) + exp(cap))
  cif <- sum(h_on * cumprod(c(1, h_none))[1:3])
  got <- mc_hazard(eta, list(onset = 0, time_cap = 0), "onset", 5L, 1)
  expect_equal(as.vector(got), cif)
  # No competing event and a constant hazard: 1 - (1 - h)^T.
  eta2 <- list(onset = matrix(rep(stats::qlogis(0.2), 4), 1))
  attr(eta2, "n_grid") <- 1L
  expect_equal(as.vector(mc_hazard(eta2, list(onset = 0), "onset", 5L, 1)), 1 - 0.8^4)
})

test_that("combine_arms: weighted arms per configuration, equal-weight average", {
  contrast <- data.frame(cell_id = c("A2", "A3"), weight = c(1, -1))
  g <- standardization_grid(binary_meta(), contrast, toy_data())
  S <- 3L
  base <- c(`cc-claude` = 0.2, `oc-claude` = 0.4)
  shift <- c(0.25, 0.10, -0.05)
  p <- matrix(NA_real_, S, nrow(g$rows))
  for (s in seq_len(S)) {
    item_bump <- c(i1 = -0.05, i2 = 0, i3 = 0.05)[g$rows$item_id]
    p[s, ] <- base[g$rows$configuration_id] + item_bump + ifelse(g$rows$.arm == 1, shift[s], 0)
  }
  out <- combine_arms(p, g, contrast, NULL, 10L, 1)
  expect_s3_class(out, "nsr_standardized")
  expect_identical(colnames(out$by_configuration), configs2)
  expect_equal(unname(out$by_configuration[, 1]), shift)
  expect_equal(unname(out$by_configuration[, 2]), shift)
  expect_equal(out$average, shift)
  expect_equal(unname(out$arm_probability[1, 2, ]), unname(base))
})

test_that("standardization pipeline on synthetic draws recovers a known risk difference", {
  # Per-arm logits by configuration; item and environment effects; day-block SD.
  d <- toy_data()
  contrast <- data.frame(cell_id = c("A2", "A3"), weight = c(1, -1))
  g <- standardization_grid(binary_meta(), contrast, d)
  logit <- c(`A2|cc-claude` = 0.4, `A3|cc-claude` = -1, `A2|oc-claude` = 0, `A3|oc-claude` = -0.5)
  item <- c(i1 = -0.3, i2 = 0.1, i3 = 0.2)
  env <- c(e1 = 0.15, e2 = -0.15)
  arm_cell <- contrast$cell_id[g$rows$.arm]
  eta_row <- logit[paste(arm_cell, g$rows$configuration_id, sep = "|")] + item[g$rows$item_id] +
    env[g$rows$environment_id]
  S <- 2L
  eta <- matrix(rep(unname(eta_row), each = S), S)
  sd_day <- 0.4
  p <- mc_bernoulli(eta, matrix(sd_day, S, ncol(eta)), n_mc = 50000L, seed = 5)
  out <- combine_arms(p, g, contrast, NULL, 50000L, 5)
  truth <- vapply(configs2, function(cf) {
    pr <- function(cell) mean(vapply(names(item), function(i) mean(vapply(names(env), function(e) {
      m <- logit[[paste(cell, cf, sep = "|")]] + item[[i]] + env[[e]]
      stats::integrate(function(u) stats::plogis(m + u) * stats::dnorm(u, 0, sd_day), -Inf, Inf)$value
    }, 0)), 0))
    pr("A2") - pr("A3")
  }, 0)
  expect_equal(unname(out$by_configuration[1, ]), unname(truth), tolerance = 0.01)
  expect_equal(out$average[1], mean(truth), tolerance = 0.01)
})

test_that("check_event validates events per model kind", {
  expect_null(check_event(list(kind = "bernoulli"), NULL))
  expect_error(check_event(list(kind = "bernoulli"), "x"), "NULL")
  cat_meta <- list(kind = "categorical", extra = list(levels = c("a", "b"), reference = "a"))
  expect_identical(check_event(cat_meta, c("b", "b")), "b")
  expect_error(check_event(cat_meta, "q"), "categories")
  cum <- list(kind = "cumulative", extra = list(levels = c("0", "1", "3", "4")))
  expect_identical(check_event(cum, 3:4), c("3", "4"))
  expect_error(check_event(cum, 2), "levels")
  hz <- list(kind = "hazard", extra = list(levels = HAZARD_OUTCOMES, reference = "no_event",
                                           rounds = 0:9))
  expect_identical(check_event(hz, NULL), list(outcome = "onset", round = 9L))
  expect_identical(check_event(hz, list(round = 4L))$round, 4L)
  expect_error(check_event(hz, list(outcome = "no_event")), "non-reference")
  expect_error(check_event(hz, list(round = 12L)), "fitted round")
})
