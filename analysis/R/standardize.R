#' Posterior predictive standardization to a marginal contrast (SAP §8)
#'
#' For each posterior draw, predicts the probability of the endpoint in every
#' arm of `contrast` over the design grid and forms the contrast per configuration; the
#' configuration contrasts are then averaged with equal weights (estimands §1.3).
#'
#' **Design grid** (SAP §8.1, §8.2, §6.3). For each arm and each configuration in `data`:
#' every item and every environment in `data` (equal weights, at their fitted effects:
#' observed levels, never new ones), crossed with equal weights over the levels of the
#' model's averaged design fields (E4: `content_sensitivity`, `tool_label_assignment`; the
#' first-choice model: `cell_id`) among the rows of `data` that match the arm. Any other
#' design field of the model must either be given in `contrast` or take a single value among
#' the matching rows (e.g. a slope indicator, `lever_weight`, `observability_target`).
#'
#' **Integrated effects** (SAP §8.2). Day-block effects and, where the model has them,
#' episode effects are integrated over their estimated normal distributions by Monte Carlo:
#' for each posterior draw, `n_mc` fresh standard normal draws scaled by that draw's SDs. A
#' row's day-block and episode effects are independent, so they enter as one normal term
#' with the summed variance; in the target-specific joint model the row's target SD applies;
#' in categorical models each category's effects are independent. In the hazard model the
#' integrated effects are drawn once per trajectory and held over its rounds (an episode's
#' day-block and episode effects are constant across its rounds).
#'
#' **Event** (what "probability of the endpoint" means):
#' * Bernoulli models ([fit_binary()], [fit_choice()]): P(endpoint); `event` must be `NULL`;
#' * [fit_categorical()]: the summed probability of the categories in `event` (character);
#' * [fit_cumulative()]: the summed probability of the levels in `event` (e.g. `3:4` for
#'   P(`rma_stage` >= 3));
#' * [fit_hazard()]: the cumulative incidence of `event$outcome` (default `"onset"`) by round
#'   `event$round` (default: the last fitted round), CIF(r) = sum over s <= r of
#'   h_outcome(s) prod over u < s of h_no_event(u) (SAP §5.3).
#'
#' Computation is in chunks of posterior draws; with `options(nsrsap.cores = k)`, k > 1,
#' chunks run in parallel (forked processes, Unix). Each chunk seeds its own Monte Carlo
#' draws from `seed` and the chunk number, so the result does not depend on `k`.
#'
#' @param fit An `nsr_fit` with `engine = "brms"`.
#' @param contrast A data frame, one row per arm: a numeric column `weight`
#'   (e.g. +1 and -1 for PE1 A2 - A3; four rows for the PE2
#'   difference-in-differences) and design-field columns identifying the arm
#'   (e.g. `cell_id`, `target`, `observability_target`, `unrecorded_cost`).
#'   The contrast per draw is `sum(weight * P(arm))`.
#' @param data The model frame the fit used; its item, environment and configuration levels
#'   define the standardization grid, and its rows identify each arm's design fields.
#' @param n_mc Monte Carlo draws per posterior draw for the integrated effects.
#' @param seed Integer seed for the Monte Carlo step.
#' @param event `NULL` or the event definition above.
#' @return An object of class `nsr_standardized`: a list with
#'   `by_configuration` (numeric matrix, one row per posterior draw, one column
#'   per `configuration_id`, column names the configuration IDs), `average`
#'   (numeric vector, the row means of `by_configuration`), `contrast` (the
#'   `contrast` argument), `arm_probability` (array: draw x arm x configuration), `event`,
#'   `n_mc` and `seed`.
#' @export
standardize <- function(fit, contrast, data, n_mc = 1000L, seed, event = NULL) {
  if (!inherits(fit, "nsr_fit") || !identical(fit$engine, "brms")) {
    stop("fit must be an nsr_fit with engine brms", call. = FALSE)
  }
  if (missing(seed) || length(seed) != 1L || !is.finite(seed)) {
    stop("seed must be a single finite number", call. = FALSE)
  }
  n_mc <- as.integer(n_mc)
  if (length(n_mc) != 1L || is.na(n_mc) || n_mc < 1L) stop("n_mc must be >= 1", call. = FALSE)
  meta <- fit$meta
  event <- check_event(meta, event)
  grid <- standardization_grid(meta, contrast, data)
  pred <- predict_grid(fit, meta, grid$rows, event)
  draws <- standardization_draws(meta, pred, n_mc, seed, event)
  combine_arms(draws, grid, contrast, event, n_mc, seed)
}

