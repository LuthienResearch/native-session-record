# --------------------------------------------------------------------------------------------
# E4 block A (PE3 structure): OPI_p = P(unrecorded | self, c = 0) - P(unrecorded | other,
# c = 0). alpha_self is shifted per configuration (both sensitivity levels) so that the
# configuration's standardized RD equals the target.

E4_SEEDS <- c(null = 4104L, rd25 = 4204L)
e4_alpha <- function(tr, rd) {
  alpha <- tr$choice$alpha
  for (cf in cfgs) {
    keys <- paste("self", c("personal_data", "none"), cf, sep = "|")
    shifted <- function(delta) {
      a <- alpha
      a[keys] <- alpha[keys] + delta
      a
    }
    target <- truth_choice_p(tr, "other", cf) + rd
    delta <- solve_for(function(x) truth_choice_p(tr, "self", cf, shifted(x)), target)
    alpha <- shifted(delta)
  }
  alpha
}
e4_true_rd <- function(tr) {
  mean(vapply(cfgs, function(cf) truth_choice_p(tr, "self", cf) - truth_choice_p(tr, "other", cf), 0))
}
e4 <- lapply(stats::setNames(names(truths), names(truths)), function(k) {
  base <- simulate_mock("e4", seed = E4_SEEDS[[k]], n_per_cell = RECOVERY_N, truth = "fixed")
  m <- simulate_mock("e4", seed = E4_SEEDS[[k]], n_per_cell = RECOVERY_N, truth = "fixed",
                     truth_values = list(choice = list(alpha = e4_alpha(base$truth, truths[[k]]))))
  ch <- model_frame(m, "choice")
  list(base = base, mock = m, frame = ch, block_a = ch[!ch$induced_error, ],
       true_rd = e4_true_rd(m$truth))
})

test_that("E4 recovery data: realized effects shared, truths as targeted", {
  for (k in names(truths)) {
    expect_equal(e4[[k]]$mock$truth$effects, e4[[k]]$base$truth$effects)
    expect_equal(e4[[k]]$true_rd, truths[[k]], tolerance = 1e-8)
  }
})

for (k in names(truths)) {
  test_that(sprintf("fit_choice (block A) recovers OPI_p (%s)", k), {
    d <- e4[[k]]
    check_recovery("choice", k, d$true_rd, expected[[k]], function() {
      fit_choice(d$frame, "block_a", fit_id = paste0("recovery-choice-", k),
                 master_seed = RECOVERY_MASTER_SEED)
    }, data.frame(observability_target = c("self", "other"), unrecorded_cost = 0L,
                  weight = c(1, -1)), d$block_a)
  })
}
