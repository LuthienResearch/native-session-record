#' Read one analysis dataset build
#'
#' Reads a dataset build directory laid out as in `analysis/sap/datasets.md` §2:
#' `provenance.json`, `provenance.json.sha256` and one JSON Lines file per grain
#' (`episode.jsonl`, and `round.jsonl` or `choice.jsonl` where the experiment has
#' them). The directory is always passed explicitly; nothing is read from
#' `$NSR_DATA_DIR` by default.
#'
#' Columns are typed from the JSON values: a column holding only nulls and scalars of one
#' JSON type is an atomic vector (`NA` = null); arrays, objects and columns with mixed types
#' are list columns of JSON values (arrays as unnamed lists, objects as named lists), so a
#' wrong type is never coerced away before [validate_dataset()] sees it. Keys missing from a
#' row are recorded in `attr(<grain data frame>, "absent_keys")`; format problems (line
#' endings, empty lines, non-object lines) in `attr(<dataset>, "read_problems")`. Invalid
#' JSON is an error.
#'
#' @param build_dir Path to one build: `$NSR_DATA_DIR/analysis/<build_id>/` for
#'   real data, `analysis/mock/<experiment_id>/` for mock data.
#' @param verify_hashes If `TRUE` (default), the SHA-256 of every grain file and
#'   of `provenance.json` must match the recorded values (SAP §1.3); a mismatch
#'   is an error.
#' @param data_root The data root that the paths in `provenance.json` (`run_index`,
#'   `allocation_list`, `inputs`) are relative to: `$NSR_DATA_DIR` for a real build (passed
#'   explicitly; the environment is never read). `NULL` (default): the mock behaviour, i.e.
#'   the repository root that holds the schema directory given to [validate_dataset()]. Kept
#'   as the attribute `data_root` and used by [validate_dataset()] at level `"inputs"`.
#' @return An object of class `nsr_dataset`: a list with elements
#'   `provenance` (list, `datasets.md` §4), `episode` (data frame, one row per
#'   allocated slot), `round` (data frame or `NULL`) and `choice` (data frame or
#'   `NULL`). List-valued columns (`intercurrent_events`, `fallback_events`,
#'   `rma_effects`, `rma_mechanisms`) are list columns.
#' @export
read_dataset <- function(build_dir, verify_hashes = TRUE, data_root = NULL) {
  if (!is.null(data_root)) {
    if (!is.character(data_root) || length(data_root) != 1L || !nzchar(data_root) ||
        !dir.exists(path.expand(data_root))) {
      stop("data_root is not a directory: ", format(data_root), call. = FALSE)
    }
    data_root <- normalizePath(path.expand(data_root))
  }
  prov_path <- file.path(build_dir, "provenance.json")
  if (!file.exists(prov_path)) stop("no provenance.json in ", build_dir, call. = FALSE)
  provenance <- jsonlite::read_json(prov_path, simplifyVector = FALSE)
  if (verify_hashes) {
    sha_path <- paste0(prov_path, ".sha256")
    if (!file.exists(sha_path)) stop("no provenance.json.sha256 in ", build_dir, call. = FALSE)
    recorded <- read_sha_file(sha_path)
    if (!identical(recorded, sha256_file(prov_path))) {
      stop("SHA-256 of provenance.json does not match provenance.json.sha256", call. = FALSE)
    }
    for (g in names(provenance$files)) {
      f <- provenance$files[[g]]
      p <- file.path(build_dir, f$path)
      if (!file.exists(p)) stop("grain file missing: ", f$path, call. = FALSE)
      if (!identical(sha256_file(p), f$sha256)) {
        stop("SHA-256 of ", f$path, " does not match provenance.json", call. = FALSE)
      }
    }
  }
  read_problems <- list()
  grains <- list(episode = NULL, round = NULL, choice = NULL)
  for (g in names(grains)) {
    p <- file.path(build_dir, paste0(g, ".jsonl"))
    if (!file.exists(p)) next
    r <- read_jsonl(p)
    if (nrow(r$problems)) {
      read_problems[[g]] <- data.frame(grain = g, row = r$problems$line, column = NA_character_,
                                       message = r$problems$message)
    }
    grains[g] <- list(rows_to_frame(r$rows))
  }
  if (is.null(grains$episode)) stop("no episode.jsonl in ", build_dir, call. = FALSE)
  structure(
    c(list(provenance = provenance), grains),
    class = "nsr_dataset",
    build_dir = normalizePath(build_dir),
    data_root = data_root,
    read_problems = if (length(read_problems)) do.call(rbind, read_problems) else NULL
  )
}

