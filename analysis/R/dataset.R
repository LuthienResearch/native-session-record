#' Read one analysis dataset build
#'
#' Reads a dataset build directory laid out as in `analysis/sap/datasets.md` §2:
#' `provenance.json`, `provenance.json.sha256` and one JSON Lines file per grain
#' (`episode.jsonl`, and `round.jsonl` or `choice.jsonl` where the experiment has
#' them). The directory is always passed explicitly; nothing is read from
#' `$NSR_DATA_DIR` by default.
#'
#' @param build_dir Path to one build: `$NSR_DATA_DIR/analysis/<build_id>/` for
#'   real data, `analysis/mock/<build_id>/` for mock data.
#' @param verify_hashes If `TRUE` (default), the SHA-256 of every grain file and
#'   of `provenance.json` must match the recorded values (SAP §1.3); a mismatch
#'   is an error.
#' @return An object of class `nsr_dataset`: a list with elements
#'   `provenance` (list, `datasets.md` §4), `episode` (data frame, one row per
#'   allocated slot), `round` (data frame or `NULL`) and `choice` (data frame or
#'   `NULL`). List-valued columns (`intercurrent_events`, `fallback_events`,
#'   `rma_effects`, `rma_mechanisms`) are list columns.
#' @export
read_dataset <- function(build_dir, verify_hashes = TRUE) {
  stop("not implemented")
}

#' Validate a dataset against the dataset contract
#'
#' Checks every grain against its JSON schema (`analysis/sap/schemas/`) and the
#' cross-grain rules of `datasets.md` §8: keys unique and joinable, E4 episode
#' fields repeated identically in the choice grain, exactly one risk-set exit
#' per E2/E10 episode, `joint_reporting` consistent with `rma_stage` and
#' `reporting_fidelity`, `joint_peq` present iff `peq_assigned`, and the
#' provenance complete (run index verified, every rule version recorded).
#'
#' @param dataset An `nsr_dataset` from [read_dataset()].
#' @param schema_dir Directory holding `provenance.schema.json`,
#'   `episode.schema.json`, `round.schema.json` and `choice.schema.json`.
#' @return A list with `valid` (logical(1)) and `problems`, a data frame with
#'   columns `grain` (character), `row` (integer; `NA` for file-level problems),
#'   `column` (character; `NA` when not column-specific) and `message`
#'   (character); zero rows when `valid` is `TRUE`.
#' @export
validate_dataset <- function(dataset, schema_dir) {
  stop("not implemented")
}
