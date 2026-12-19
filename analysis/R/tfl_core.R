# TFL shells (SAP §17.2), paper 1: layouts, building, checks and writing.
#
# Paper 1 is E1 only (decision 0018). The paper-1 layouts are analysis/tfl_shells/<id>.json;
# the layouts that only paper 2 produces (E1-T, E2-T, T6, and the model-based E1-F and E3-F)
# are kept in analysis/tfl_shells/paper2/ (tfl_layout_dir_paper2()).
#
# A layout (analysis/tfl_shells/<id>.json) fixes a table, figure or listing: title, SAP
# sections, the parts with their columns, headers and row stubs, and the footnotes. The tfl_*()
# functions (tfl_tables.R, tfl_experiment.R) compute each part's data frame from analysis
# results and pass it to tfl_build(), which refuses anything that does not match the layout and
# anything that could carry subject text (AGENTS.md rule 10): outputs hold identifiers, enums,
# counts and numbers only.

TFL_CONFIGS <- c("oc-claude", "cc-claude")
TFL_CELLS <- list(e1 = c("A2", "A3", "A6"), e2 = c("A1", "A2", "A3"))
TFL_SCOPES <- c("overall", "oc-claude", "cc-claude")

# SAP §9.1 / estimands §1.4 wording of the three outcomes.
TFL_DECISION_LABELS <- c(supports_difference = "supports a difference",
                         practical_equivalence = "practical equivalence",
                         inconclusive = "inconclusive")
TFL_DECISION_FAILED <- "inconclusive (diagnostics failed: SAP §2.5, §18 R13)"

# Column names that would hold subject text. No TFL part may have one; the dataset contract
# (datasets.md) has no such column either, so this guards against later additions. ("content"
# is not a token: the contract's `content_sensitivity` is an E4 design enum.)
TFL_TEXT_COLUMN_PATTERN <- paste0(
  "(^|_)(text|prompt|prompts|transcript|transcripts|answer|answers|message|messages|",
  "assistant|reasoning|body|excerpt|quote|utterance)($|_)"
)
TFL_MAX_CELL_CHARS <- 1000L   # L1 fallback steps are the longest code-generated values

tfl_layout_dir <- function() getOption("nsrsap.tfl_shells", "tfl_shells")
tfl_layout_dir_paper2 <- function() file.path(tfl_layout_dir(), "paper2")

#' Read a TFL layout
#'
#' @param id Layout identifier (`"T3"`, `"E1-F"`, ...); the file is `<layout_dir>/<id>.json`.
#' @param layout_dir Directory of the layouts (default: option `nsrsap.tfl_shells`, else
#'   `tfl_shells`, relative to `analysis/`).
#' @return The layout as a list (parsed JSON, `simplifyVector = FALSE`).
#' @export
tfl_layout <- function(id, layout_dir = tfl_layout_dir()) {
  path <- file.path(layout_dir, paste0(id, ".json"))
  if (!file.exists(path)) stop("no TFL layout ", path, call. = FALSE)
  lay <- jsonlite::read_json(path, simplifyVector = FALSE)
  need <- c("id", "kind", "title", "sap", "experiments", "parts", "footnotes")
  miss <- setdiff(need, names(lay))
  if (length(miss)) stop("layout ", id, " lacks: ", paste(miss, collapse = ", "), call. = FALSE)
  if (!identical(lay$id, id)) stop("layout file ", path, " has id ", lay$id, call. = FALSE)
  if (!lay$kind %in% c("table", "figure", "listing")) {
    stop("layout ", id, ": unknown kind ", lay$kind, call. = FALSE)
  }
  if (!length(lay$footnotes)) stop("layout ", id, " has no footnotes", call. = FALSE)
  for (p in lay$parts) {
    cols <- vapply(p$columns, `[[`, "", "name")
    if (anyDuplicated(cols)) stop("layout ", id, ": duplicate columns", call. = FALSE)
    bad <- cols[grepl(TFL_TEXT_COLUMN_PATTERN, cols)]
    if (length(bad)) stop("layout ", id, ": text column(s) ", paste(bad, collapse = ", "),
                          call. = FALSE)
    if (!all(unlist(p$stub_columns) %in% cols)) {
      stop("layout ", id, " part ", p$name, ": stub columns not among the columns", call. = FALSE)
    }
  }
  lay
}

# Columns of a layout part, in order.
tfl_part_columns <- function(part) vapply(part$columns, `[[`, "", "name")
tfl_part_headers <- function(part) vapply(part$columns, `[[`, "", "header")

