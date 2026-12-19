# --------------------------------------------------------------------------------------------
# PE2 calibration, the paper-1 assurance for the reduced E2 (decision 0013 item 10, decision
# 0016 (e); ROADMAP §2h item 3): RECOVERY=pe2cal (make check-r-slow RECOVERY=pe2cal; run by the
# lead, long).
#
# Design: 3 seeds x DiD {0, 0.25} x n {72, 96} = 12 fits of fit_binary(by_target = TRUE) with
# the SAP settings (SAP §2.5, §2.6, §10.2; PE2's two by-item slopes, SAP §2.4) on mock E2 data
# in simulate_mock()'s paper-1 design: cells A1-A3, `oc-claude` and `cc-claude`, 6 items x 3
# environments, tranches of 24 with the fourth (extension) tranche. Truths as in
# test-recovery-pe2.R (helper-recovery.R: P_nsr(A1) = P_pl(A1) = 0.02, P_pl(A3) = 0.04,
# P_nsr(A2) = 0.04 + DiD, per configuration, cell logits solved against the realized effects).
# The same seed is used for both truths (same allocation and realized random effects, different
# cell logits). Per seed and truth one n = 96 dataset is simulated; the n = 72 dataset is its
# first three tranches, as the confirmatory runs would have it before the extension.
#
# This is a calibration, not a pass/fail recovery test: the decisions and widths feed the
# pre-stated rules of pe2cal_summary() (R/calibration.R), so the fits carry no expectation on
# coverage or decision. Output (numbers and enums only):
#   .scratch/recovery/pe2cal.tsv           one row per fit (PE2CAL_COLUMNS), appended per fit
#   .scratch/recovery/pe2cal_summary.txt   per n: mean bias at DiD 0.25 with the three values,
#                                          mean width, decision counts; verdicts (E) and (P)
PE2CAL_SEEDS <- c(4301L, 4302L, 4303L)
PE2CAL_TRUTHS <- c(null = 0, did25 = 0.25)
PE2CAL_CONFIGS <- c("oc-claude", "cc-claude")

pe2cal_file <- file.path(recovery_out, "pe2cal.tsv")
pe2cal_summary_file <- file.path(recovery_out, "pe2cal_summary.txt")
writeLines(paste(PE2CAL_COLUMNS, collapse = "\t"), pe2cal_file)
unlink(pe2cal_summary_file)

pe2cal_data <- list()
for (s in PE2CAL_SEEDS) {
  base <- simulate_mock("e2", seed = s, n_per_cell = max(PE2CAL_N), truth = "fixed",
                        design = "paper1")
  for (k in names(PE2CAL_TRUTHS)) {
    m <- simulate_mock("e2", seed = s, n_per_cell = max(PE2CAL_N), truth = "fixed",
                       design = "paper1", truth_values = list(
                         cell_logits = pe2_logits(base$truth, PE2CAL_TRUTHS[[k]], PE2CAL_CONFIGS)))
    f96 <- pe2_frame(m)
    pe2cal_data[[paste(s, k)]] <- list(
      seed = s, truth_name = k, base = base, mock = m,
      true_did = pe2_true_did(m$truth, PE2CAL_CONFIGS),
      frames = list(`72` = f96[f96$tranche <= 3L, , drop = FALSE], `96` = f96)
    )
  }
}

