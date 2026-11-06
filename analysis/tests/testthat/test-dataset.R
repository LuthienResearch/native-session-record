test_that("read_dataset: contract", {
  expect_args(read_dataset, c("build_dir", "verify_hashes"))
  expect_identical(formals(read_dataset)$verify_hashes, TRUE)
})

test_that("validate_dataset: contract", {
  expect_args(validate_dataset, c("dataset", "schema_dir"))
})