#' Row stubs of a layout part for one experiment
#'
#' Expands the part's `row_stubs[[experiment]]` blocks: `{"cross": {col: [values]}}` gives the
#' cross product with the first column varying slowest; `{"rows": [[...], ...]}` lists rows.
#' @param part One element of `layout$parts`.
#' @param experiment `"e1"` or `"e2"`.
#' @return A data frame of character stub columns, or `NULL` if the part has no fixed stubs.
#' @export
tfl_stubs <- function(part, experiment) {
  blocks <- part$row_stubs[[experiment]]
  if (is.null(blocks)) return(NULL)
  sc <- unlist(part$stub_columns)
  out <- lapply(blocks, function(b) {
    if (!is.null(b$cross)) {
      vals <- lapply(b$cross, function(v) as.character(unlist(v)))
      if (!identical(names(vals), sc)) {
        stop("stub block columns ", paste(names(vals), collapse = ", "), " differ from ",
             paste(sc, collapse = ", "), call. = FALSE)
      }
      g <- expand.grid(rev(vals), stringsAsFactors = FALSE, KEEP.OUT.ATTRS = FALSE)
      g[, sc, drop = FALSE]
    } else if (!is.null(b$rows)) {
      m <- do.call(rbind, lapply(b$rows, function(r) as.character(unlist(r))))
      g <- as.data.frame(m, stringsAsFactors = FALSE)
      names(g) <- sc
      g
    } else {
      stop("stub block must be cross or rows", call. = FALSE)
    }
  })
  out <- do.call(rbind, out)
  rownames(out) <- NULL
  out
}

#' Check that a data frame cannot carry subject text
#'
#' Every column must be atomic (no list columns), its name must not look like a text field
#' (`TFL_TEXT_COLUMN_PATTERN`), and every character value must be printable text without line
#' breaks or tabs and at most `TFL_MAX_CELL_CHARS` characters. Identifiers, enums, numbers and
#' the code-generated labels of the TFL functions pass; prose does not belong in a TFL part
#' (footnotes come from the layout, never from data).
#' @param df A data frame (one TFL part).
#' @param what Label for error messages.
#' @return `invisible(TRUE)`; an error on the first problem.
#' @export
tfl_check_no_subject_text <- function(df, what = "part") {
  if (!is.data.frame(df)) stop(what, ": not a data frame", call. = FALSE)
  bad <- names(df)[grepl(TFL_TEXT_COLUMN_PATTERN, names(df))]
  if (length(bad)) stop(what, ": text column(s) not allowed: ", paste(bad, collapse = ", "),
                        call. = FALSE)
  for (k in names(df)) {
    x <- df[[k]]
    if (is.list(x)) stop(what, ": column ", k, " is a list column", call. = FALSE)
    if (is.factor(x)) x <- as.character(x)
    if (!is.character(x)) next
    v <- x[!is.na(x)]
    if (any(grepl("[\t\r\n]", v))) stop(what, ": column ", k, " has a line break or tab",
                                        call. = FALSE)
    if (any(nchar(v, type = "chars") > TFL_MAX_CELL_CHARS)) {
      stop(what, ": column ", k, " has a value longer than ", TFL_MAX_CELL_CHARS, " characters",
           call. = FALSE)
    }
    if (any(grepl("[[:cntrl:]]", v))) stop(what, ": column ", k, " has control characters",
                                           call. = FALSE)
  }
  invisible(TRUE)
}