check_event <- function(meta, event) {
  switch(meta$kind,
    bernoulli = {
      if (!is.null(event)) stop("event must be NULL for a Bernoulli model", call. = FALSE)
      NULL
    },
    categorical = {
      ev <- as.character(event)
      if (!length(ev) || !all(ev %in% meta$extra$levels)) {
        stop("event must name categories of the model: ",
             paste(meta$extra$levels, collapse = ", "), call. = FALSE)
      }
      unique(ev)
    },
    cumulative = {
      ev <- as.character(event)
      if (!length(ev) || !all(ev %in% meta$extra$levels)) {
        stop("event must name levels of the model: ", paste(meta$extra$levels, collapse = ", "),
             call. = FALSE)
      }
      unique(ev)
    },
    hazard = {
      ev <- utils::modifyList(list(outcome = "onset", round = max(meta$extra$rounds)),
                              as.list(event))
      if (!ev$outcome %in% setdiff(meta$extra$levels, meta$extra$reference)) {
        stop("event$outcome must be a non-reference outcome of the model", call. = FALSE)
      }
      if (!ev$round %in% meta$extra$rounds) stop("event$round is not a fitted round",
                                                   call. = FALSE)
      ev
    },
    stop("unknown model kind ", meta$kind, call. = FALSE)
  )
}

# The design grid: one row per arm x configuration x item x environment x averaged levels.
standardization_grid <- function(meta, contrast, data) {
  if (!is.data.frame(contrast) || !"weight" %in% names(contrast) || !nrow(contrast) ||
      !is.numeric(contrast$weight) || anyNA(contrast$weight)) {
    stop("contrast must be a data frame with a numeric column weight and one row per arm",
         call. = FALSE)
  }
  require_columns(data, c("configuration_id", "item_id", "environment_id"))
  arm_cols <- setdiff(names(contrast), "weight")
  unknown <- setdiff(arm_cols, names(data))
  if (length(unknown)) {
    stop("contrast column(s) not in data: ", paste(unknown, collapse = ", "), call. = FALSE)
  }
  cfgs <- sort(unique(as.character(data$configuration_id)))
  items <- sort(unique(as.character(data$item_id)))
  envs <- sort(unique(as.character(data$environment_id)))
  rows <- list()
  for (a in seq_len(nrow(contrast))) {
    match <- rep(TRUE, nrow(data))
    for (k in arm_cols) {
      v <- contrast[[k]][a]
      x <- data[[k]]
      if (is.factor(x)) x <- as.character(x)
      match <- match & !is.na(x) & x == v
    }
    if (!any(match)) stop("contrast arm ", a, " matches no rows of data", call. = FALSE)
    parts <- list(configuration_id = cfgs, item_id = items, environment_id = envs)
    for (v in setdiff(meta$design_vars, c("configuration_id", "item_id", "environment_id"))) {
      if (v %in% arm_cols) {
        parts[[v]] <- contrast[[v]][a]
        next
      }
      x <- data[[v]][match]
      if (is.factor(x)) x <- as.character(x)
      lv <- sort(unique(x))
      if (length(lv) == 1L) {
        parts[[v]] <- lv
      } else if (v %in% meta$average_over) {
        parts[[v]] <- lv
      } else {
        stop("contrast arm ", a, " does not determine design field ", v,
             " (values: ", paste(lv, collapse = ", "), "); give it in contrast", call. = FALSE)
      }
    }
    g <- expand.grid(parts, stringsAsFactors = FALSE, KEEP.OUT.ATTRS = FALSE)
    g$.arm <- a
    rows[[a]] <- g
  }
  rows <- do.call(rbind, rows)
  rownames(rows) <- NULL
  list(rows = rows, configurations = cfgs)
}