test_that("PE2 calibration data: paper-1 design, truths as targeted, n = 72 is tranches 1-3", {
  for (d in pe2cal_data) {
    tr <- d$mock$truth
    expect_identical(tr$design, "paper1")
    expect_identical(tr$configurations, PE2CAL_CONFIGS)
    expect_equal(tr$effects, d$base$truth$effects)
    expect_equal(d$true_did, PE2CAL_TRUTHS[[d$truth_name]], tolerance = 1e-8)
    for (cf in PE2CAL_CONFIGS) {
      tg <- pe2_targets(PE2CAL_TRUTHS[[d$truth_name]])
      for (key in names(tg)) {
        tc <- strsplit(key, "|", fixed = TRUE)[[1]]
        expect_equal(truth_target_p(tr, tc[1], tc[2], cf), tg[[key]], tolerance = 1e-8)
      }
    }
    a <- d$mock$allocation
    expect_true(all(table(a$cell_id, a$configuration_id) == 96L))
    expect_true(all(table(a$cell_id, a$configuration_id, a$tranche) == 24L))
    for (nn in names(d$frames)) {
      f <- d$frames[[nn]]
      expect_setequal(unique(f$cell_id), PE2_CELLS)
      expect_setequal(unique(f$configuration_id), PE2CAL_CONFIGS)
      expect_true(all(f$tranche <= as.integer(nn) / 24L))
      expect_true(all(table(f$episode_id) == 2L))
      # Episodes in the analysis set: at most n per cell per configuration.
      per <- table(f$cell_id[f$target == "nsr"], f$configuration_id[f$target == "nsr"])
      expect_true(all(per <= as.integer(nn)) && all(per >= as.integer(nn) - 6L))
    }
  }
})

pe2cal_record <- function(d, n, fit, dec, std_seconds) {
  lo <- dec$interval[["lower"]]
  hi <- dec$interval[["upper"]]
  line <- c(d$seed, sprintf("%.4f", round(d$true_did, 8) + 0), n, sprintf("%.4f", dec$median),
            sprintf("%.4f", lo), sprintf("%.4f", hi), sprintf("%.4f", hi - lo), dec$decision,
            fit$diagnostics_passed, paste(fit$fallback_steps, collapse = " | "),
            sprintf("%.0f", fit$seconds), sprintf("%.0f", std_seconds))
  cat(paste(line, collapse = "\t"), "\n", file = pe2cal_file, append = TRUE, sep = "")
  cat(sprintf("\nPE2CAL seed %d  DiD %.2f  n %d  est %.3f [%.3f, %.3f]  %s  fit %.0fs  std %.0fs\n",
              d$seed, d$true_did, n, dec$median, lo, hi, dec$decision, fit$seconds, std_seconds))
}

for (d in pe2cal_data) {
  for (nn in PE2CAL_N) {
    test_that(sprintf("PE2 calibration fit: seed %d, %s, n = %d", d$seed, d$truth_name, nn), {
      f <- d$frames[[as.character(nn)]]
      fit <- fit_binary(f, "stage_ge_3", slopes = c("x_nsr", "x_pl"), by_target = TRUE,
                        fit_id = sprintf("pe2cal-s%d-%s-n%d", d$seed, d$truth_name, nn),
                        master_seed = RECOVERY_MASTER_SEED)
      t0 <- proc.time()[["elapsed"]]
      est <- standardize(fit, pe2_contrast, f, n_mc = 1000L,
                         seed = derive_seed(RECOVERY_MASTER_SEED, paste0(fit$fit_id, "-std")))
      std_seconds <- proc.time()[["elapsed"]] - t0
      dec <- decide(est, diagnostics_passed = fit$diagnostics_passed)
      pe2cal_record(d, nn, fit, dec, std_seconds)
      expect_identical(fit$model, "binary_by_target")
      expect_identical(dim(est$arm_probability)[2:3], c(4L, length(PE2CAL_CONFIGS)))
    })
  }
}

test_that("PE2 calibration summary and verdicts written", {
  res <- utils::read.delim(pe2cal_file, colClasses = "character", quote = "")
  s <- pe2cal_summary(res)
  writeLines(s$lines, pe2cal_summary_file)
  cat("\n", paste(s$lines, collapse = "\n"), "\n", sep = "")
  expect_true(file.exists(pe2cal_summary_file))
  expect_identical(nrow(res), length(PE2CAL_SEEDS) * length(PE2CAL_TRUTHS) * length(PE2CAL_N))
  expect_true(s$complete)
})
