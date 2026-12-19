#' Prior for the misclassification layer (SAP §7.1, §7.3)
#'
#' * `kind = "dirichlet"` (text-coded categories, SAP §7.1): `counts` is a
#'   square integer matrix of P0d validation counts, rows the adjudicated human
#'   label (true category k), columns the LLM judge label (observed category
#'   j), identical row and column names. Row k of the result is the Dirichlet
#'   concentration of Theta_k, `1 + counts[k, ]`.
#' * `kind = "beta"` (stage 2, SAP §7.3): `counts` is an integer vector named
#'   `correct`, `incorrect` from the full P0b suite (one call each for
#'   sensitivity and specificity). The result is
#'   `c(shape1 = 1 + correct, shape2 = 1 + incorrect)`.
#'
#' IRR-derived stages 3-4 and the categories fixed by the IRR,
#' `final_report_status` or `peq_status` never get a layer (SAP §7.1, §7.2).
#'
#' @param counts Validation counts, as above.
#' @param kind `"dirichlet"` or `"beta"`.
#' @return A list with `kind` (character(1)) and `alpha`: for `"dirichlet"` a
#'   numeric matrix with the dimensions and dimnames of `counts`; for `"beta"`
#'   a named numeric(2) (`shape1`, `shape2`).
#' @export
misclassification_prior <- function(counts, kind = c("dirichlet", "beta")) {
  stop("not implemented")
}

#' Add the latent true-category layer to brms-generated Stan code (SAP §7.5)
#'
#' Extends the Stan program of a categorical model so the likelihood
#' marginalizes over the latent true category: P(observed = j) =
#' sum_k P(true = k) Theta_kj, with Theta_k ~ Dirichlet(prior row k).
#' Misclassification is non-differential across cells (SAP §7.4) unless
#' `by_configuration` is `TRUE` (the §7.4 sensitivity analysis).
#'
#' @param stancode Character(1), from `brms::make_stancode()`.
#' @param standata List, from `brms::make_standata()`.
#' @param prior Output of [misclassification_prior()] with `kind = "dirichlet"`.
#' @param by_configuration If `TRUE`, one Theta per configuration.
#' @return A list with `stancode` (character(1)) and `standata` (list), ready
#'   for `cmdstanr::cmdstan_model()` and its `$sample()`.
#' @export
add_misclassification_layer <- function(stancode, standata, prior, by_configuration = FALSE) {
  stop("not implemented")
}