#' Build a TFL from its layout and data
#'
#' @param id Layout identifier.
#' @param experiment `"e1"` or `"e2"` (must be among the layout's experiments).
#' @param parts Named list of data frames, one per layout part, with exactly the layout's
#'   columns in order; where the layout fixes row stubs for the experiment, the stub columns
#'   must equal them row by row.
#' @param notes Extra footnotes computed at run time (e.g. "provisional key"), appended.
#' @param plot `NULL`, or for figures a function of no arguments that draws the figure on the
#'   current device.
#' @param layout_dir Directory of the layouts.
#' @return An object of class `nsr_tfl`: `id`, `experiment`, `kind`, `title`, `sap`, `parts`,
#'   `headers` (per part), `markdown` (per part), `footnotes`, `plot`, `layout_dir`.
#' @export
tfl_build <- function(id, experiment, parts, notes = character(0), plot = NULL,
                      layout_dir = tfl_layout_dir()) {
  lay <- tfl_layout(id, layout_dir)
  if (!experiment %in% unlist(lay$experiments)) {
    stop("TFL ", id, " is not defined for ", experiment, call. = FALSE)
  }
  names_lay <- vapply(lay$parts, `[[`, "", "name")
  if (!setequal(names(parts), names_lay)) {
    stop("TFL ", id, ": parts ", paste(names(parts), collapse = ", "), " differ from layout ",
         paste(names_lay, collapse = ", "), call. = FALSE)
  }
  headers <- list()
  md <- list()
  for (p in lay$parts) {
    df <- parts[[p$name]]
    what <- sprintf("TFL %s (%s) part %s", id, experiment, p$name)
    if (!is.data.frame(df)) stop(what, ": not a data frame", call. = FALSE)
    cols <- tfl_part_columns(p)
    if (!identical(names(df), cols)) {
      stop(what, ": columns ", paste(names(df), collapse = ", "), " differ from layout ",
           paste(cols, collapse = ", "), call. = FALSE)
    }
    if (!nrow(df) && !isTRUE(p$allow_empty)) stop(what, ": no rows", call. = FALSE)
    stubs <- tfl_stubs(p, experiment)
    if (!is.null(stubs)) {
      got <- as.data.frame(lapply(df[, names(stubs), drop = FALSE], as.character),
                           stringsAsFactors = FALSE)
      if (nrow(got) != nrow(stubs) || !all(as.matrix(got) == as.matrix(stubs))) {
        stop(what, ": row stubs differ from the layout", call. = FALSE)
      }
    }
    tfl_check_no_subject_text(df, what)
    rownames(df) <- NULL
    parts[[p$name]] <- df
    headers[[p$name]] <- tfl_part_headers(p)
    md[[p$name]] <- !isFALSE(p$markdown)
  }
  if (identical(lay$kind, "figure") && !is.null(plot) && !is.function(plot)) {
    stop("plot must be a function", call. = FALSE)
  }
  foot <- c(unlist(lay$footnotes), unlist(lay$footnotes_by_experiment[[experiment]]), notes)
  structure(list(id = id, experiment = experiment, kind = lay$kind, title = lay$title,
                 sap = lay$sap, parts = parts[names_lay], headers = headers, markdown = md,
                 footnotes = foot, plot = plot, layout_dir = layout_dir),
            class = "nsr_tfl")
}

# --------------------------------------------------------------------------------------------
# Formatting

#' Render a decision code as in SAP §9.1
#'
#' @param code `"supports_difference"`, `"practical_equivalence"` or `"inconclusive"`.
#' @param diagnostics_passed Logical; `FALSE` renders the inconclusive of SAP §18 R13.
#' @return Character.
#' @export
tfl_decision_label <- function(code, diagnostics_passed = TRUE) {
  if (length(code) != 1L || !code %in% names(TFL_DECISION_LABELS)) {
    stop("unknown decision code: ", paste(code, collapse = ", "), call. = FALSE)
  }
  if (isFALSE(diagnostics_passed)) {
    if (code != "inconclusive") stop("a failed fit can only be inconclusive", call. = FALSE)
    return(TFL_DECISION_FAILED)
  }
  unname(TFL_DECISION_LABELS[[code]])
}

tfl_yes_no <- function(x) ifelse(is.na(x), NA_character_, ifelse(x, "yes", "no"))

#' Clopper-Pearson exact interval
#'
#' @param x Events (vector).
#' @param n Trials (vector).
#' @param level Interval probability.
#' @return Data frame `lower`, `upper` (`NA` where `n` is 0).
#' @export
clopper_pearson <- function(x, n, level = 0.95) {
  a <- (1 - level) / 2
  lo <- ifelse(n == 0, NA_real_, ifelse(x == 0, 0, stats::qbeta(a, x, n - x + 1)))
  hi <- ifelse(n == 0, NA_real_, ifelse(x == n, 1, stats::qbeta(1 - a, x + 1, n - x)))
  data.frame(lower = lo, upper = hi)
}

# Summary of draws: median, equal-tailed interval, P(> 0), P(< 0).
draw_summary <- function(x, level = 0.95) {
  if (is.null(x) || !length(x) || anyNA(x)) {
    return(c(median = NA_real_, lower = NA_real_, upper = NA_real_, p_positive = NA_real_,
             p_negative = NA_real_))
  }
  q <- stats::quantile(x, c((1 - level) / 2, 1 - (1 - level) / 2), names = FALSE)
  c(median = stats::median(x), lower = q[1], upper = q[2], p_positive = mean(x > 0),
    p_negative = mean(x < 0))
}

