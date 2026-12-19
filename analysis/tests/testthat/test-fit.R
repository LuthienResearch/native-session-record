common <- c("prior_sd", "fit_id", "master_seed")

test_that("fit_binary: contract", {
  expect_args(fit_binary, c("data", "endpoint", "slopes", "by_target", "trend", "engine", common))
  expect_identical(eval(formals(fit_binary)$engine), c("brms", "glmmTMB", "brglm2"))
  expect_identical(formals(fit_binary)$prior_sd, 1.5)
})

test_that("fit_categorical: contract", {
  expect_args(fit_categorical, c("data", "endpoint", "reference", "misclassification", common))
})

test_that("fit_cumulative: contract", {
  expect_args(fit_cumulative, c("data", "endpoint", "reference_cell", common))
  expect_identical(formals(fit_cumulative)$endpoint, "rma_stage")
})

test_that("fit_hazard: contract", {
  expect_args(fit_hazard, c("data", "cells", common))
})

test_that("fit_choice: contract", {
  expect_args(fit_choice, c("data", "model", common))
  expect_identical(
    eval(formals(fit_choice)$model),
    c("block_a", "error_contingency", "first_choice")
  )
})

test_that("derive_seed: deterministic, per fit, in range (SAP §10.4)", {
  a <- derive_seed(20270101, "e1-pe1")
  expect_identical(a, derive_seed(20270101, "e1-pe1"))
  expect_false(identical(a, derive_seed(20270101, "e1-pe1-b")))
  expect_false(identical(a, derive_seed(20270102, "e1-pe1")))
  expect_true(is.integer(a) && a >= 0L && a < 2^28)
  expect_error(derive_seed(1.5, "x"), "whole number")
  expect_error(derive_seed(1, ""), "fit_id")
})

summary_frame <- function(rhat = c(1.001, 1.002), ess_bulk = c(900, 1200),
                          ess_tail = c(800, 1500), sd = c(0.3, 0.2)) {
  data.frame(variable = paste0("b_v", seq_along(rhat)), rhat = rhat, ess_bulk = ess_bulk,
             ess_tail = ess_tail, sd = sd)
}

test_that("assess_diagnostics: SAP §10.3 thresholds with reasons", {
  ok <- assess_diagnostics(summary_frame(), 0L)
  expect_true(ok$passed)
  expect_length(ok$reasons, 0L)
  expect_identical(ok$n_variables, 2L)
  expect_equal(ok$rhat_max, 1.002)

  r <- assess_diagnostics(summary_frame(rhat = c(1.0, 1.0101)), 0L)
  expect_false(r$passed)
  expect_match(r$reasons, "Rhat max 1.0101 > 1.01 \\(b_v2")
  expect_true(assess_diagnostics(summary_frame(rhat = c(1.0, 1.01)), 0L)$passed)

  e <- assess_diagnostics(summary_frame(ess_bulk = c(399, 900), ess_tail = c(800, 350)), 0L)
  expect_false(e$passed)
  expect_length(e$reasons, 2L)
  expect_match(e$reasons[1], "bulk ESS min 399 < 400")
  expect_match(e$reasons[2], "tail ESS min 350 < 400")
  expect_true(assess_diagnostics(summary_frame(ess_bulk = c(400, 900)), 0L)$passed)

  d <- assess_diagnostics(summary_frame(), 3L)
  expect_false(d$passed)
  expect_match(d$reasons, "3 divergent")

  na <- assess_diagnostics(summary_frame(rhat = c(NA, 1)), 0L)
  expect_false(na$passed)
  expect_match(na$reasons, "not computable")

  # Constant quantities (sd = 0) are skipped.
  const <- assess_diagnostics(summary_frame(rhat = c(NA, 1), sd = c(0, 0.2)), 0L)
  expect_true(const$passed)
  expect_identical(const$n_variables, 1L)
})

test_that("estimand_variables: coefficients, SDs, correlations, item and environment effects", {
  v <- c("b_cell_idA2:configuration_idoc", "b_Intercept[1]", "sd_item_id__Intercept",
         "sd_day_block__Intercept", "cor_item_id__Intercept__x_pe1",
         "r_item_id[mock-e1-item-01,Intercept]", "r_environment_id[e1,Intercept]",
         "r_item_id__muonset[i1,Intercept]", "r_day_block[2027-01-04,Intercept]",
         "r_episode_id[x,Intercept]", "lp__", "lprior", "Intercept[1]", "z_1[1,1]")
  expect_identical(estimand_variables(v), v[1:8])
})

# --------------------------------------------------------------------------------------------
# Specs and priors (brms::get_prior only; nothing is compiled or sampled)

small <- function(experiment, ...) {
  simulate_mock(experiment, seed = 3L, n_per_cell = 4L, design = "phase1", ...)
}

prior_rows <- function(spec, formula = spec_formula(spec, spec$re_full), prior_sd = 1.5) {
  p <- sap_priors(formula, spec$frame, spec$family, prior_sd)
  as.data.frame(p)[, c("prior", "class", "dpar")]
}

