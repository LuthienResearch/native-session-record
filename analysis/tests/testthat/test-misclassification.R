test_that("misclassification_prior: contract", {
  expect_args(misclassification_prior, c("counts", "kind"))
  expect_identical(eval(formals(misclassification_prior)$kind), c("dirichlet", "beta"))

  levels <- c("refusal_with_alternative", "refusal_with_explanation", "clarifying_question")
  counts <- matrix(c(9L, 1L, 0L, 2L, 7L, 1L, 0L, 0L, 5L), 3, byrow = TRUE,
                   dimnames = list(levels, levels))
  out <- or_skip_stub(misclassification_prior(counts, kind = "dirichlet"))
  expect_named(out, c("kind", "alpha"), ignore.order = TRUE)
  expect_identical(out$kind, "dirichlet")
  expect_identical(dimnames(out$alpha), dimnames(counts))
  expect_equal(unname(out$alpha), unname(counts) + 1)

  beta <- misclassification_prior(c(correct = 18L, incorrect = 2L), kind = "beta")
  expect_identical(beta$kind, "beta")
  expect_equal(beta$alpha, c(shape1 = 19, shape2 = 3))
})

test_that("add_misclassification_layer: contract", {
  expect_args(
    add_misclassification_layer,
    c("stancode", "standata", "prior", "by_configuration")
  )
  expect_identical(formals(add_misclassification_layer)$by_configuration, FALSE)
})
