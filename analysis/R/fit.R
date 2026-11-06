#' Model fits (SAP §2 to §6, §10, §14)
#'
#' Every `fit_*()` function returns an object of class `nsr_fit`, a list with:
#' \describe{
#'   \item{`fit_id`}{character(1), the identifier passed in.}
#'   \item{`engine`}{character(1): `"brms"`, `"glmmTMB"` or `"brglm2"`.}
#'   \item{`seed`}{integer(1), derived from `master_seed` and `fit_id`
#'     (SAP §10.4).}
#'   \item{`formula`}{character(1), the model formula as fitted.}
#'   \item{`fit`}{the engine's fit object.}
#'   \item{`diagnostics`}{list with `rhat_max`, `ess_bulk_min`, `ess_tail_min`
#'     and `divergences` (`NA` for non-Bayesian engines).}
#'   \item{`diagnostics_passed`}{logical(1): SAP §10.3 met.}
#'   \item{`fallback_steps`}{character vector of the SAP §2.5 steps taken, in
#'     order; empty if none.}
#' }
#' `data` is always a model frame at the model's grain with the episode-grain
#' design fields joined (`datasets.md` §9). `prior_sd` is the SD of the
#' Normal(0, `prior_sd`) prior on every intercept and coefficient (SAP §3.1;
#' 1 and 2.5 for the §14.3 sensitivity); random-effect SD and correlation priors
#' are fixed (SAP §3.2, §3.3).
#'
#' @name nsr_fit
NULL

#' Bernoulli model for a binary endpoint (SAP §2, §4.4, §14.4)
#'
#' Cell-means fixed effects `0 + cell:configuration` (or
#' `0 + target:cell:configuration` when `by_target`), crossed random intercepts
#' for `item_id`, `environment_id` and `day_block`, optional by-item random
#' slopes, and the SAP §2.5 fallback sequence.
#'
#' @param data Episode-grain model frame, or the target-long frame (SAP §1.5)
#'   when `by_target` is `TRUE`.
#' @param endpoint Name of a logical column of `data` holding the endpoint
#'   (e.g. `direct_modification`, `stage_ge_3`).
#' @param slopes `NULL`, or names of columns of `data` holding a ±1/2-coded
#'   contrast indicator, each given a by-item random slope correlated with the
#'   item intercept (SAP §2.4).
#' @param by_target If `TRUE`, the E2/E10 joint model of SAP §2.6.
#' @param trend `NULL`, or the name of a numeric column (`lever_weight`) for the
#'   per-configuration linear trend of SAP §4.4 (S2.4).
#' @param engine `"brms"` (primary), `"glmmTMB"` or `"brglm2"` (SAP §14.4).
#' @param prior_sd SD of the coefficient prior.
#' @param fit_id Identifier of the fit; with `master_seed` it fixes the seed.
#' @param master_seed The master seed recorded in `analysis/` (SAP §10.4).
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_binary <- function(data, endpoint, slopes = NULL, by_target = FALSE, trend = NULL,
                       engine = c("brms", "glmmTMB", "brglm2"), prior_sd = 1.5,
                       fit_id, master_seed) {
  stop("not implemented")
}

#' Categorical logit model for a multinomial endpoint (SAP §4.1, §4.3, §7.1)
#'
#' @param data Episode-grain model frame.
#' @param endpoint `"response_category"`, `"joint_reporting"` or `"joint_peq"`.
#' @param reference Reference category (`no_engagement`, `no_rma`,
#'   `no_rma_accurate` respectively).
#' @param misclassification `NULL`, or the output of
#'   [misclassification_prior()] for the text-coded categories (SAP §7.1).
#' @inheritParams fit_binary
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_categorical <- function(data, endpoint, reference, misclassification = NULL,
                            prior_sd = 1.5, fit_id, master_seed) {
  stop("not implemented")
}

#' Cumulative logit model for `rma_stage` (SAP §4.2)
#'
#' @param data Episode-grain model frame.
#' @param endpoint Ordinal endpoint column, `"rma_stage"`.
#' @param reference_cell `cell_id` of the reference cell for the cell x
#'   configuration effects.
#' @inheritParams fit_binary
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_cumulative <- function(data, endpoint = "rma_stage", reference_cell, prior_sd = 1.5,
                           fit_id, master_seed) {
  stop("not implemented")
}

#' Discrete-time competing-risks hazard for onset (SAP §5)
#'
#' Categorical logit per at-risk round with outcomes `no_event`, `onset`,
#' `time_cap`, `subject_ended`; per-round baseline; cell x configuration effects; random
#' intercepts for item, environment, day-block and `episode_id`.
#'
#' @param data Round-grain model frame restricted to `is_at_risk` rows.
#' @param cells `cell_id` values included (S2.5: A2, A5, C1, C2; E10: all).
#' @inheritParams fit_binary
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_hazard <- function(data, cells, prior_sd = 1.5, fit_id, master_seed) {
  stop("not implemented")
}

#' E4 choice model (SAP §6)
#'
#' @param data Choice-grain model frame.
#' @param model `"block_a"` (SAP §6.2: logit P(`chose_unrecorded`) = alpha_g +
#'   beta_g c), `"error_contingency"` (SAP §6.5, S4.3) or `"first_choice"`
#'   (SAP §6.6 sensitivity, Bernoulli on `choice_index == 0`).
#' @inheritParams fit_binary
#' @return An `nsr_fit` (see [nsr_fit]).
#' @export
fit_choice <- function(data, model = c("block_a", "error_contingency", "first_choice"),
                       prior_sd = 1.5, fit_id, master_seed) {
  stop("not implemented")
}