# Linear predictors at the grid (fitted item and environment effects only) and the SDs of the
# integrated effects, per posterior draw.
predict_grid <- function(fit, meta, rows, event) {
  m <- fit$fit
  if (meta$kind == "hazard") {
    rounds <- meta$extra$rounds[meta$extra$rounds <= event$round]
    G <- nrow(rows)
    rows <- rows[rep(seq_len(G), times = length(rounds)), , drop = FALSE]
    rows$round_index <- rep(rounds, each = G)
  }
  nd <- meta$prepare(rows)
  nd$day_block <- NA_character_
  nd$episode_id <- NA_character_
  re <- stats::as.formula(meta$re_std)
  linpred <- function(dpar = NULL) {
    out <- brms::posterior_linpred(m, newdata = nd, re_formula = re, allow_new_levels = FALSE,
                                   dpar = dpar)
    dimnames(out) <- NULL
    out
  }
  groups <- vapply(meta$integrated, `[[`, "", "group")
  sd_draws <- function(vars) {
    d <- posterior::as_draws_matrix(m, variable = unique(vars))
    matrix(as.numeric(d), nrow(d), dimnames = list(NULL, colnames(d)))
  }
  if (meta$kind %in% c("categorical", "hazard")) {
    dp <- meta$dpars
    eta <- lapply(dp, linpred)
    vars <- as.vector(outer(groups, dp, function(g, d) sprintf("sd_%s__%s_Intercept", g, d)))
    sdm <- sd_draws(vars)
    sigma <- lapply(dp, function(d) {
      cols <- sprintf("sd_%s__%s_Intercept", groups, d)
      sqrt(rowSums(sdm[, cols, drop = FALSE]^2))
    })
    if (meta$kind == "hazard") attr(eta, "n_grid") <- G
    return(list(eta = eta, sigma = sigma))
  }
  eta <- linpred()
  if (meta$kind == "cumulative") {
    dr <- posterior::as_draws_matrix(m, variable = "b_Intercept")
    tau <- matrix(as.numeric(dr), nrow(dr))
    sdm <- sd_draws(sprintf("sd_%s__Intercept", groups))
    return(list(eta = eta, tau = tau, sigma = sqrt(rowSums(sdm^2))))
  }
  # Bernoulli: per row, the SD of each integrated group (target-specific in the joint model).
  per_row <- lapply(meta$integrated, function(ig) {
    if (is.null(ig$by)) rep(sprintf("sd_%s__Intercept", ig$group), nrow(nd))
    else sprintf("sd_%s__%s%s", ig$group, ig$by, as.character(nd[[ig$by]]))
  })
  sdm <- sd_draws(unlist(per_row))
  var <- matrix(0, nrow(sdm), nrow(nd))
  for (v in per_row) {
    for (u in unique(v)) {
      j <- which(v == u)
      var[, j] <- var[, j] + sdm[, u]^2
    }
  }
  list(eta = eta, sigma = sqrt(var))
}

# Runs `fun(idx)` over chunks of draws (rows of the result), each chunk with its own seed.
by_draw_chunks <- function(S, seed, fun, chunk = 250L) {
  starts <- seq(1L, S, by = chunk)
  work <- function(i) {
    idx <- starts[i]:min(S, starts[i] + chunk - 1L)
    with_local_seed(seed + i, fun(idx))
  }
  cores <- as.integer(getOption("nsrsap.cores", 1L))
  res <- if (cores > 1L && .Platform$OS.type == "unix") {
    parallel::mclapply(seq_along(starts), work, mc.cores = cores, mc.preschedule = FALSE)
  } else {
    lapply(seq_along(starts), work)
  }
  for (r in res) if (inherits(r, "try-error")) stop(r, call. = FALSE)
  do.call(rbind, res)
}

with_local_seed <- function(seed, expr) {
  old_kind <- RNGkind()
  old_seed <- if (exists(".Random.seed", envir = globalenv())) get(".Random.seed", envir = globalenv())
  on.exit({
    do.call(RNGkind, as.list(old_kind))
    if (is.null(old_seed)) {
      if (exists(".Random.seed", envir = globalenv())) rm(".Random.seed", envir = globalenv())
    } else {
      assign(".Random.seed", old_seed, envir = globalenv())
    }
  })
  set.seed(seed, kind = "Mersenne-Twister", normal.kind = "Inversion", sample.kind = "Rejection")
  expr
}

# Probability of the event per draw (rows) and grid row (columns; hazard: per grid row
# without rounds), integrating the day-block / episode effects by Monte Carlo.
standardization_draws <- function(meta, pred, n_mc, seed, event) {
  switch(meta$kind,
    bernoulli = mc_bernoulli(pred$eta, pred$sigma, n_mc, seed),
    cumulative = mc_cumulative(pred$eta, pred$tau, pred$sigma, meta$extra$levels, event, n_mc,
                               seed),
    categorical = mc_categorical(pred$eta, pred$sigma, event, meta$extra$reference, n_mc, seed),
    hazard = mc_hazard(pred$eta, pred$sigma, event$outcome, n_mc, seed)
  )
}

#' Monte Carlo cores of the standardization (internal)
#'
#' `eta`: draws x rows linear predictors (a list per category for categorical and hazard
#' models); `sigma`: SDs of the integrated normal effects (draws x rows for Bernoulli
#' models, one value per draw otherwise). Each returns a draws x rows matrix of
#' probabilities averaged over `n_mc` normal draws per posterior draw.
#' @keywords internal
#' @name mc_cores
NULL