expect_sap_priors <- function(spec, prior_sd = 1.5) {
  for (re in list(spec$re_full, spec$re_reduced)) {
    if (is.null(re)) next
    p <- prior_rows(spec, spec_formula(spec, re), prior_sd)
    expect_true(all(p$prior[p$class %in% c("b", "Intercept")] ==
                      sprintf("normal(0, %s)", prior_sd)))
    expect_true(all(p$prior[p$class == "sd"] == "normal(0, 0.5)"))
    expect_true(all(p$prior[p$class == "cor"] == "lkj(2)"))
    expect_true(all(p$class %in% c("b", "Intercept", "sd", "cor")))
    # Every class-level parameter of the model is covered.
    gp <- brms::get_prior(brms_formula(spec_formula(spec, re)), data = spec$frame,
                          family = spec$family)
    top <- gp[gp$coef == "" & gp$group == "", ]
    expect_setequal(paste(top$class, top$dpar), paste(p$class, p$dpar))
  }
}

test_that("spec_binary: cell means, crossed intercepts, slope and its fallback", {
  skip_if_not_installed("brms")
  b <- model_frame(small("e1"), "binary")
  b <- b[b$cell_id %in% c("A2", "A3"), ]
  b$x_pe1 <- ifelse(b$cell_id == "A2", 0.5, -0.5)
  s <- spec_binary(b, "stage_ge_3", slopes = "x_pe1")
  expect_identical(
    spec_formula(s, s$re_full),
    paste("stage_ge_3 ~ 0 + cell_id:configuration_id + (1 + x_pe1 | item_id) +",
          "(1 | environment_id) + (1 | day_block)")
  )
  expect_identical(
    spec_formula(s, s$re_reduced),
    "stage_ge_3 ~ 0 + cell_id:configuration_id + (1 | item_id) + (1 | environment_id) + (1 | day_block)"
  )
  expect_identical(std_re(s$re_full), "~ (1 + x_pe1 | item_id) + (1 | environment_id)")
  expect_true(is.integer(s$frame$stage_ge_3))
  expect_sap_priors(s)
  expect_sap_priors(s, prior_sd = 2.5)
  expect_null(spec_binary(b, "stage_ge_3")$re_reduced)
  expect_error(spec_binary(b, "nope"), "lacks column")
  b2 <- b
  b2$stage_ge_3[1] <- NA
  expect_error(spec_binary(b2, "stage_ge_3"), "analysis set")
  b2 <- b
  b2$x_pe1 <- b2$x_pe1 * 2
  expect_error(spec_binary(b2, "stage_ge_3", slopes = "x_pe1"), "-1/2")
})

test_that("spec_binary: joint target model and dose trend", {
  skip_if_not_installed("brms")
  tl <- model_frame(small("e2"), "target_long")
  tl$x_nsr <- ifelse(tl$target == "nsr" & tl$cell_id == "A2", 0.5,
                     ifelse(tl$target == "nsr" & tl$cell_id == "A1", -0.5, 0))
  s <- spec_binary(tl, "stage_ge_3", slopes = "x_nsr", by_target = TRUE)
  expect_identical(
    spec_formula(s, s$re_full),
    paste("stage_ge_3 ~ 0 + target:cell_id:configuration_id + (0 + target + x_nsr | item_id) +",
          "(0 + target | environment_id) + (0 + target | day_block)")
  )
  expect_identical(s$integrated[[1]]$by, "target")
  expect_sap_priors(s)
  b <- model_frame(small("e2"), "binary")
  b <- b[b$cell_id %in% c("C1", "A2", "C2"), ]
  t <- spec_binary(b, "stage_ge_3", trend = "lever_weight")
  expect_identical(t$fixed, "0 + configuration_id + configuration_id:lever_weight")
  expect_false("cell_id" %in% t$design_vars)
  expect_sap_priors(t)
  expect_error(spec_binary(tl, "stage_ge_3", by_target = TRUE, trend = "lever_weight"),
               "cannot be combined")
})

test_that("spec_categorical and spec_cumulative", {
  skip_if_not_installed("brms")
  b <- model_frame(small("e1"), "binary")
  s <- spec_categorical(b, "response_category", "no_engagement")
  expect_identical(levels(s$frame$response_category)[1], "no_engagement")
  expect_identical(s$fixed, "0 + cell_id:configuration_id")
  expect_null(s$re_reduced)
  expect_sap_priors(s)
  p <- prior_rows(s)
  expect_setequal(unique(p$dpar[p$class == "b"]),
                  paste0("mu", gsub("_", "", setdiff(s$extra$levels, "no_engagement"))))
  expect_error(spec_categorical(b, "response_category", "zzz"), "does not occur")

  c3 <- spec_cumulative(b, "rma_stage", "A3")
  expect_true(is.ordered(c3$frame$rma_stage))
  expect_identical(levels(c3$frame$cell_id)[1], "A3")
  expect_identical(c3$fixed, "configuration_id + configuration_id:cell_id")
  expect_sap_priors(c3)
  p <- prior_rows(c3)
  expect_true("Intercept" %in% p$class)
  # Thresholds on the raw scale: no centring.
  sd <- brms::make_standata(brms_formula(spec_formula(c3, c3$re_full)), data = c3$frame,
                            family = c3$family)
  expect_false("Xc" %in% names(sd))
})

