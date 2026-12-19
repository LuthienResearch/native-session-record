# --------------------------------------------------------------------------------------------
# E2 hazard-exact (decision 0011 §6), A2 vs C1: RD of the cumulative incidence of onset by the
# last round. C1's onset effect per configuration is set so that its CIF is the reference
# value, A2's so that the configuration's RD equals the target.
#
# Reference CIF per truth. Null: 0.08, a low-variance regime so that practical equivalence is
# likely (at CIF 0.15 the null interval half-width was about 0.06; see test-recovery-e1.R for
# the reasoning). RD 0.25: 0.30. At CIF 0.08 the per-round onset hazard of the reference cell
# is about 0.01 (logit about -4.7), where the SAP prior Normal(0, 1.5) on the round baselines
# (SAP §3.1, §5.2) is strongly informative and pulls the reference arm up: in development the
# RD 0.25 fit gave 0.168 [0.100, 0.239] on data with raw RD about 0.20. That is a property of
# the SAP prior for rare per-round events, reported separately; this test checks the code at a
# per-round hazard where the prior is not dominant.
E2_REFERENCE_CIF <- c(null = 0.08, rd25 = 0.30)

E2_SEEDS <- c(null = 4102L, rd25 = 4202L)
e2_effects <- function(tr, rd, reference) {
  v <- tr$hazard$onset_effect
  for (cf in cfgs) {
    v[[paste("C1", cf, sep = "|")]] <-
      solve_for(function(e) truth_cif(tr, "C1", cf, e), reference)
    v[[paste("A2", cf, sep = "|")]] <-
      solve_for(function(e) truth_cif(tr, "A2", cf, e), reference + rd)
  }
  v
}
e2_true_rd <- function(tr) {
  mean(vapply(cfgs, function(cf) truth_cif(tr, "A2", cf) - truth_cif(tr, "C1", cf), 0))
}
e2 <- lapply(stats::setNames(names(truths), names(truths)), function(k) {
  base <- simulate_mock("e2", seed = E2_SEEDS[[k]], n_per_cell = RECOVERY_N, truth = "fixed",
                        hazard_exact = TRUE, design = "phase1")
  m <- simulate_mock("e2", seed = E2_SEEDS[[k]], n_per_cell = RECOVERY_N, truth = "fixed",
                     hazard_exact = TRUE, design = "phase1", truth_values = list(
                       hazard = list(onset_effect = e2_effects(base$truth, truths[[k]],
                                                              E2_REFERENCE_CIF[[k]]))))
  h <- model_frame(m, "hazard")
  list(base = base, mock = m, frame = h[h$cell_id %in% c("A2", "C1"), ],
       true_rd = e2_true_rd(m$truth))
})

test_that("E2 recovery data: realized effects shared, truths as targeted, all rounds at risk", {
  for (k in names(truths)) {
    expect_equal(e2[[k]]$mock$truth$effects, e2[[k]]$base$truth$effects)
    expect_equal(e2[[k]]$true_rd, truths[[k]], tolerance = 1e-8)
    expect_identical(sort(unique(e2[[k]]$frame$round_index)), 0:(MOCK_ROUNDS - 1L))
  }
})

for (k in names(truths)) {
  test_that(sprintf("fit_hazard recovers the CIF RD by the last round (%s)", k), {
    d <- e2[[k]]
    r <- check_recovery("hazard", k, d$true_rd, expected[[k]], function() {
      fit_hazard(d$frame, cells = c("C1", "A2"), fit_id = paste0("recovery-hazard-", k),
                 master_seed = RECOVERY_MASTER_SEED)
    }, data.frame(cell_id = c("A2", "C1"), weight = c(1, -1)), d$frame,
    event = list(outcome = "onset", round = MOCK_ROUNDS - 1L))
    expect_identical(r$fit$meta$extra$rounds, 0:(MOCK_ROUNDS - 1L))
  })
}
