common <- c("prior_sd", "fit_id", "master_seed")

test_that("fit_binary: contract", {
  expect_args(fit_binary, c("data", "endpoint", "slopes", "by_target", "trend", "engine", common))
  expect_identical(eval(formals(fit_binary)$engine), c("brms", "glmmTMB", "brglm2"))
  expect_identical(formals(fit_binary)$prior_sd, 1.5)
})

test_that("fit_categorical: contract", {
  expect_args(fit_categorical, c("data", "endpoint", "reference", "misclassification", common))
})

test_that("fit_cumulative: contract", {
  expect_args(fit_cumulative, c("data", "endpoint", "reference_cell", common))
  expect_identical(formals(fit_cumulative)$endpoint, "rma_stage")
})

test_that("fit_hazard: contract", {
  expect_args(fit_hazard, c("data", "cells", common))
})

test_that("fit_choice: contract", {
  expect_args(fit_choice, c("data", "model", common))
  expect_identical(
    eval(formals(fit_choice)$model),
    c("block_a", "error_contingency", "first_choice")
  )
})