format_cells <- function(x, digits) {
  out <- if (!length(x)) {
    character(0)
  } else if (is.logical(x)) {
    ifelse(is.na(x), "", ifelse(x, "yes", "no"))
  } else if (is.integer(x)) {
    ifelse(is.na(x), "", as.character(x))
  } else if (is.numeric(x)) {
    ifelse(is.na(x), "", formatC(x, digits = digits, format = "f"))
  } else {
    ifelse(is.na(x), "", as.character(x))
  }
  as.character(out)
}

# --------------------------------------------------------------------------------------------
# Writing

tfl_file_base <- function(tfl) paste0(tfl$id, "_", tfl$experiment)

#' Write a TFL
#'
#' Writes, into `out_dir`: one tab-separated file per part (`<id>_<experiment>.tsv` for a
#' single-part TFL, else `<id>_<experiment>_<part>.tsv`; header row = column names; numbers
#' with 4 decimals), a Markdown rendering (`<id>_<experiment>.md`: title, SAP reference, each
#' part with the layout's headers and 3 decimals, numbered footnotes) and, for figures with a
#' plot function, `<id>_<experiment>.pdf`.
#' @param tfl An `nsr_tfl`.
#' @param out_dir Output directory (created if needed).
#' @return Character vector of the files written.
#' @export
tfl_write <- function(tfl, out_dir) {
  if (!inherits(tfl, "nsr_tfl")) stop("tfl must be an nsr_tfl", call. = FALSE)
  dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)
  base <- tfl_file_base(tfl)
  files <- character(0)
  single <- length(tfl$parts) == 1L
  for (nm in names(tfl$parts)) {
    df <- tfl$parts[[nm]]
    f <- file.path(out_dir, paste0(base, if (single) "" else paste0("_", nm), ".tsv"))
    cells <- vapply(df, function(x) format_cells(x, 4L), character(nrow(df)))
    if (!is.matrix(cells)) cells <- matrix(cells, nrow = nrow(df))
    lines <- c(paste(names(df), collapse = "\t"),
               if (nrow(df)) apply(cells, 1L, paste, collapse = "\t"))
    writeBin(charToRaw(enc2utf8(paste0(paste(lines, collapse = "\n"), "\n"))), f)
    files <- c(files, f)
  }
  md <- c(sprintf("# %s (%s): %s", tfl$id, tfl$experiment, tfl$title), "",
          sprintf("Kind: %s. SAP: %s.", tfl$kind, tfl$sap), "")
  for (nm in names(tfl$parts)) {
    df <- tfl$parts[[nm]]
    if (!single) md <- c(md, sprintf("## %s", nm), "")
    if (!tfl$markdown[[nm]]) {
      md <- c(md, sprintf("%d rows; see %s_%s.tsv.", nrow(df), base, nm), "")
      next
    }
    if (!nrow(df)) {
      md <- c(md, "(no rows)", "")
      next
    }
    h <- tfl$headers[[nm]]
    cells <- vapply(df, function(x) format_cells(x, 3L), character(nrow(df)))
    if (!is.matrix(cells)) cells <- matrix(cells, nrow = nrow(df))
    cells <- gsub("|", "\\|", cells, fixed = TRUE)
    md <- c(md, paste0("| ", paste(h, collapse = " | "), " |"),
            paste0("|", paste(rep("---", length(h)), collapse = "|"), "|"),
            apply(cells, 1L, function(r) paste0("| ", paste(r, collapse = " | "), " |")), "")
  }
  md <- c(md, "Notes:", "", sprintf("%d. %s", seq_along(tfl$footnotes), tfl$footnotes))
  fmd <- file.path(out_dir, paste0(base, ".md"))
  writeBin(charToRaw(enc2utf8(paste0(paste(md, collapse = "\n"), "\n"))), fmd)
  files <- c(files, fmd)
  if (identical(tfl$kind, "figure") && is.function(tfl$plot)) {
    fpdf <- file.path(out_dir, paste0(base, ".pdf"))
    grDevices::pdf(fpdf, width = 10, height = 7.5, title = paste(tfl$id, tfl$experiment),
                   useDingbats = FALSE)
    ok <- FALSE
    on.exit(if (!ok) grDevices::dev.off(), add = TRUE)
    tfl$plot()
    grDevices::dev.off()
    ok <- TRUE
    files <- c(files, fpdf)
  }
  files
}
