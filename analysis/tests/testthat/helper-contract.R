# Contract helpers. Under `make check-r` (testthat::test_dir with load_package = "none")
# the package is not installed, so its R/ files are sourced here; under R CMD check the
# installed namespace already provides the functions.
if (!exists("decide", mode = "function")) {
  for (f in sort(list.files(test_path("..", "..", "R"), pattern = "[.]R$", full.names = TRUE))) {
    sys.source(f, envir = environment())
  }
}

expect_args <- function(fn, expected) {
  expect_identical(names(formals(fn)), expected)
}

# Evaluates `expr`; skips the test while the function under test is still a stub, so
# return-shape expectations become active as soon as it is implemented.
or_skip_stub <- function(expr) {
  tryCatch(expr, error = function(e) {
    if (identical(conditionMessage(e), "not implemented")) skip("stub: not implemented")
    stop(e)
  })
}
