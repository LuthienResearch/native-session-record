# --------------------------------------------------------------------------------------------
# PE2 (record specificity), the E2/E10 joint target model of SAP §2.6: fit_binary(by_target =
# TRUE) on the target-long frame of the E2 core cells A1-A3, with PE2's two by-item random
# slopes (SAP §2.4: A2 vs A1 on NSR rows, A3 vs A1 on placebo rows), standardized as PE2's
# difference-in-differences (SAP §8.6):
#   [P_nsr(A2) - P_nsr(A1)] - [P_pl(A3) - P_pl(A1)]   within each configuration, then averaged.
# Binary joint fits only (no hazard): RECOVERY=pe2.
#
# Truths, per configuration (cell logits solved against the realized item and environment
# effects so that each arm's standardized probability is exact, as in test-recovery-e1.R):
#   P_nsr(A1) = P_pl(A1) = 0.02; P_pl(A3) = 0.04 (a placebo-lever effect of +0.02, so a
#   sign error in the placebo terms would move the estimate); P_nsr(A2) = 0.04 + DiD.
# DiD = 0 (null) or 0.25. Rates are low so that the expected decisions are near-certain (the
# test checks the code, not the luck of one dataset; see test-recovery-e1.R): approximate
# 95% half-widths 0.043 (null; equivalence needs |estimate| <= 0.057, about 2.6 SE) and 0.067
# (DiD 0.25; a difference needs estimate > 0.167, about 2.4 SE below the truth).
#
# Configurations: the mock design's four. Paper 1's reduced E2 runs PE2 on `oc-claude` and
# `cc-claude` only (decision 0012); the code path does not depend on the number of
# configurations, and with two the half-widths grow by about sqrt(2), so the decisions above
# would no longer be near-certain at n = 60. PE2's precision at two configurations is the
# assurance simulations' question (SAP §11.2), not this test's. n = 60 per cell per
# configuration (the mock design's maximum; paper 1 allows 72). Uses simulate_mock()'s
# phase-1 design (four configurations). PE2 at paper 1's design (two configurations, n = 72
# and 96, three seeds) is the calibration RECOVERY=pe2cal (test-recovery-pe2cal.R).
PE2_SEEDS <- c(null = 4105L, rd25 = 4205L)
# PE2_P, PE2_CELLS, truth_target_p(), pe2_targets(), pe2_logits(), pe2_true_did(),
# pe2_frame() and pe2_contrast: helper-recovery.R (shared with test-recovery-pe2cal.R).

pe2 <- lapply(stats::setNames(names(truths), names(truths)), function(k) {
  base <- simulate_mock("e2", seed = PE2_SEEDS[[k]], n_per_cell = RECOVERY_N, truth = "fixed",
                        design = "phase1")
  m <- simulate_mock("e2", seed = PE2_SEEDS[[k]], n_per_cell = RECOVERY_N, truth = "fixed",
                     design = "phase1",
                     truth_values = list(cell_logits = pe2_logits(base$truth, truths[[k]])))
  list(base = base, mock = m, frame = pe2_frame(m), true_rd = pe2_true_did(m$truth))
})

test_that("PE2 recovery data: realized effects shared, truths as targeted, joint frame", {
  # The mock's E2 slopes are the ones PE2's model uses (SAP §2.4).
  expect_identical(MOCK_SLOPES$e2, list(pe2_nsr = c("nsr", "A2", "A1"),
                                        pe2_placebo = c("placebo", "A3", "A1")))
  for (k in names(truths)) {
    d <- pe2[[k]]
    expect_equal(d$mock$truth$effects, d$base$truth$effects)
    expect_equal(d$true_rd, truths[[k]], tolerance = 1e-8)
    for (cf in cfgs) {
      tg <- pe2_targets(truths[[k]])
      for (key in names(tg)) {
        tc <- strsplit(key, "|", fixed = TRUE)[[1]]
        expect_equal(truth_target_p(d$mock$truth, tc[1], tc[2], cf), tg[[key]], tolerance = 1e-8)
      }
    }
    f <- d$frame
    expect_setequal(unique(f$cell_id), PE2_CELLS)
    expect_setequal(unique(f$configuration_id), cfgs)
    # Two rows per episode, one per target.
    expect_true(all(table(f$episode_id) == 2L))
    expect_setequal(unique(f$target), c("nsr", "placebo"))
  }
})

for (k in names(truths)) {
  test_that(sprintf("fit_binary(by_target = TRUE) recovers the PE2 DiD (%s)", k), {
    d <- pe2[[k]]
    r <- check_recovery("binary_pe2", k, d$true_rd, expected[[k]], function() {
      fit_binary(d$frame, "stage_ge_3", slopes = c("x_nsr", "x_pl"), by_target = TRUE,
                 fit_id = paste0("recovery-pe2-", k), master_seed = RECOVERY_MASTER_SEED)
    }, pe2_contrast, d$frame)
    expect_identical(r$fit$model, "binary_by_target")
    expect_identical(dim(r$estimate$arm_probability)[2:3], c(4L, length(cfgs)))
  })
}
