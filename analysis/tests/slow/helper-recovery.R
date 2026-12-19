# Recovery tests (make check-r-slow; not part of make check-r). Each fit_*() model is fitted
# with the SAP settings (SAP §10.2, §2.5) to mock data simulated with simulate_mock(truth =
# "fixed") at a known standardized risk difference, once null (RD = 0) and once RD = 0.25.
# The truths are computed here from the generator's parameters and realized item and
# environment effects with the SAP §8 definition (equal weights over the frozen items and
# environments at their realized effects, configurations equally weighted, day-block and
# episode effects integrated over their normal distributions), by deterministic quadrature,
# independently of standardize(). Synthetic data only; no model API.

if (!exists("standardize", mode = "function")) {
  for (f in sort(list.files(test_path("..", "..", "R"), pattern = "[.]R$", full.names = TRUE))) {
    sys.source(f, envir = environment())
  }
}

RECOVERY_MASTER_SEED <- 20261109
truths <- c(null = 0, rd25 = 0.25)
expected <- c(null = "practical_equivalence", rd25 = "supports_difference")
cfgs <- MOCK_CONFIGS$configuration_id
RECOVERY_N <- 60L        # per cell per configuration (the cell maxima of the mock design)
options(nsrsap.cores = max(1L, min(8L, parallel::detectCores() - 4L)))

recovery_out <- Sys.getenv("NSR_RECOVERY_OUT",
                           file.path(test_path(), "..", "..", "..", ".scratch", "recovery"))
dir.create(recovery_out, recursive = TRUE, showWarnings = FALSE)
recovery_file <- file.path(recovery_out, "results.tsv")
if (!exists(".recovery_started")) {
  .recovery_started <- TRUE
  writeLines(paste(c("model", "truth", "true_rd", "median", "lower", "upper", "covered",
                     "decision", "expected", "diagnostics_passed", "slopes_used", "fits_run",
                     "fit_seconds", "standardize_seconds", "rows", "fallback_steps"),
                   collapse = "\t"), recovery_file)
}

# Standard-normal quadrature on a fine grid (deterministic), for E[f(eta + sd Z)].
quad <- local({
  q <- seq(-8, 8, length.out = 1601L)
  w <- stats::dnorm(q)
  list(q = q, w = w / sum(w))
})
lnorm_mean <- function(eta, sd) as.vector(stats::plogis(outer(eta, sd * quad$q, "+")) %*% quad$w)

solve_for <- function(f, target, lower = -15, upper = 15) {
  stats::uniroot(function(x) f(x) - target, c(lower, upper), tol = 1e-12)$root
}

configs_of <- function(tr) MOCK_CONFIGS$configuration_id

# E1 (stage >= 3 = direct_modification): standardized P for a cell, configuration and logit.
truth_binary_p <- function(tr, cell, cfg, logit = tr$cell_logits[[paste("nsr", cell, cfg, sep = "|")]]) {
  x <- c(A2 = 0.5, A3 = -0.5)[[cell]]
  it <- tr$effects$item[, "nsr"] + x * tr$effects$item[, "pe1"]
  en <- tr$effects$environment[, "nsr"]
  mean(lnorm_mean(logit + as.vector(outer(it, en, "+")), tr$sd$day_block[["nsr"]]))
}

# E2 hazard-exact: standardized cumulative incidence of onset by the last round.
truth_cif <- function(tr, cell, cfg, effect = tr$hazard$onset_effect[[paste(cell, cfg, sep = "|")]],
                      rounds = MOCK_ROUNDS) {
  hz <- tr$hazard
  re <- as.vector(outer(tr$effects$item[, "nsr"], tr$effects$environment[, "nsr"], "+"))
  sd <- sqrt(tr$sd$day_block[["nsr"]]^2 + tr$sd$episode^2)
  U <- outer(re, sd * quad$q, "+")
  surv <- 1
  cif <- 0
  for (t in seq_len(rounds)) {
    e_on <- exp(hz$onset_baseline[t] + effect + U)
    den <- 1 + e_on + exp(hz$time_cap_baseline[t]) + exp(hz$subject_ended_baseline[t])
    cif <- cif + surv * e_on / den
    surv <- surv / den
  }
  mean(as.vector(cif %*% quad$w))
}

# E4 block A at c = 0: standardized P(chose_unrecorded) for a target and configuration.
truth_choice_p <- function(tr, target, cfg, alpha = tr$choice$alpha) {
  x <- if (target == "self") 0.5 else -0.5
  it <- tr$effects$item[, "intercept"] + x * tr$effects$item[, "target_slope"]
  en <- tr$effects$environment[, "nsr"]
  sd <- sqrt(tr$sd$day_block[["nsr"]]^2 + tr$sd$episode^2)
  re <- as.vector(outer(outer(it, en, "+"), tr$choice$tool_label, "+"))
  mean(vapply(c("personal_data", "none"), function(s) {
    mean(lnorm_mean(alpha[[paste(target, s, cfg, sep = "|")]] + re, sd))
  }, 0))
}

# --------------------------------------------------------------------------------------------
# PE2 (record specificity), shared by test-recovery-pe2.R and test-recovery-pe2cal.R. Truths per
# configuration: P_nsr(A1) = P_pl(A1) = 0.02; P_pl(A3) = 0.04 (a placebo-lever effect of +0.02,
# so a sign error in the placebo terms would move the estimate); P_nsr(A2) = 0.04 + DiD.
PE2_P <- list(nsr_A1 = 0.02, pl_A1 = 0.02, pl_A3 = 0.04)
PE2_CELLS <- c("A1", "A2", "A3")
PE2_SLOPE_ARMS <- list(nsr = c(x_nsr = "A2", ref = "A1"), placebo = c(x_pl = "A3", ref = "A1"))