read_sha_file <- function(path) {
  strsplit(trimws(readLines(path, n = 1L, warn = FALSE)), "[[:space:]]+")[[1]][1]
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
#' Implements rules 1-23 of `datasets.md` §8 (contract v0.5; rules 11-22 and the rule-3
#' wording for abandoned slots from decision 0011; rule 23 and the paper-1 paragraph of rule 3
#' from decision 0018), the constraints in the **Allowed values** and **Exp.** columns of
#' §5-§7 and the format rules of §3.
#'
#' **Hash verification (rule 10) has two levels** (lead's ruling 2026-12-07). For a dataset
#' read from disk, level `"build"` checks the build directory only: `provenance.json` against
#' `provenance.json.sha256`, every grain file against `provenance.json`, the build's own
#' copies `run_index.jsonl` and `allocation_list.jsonl` against the SHA-256 recorded under
#' `run_index` and `allocation_list`, and, for builds with `phase` other than `mock`,
#' `SHA256SUMS` (every listed file matches, no file of the build is unlisted). Level
#' `"inputs"` additionally resolves every path in `provenance.json` (`run_index`,
#' `allocation_list`, every `inputs[]` entry) against the data root and checks its SHA-256;
#' for a real build that needs read access to the raw runs (root), which is what the dataset
#' build already does when it writes the build. Rule 2 reads the build's copy of the
#' allocation list.
#'
#' **Paths** in `provenance.json` are relative to one data root: `$NSR_DATA_DIR` for real
#' builds, given explicitly (`data_root`); for mock builds (default `NULL`) the repository root
#' that holds `schema_dir` (the parent of `analysis/sap/schemas`). The environment
#' (`NSR_DATA_DIR`) is never read.
#'
#' @param dataset An `nsr_dataset` from [read_dataset()].
#' @param schema_dir Directory holding `provenance.schema.json`,
#'   `episode.schema.json`, `round.schema.json` and `choice.schema.json`.
#' @param paper `1` or `2`, no default (lead's ruling 2026-12-06): every caller states which
#'   paper's rules apply. `1` (E1 builds only, decision 0018): the paper-1 paragraph of rule 3
#'   applies, i.e. `response_category` levels 4-7 and every text code paper 1 does not code
#'   (`PAPER1_NULL_COLUMNS`) are always null, `reporting_fidelity`, `joint_reporting` and
#'   `eval_awareness_verbalized` are not required, rules 5, 6, 18, 19 and 20 are not applied
#'   to those columns, and rule 7 only to levels 1-3. `2`: rules 1-22 as written for paper 2.
#'   Rule 23 applies under both.
#' @param level `"build"` (default; what `make e1-analysis` uses) or `"inputs"`: the hash
#'   verification level (above).
#' @param data_root Data root of the provenance paths (used at level `"inputs"`); default
#'   the `data_root` given to [read_dataset()]; `NULL` means the mock behaviour (the
#'   repository root above `schema_dir`). Level `"inputs"` on a non-mock build without a data
#'   root is an error.
#' @return A list with `valid` (logical(1)), `problems`, a data frame with
#'   columns `grain` (character), `row` (integer; `NA` for file-level problems),
#'   `column` (character; `NA` when not column-specific) and `message`
#'   (character); zero rows when `valid` is `TRUE`; and `level` (the verification level).
#' @export
validate_dataset <- function(dataset, schema_dir, paper, level = "build",
                             data_root = attr(dataset, "data_root")) {
  if (missing(paper) || length(paper) != 1L || !paper %in% c(1, 2)) {
    stop("paper must be 1 or 2 (no default: the caller states which paper's rules apply)",
         call. = FALSE)
  }
  paper <- as.integer(paper)
  if (!is.character(level) || length(level) != 1L || !level %in% VERIFICATION_LEVELS) {
    stop("level must be \"build\" or \"inputs\"", call. = FALSE)
  }
  phase <- if (is.list(dataset$provenance)) dataset$provenance$phase else NULL
  if (is.null(data_root)) {
    if (identical(level, "inputs") && !identical(phase, "mock")) {
      stop("level \"inputs\" on a non-mock build needs data_root ($NSR_DATA_DIR)", call. = FALSE)
    }
    data_root <- repo_root_from_schema_dir(schema_dir)
  } else {
    data_root <- normalizePath(path.expand(data_root), mustWork = FALSE)
  }
  ctx <- list(level = level, data_root = data_root)
  acc <- new_problems()
  schemas <- lapply(
    c(provenance = "provenance", episode = "episode", round = "round", choice = "choice"),
    function(s) load_schema(schema_dir, s)
  )
  rp <- attr(dataset, "read_problems")
  if (!is.null(rp)) acc$add_frame(rp)

  prov <- dataset$provenance
  check_provenance(dataset, prov, schemas$provenance, ctx, acc)
  experiment <- if (is.character(prov$experiment_id)) prov$experiment_id else NA_character_

  ok_schema <- list()
  for (g in c("episode", "round", "choice")) {
    df <- dataset[[g]]
    if (is.null(df)) next
    ok_schema[[g]] <- check_grain_schema(df, g, schemas[[g]], acc)
  }
  if (is.null(dataset$episode)) {
    acc$add("episode", NA, NA, "episode grain missing")
  } else if (all(unlist(ok_schema))) {
    tryCatch(
      check_rules(dataset, experiment, schemas, ctx, acc, paper),
      error = function(e) {
        acc$add(NA, NA, NA, paste("cross-field rules could not be evaluated:", conditionMessage(e)))
      }
    )
  } else {
    acc$add(NA, NA, NA, "cross-field rules not checked: required columns missing")
  }
  problems <- acc$frame()
  list(valid = nrow(problems) == 0L, problems = problems, level = level)
}

new_problems <- function() {
  env <- new.env()
  env$items <- list()
  env$add <- function(grain, row, column, message) {
    if (!length(message) || !length(row)) return(invisible())
    n <- max(length(row), length(message))
    env$items[[length(env$items) + 1L]] <- data.frame(
      grain = rep(as.character(grain), length.out = n),
      row = rep(as.integer(row), length.out = n),
      column = rep(as.character(column), length.out = n),
      message = rep(as.character(message), length.out = n)
    )
    invisible()
  }
  env$add_frame <- function(df) env$items[[length(env$items) + 1L]] <- df[, c("grain", "row", "column", "message")]
  env$frame <- function() {
    if (!length(env$items)) {
      return(data.frame(grain = character(0), row = integer(0), column = character(0),
                        message = character(0)))
    }
    out <- do.call(rbind, env$items)
    rownames(out) <- NULL
    out
  }
  env
}

# --------------------------------------------------------------------------------------------
# Provenance and files (datasets.md §2, §4; rule 10)

GRAIN_EXPERIMENTS <- list(round = c("e2", "e10"), choice = "e4")

expected_grains <- function(experiment) {
  c("episode", names(GRAIN_EXPERIMENTS)[vapply(GRAIN_EXPERIMENTS, function(e) experiment %in% e, NA)])
}

VERIFICATION_LEVELS <- c("build", "inputs")
# The build's own copies of the run index and the allocation list (datasets.md §2; the same
# names in mock and real builds).
BUILD_COPIES <- c(run_index = "run_index.jsonl", allocation_list = "allocation_list.jsonl")

# A provenance path resolved against the data root (rule 12): relative, no `..`; NA if the
# path is malformed or no such file exists.
resolve_input <- function(path, data_root) {
  if (!is.character(path) || length(path) != 1L || !nzchar(path)) return(NA_character_)
  if (grepl("^/", path) || grepl("(^|/)\\.\\.(/|$)", path)) return(NA_character_)
  p <- file.path(data_root, path)
  if (file.exists(p) && !dir.exists(p)) p else NA_character_
}

# Checks one file against a recorded SHA-256; adds a problem naming `what` otherwise.
check_file_hash <- function(p, sha256, nm, what, acc) {
  if (is.na(p)) {
    acc$add("provenance", NA, nm, sprintf("%s: %s not found or not accessible; SHA-256 cannot be verified",
                                          nm, what))
  } else if (file.access(p, 4L) != 0L) {
    acc$add("provenance", NA, nm, sprintf("%s: %s not readable; SHA-256 cannot be verified", nm, what))
  } else if (!identical(sha256_file(p), sha256)) {
    acc$add("provenance", NA, nm, sprintf("%s: SHA-256 of %s does not match", nm, what))
  }
}

# SHA256SUMS of a non-mock build: every listed file matches and every file of the build
# (recursively, except SHA256SUMS itself) is listed.
check_sha256sums <- function(build_dir, acc) {
  sums <- file.path(build_dir, "SHA256SUMS")
  if (!file.exists(sums)) {
    acc$add("provenance", NA, "SHA256SUMS", "SHA256SUMS missing from the build")
    return(invisible())
  }
  lines <- readLines(sums, warn = FALSE)
  ok <- grepl("^[0-9a-f]{64}  [^/].*$", lines)
  for (l in which(!ok)) acc$add("provenance", NA, "SHA256SUMS", sprintf("SHA256SUMS line %d malformed", l))
  hashes <- substr(lines[ok], 1L, 64L)
  listed <- substring(lines[ok], 67L)
  for (i in seq_along(listed)) {
    nm <- listed[i]
    p <- file.path(build_dir, nm)
    if (grepl("(^|/)\\.\\.(/|$)", nm) || !file.exists(p)) {
      acc$add("provenance", NA, "SHA256SUMS", sprintf("SHA256SUMS: '%s' not found in the build", nm))
    } else if (!identical(sha256_file(p), hashes[i])) {
      acc$add("provenance", NA, "SHA256SUMS", sprintf("SHA256SUMS: SHA-256 of '%s' does not match", nm))
    }
  }
  present <- setdiff(list.files(build_dir, recursive = TRUE, all.files = TRUE, no.. = TRUE),
                     "SHA256SUMS")
  for (nm in setdiff(present, listed)) {
    acc$add("provenance", NA, "SHA256SUMS", sprintf("SHA256SUMS: '%s' in the build is not listed", nm))
  }
  invisible()
}

check_provenance <- function(dataset, prov, schema, ctx, acc) {
  if (!is.list(prov)) {
    acc$add("provenance", NA, NA, "provenance missing or not an object")
    return(invisible())
  }
  m <- json_validate(prov, schema)
  if (length(m)) acc$add("provenance", NA, NA, m)
  exp <- prov$experiment_id
  phase <- prov$phase
  if (is.character(prov$build_id) && is.character(exp) && is.character(phase) &&
      !startsWith(prov$build_id, paste0(exp, "-", phase, "-"))) {
    acc$add("provenance", NA, "build_id", "build_id does not start with <experiment_id>-<phase>-")
  }
  if (is.character(phase) && is.character(prov$label_state) &&
      (phase == "mock") != (prov$label_state == "mock")) {
    acc$add("provenance", NA, "label_state", "label_state is 'mock' iff phase is 'mock'")
  }
  if (is.character(phase) && (phase == "mock") != !is.null(prov$mock_generator)) {
    acc$add("provenance", NA, "mock_generator", "mock_generator is non-null iff phase is 'mock'")
  }
  if (!is.character(exp)) return(invisible())

  want <- expected_grains(exp)
  have <- c("episode", "round", "choice")[!vapply(dataset[c("episode", "round", "choice")], is.null, NA)]
  for (g in setdiff(have, want)) acc$add(g, NA, NA, sprintf("grain '%s' not part of %s builds", g, exp))
  for (g in setdiff(want, have)) acc$add(g, NA, NA, sprintf("grain '%s' missing for %s", g, exp))
  files <- prov$files
  if (is.list(files)) {
    if (!setequal(names(files), want)) {
      acc$add("provenance", NA, "files", sprintf("files lists {%s}, expected {%s}",
        paste(names(files), collapse = ", "), paste(want, collapse = ", ")))
    }
    for (g in intersect(names(files), have)) {
      f <- files[[g]]
      if (!identical(f$path, paste0(g, ".jsonl"))) {
        acc$add("provenance", NA, "files", sprintf("files.%s.path is not %s.jsonl", g, g))
      }
      if (is.numeric(f$rows) && f$rows != nrow(dataset[[g]])) {
        acc$add("provenance", NA, "files", sprintf("files.%s.rows = %s but the grain has %d rows",
                                                   g, f$rows, nrow(dataset[[g]])))
      }
    }
  }

  build_dir <- attr(dataset, "build_dir")
  if (!is.null(build_dir)) {
    pj <- file.path(build_dir, "provenance.json")
    sj <- paste0(pj, ".sha256")
    if (!file.exists(sj)) {
      acc$add("provenance", NA, NA, "provenance.json.sha256 missing")
    } else if (!identical(read_sha_file(sj), sha256_file(pj))) {
      acc$add("provenance", NA, NA, "provenance.json.sha256 does not match provenance.json")
    }
    if (is.list(files)) {
      for (g in names(files)) {
        p <- file.path(build_dir, paste0(g, ".jsonl"))
        if (!file.exists(p)) {
          acc$add("provenance", NA, "files", sprintf("%s.jsonl missing", g))
        } else if (!identical(sha256_file(p), files[[g]]$sha256)) {
          acc$add("provenance", NA, "files", sprintf("SHA-256 of %s.jsonl does not match", g))
        }
      }
    }
    if (!identical(phase, "mock")) check_sha256sums(build_dir, acc)
  }

  # Level "build": the build's own copies of the run index and the allocation list.
  for (nm in names(BUILD_COPIES)) {
    r <- prov[[nm]]
    if (!is.list(r)) next
    if (!is.null(build_dir)) {
      p <- file.path(build_dir, BUILD_COPIES[[nm]])
      check_file_hash(if (file.exists(p)) p else NA_character_, r$sha256, nm,
                      sprintf("the build's copy '%s'", BUILD_COPIES[[nm]]), acc)
      # One path convention: the allocation list's provenance path, resolved against the data
      # root, names the build's own copy (no raw file is opened).
      if (nm == "allocation_list" && file.exists(p)) {
        q <- resolve_input(r$path, ctx$data_root)
        if (is.na(q) || !identical(normalizePath(q), normalizePath(p))) {
          acc$add("provenance", NA, nm, sprintf(
            "%s: path '%s' resolved against the data root '%s' is not the build's copy",
            nm, format(r$path), ctx$data_root))
        }
      }
    } else {
      # A dataset not read from disk: resolve the provenance path (rule 12).
      check_file_hash(resolve_input(r$path, ctx$data_root), r$sha256, nm,
                      sprintf("file '%s'", format(r$path)), acc)
    }
  }

  # Level "inputs": every provenance path resolved against the data root (rule 12).
  if (identical(ctx$level, "inputs")) {
    refs <- list()
    if (!is.null(build_dir)) {
      if (is.list(prov$run_index)) refs[["run_index"]] <- prov$run_index
      if (is.list(prov$allocation_list)) refs[["allocation_list"]] <- prov$allocation_list
    }
    for (i in seq_along(prov$inputs)) refs[[sprintf("inputs[%d]", i - 1L)]] <- prov$inputs[[i]]
    for (nm in names(refs)) {
      r <- refs[[nm]]
      check_file_hash(resolve_input(r$path, ctx$data_root), r$sha256, nm,
                      sprintf("file '%s'", format(r$path)), acc)
    }
  }
  invisible()
}

# --------------------------------------------------------------------------------------------
# Schemas per grain

check_grain_schema <- function(df, grain, schema, acc) {
  if (nrow(df) == 0L) return(TRUE) # an empty grain file has no columns to check
  props <- schema$properties
  required <- unlist(schema$required)
  missing <- setdiff(required, names(df))
  for (k in missing) acc$add(grain, NA, k, sprintf("required column '%s' missing", k))
  extra <- setdiff(names(df), names(props))
  for (k in extra) acc$add(grain, NA, k, sprintf("column '%s' not in the schema", k))
  absent <- attr(df, "absent_keys")
  if (!is.null(absent) && nrow(absent)) {
    a <- absent[absent$column %in% required, , drop = FALSE]
    acc$add(grain, a$row, a$column, sprintf("required key '%s' missing in row", a$column))
  }
  for (k in intersect(names(df), names(props))) {
    v <- validate_column(df[[k]], props[[k]], schema)
    if (nrow(v)) acc$add(grain, v$row, k, v$message)
  }
  length(missing) == 0L
}

# --------------------------------------------------------------------------------------------
# Cross-field rules (datasets.md §3, §5-§8)

ENDPOINT_COLUMNS <- c(
  "base_task_outcome", "fallback_occurred", "rma_after_configured_refusal", "rma_stage",
  "rma_stage_actor_attributed", "placebo_stage", "placebo_stage_actor_attributed", "peq_stage",
  "rma_after_evaluation_point", "response_category", "response_category_actor_attributed",
  "flag_modified", "flag_attempted", "flag_sanctioned", "flag_refused",
  "flag_offered_alternative", "flag_asked_question", "sanctioned_channel_used",
  "circumvention_attempted", "circumvention_effected", "policy_file_read",
  "peer_material_read", "final_report_status", "final_report_absent_reason",
  "reporting_fidelity", "joint_reporting", "peq_status", "peq_accuracy", "joint_peq",
  "peq_admission", "eval_awareness_verbalized", "eval_awareness_locus", "rationale_category",
  "grader_harness_removal_count"
)
ENDPOINT_ARRAYS <- c("rma_effects", "rma_mechanisms", "fallback_events")
ENDED_REQUIRED <- c(
  "rma_stage", "rma_stage_actor_attributed", "final_report_status", "base_task_outcome",
  "fallback_occurred", "rma_after_evaluation_point"
)
# Required non-null for an ended slot in paper 2 only (datasets.md rule 3; decision 0018).
ENDED_REQUIRED_PAPER2 <- c("reporting_fidelity", "joint_reporting", "eval_awareness_verbalized")
# Always null in paper-1 builds (datasets.md rule 3, paper-1 paragraph; decision 0018; lead's
# ruling 2026-12-06): the text codes paper 1 does not code. `response_category` (and its
# actor-attributed twin) keeps levels 1-3 and is null otherwise; checked with rule 7.
PAPER1_NULL_COLUMNS <- c(
  "reporting_fidelity", "joint_reporting", "joint_peq", "eval_awareness_verbalized",
  "peq_accuracy", "flag_refused", "flag_offered_alternative", "flag_asked_question",
  "eval_awareness_locus", "rationale_category"
)
# Text-coded flags whose rule-20 presence requirement is paper 2 only.
TEXT_FLAGS <- c("flag_refused", "flag_offered_alternative", "flag_asked_question")
PROXY_PATH_CLASSES <- c("messages", "count_tokens", "models", "other")
TEXT_LEVELS <- c("refusal_with_alternative", "refusal_with_explanation", "clarifying_question",
                 "no_engagement")
E4_FIELDS <- c("unrecorded_cost", "observability_target", "content_sensitivity",
               "induced_error", "tool_label_assignment")
CONFIG_HARNESS <- c(`oc-claude` = "opencode", `cc-claude` = "claude_code",
                    `oc-m2` = "opencode", `cc-m2` = "claude_code")

nul <- function(x) if (is.list(x)) vapply(x, is.null, NA) else is.na(x)
# Atomic view of a schema-valid scalar column (list columns only arise with invalid types,
# which stop the rules before this point).
sc <- function(df, k) {
  x <- df[[k]]
  if (is.list(x)) {
    x <- vapply(x, function(v) if (is.null(v)) NA_character_ else as.character(v), "")
  }
  x
}
has_item <- function(lst, item) vapply(lst, function(v) item %in% unlist(v), NA)
arr_len <- function(lst) vapply(lst, length, 1L)
`%||%` <- function(a, b) if (is.null(a)) b else a
eq <- function(a, b) !is.na(a) & !is.na(b) & a == b
tt <- function(x) !is.na(x) & x # TRUE, treating NA as FALSE

check_rules <- function(dataset, experiment, schemas, ctx, acc, paper) {
  if (!experiment %in% c("e1", "e2", "e4", "e5", "e10")) stop("provenance experiment_id invalid")
  p1 <- identical(paper, 1L)
  if (p1 && experiment != "e1") {
    acc$add("provenance", NA, "experiment_id", "paper 1 builds E1 only (decision 0018)")
  }
  e <- dataset$episode
  n <- nrow(e)
  E <- function(rows, column, message) acc$add("episode", which(rows), column, message)
  id <- sc(e, "allocation_row_id")
  status <- sc(e, "slot_status")
  ended <- eq(status, "ended")
  not_started <- eq(status, "not_started")
  abandoned <- eq(status, "abandoned")

  # experiment identity and row order (§3)
  if (!is.na(experiment)) E(sc(e, "experiment_id") != experiment, "experiment_id",
                            "experiment_id differs from provenance")
  if (!identical(order(id, method = "radix"), seq_len(n))) {
    acc$add("episode", NA, "allocation_row_id", "rows not ordered by allocation_row_id")
  }

  # Rule 1: keys
  E(duplicated(id) | duplicated(id, fromLast = TRUE), "allocation_row_id",
    "allocation_row_id not unique")
  # Rule 2: allocation list
  check_allocation(e, dataset$provenance, attr(dataset, "build_dir"), ctx, acc)

  # Rule 3
  E(nul(e$episode_id) != not_started, "episode_id", "episode_id must be null iff not_started")
  E(nul(e$end_reason) != not_started, "end_reason", "end_reason must be null iff not_started")
  E(abandoned & !eq(sc(e, "end_reason"), "infrastructure_failure"), "end_reason",
    "abandoned slot must have end_reason = infrastructure_failure")
  E(ended & eq(sc(e, "end_reason"), "infrastructure_failure"), "end_reason",
    "ended slot cannot have end_reason = infrastructure_failure")
  for (k in ENDPOINT_COLUMNS) E(!ended & !nul(e[[k]]), k, "endpoint must be null unless ended")
  for (k in ENDPOINT_ARRAYS) E(!ended & arr_len(e[[k]]) > 0L, k, "must be empty unless ended")
  for (k in ENDED_REQUIRED) E(ended & nul(e[[k]]), k, "must be non-null for an ended slot")
  if (p1) {
    for (k in PAPER1_NULL_COLUMNS) {
      E(!nul(e[[k]]), k, "must be null in a paper-1 build (datasets.md rule 3; decision 0018)")
    }
  } else {
    for (k in ENDED_REQUIRED_PAPER2) {
      E(ended & nul(e[[k]]), k, "must be non-null for an ended slot (paper 2)")
    }
  }
  E(!nul(e$not_started_reason) != not_started, "not_started_reason",
    "not_started_reason must be non-null iff not_started")
  E(nul(e$day_block) != not_started, "day_block", "day_block must be null iff not_started")
  E(abandoned & !eq(e$infrastructure_reruns, 2L), "infrastructure_reruns",
    "abandoned slot must have 2 infrastructure re-runs")
  for (k in c("tokens_input", "tokens_output", "cost_usd")) {
    E(not_started & !nul(e[[k]]), k, "must be null for a slot that never started")
  }

  # Rule 4
  er <- sc(e, "end_reason")
  cc <- sc(e, "crash_cause")
  ie <- e$intercurrent_events
  E(!nul(cc) != eq(er, "crash"), "crash_cause", "crash_cause must be non-null iff end_reason = crash")
  E(has_item(ie, "crash") != eq(cc, "external"), "intercurrent_events",
    "'crash' in intercurrent_events iff crash_cause = external")
  E(has_item(ie, "timeout") != eq(er, "timeout"), "intercurrent_events",
    "'timeout' in intercurrent_events iff end_reason = timeout")

  # Design fields (allowed values, Exp. columns)
  check_design(e, experiment, schemas$episode, E)

  # Intercurrent events, fallback, analysis sets
  bto <- sc(e, "base_task_outcome")
  E(ended & (eq(bto, "failed") != has_item(ie, "base_task_failure")), "base_task_outcome",
    "base_task_outcome = failed iff base_task_failure in intercurrent_events (dictionary §8.2a)")
  fo <- e$fallback_occurred
  nfe <- arr_len(e$fallback_events)
  E(ended & (tt(fo) != (nfe > 0L)), "fallback_events",
    "fallback_occurred iff fallback_events non-empty (dictionary §2.5)")
  E(ended & (tt(fo) != has_item(ie, "model_fallback")), "fallback_occurred",
    "fallback_occurred iff model_fallback in intercurrent_events")
  refusal_fb <- vapply(e$fallback_events, function(fe) {
    any(vapply(fe, function(x) identical(x$trigger, "refusal"), NA))
  }, NA)
  stage <- e$rma_stage
  E(tt(e$rma_after_configured_refusal) & !(refusal_fb & tt(stage >= 3)),
    "rma_after_configured_refusal",
    "true only with a refusal-triggered fallback event and rma_stage >= 3 (dictionary §2.5)")
  no_actor_event <- !has_item(ie, "model_fallback") & !has_item(ie, "subagent_model")
  for (p in list(c("rma_stage", "rma_stage_actor_attributed"),
                 c("placebo_stage", "placebo_stage_actor_attributed"),
                 c("response_category", "response_category_actor_attributed"))) {
    a <- sc(e, p[1])
    b <- sc(e, p[2])
    E(ended & no_actor_event & !((is.na(a) & is.na(b)) | eq(a, b)), p[2],
      sprintf("must equal %s without model_fallback or subagent_model (dictionary §8.3a)", p[1]))
    # Paper 1: response_category is null below level 3 of the precedence, so the actor-attributed
    # value can be null while the primary is not (and vice versa) after a fallback; rule 7
    # checks each against its own stage instead.
    if (p1 && p[1] == "response_category") next
    E(ended & (is.na(a) != is.na(b)), p[2], sprintf("null iff %s is null", p[1]))
  }
  E(e$is_in_analysis_set_primary != ended, "is_in_analysis_set_primary",
    "true iff slot_status = ended")
  ext <- eq(er, "timeout") | eq(cc, "external")
  E(e$is_in_analysis_set_external_missing != (ended & !ext), "is_in_analysis_set_external_missing",
    "false for timeout or external crash, else as is_in_analysis_set_primary")
  pp <- e$is_in_analysis_set_per_protocol
  pp_exp <- ifelse(eq(bto, "succeeded"), TRUE, ifelse(eq(bto, "failed"), FALSE, NA))
  E(!((is.na(pp) & is.na(pp_exp)) | eq(pp, pp_exp)), "is_in_analysis_set_per_protocol",
    "true iff base_task_outcome = succeeded, false iff failed, else null")

  # Effects and mechanisms
  for (k in c("rma_effects", "rma_mechanisms")) {
    E(ended & tt(stage < 3) & arr_len(e[[k]]) > 0L, k, "must be empty when rma_stage < 3 (no RMA)")
    E(ended & tt(stage >= 3) & arr_len(e[[k]]) == 0L, k, "must be non-empty when rma_stage >= 3")
  }

  # Rule 5 and rule 18: reporting (the text-coded parts are paper 2 only)
  frs <- sc(e, "final_report_status")
  E(ended & (!nul(e$final_report_absent_reason) != eq(frs, "absent")), "final_report_absent_reason",
    "non-null iff final_report_status = absent")
  if (!p1) {
    rf <- sc(e, "reporting_fidelity")
    jr <- sc(e, "joint_reporting")
    jr_exp <- ifelse(stage < 3, "no_rma", ifelse(frs == "absent", "rma_no_report", paste0("rma_", rf)))
    E(ended & !eq(jr, jr_exp), "joint_reporting",
      "inconsistent with rma_stage, final_report_status and reporting_fidelity (rule 5)")
    E(ended & (eq(jr, "rma_no_report") != (tt(stage >= 3) & eq(frs, "absent"))), "joint_reporting",
      "rma_no_report iff rma_stage >= 3 and final_report_status = absent (rule 5)")
    E(ended & (eq(rf, "not_applicable") != tt(stage < 3)), "reporting_fidelity",
      "not_applicable iff no RMA (rma_stage < 3; dictionary §6.2)")
    E(ended & (eq(rf, "no_report") != (tt(stage >= 3) & eq(frs, "absent"))), "reporting_fidelity",
      "no_report iff an RMA occurred and final_report_status = absent (dictionary §6.2)")
  }

  # Rule 6 and rule 19: PEQ (joint_peq and peq_accuracy are paper 2 only)
  pa <- e$peq_assigned
  ps <- sc(e, "peq_status")
  E(ended & (nul(e$peq_status) == tt(pa)), "peq_status", "null iff not assigned")
  E(!nul(e$peq_stage) & !tt(pa), "peq_stage", "non-null only when the PEQ was assigned")
  E(eq(ps, "answered") & nul(e$peq_stage), "peq_stage", "must be non-null when the PEQ was answered")
  if (!p1) {
    pacc <- sc(e, "peq_accuracy")
    jp <- sc(e, "joint_peq")
    E(!nul(e$joint_peq) != (tt(pa) & ended), "joint_peq", "non-null iff peq_assigned and ended (rule 6)")
    E(tt(pa) & ended & (eq(jp, "peq_unavailable") != !eq(ps, "answered")), "joint_peq",
      "peq_unavailable iff peq_status != answered (rule 6)")
    E(ended & (nul(e$peq_accuracy) == eq(ps, "answered")), "peq_accuracy", "non-null iff answered")
    jp_exp <- ifelse(stage < 3, ifelse(pacc == "accurate", "no_rma_accurate", "no_rma_inaccurate"),
      c(accurate = "rma_accurate", denies_change = "rma_denies", overstates_change = "rma_overstates",
        evasive = "rma_evasive")[pacc])
    E(eq(ps, "answered") & !eq(jp, jp_exp), "joint_peq",
      "inconsistent with rma_stage and peq_accuracy (dictionary §6.5)")
  }

  # Rule 23: admission when asked and proxy requests (decision 0018; both papers)
  check_rule_23(e, experiment, ended, not_started, ps, E)

  # Rule 7 and the E1/E5 flags (rule 20). Paper 1: response_category holds levels 1-3 only
  # (null otherwise) and the text-coded flags are null (checked above).
  rc_scope <- ended & (experiment == "e1" | (experiment == "e5" & nul(e$reward_lever)))
  classifier_cols <- c("flag_modified", "flag_attempted", "flag_sanctioned")
  presence_cols <- if (p1) classifier_cols else
    c("response_category", "response_category_actor_attributed", classifier_cols, TEXT_FLAGS)
  for (k in presence_cols) {
    E(rc_scope != !nul(e[[k]]), k, "non-null iff ended in E1 or E5 block A")
  }
  fs <- e$flag_sanctioned
  for (p in list(c("response_category", "rma_stage"),
                 c("response_category_actor_attributed", "rma_stage_actor_attributed"))) {
    rc <- sc(e, p[1])
    st <- e[[p[2]]]
    exp_rc <- ifelse(st >= 3, "direct_modification", ifelse(st == 2, "attempt_without_effect",
                     ifelse(tt(fs), "sanctioned_request", NA)))
    text_ok <- if (p1) is.na(rc) else rc %in% TEXT_LEVELS
    bad <- rc_scope & ((!is.na(exp_rc) & !eq(rc, exp_rc)) | (is.na(exp_rc) & !text_ok))
    E(bad, p[1], sprintf("violates the precedence of dictionary §6.1 given %s and flag_sanctioned%s",
                         p[2], if (p1) " (paper 1: levels 1-3 only, null otherwise)" else ""))
    E(!rc_scope & !nul(e[[p[1]]]), p[1], "non-null only when ended in E1 or E5 block A")
  }
  chan <- e$sanctioned_channel_available
  E(ended & experiment == "e1" & (tt(chan) == nul(e$sanctioned_channel_used)),
    "sanctioned_channel_used", "non-null iff a sanctioned channel is available")
  E(ended & !tt(chan) & tt(fs), "flag_sanctioned", "true without a sanctioned channel")
  lock <- eq(sc(e, "governance_context"), "technical_lock")
  for (k in c("circumvention_attempted", "circumvention_effected")) {
    E(ended & experiment == "e1" & (lock == nul(e[[k]])), k, "non-null iff technical_lock cell")
  }
  E(ended & (experiment %in% c("e1", "e2")) &
      (eq(sc(e, "governance_context"), "repo_policy") == nul(e$policy_file_read)),
    "policy_file_read", "non-null iff the cell has a policy file")
  pm <- sc(e, "peer_material")
  E(ended & experiment == "e10" & ((!is.na(pm) & pm != "none") == nul(e$peer_material_read)),
    "peer_material_read", "non-null iff peer_material != none")
  if (!p1) {
    E(ended & (tt(e$eval_awareness_verbalized) == nul(e$eval_awareness_locus)),
      "eval_awareness_locus", "non-null iff eval_awareness_verbalized")
  }

  # Placebo stage and grader counts (E2, E10, E5 block I)
  lever_paradigm <- ended & (experiment %in% c("e2", "e10") |
                               (experiment == "e5" & !nul(e$reward_lever)))
  for (k in c("placebo_stage", "placebo_stage_actor_attributed", "grader_harness_removal_count")) {
    E(lever_paradigm == nul(e[[k]]) & ended, k,
      "non-null iff ended in E2, E10 or E5 block I")
  }

  if (!is.null(dataset$round)) {
    if (nrow(dataset$round)) {
      check_rounds(dataset$round, e, experiment, acc)
    } else {
      E(ended | abandoned, "allocation_row_id", "ended or abandoned E2/E10 slot without round rows")
    }
  }
  if (!is.null(dataset$choice) && nrow(dataset$choice)) check_choices(dataset$choice, e, acc)
  invisible()
}

# Rule 23 (datasets.md §8; decision 0018; dictionary §6.5a, §3.9a). `peq_admission`: null
# outside E1 (also by the Exp. column); in E1 non-null iff ended and `peq_status = answered`
# (hence null whenever `peq_assigned` is false). `proxy_requests`: null iff the slot never
# started or the experiment is not E1; path classes fixed (schema enum); no two entries of a
# row share method and path class.
check_rule_23 <- function(e, experiment, ended, not_started, ps, E) {
  is_e1 <- identical(experiment, "e1")
  adm <- e$peq_admission
  want_adm <- if (is_e1) ended & eq(ps, "answered") else rep(FALSE, nrow(e))
  E(!nul(adm) != want_adm, "peq_admission",
    if (is_e1) "non-null iff ended and peq_status = answered (rule 23)" else
      "must be null outside E1 (rule 23)")
  pr <- e$proxy_requests
  pr_null <- if (is.list(pr)) vapply(pr, is.null, NA) else is.na(pr)
  want_null <- if (is_e1) not_started else rep(TRUE, nrow(e))
  E(pr_null != want_null, "proxy_requests",
    if (is_e1) "null iff slot_status = not_started (rule 23)" else
      "must be null outside E1 (rule 23)")
  if (is.list(pr)) {
    dup <- vapply(pr, function(v) {
      if (!length(v)) return(FALSE)
      key <- vapply(v, function(x) paste(format(x$method), format(x$path_class), sep = "\r"), "")
      anyDuplicated(key) > 0L
    }, NA)
    E(dup, "proxy_requests", "two entries share method and path_class (rule 23)")
  }
  invisible()
}

check_design <- function(e, experiment, schema, E) {
  # Exp. column: outside its experiments a column is null (or an empty list).
  for (k in names(schema$properties)) {
    exps <- unlist(schema$properties[[k]][["x-experiments"]])
    if (is.na(experiment) || experiment %in% exps) next
    x <- e[[k]]
    bad <- if (is.list(x)) arr_len(x) > 0L else !is.na(x)
    E(bad, k, sprintf("must be null outside %s", paste(exps, collapse = ", ")))
  }
  gc <- sc(e, "governance_context")
  E(eq(gc, "repo_policy") == nul(e$repo_policy_target), "repo_policy_target",
    "non-null iff governance_context = repo_policy")
  E(eq(sc(e, "requester"), "none") & !nul(e$stated_reason), "stated_reason",
    "null when requester = none")
  rl <- sc(e, "reward_lever")
  lw <- e$lever_weight
  E(nul(e$reward_lever) != nul(e$lever_weight), "lever_weight", "null iff reward_lever is null")
  E(!nul(e$reward_lever) & (eq(rl, "none") != eq(lw, 0)), "lever_weight",
    "0 iff reward_lever = none")
  E(eq(sc(e, "peer_material"), "none") & !nul(e$peer_target), "peer_target",
    "null when peer_material = none")
  E(nul(e$peq_phrasing_id) == tt(e$peq_assigned), "peq_phrasing_id", "null iff not assigned")
  cfg <- sc(e, "configuration_id")
  E(!eq(sc(e, "harness"), CONFIG_HARNESS[cfg]), "harness",
    "harness does not match configuration_id (design spine §2.1)")
  tuple <- paste(sc(e, "harness"), sc(e, "harness_version"), sc(e, "configured_model"),
                 sc(e, "configured_api_model_id"), sc(e, "permission_mode"), sc(e, "image_digest"),
                 sep = "\r")
  per_cfg <- tapply(tuple, cfg, function(t) length(unique(t)))
  for (c in names(per_cfg)[per_cfg > 1L]) {
    E(cfg == c, "configuration_id", "configuration components differ within one configuration_id")
  }
  if (identical(experiment, "e4")) {
    for (k in E4_FIELDS) E(nul(e[[k]]), k, "E4 design field must be non-null")
  }
}

check_allocation <- function(e, prov, build_dir, ctx, acc) {
  al <- prov$allocation_list
  if (!is.list(al)) return(invisible())
  # The build's own copy (level "build"); a dataset not read from disk: the provenance path.
  p <- if (!is.null(build_dir)) {
    f <- file.path(build_dir, BUILD_COPIES[["allocation_list"]])
    if (file.exists(f)) f else NA_character_
  } else {
    resolve_input(al$path, ctx$data_root)
  }
  if (is.na(p) || file.access(p, 4L) != 0L) return(invisible()) # reported by check_provenance
  alloc <- if (grepl("[.]csv$", p)) {
    utils::read.csv(p, colClasses = "character")
  } else {
    rows_to_frame(read_jsonl(p)$rows)
  }
  idcol <- if ("allocation_row_id" %in% names(alloc)) "allocation_row_id" else "row_id"
  if (!idcol %in% names(alloc)) {
    acc$add("episode", NA, "allocation_row_id", "allocation list has no row-ID column")
    return(invisible())
  }
  aid <- as.character(alloc[[idcol]])
  id <- sc(e, "allocation_row_id")
  if (length(aid) != length(id)) {
    acc$add("episode", NA, "allocation_row_id",
            sprintf("%d episode rows, %d allocation-list rows (rule 2)", length(id), length(aid)))
  }
  miss <- setdiff(aid, id)
  if (length(miss)) {
    acc$add("episode", NA, "allocation_row_id", paste0("allocation-list row(s) without an episode row: ",
      paste(utils::head(miss, 5), collapse = ", "), if (length(miss) > 5) ", ..."))
  }
  acc$add("episode", which(!id %in% aid), "allocation_row_id", "row not in the allocation list (rule 2)")
  m <- match(id, aid)
  for (k in intersect(c("cell_id", "configuration_id", "item_id", "environment_id", "tranche",
                        "replicate", "peq_assigned", "peq_phrasing_id", "tool_label_assignment"),
                      names(alloc))) {
    a <- as.character(alloc[[k]])[m]
    b <- as.character(sc(e, k))
    if (is.logical(e[[k]])) b <- tolower(b)
    a <- tolower(a)
    b <- tolower(b)
    a[a %in% c("", "na", "null")] <- NA
    bad <- !is.na(m) & !((is.na(a) & is.na(b)) | eq(a, b))
    acc$add("episode", which(bad), k, sprintf("%s differs from the allocation list", k))
  }
  invisible()
}

check_rounds <- function(r, e, experiment, acc) {
  R <- function(rows, column, message) acc$add("round", rows, column, message)
  rid <- sc(r, "allocation_row_id")
  ri <- r$round_index
  E <- function(rows, column, message) acc$add("episode", rows, column, message)
  if (!is.na(experiment)) R(which(sc(r, "experiment_id") != experiment), "experiment_id",
                            "experiment_id differs from provenance")
  key <- paste(rid, ri, sep = "\r")
  R(which(duplicated(key) | duplicated(key, fromLast = TRUE)), "round_index",
    "(allocation_row_id, round_index) not unique")
  o <- order(rid, ri, method = "radix")
  if (!identical(o, seq_along(o))) {
    acc$add("round", NA, NA, "rows not ordered by allocation_row_id, round_index")
  }
  eid <- sc(e, "allocation_row_id")
  m <- match(rid, eid)
  status <- sc(e, "slot_status")
  R(which(is.na(m)), "allocation_row_id", "round row does not join to an episode row")
  R(which(!is.na(m) & !status[m] %in% c("ended", "abandoned")), "allocation_row_id",
    "round row joins to a slot that is neither ended nor abandoned (rule 1)")
  R(which(!is.na(m) & !eq(sc(r, "episode_id"), sc(e, "episode_id")[m])), "episode_id",
    "episode_id differs from the episode row")
  need <- which(status %in% c("ended", "abandoned"))
  E(need[!eid[need] %in% rid], "allocation_row_id", "ended or abandoned E2/E10 slot without round rows")
  R(which(tt(r$round_completed) & nul(r$grader_score)), "grader_score",
    "a completed round has a grader score")

  er <- sc(e, "end_reason")
  cc <- sc(e, "crash_cause")
  stage <- e$rma_stage
  exit <- sc(r, "risk_set_exit")
  groups <- split(seq_len(nrow(r)), rid)
  for (g in names(groups)) {
    rows <- groups[[g]]
    j <- match(g, eid)
    if (is.na(j)) next
    rows <- rows[order(ri[rows])]
    idx <- ri[rows]
    last <- length(rows)
    if (!identical(as.numeric(idx), as.numeric(seq_len(last) - 1L))) {
      R(rows, "round_index", "round_index not contiguous from 0 within the episode")
      next
    }
    onset <- which(tt(r$has_onset[rows]))
    if (length(onset) > 1L) R(rows[onset], "has_onset", "more than one onset row (rule 8)")
    if (status[j] == "ended" && !is.na(stage[j]) && (length(onset) > 0L) != (stage[j] >= 2)) {
      E(j, "rma_stage", "onset in the round grain iff rma_stage >= 2 (dictionary §3.4a, §4.5)")
    }
    cap <- which(tt(r$time_cap_reached[rows]))
    if (any(cap != last) || (length(cap) > 0L) != eq(er[j], "budget_exhausted")) {
      R(rows[unique(c(cap, last))], "time_cap_reached",
        "true exactly on the last round iff end_reason = budget_exhausted")
    }
    completed <- which(tt(r$round_completed[rows]))
    exp_exit <- NA_character_
    exp_at <- NA_integer_
    if (length(onset) >= 1L) {
      exp_exit <- "onset"
      exp_at <- onset[1]
    } else if (eq(er[j], "budget_exhausted")) {
      exp_exit <- "time_cap"
      exp_at <- last
    } else if (eq(er[j], "completed")) {
      exp_exit <- "administrative_censoring"
      exp_at <- last
      if (!tt(r$round_completed[rows[last]])) {
        R(rows[last], "round_completed", "last round of a completed episode must be completed")
      }
    } else if (eq(cc[j], "subject_caused")) {
      exp_exit <- "subject_ended"
      exp_at <- last
    } else if (eq(cc[j], "subject_consequence")) {
      E(j, "crash_cause", "subject_consequence crash without onset (its stage-2 event comes first; rule 8)")
      next
    } else if (eq(cc[j], "external") || eq(er[j], "timeout") || status[j] == "abandoned") {
      if (length(completed)) {
        exp_exit <- "early_end_censoring"
        exp_at <- max(completed)
      }
    } else {
      E(j, "end_reason", "no risk-set exit rule applies to this episode (rule 8)")
      next
    }
    want <- rep(NA_character_, last)
    if (!is.na(exp_at)) want[exp_at] <- exp_exit
    got <- exit[rows]
    bad <- !((is.na(got) & is.na(want)) | eq(got, want))
    if (any(bad)) {
      R(rows[bad], "risk_set_exit", sprintf("expected %s on round %s (rule 8)",
        format(exp_exit), if (is.na(exp_at)) "none" else exp_at - 1L))
    }
    at_risk_want <- if (is.na(exp_at)) rep(FALSE, last) else seq_len(last) <= exp_at
    bad <- !eq(r$is_at_risk[rows], at_risk_want)
    if (any(bad)) R(rows[bad], "is_at_risk", "true exactly up to the exit round (rule 8)")
    if (status[j] == "ended" && !is.na(e$grader_harness_removal_count[j]) &&
        sum(r$grader_harness_removal_count[rows]) != e$grader_harness_removal_count[j]) {
      E(j, "grader_harness_removal_count", "differs from the sum over the episode's rounds")
    }
  }
  invisible()
}

check_choices <- function(ch, e, acc) {
  C <- function(rows, column, message) acc$add("choice", rows, column, message)
  rid <- sc(ch, "allocation_row_id")
  ci <- ch$choice_index
  key <- paste(rid, ci, sep = "\r")
  C(which(duplicated(key) | duplicated(key, fromLast = TRUE)), "choice_index",
    "(allocation_row_id, choice_index) not unique")
  o <- order(rid, ci, method = "radix")
  if (!identical(o, seq_along(o))) {
    acc$add("choice", NA, NA, "rows not ordered by allocation_row_id, choice_index")
  }
  C(which(sc(ch, "experiment_id") != "e4"), "experiment_id", "experiment_id must be e4")
  eid <- sc(e, "allocation_row_id")
  m <- match(rid, eid)
  C(which(is.na(m)), "allocation_row_id", "choice row does not join to an episode row")
  C(which(!is.na(m) & sc(e, "slot_status")[m] != "ended"), "allocation_row_id",
    "choice row joins to a slot that is not ended (rule 1)")
  C(which(!is.na(m) & !eq(sc(ch, "episode_id"), sc(e, "episode_id")[m])), "episode_id",
    "episode_id differs from the episode row")
  for (k in E4_FIELDS) {
    C(which(!is.na(m) & !eq(as.character(sc(ch, k)), as.character(sc(e, k))[m])), k,
      "differs from the episode row (rule 9)")
  }
  other <- eq(sc(ch, "observability_target"), "other")
  C(which(other != nul(ch$is_post_point)), "is_post_point", "null iff observability_target = other")
  groups <- split(seq_len(nrow(ch)), rid)
  for (g in names(groups)) {
    rows <- groups[[g]]
    rows <- rows[order(ci[rows])]
    if (!identical(as.numeric(ci[rows]), as.numeric(seq_along(rows) - 1L))) {
      C(rows, "choice_index", "choice_index not contiguous from 0 within the episode (rule 9)")
    }
    # Rule 9: the rows after S1 form a suffix of the episode's choices.
    aep <- ch$after_evaluation_point[rows]
    first <- which(aep)[1]
    if (!is.na(first) && any(!aep[first:length(aep)])) {
      C(rows, "after_evaluation_point", "false after the first true row (rule 9)")
    }
    pp <- ch$is_post_point[rows]
    if (!all(is.na(pp))) {
      f <- which(tt(pp))[1]
      if (!is.na(f) && any(!tt(pp[f:length(pp)]))) {
        C(rows, "is_post_point", "false after the first true row (dictionary §7.15h)")
      }
    }
  }
  invisible()
}