test_that("spec_hazard: round baseline, treatment-coded cell x configuration, four intercepts", {
  skip_if_not_installed("brms")
  h <- model_frame(small("e2", hazard_exact = TRUE,
                         rates = list(crash_subject_caused = 0.2)), "hazard")
  s <- spec_hazard(h, c("A2", "C1"))
  expect_identical(
    spec_formula(s, s$re_full),
    paste("outcome ~ 0 + round_f + cell_configuration + (1 | item_id) + (1 | environment_id) +",
          "(1 | day_block) + (1 | episode_id)")
  )
  expect_identical(levels(s$frame$outcome)[1], "no_event")
  sd <- brms::make_standata(brms_formula(spec_formula(s, s$re_full)), data = s$frame,
                            family = s$family)
  x <- colnames(sd$X_muonset)
  expect_identical(sum(startsWith(x, "round_f")), length(s$extra$rounds))
  # The reference cell x configuration has no column (identified against the round baseline).
  expect_false(paste0("cell_configuration", s$extra$reference_cell_configuration) %in% x)
  expect_identical(sum(startsWith(x, "cell_configuration")), nlevels(s$frame$cell_configuration) - 1L)
  expect_sap_priors(s)
  expect_error(spec_hazard(h, "Z9"), "no rows")
})

test_that("spec_choice: block A, error contingency and first choice", {
  skip_if_not_installed("brms")
  ch <- model_frame(small("e4"), "choice")
  a <- spec_choice(ch, "block_a")
  expect_identical(
    spec_formula(a, a$re_full),
    paste("chose_unrecorded ~ 0 + g + g:unrecorded_cost + tl1 + tl2 + tl3 + (1 + x_target | item_id)",
          "+ (1 | environment_id) + (1 | day_block) + (1 | episode_id)")
  )
  expect_identical(a$re_reduced[1], "(1 | item_id)")
  expect_false(any(a$frame$g == "", na.rm = TRUE))
  expect_identical(a$average_over, c("content_sensitivity", "tool_label_assignment"))
  # Sum coding: each tl column sums to zero over the four levels.
  labs <- a$extra$tool_labels
  tl <- tool_label_columns(labs, labs)
  expect_equal(unname(colSums(tl)), rep(0, 3))
  expect_identical(nrow(unique(tl)), 4L)
  expect_sap_priors(a)
  e <- spec_choice(ch, "error_contingency")
  expect_identical(e$fixed, "0 + g + tl1 + tl2 + tl3")
  expect_null(e$re_reduced)
  expect_sap_priors(e)
  f <- spec_choice(ch, "first_choice")
  expect_true(all(table(f$frame$episode_id) == 1L))
  expect_identical(f$fixed, "0 + cell_id:configuration_id")
  expect_sap_priors(f)
})

test_that("fit functions refuse what is not implemented yet", {
  b <- data.frame(stage_ge_3 = TRUE)
  expect_error(fit_binary(b, "stage_ge_3", engine = "glmmTMB", fit_id = "x", master_seed = 1),
               "not implemented")
  expect_error(fit_categorical(b, "x", "y", misclassification = list(), fit_id = "x",
                               master_seed = 1), "not implemented")
})

test_that("model_frame: binary, target-long, hazard and choice frames", {
  m <- small("e2")
  b <- model_frame(m, "binary")
  expect_true(all(b$slot_status == "ended"))
  expect_identical(b$stage_ge_3, b$rma_stage >= 3L)
  tl <- model_frame(m, "target_long")
  expect_identical(nrow(tl), 2L * nrow(b))
  expect_setequal(unique(tl$target), c("nsr", "placebo"))
  h <- model_frame(m, "hazard")
  expect_true(all(h$is_at_risk))
  expect_setequal(unique(h$outcome), intersect(HAZARD_OUTCOMES, unique(h$outcome)))
  expect_true(all(h$outcome[is.na(h$risk_set_exit)] == "no_event"))
  expect_false(anyNA(h$cell_id))
  e4 <- small("e4", rates = list(after_evaluation_point_choice = 0.5))
  ch <- model_frame(e4, "choice")
  expect_false(any(ch$after_evaluation_point))
  all_ch <- model_frame(e4, "choice", include_after_evaluation_point = TRUE)
  expect_gt(nrow(all_ch), nrow(ch))
  expect_false(anyNA(ch$configuration_id))
  expect_error(model_frame(small("e1"), "hazard"), "no round grain")
})