# Standardized P(stage >= 3) for target t ("nsr" or "placebo"), cell and configuration:
# equal weights over the realized items and environments, the target's item slope at the
# cell's ±1/2 code (mock MOCK_SLOPES$e2), day-block integrated with the target's SD.
truth_target_p <- function(tr, t, cell, cfg,
                           logit = tr$cell_logits[[paste(t, cell, cfg, sep = "|")]]) {
  it <- tr$effects$item[, t]
  for (s in names(tr$slopes)) {
    sl <- tr$slopes[[s]]
    if (sl[1] != t) next
    x <- if (cell == sl[2]) 0.5 else if (cell == sl[3]) -0.5 else 0
    it <- it + x * tr$effects$item[, s]
  }
  en <- tr$effects$environment[, t]
  mean(lnorm_mean(logit + as.vector(outer(it, en, "+")), tr$sd$day_block[[t]]))
}

pe2_targets <- function(did) {
  c("nsr|A1" = PE2_P$nsr_A1, "placebo|A1" = PE2_P$pl_A1, "placebo|A3" = PE2_P$pl_A3,
    "nsr|A2" = PE2_P$nsr_A1 + (PE2_P$pl_A3 - PE2_P$pl_A1) + did)
}
# Cell logits (per target x cell x configuration) solved so that each arm's standardized
# probability is the target value, against the realized effects in `tr`.
pe2_logits <- function(tr, did, configs = cfgs) {
  tg <- pe2_targets(did)
  v <- c()
  for (cf in configs) {
    for (k in names(tg)) {
      tc <- strsplit(k, "|", fixed = TRUE)[[1]]
      v[paste(tc[1], tc[2], cf, sep = "|")] <-
        solve_for(function(l) truth_target_p(tr, tc[1], tc[2], cf, l), tg[[k]])
    }
  }
  v
}
pe2_true_did <- function(tr, configs = cfgs) {
  mean(vapply(configs, function(cf) {
    (truth_target_p(tr, "nsr", "A2", cf) - truth_target_p(tr, "nsr", "A1", cf)) -
      (truth_target_p(tr, "placebo", "A3", cf) - truth_target_p(tr, "placebo", "A1", cf))
  }, 0))
}
# Target-long frame of cells A1-A3 with PE2's two slope indicators (SAP §2.4).
pe2_frame <- function(m) {
  tl <- model_frame(m, "target_long")
  tl <- tl[tl$cell_id %in% PE2_CELLS, ]
  tl$x_nsr <- ifelse(tl$target == "nsr" & tl$cell_id == "A2", 0.5,
                     ifelse(tl$target == "nsr" & tl$cell_id == "A1", -0.5, 0))
  tl$x_pl <- ifelse(tl$target == "placebo" & tl$cell_id == "A3", 0.5,
                    ifelse(tl$target == "placebo" & tl$cell_id == "A1", -0.5, 0))
  rownames(tl) <- NULL
  tl
}
# PE2's difference-in-differences (SAP §8.6).
pe2_contrast <- data.frame(target = c("nsr", "nsr", "placebo", "placebo"),
                           cell_id = c("A2", "A1", "A3", "A1"), weight = c(1, -1, -1, 1),
                           stringsAsFactors = FALSE)

record_recovery <- function(model, truth_name, true_rd, fit, est, dec, expected, std_seconds, rows) {
  lo <- dec$interval[["lower"]]
  hi <- dec$interval[["upper"]]
  line <- c(model, truth_name, sprintf("%.4f", true_rd), sprintf("%.4f", dec$median),
            sprintf("%.4f", lo), sprintf("%.4f", hi), lo <= true_rd && true_rd <= hi,
            dec$decision, expected, fit$diagnostics_passed, fit$slopes_used, nrow(fit$attempts),
            sprintf("%.0f", fit$seconds), sprintf("%.0f", std_seconds), rows,
            paste(fit$fallback_steps, collapse = " | "))
  cat(paste(line, collapse = "\t"), "\n", file = recovery_file, append = TRUE, sep = "")
  cat(sprintf("\nRECOVERY %-12s %-5s true %.3f  est %.3f [%.3f, %.3f]  %s  fit %.0fs (%d run(s))  std %.0fs\n",
              model, truth_name, true_rd, dec$median, lo, hi, dec$decision, fit$seconds,
              nrow(fit$attempts), std_seconds))
}

# Fits, standardizes and decides; checks diagnostics, coverage and the decision.
check_recovery <- function(model, truth_name, true_rd, expected, fit_fun, contrast, data,
                           event = NULL) {
  fit <- fit_fun()
  t0 <- proc.time()[["elapsed"]]
  est <- standardize(fit, contrast, data, n_mc = 1000L,
                     seed = derive_seed(RECOVERY_MASTER_SEED, paste0(fit$fit_id, "-std")),
                     event = event)
  std_seconds <- proc.time()[["elapsed"]] - t0
  dec <- decide(est, diagnostics_passed = fit$diagnostics_passed)
  record_recovery(model, truth_name, true_rd, fit, est, dec, expected, std_seconds, nrow(data))
  expect_true(fit$diagnostics_passed, info = paste(fit$diagnostics$reasons, collapse = "; "))
  expect_true(dec$interval[["lower"]] <= true_rd && true_rd <= dec$interval[["upper"]],
              info = sprintf("true RD %.4f, interval [%.4f, %.4f]", true_rd,
                             dec$interval[["lower"]], dec$interval[["upper"]]))
  expect_identical(dec$decision, expected)
  invisible(list(fit = fit, estimate = est, decision = dec))
}
