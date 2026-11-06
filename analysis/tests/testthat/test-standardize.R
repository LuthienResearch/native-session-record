test_that("standardize: contract", {
  expect_args(standardize, c("fit", "contrast", "data", "n_mc", "seed"))
  expect_identical(formals(standardize)$n_mc, 1000L)
})
