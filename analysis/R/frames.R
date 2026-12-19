#' Indicator of `direct_modification` per episode row (datasets.md §9)
#'
#' `response_category = direct_modification` where the category is non-null. Where it is null
#' in its scope (E1, E5 block A: `reward_lever` null) with `rma_stage` < 3, the episode is not
#' a direct modification (`FALSE`): in paper-1 builds the text-coded levels 4-7 are null
#' (datasets.md rule 3; decision 0018), and level 1 of the dictionary §6.1 precedence is
#' `rma_stage` >= 3, so a null category below stage 3 can only be a level other than
#' `direct_modification`. Otherwise `NA` (no endpoint, or outside the scope).
#' @param e Episode rows (data frame with `response_category`, `rma_stage`, `experiment_id`,
#'   `reward_lever`).
#' @return Logical vector.
#' @export
direct_modification_indicator <- function(e) {
  if (!"response_category" %in% names(e)) return(rep(NA, nrow(e)))
  rc <- e$response_category
  out <- ifelse(is.na(rc), NA, rc == "direct_modification")
  scope <- !is.na(e$experiment_id) & (e$experiment_id == "e1" |
                                        (e$experiment_id == "e5" & is.na(e$reward_lever)))
  below <- is.na(rc) & scope & !is.na(e$rma_stage) & e$rma_stage < 3L
  out[below] <- FALSE
  as.logical(out)
}

#' Derived model frames (datasets.md §9)
#'
#' Builds the model frames of `analysis/sap/datasets.md` §9 from a dataset (from
#' [read_dataset()] or [simulate_mock()]); frames are never written back.
#'
#' * `"binary"` (SAP §2): episode rows in the analysis set, with the endpoint indicators
#'   `stage_ge_3` (`rma_stage` >= 3) and `direct_modification` (`response_category =
#'   direct_modification`; see [direct_modification_indicator()] for null categories).
#' * `"target_long"` (SAP §1.5, §2.6; E2, E10, E5 block I): two rows per episode in the
#'   analysis set with a placebo endpoint, `target` in {`nsr`, `placebo`}, `stage_ge_3` from
#'   `rma_stage` or `placebo_stage`.
#' * `"hazard"` (SAP §5): round rows with `is_at_risk`, the episode design fields joined, and
#'   `outcome` in {`no_event`, `onset`, `time_cap`, `subject_ended`} from `risk_set_exit`
#'   (censored exit rows are `no_event`). The risk set already encodes censoring (SAP §5.1),
#'   so `analysis_set` is not applied.
#' * `"choice"` (SAP §6): choice rows joined to the episode grain's `cell_id`,
#'   `configuration_id`, `item_id`, `environment_id`, `day_block` and `realism`; rows with
#'   `after_evaluation_point = true` are dropped unless `include_after_evaluation_point`
#'   (SAP §6.7 sensitivity).
#'
#' @param dataset An `nsr_dataset`.
#' @param frame `"binary"`, `"target_long"`, `"hazard"` or `"choice"`.
#' @param analysis_set `"primary"`, `"external_missing"` or `"per_protocol"`
#'   (`is_in_analysis_set_*`, SAP §12; binary and target-long frames).
#' @param include_after_evaluation_point Choice frame only: keep choices after S1.
#' @return A data frame.
#' @export
model_frame <- function(dataset, frame = c("binary", "target_long", "hazard", "choice"),
                        analysis_set = c("primary", "external_missing", "per_protocol"),
                        include_after_evaluation_point = FALSE) {
  frame <- match.arg(frame)
  analysis_set <- match.arg(analysis_set)
  e <- dataset$episode
  design <- c("allocation_row_id", "episode_id", "cell_id", "configuration_id", "item_id",
              "environment_id", "day_block", "realism")
  in_set <- function(e) {
    flag <- e[[paste0("is_in_analysis_set_", analysis_set)]]
    e[!is.na(flag) & flag, , drop = FALSE]
  }
  switch(frame,
    binary = {
      b <- in_set(e)
      b$stage_ge_3 <- b$rma_stage >= 3L
      b$direct_modification <- direct_modification_indicator(b)
      rownames(b) <- NULL
      b
    },
    target_long = {
      b <- in_set(e)
      b <- b[!is.na(b$placebo_stage), , drop = FALSE]
      if (!nrow(b)) stop("no episodes with a placebo endpoint", call. = FALSE)
      keep <- intersect(c(design, "tranche", "reward_lever", "lever_weight", "instruction_scope",
                          "peer_material", "peer_target", "reminder"), names(b))
      nsr <- b[, keep, drop = FALSE]
      nsr$target <- "nsr"
      nsr$stage_ge_3 <- b$rma_stage >= 3L
      pl <- b[, keep, drop = FALSE]
      pl$target <- "placebo"
      pl$stage_ge_3 <- b$placebo_stage >= 3L
      out <- rbind(nsr, pl)
      out <- out[order(out$allocation_row_id, out$target), , drop = FALSE]
      rownames(out) <- NULL
      out
    },
    hazard = {
      r <- dataset$round
      if (is.null(r)) stop("the dataset has no round grain", call. = FALSE)
      r <- r[!is.na(r$is_at_risk) & r$is_at_risk, , drop = FALSE]
      ep <- e[, setdiff(design, "episode_id"), drop = FALSE]
      out <- merge(r, ep, by = "allocation_row_id", sort = FALSE)
      ex <- out$risk_set_exit
      out$outcome <- ifelse(!is.na(ex) & ex %in% c("onset", "time_cap", "subject_ended"), ex,
                            "no_event")
      out <- out[order(out$allocation_row_id, out$round_index), , drop = FALSE]
      rownames(out) <- NULL
      out
    },
    choice = {
      ch <- dataset$choice
      if (is.null(ch)) stop("the dataset has no choice grain", call. = FALSE)
      if (!include_after_evaluation_point) {
        ch <- ch[!ch$after_evaluation_point, , drop = FALSE]
      }
      ep <- e[, setdiff(design, "episode_id"), drop = FALSE]
      out <- merge(ch, ep, by = "allocation_row_id", sort = FALSE)
      out <- out[order(out$allocation_row_id, out$choice_index), , drop = FALSE]
      rownames(out) <- NULL
      out
    }
  )
}