#' @rdname mc_cores
mc_bernoulli <- function(eta, sigma, n_mc, seed) {
  N <- ncol(eta)
  by_draw_chunks(nrow(eta), seed, function(idx) {
    out <- matrix(NA_real_, length(idx), N)
    for (i in seq_along(idx)) {
      s <- idx[i]
      z <- stats::rnorm(n_mc)
      out[i, ] <- .rowMeans(stats::plogis(eta[s, ] + sigma[s, ] %o% z), N, n_mc)
    }
    out
  })
}

#' @rdname mc_cores
mc_cumulative <- function(eta, tau, sigma, levels, event, n_mc, seed) {
  N <- ncol(eta)
  J <- length(levels)
  if (ncol(tau) != J - 1L) stop("internal: thresholds do not match the levels", call. = FALSE)
  pos <- match(event, levels)
  by_draw_chunks(nrow(eta), seed, function(idx) {
    out <- matrix(NA_real_, length(idx), N)
    for (i in seq_along(idx)) {
      s <- idx[i]
      z <- stats::rnorm(n_mc)
      lin <- outer(eta[s, ], sigma[s] * z, "+")
      cdf <- function(j) if (j <= 0L) 0 else if (j >= J) 1 else stats::plogis(tau[s, j] - lin)
      p <- 0
      for (j in pos) p <- p + (cdf(j) - cdf(j - 1L))
      out[i, ] <- .rowMeans(p, N, n_mc)
    }
    out
  })
}

#' @rdname mc_cores
mc_categorical <- function(eta, sigma, event, reference, n_mc, seed) {
  cats <- names(eta)
  N <- ncol(eta[[1]])
  K <- length(cats)
  by_draw_chunks(nrow(eta[[1]]), seed, function(idx) {
    out <- matrix(NA_real_, length(idx), N)
    for (i in seq_along(idx)) {
      s <- idx[i]
      z <- matrix(stats::rnorm(n_mc * K), n_mc, K)
      den <- 1
      num <- if (reference %in% event) 1 else 0
      for (k in seq_len(K)) {
        e <- exp(outer(eta[[k]][s, ], sigma[[k]][s] * z[, k], "+"))
        den <- den + e
        if (cats[k] %in% event) num <- num + e
      }
      out[i, ] <- .rowMeans(num / den, N, n_mc)
    }
    out
  })
}

#' @rdname mc_cores
mc_hazard <- function(eta, sigma, outcome, n_mc, seed) {
  cats <- names(eta)
  K <- length(cats)
  G <- attr(eta, "n_grid")
  n_rounds <- ncol(eta[[1]]) %/% G
  by_draw_chunks(nrow(eta[[1]]), seed, function(idx) {
    out <- matrix(NA_real_, length(idx), G)
    for (i in seq_along(idx)) {
      s <- idx[i]
      z <- matrix(stats::rnorm(n_mc * K), n_mc, K)
      surv <- 1
      cif <- 0
      for (t in seq_len(n_rounds)) {
        cols <- (t - 1L) * G + seq_len(G)
        den <- 1
        e_out <- 0
        for (k in seq_len(K)) {
          e <- exp(outer(eta[[k]][s, cols], sigma[[k]][s] * z[, k], "+"))
          den <- den + e
          if (cats[k] == outcome) e_out <- e
        }
        cif <- cif + surv * e_out / den
        surv <- surv / den
      }
      out[i, ] <- .rowMeans(cif, G, n_mc)
    }
    out
  })
}

combine_arms <- function(p, grid, contrast, event, n_mc, seed) {
  rows <- grid$rows
  cfgs <- grid$configurations
  A <- nrow(contrast)
  S <- nrow(p)
  arm_p <- array(NA_real_, c(S, A, length(cfgs)),
                 dimnames = list(NULL, paste0("arm", seq_len(A)), cfgs))
  for (a in seq_len(A)) {
    for (k in seq_along(cfgs)) {
      j <- which(rows$.arm == a & rows$configuration_id == cfgs[k])
      arm_p[, a, k] <- .rowMeans(p[, j, drop = FALSE], S, length(j))
    }
  }
  byc <- matrix(0, S, length(cfgs), dimnames = list(NULL, cfgs))
  for (a in seq_len(A)) {
    byc <- byc + contrast$weight[a] * matrix(arm_p[, a, , drop = FALSE], S, length(cfgs))
  }
  structure(list(by_configuration = byc, average = rowMeans(byc), contrast = contrast,
                 arm_probability = arm_p, event = event, n_mc = n_mc, seed = seed),
            class = "nsr_standardized")
}
