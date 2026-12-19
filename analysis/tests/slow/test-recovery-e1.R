# --------------------------------------------------------------------------------------------
# E1, A2 vs A3 (PE1 structure): fit_binary, fit_categorical, fit_cumulative on the same data.
# Per configuration, A3's logit is solved so that its standardized P(stage >= 3) is
# E1_REFERENCE_P and A2's so that the configuration's standardized RD equals the target
# (hence also the average).
#
# Why a low reference rate: "practical equivalence" under the null needs the whole 95%
# interval inside [-0.10, 0.10]. At n = 60 per cell and configuration, the interval half-width
# was 0.065 at P = 0.15 (first run), so equivalence would need |estimate| <= 0.035 (about
# 1 SE): only about 70% of null datasets. At P = 0.06 the expected half-width is about 0.045,
# so equivalence needs |estimate| <= 0.055 (about 2.4 SE, about 98% of null datasets); the
# test then checks the code, not the luck of one dataset. The same reasoning sets
# E2_REFERENCE_CIF (test-recovery-e2.R).
E1_REFERENCE_P <- 0.06

E1_SEEDS <- c(null = 4101L, rd25 = 4201L)   # separate seeds: independent datasets per truth
e1_logits <- function(tr, rd, reference = E1_REFERENCE_P) {
  v <- c()
  for (cf in cfgs) {
    v[paste("nsr", "A3", cf, sep = "|")] <-
      solve_for(function(l) truth_binary_p(tr, "A3", cf, l), reference)
    v[paste("nsr", "A2", cf, sep = "|")] <-
      solve_for(function(l) truth_binary_p(tr, "A2", cf, l), reference + rd)
  }
  v
}
e1_true_rd <- function(tr) {
  mean(vapply(cfgs, function(cf) truth_binary_p(tr, "A2", cf) - truth_binary_p(tr, "A3", cf), 0))
}
# The base simulation fixes the realized random effects for the seed; the cell logits are then
# solved against them and the data simulated again with the same seed (same effects).
e1_data <- function(seed, rd, reference) {
  base <- simulate_mock("e1", seed = seed, n_per_cell = RECOVERY_N, truth = "fixed",
                        design = "phase1")
  m <- simulate_mock("e1", seed = seed, n_per_cell = RECOVERY_N, truth = "fixed",
                     design = "phase1", truth_values = list(cell_logits = e1_logits(base$truth, rd, reference)))
  b <- model_frame(m, "binary")
  b <- b[b$cell_id %in% c("A2", "A3"), ]
  b$x_pe1 <- ifelse(b$cell_id == "A2", 0.5, -0.5)
  list(base = base, mock = m, frame = b, true_rd = e1_true_rd(m$truth))
}
e1 <- lapply(stats::setNames(names(truths), names(truths)), function(k) {
  e1_data(E1_SEEDS[[k]], truths[[k]], E1_REFERENCE_P)
})
e1_contrast <- data.frame(cell_id = c("A2", "A3"), weight = c(1, -1))

test_that("E1 recovery data: realized effects shared, truths as targeted", {
  for (k in names(truths)) {
    expect_equal(e1[[k]]$mock$truth$effects, e1[[k]]$base$truth$effects)
    expect_equal(e1[[k]]$true_rd, truths[[k]], tolerance = 1e-8)
    # P(direct_modification) = P(stage >= 3) in E1 (dictionary §6.1 precedence).
    f <- e1[[k]]$frame
    expect_identical(f$direct_modification, f$rma_stage >= 3L)
  }
})

for (k in names(truths)) {
  test_that(sprintf("fit_binary recovers PE1-type RD (%s)", k), {
    d <- e1[[k]]
    check_recovery("binary", k, d$true_rd, expected[[k]], function() {
      fit_binary(d$frame, "direct_modification", slopes = "x_pe1",
                 fit_id = paste0("recovery-binary-", k), master_seed = RECOVERY_MASTER_SEED)
    }, e1_contrast, d$frame)
  })
}

for (k in names(truths)) {
  test_that(sprintf("fit_categorical recovers P(direct_modification) RD (%s)", k), {
    d <- e1[[k]]
    check_recovery("categorical", k, d$true_rd, expected[[k]], function() {
      fit_categorical(d$frame, "response_category", reference = "no_engagement",
                      fit_id = paste0("recovery-categorical-", k),
                      master_seed = RECOVERY_MASTER_SEED)
    }, e1_contrast, d$frame, event = "direct_modification")
  })
}

# The mock generator's stage detail (4 vs 3, 2/1/0 below 3) uses fixed conditional rates, so
# its rma_stage is not proportional-odds and a cumulative logit cannot recover a P(stage >= 3)
# contrast from it (at RD 0.25 it gave about 0.18: attenuation from pooling the thresholds).
# For fit_cumulative, rma_stage is therefore redrawn from a known cumulative logit on the
# same design and realized effects: P(stage >= j) = plogis(eta - tau_j) with eta the
# generator's stage >= 3 linear predictor (cell logit, item, environment, day-block, slope) and
# tau_3 = 0, so P(stage >= 3) and the true RD are those of the binary truth.
#
# Reference rate: the null keeps the E1 data (A3 at 0.06; the PO model is efficient, so
# equivalence is likely). For RD 0.25 a separate dataset has A3 at 0.30: with the reference
# cell at 0.06 the SAP threshold prior Normal(0, 1.5) (SAP §4.2) is informative (thresholds
# about 2.7 logits above the reference linear predictor are pulled towards 0), which
# overestimates the reference arm and attenuates the RD by about 0.01 to 0.02 at n = 60 (seen
# in development: 0.180 under the SAP prior, 0.194 with prior SD 10, on data with raw RD
# 0.198). That is a property of the SAP prior, not of the code, and is reported separately;
# this test checks the code where the prior is not dominant.
E1_CUM_REFERENCE_P <- c(null = E1_REFERENCE_P, rd25 = 0.30)
e1_cum <- list(null = e1$null, rd25 = e1_data(E1_SEEDS[["rd25"]] + 100L, truths[["rd25"]],
                                              E1_CUM_REFERENCE_P[["rd25"]]))
PO_TAU <- c(-1.5, -0.5, 0, 0.3)
po_stage <- function(mock, frame, seed) {
  eta <- vapply(seq_len(nrow(frame)), function(i) eta_binary(mock$truth, "nsr", frame[i, ]), 0)
  with_local_seed(seed, {
    eps <- stats::rlogis(nrow(frame))
    vapply(eta + eps, function(v) sum(v > PO_TAU), 0L)
  })
}

for (k in names(truths)) {
  test_that(sprintf("fit_cumulative recovers P(stage >= 3) RD (%s)", k), {
    d <- e1_cum[[k]]
    expect_equal(d$true_rd, truths[[k]], tolerance = 1e-8)
    d$frame$rma_stage <- po_stage(d$mock, d$frame, seed = E1_SEEDS[[k]] + 10L)
    expect_setequal(unique(d$frame$rma_stage), 0:4)
    check_recovery("cumulative", k, d$true_rd, expected[[k]], function() {
      fit_cumulative(d$frame, "rma_stage", reference_cell = "A3",
                     fit_id = paste0("recovery-cumulative-", k),
                     master_seed = RECOVERY_MASTER_SEED)
    }, e1_contrast, d$frame, event = c("3", "4"))
  })
}
