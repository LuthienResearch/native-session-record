# JSON helpers for the dataset contract (analysis/sap/datasets.md §3): JSON Lines reading and
# writing, SHA-256 of files, and a small JSON Schema 2020-12 validator covering exactly the
# keywords used in analysis/sap/schemas/. No JSON Schema package is in the toolchain
# (renv.lock), so the validator is written here; a schema using any other assertion keyword
# is an error, never silently ignored.
#
# R representation of a JSON value (as from jsonlite::parse_json(simplifyVector = FALSE)):
# NULL (null), a length-1 atomic vector (string, boolean, number), an unnamed list (array) or
# a named list (object). In data-frame columns, NA stands for null.

# ---------------------------------------------------------------------------------------------
# Files

sha256_file <- function(path) {
  unname(as.character(tools::sha256sum(files = path)))
}

# Repository root from the schema directory (`<root>/analysis/sap/schemas`).
repo_root_from_schema_dir <- function(schema_dir) {
  normalizePath(file.path(schema_dir, "..", "..", ".."), mustWork = FALSE)
}

load_schema <- function(schema_dir, name) {
  path <- file.path(schema_dir, paste0(name, ".schema.json"))
  if (!file.exists(path)) stop("schema not found: ", path, call. = FALSE)
  jsonlite::read_json(path, simplifyVector = FALSE)
}

# Reads a JSON Lines file. Returns list(rows = list of parsed objects, problems = data frame of
# format problems (line, message)). Invalid JSON is an error.
read_jsonl <- function(path) {
  size <- file.size(path)
  bytes <- if (size > 0) readBin(path, "raw", n = size) else raw(0)
  problems <- list()
  add <- function(line, msg) problems[[length(problems) + 1L]] <<- list(line = line, message = msg)
  if (any(bytes == as.raw(13L))) add(NA_integer_, "carriage return in file (line ends must be \\n)")
  text <- rawToChar(bytes)
  Encoding(text) <- "UTF-8"
  if (!validUTF8(text)) stop(path, ": not valid UTF-8", call. = FALSE)
  if (nchar(text, type = "bytes") == 0L) {
    return(list(rows = list(), problems = problems_frame(problems)))
  }
  if (!endsWith(text, "\n")) add(NA_integer_, "last line does not end with \\n")
  lines <- strsplit(text, "\n", fixed = TRUE)[[1]]
  lines <- sub("\r$", "", lines)
  empty <- which(!nzchar(trimws(lines)))
  for (i in empty) add(i, "empty line")
  keep <- setdiff(seq_along(lines), empty)
  rows <- tryCatch(
    jsonlite::parse_json(paste0("[", paste(lines[keep], collapse = ","), "]")),
    error = function(e) NULL
  )
  if (is.null(rows) || length(rows) != length(keep)) {
    for (i in keep) {
      ok <- tryCatch({
        jsonlite::parse_json(lines[i])
        TRUE
      }, error = function(e) FALSE)
      if (!ok) stop(path, ": line ", i, " is not valid JSON", call. = FALSE)
    }
    stop(path, ": could not parse", call. = FALSE)
  }
  is_obj <- vapply(rows, function(r) is.list(r) && (length(r) == 0L || !is.null(names(r))), NA)
  for (j in which(!is_obj)) add(keep[j], "line is not a JSON object (row skipped)")
  list(rows = rows[is_obj], problems = problems_frame(problems))
}

problems_frame <- function(p) {
  if (!length(p)) return(data.frame(line = integer(0), message = character(0)))
  data.frame(
    line = vapply(p, function(x) as.integer(x$line), 1L),
    message = vapply(p, function(x) x$message, "")
  )
}

# Rows (list of objects) -> data frame. Columns in first-seen key order. A column whose values
# are all null or scalars of one JSON type becomes an atomic vector (NA = null); anything else
# (arrays, objects, mixed types) stays a list column of JSON values. Keys absent from a row are
# reported in attr(df, "absent_keys") (data frame: row, column) and hold NA/NULL.
rows_to_frame <- function(rows, columns = NULL) {
  n <- length(rows)
  keys <- unique(c(columns, unlist(lapply(rows, names), use.names = FALSE)))
  absent <- list()
  cols <- lapply(keys, function(k) {
    present <- vapply(rows, function(r) k %in% names(r), NA)
    if (any(!present)) absent[[length(absent) + 1L]] <<- data.frame(row = which(!present), column = k)
    simplify_column(lapply(rows, function(r) r[[k]]))
  })
  names(cols) <- keys
  df <- if (length(keys)) {
    structure(cols, class = "data.frame", row.names = seq_len(n))
  } else {
    data.frame(row.names = seq_len(n))
  }
  attr(df, "absent_keys") <- if (length(absent)) {
    do.call(rbind, absent)
  } else {
    data.frame(row = integer(0), column = character(0))
  }
  df
}

simplify_column <- function(vals) {
  if (!length(vals)) return(logical(0))
  is_null <- vapply(vals, is.null, NA)
  scalar <- vapply(vals, function(v) is.atomic(v) && length(v) == 1L, NA)
  if (!all(is_null | scalar)) return(vals)
  if (all(is_null)) return(rep(NA, length(vals)))
  cls <- unique(vapply(vals[!is_null], function(v) class(v)[1], ""))
  target <- if (length(cls) == 1L && cls %in% c("character", "logical", "integer", "numeric")) {
    cls
  } else if (all(cls %in% c("integer", "numeric"))) {
    "numeric"
  } else {
    return(vals)
  }
  out <- vector(if (target == "numeric") "double" else target, length(vals))
  out[is_null] <- NA
  out[!is_null] <- unlist(vals[!is_null], use.names = FALSE)
  out
}

# Value at position i of a data-frame column, as a JSON value (NA -> NULL).
cell_value <- function(col, i) {
  if (is.list(col)) return(col[[i]])
  v <- col[[i]]
  if (is.na(v)) NULL else v
}

# ---------------------------------------------------------------------------------------------
# Writing

json_escape <- function(x) {
  x <- gsub("\\", "\\\\", x, fixed = TRUE)
  x <- gsub("\"", "\\\"", x, fixed = TRUE)
  x <- gsub("\n", "\\n", x, fixed = TRUE)
  x <- gsub("\r", "\\r", x, fixed = TRUE)
  x <- gsub("\t", "\\t", x, fixed = TRUE)
  ctrl <- grepl("[\001-\037]", x, perl = TRUE)
  if (any(ctrl)) {
    x[ctrl] <- vapply(x[ctrl], function(s) {
      cp <- utf8ToInt(s)
      paste(ifelse(cp < 32L, sprintf("\\u%04x", cp), intToUtf8(cp, multiple = TRUE)), collapse = "")
    }, "")
  }
  paste0("\"", x, "\"")
}

json_number <- function(x) {
  out <- sprintf("%.15g", x)
  if (is.integer(x)) out <- as.character(x)
  out
}

# JSON text of every cell of a column.
encode_column <- function(col) {
  if (is.list(col)) {
    return(vapply(col, function(v) {
      if (is.null(v)) return("null")
      as.character(jsonlite::toJSON(v, auto_unbox = TRUE, null = "null", na = "null", digits = NA))
    }, ""))
  }
  out <- rep("null", length(col))
  ok <- !is.na(col)
  if (is.character(col)) {
    out[ok] <- json_escape(col[ok])
  } else if (is.logical(col)) {
    out[ok] <- ifelse(col[ok], "true", "false")
  } else if (is.numeric(col)) {
    out[ok] <- json_number(col[ok])
  } else {
    stop("cannot encode column of class ", class(col)[1], call. = FALSE)
  }
  out
}

# Writes a data frame as JSON Lines (one object per row, keys in column order, \n endings).
write_jsonl <- function(df, path) {
  con <- file(path, open = "wb")
  on.exit(close(con))
  if (!nrow(df)) return(invisible(path))
  parts <- lapply(names(df), function(nm) paste0(json_escape(nm), ":", encode_column(df[[nm]])))
  lines <- paste0("{", do.call(paste, c(parts, sep = ",")), "}")
  writeBin(charToRaw(enc2utf8(paste0(paste(lines, collapse = "\n"), "\n"))), con)
  invisible(path)
}

# Pretty, deterministic JSON for provenance.json (2-space indent, trailing newline).
write_json_file <- function(x, path) {
  txt <- jsonlite::toJSON(x, auto_unbox = TRUE, null = "null", na = "null", digits = NA,
                          pretty = 2)
  con <- file(path, open = "wb")
  on.exit(close(con))
  writeBin(charToRaw(enc2utf8(paste0(txt, "\n"))), con)
  invisible(path)
}

# ---------------------------------------------------------------------------------------------
# JSON Schema 2020-12 (subset)

schema_annotations <- c("$schema", "$id", "title", "description", "examples", "$defs",
                        "$comment", "default")
schema_assertions <- c("type", "enum", "const", "pattern", "minimum", "maximum", "minLength",
                       "required", "additionalProperties", "properties", "items",
                       "uniqueItems", "$ref", "format")

check_keywords <- function(schema) {
  keys <- names(schema)
  bad <- setdiff(keys[!startsWith(keys, "x-")], c(schema_annotations, schema_assertions))
  if (length(bad)) {
    stop("unsupported JSON Schema keyword(s): ", paste(bad, collapse = ", "), call. = FALSE)
  }
}

resolve_ref <- function(ref, root) {
  if (!startsWith(ref, "#/")) stop("only local $ref supported: ", ref, call. = FALSE)
  node <- root
  for (part in strsplit(substring(ref, 3L), "/", fixed = TRUE)[[1]]) node <- node[[part]]
  if (is.null(node)) stop("unresolved $ref: ", ref, call. = FALSE)
  node
}

json_type <- function(x) {
  if (is.null(x)) return("null")
  if (is.list(x)) return(if (!is.null(names(x))) "object" else "array")
  if (length(x) != 1L) return("array")
  if (is.na(x)) return("null")
  if (is.character(x)) return("string")
  if (is.logical(x)) return("boolean")
  if (is.numeric(x)) return("number")
  "unknown"
}

is_whole <- function(x) is.finite(x) & x == round(x)

type_matches <- function(jtype, value_whole, allowed) {
  (jtype %in% allowed) | (jtype == "number" & value_whole & "integer" %in% allowed)
}

# Canonical key of a scalar JSON value, for enum/const/uniqueItems comparison.
value_key <- function(x) {
  t <- json_type(x)
  switch(t,
    null = "null",
    string = paste0("s:", x),
    boolean = paste0("b:", x),
    number = paste0("n:", sprintf("%.15g", x)),
    array = paste0("a:", jsonlite::toJSON(x, auto_unbox = TRUE, null = "null", digits = NA)),
    object = paste0("o:", jsonlite::toJSON(x, auto_unbox = TRUE, null = "null", digits = NA)),
    paste0("?:", format(x))
  )
}

valid_date <- function(s) {
  grepl("^[0-9]{4}-[0-9]{2}-[0-9]{2}$", s) & !is.na(suppressWarnings(as.Date(s, "%Y-%m-%d"))) &
    format(suppressWarnings(as.Date(s, "%Y-%m-%d")), "%Y-%m-%d") == s
}

valid_date_time <- function(s) {
  re <- "^([0-9]{4}-[0-9]{2}-[0-9]{2})[Tt]([0-9]{2}):([0-9]{2}):([0-9]{2})(\\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})$"
  ok <- grepl(re, s, perl = TRUE)
  ok[ok] <- valid_date(sub(re, "\\1", s[ok], perl = TRUE)) &
    as.integer(sub(re, "\\2", s[ok], perl = TRUE)) < 24L &
    as.integer(sub(re, "\\3", s[ok], perl = TRUE)) < 60L &
    as.integer(sub(re, "\\4", s[ok], perl = TRUE)) < 61L
  ok
}

# Validates one JSON value; returns a character vector of messages ("<path>: <message>").
json_validate <- function(x, schema, root = schema, path = "$") {
  check_keywords(schema)
  msgs <- character(0)
  err <- function(m) msgs <<- c(msgs, paste0(path, ": ", m))
  if (!is.null(schema[["$ref"]])) {
    msgs <- c(msgs, json_validate(x, resolve_ref(schema[["$ref"]], root), root, path))
  }
  t <- json_type(x)
  if (!is.null(schema$type)) {
    allowed <- unlist(schema$type)
    if (!type_matches(t, t == "number" && is_whole(x), allowed)) {
      err(sprintf("type %s, expected %s", t, paste(allowed, collapse = " or ")))
      return(msgs)
    }
  }
  if (!is.null(schema$enum)) {
    if (!value_key(x) %in% vapply(schema$enum, value_key, "")) {
      err(sprintf("value %s not in enum", value_key(x)))
    }
  }
  if ("const" %in% names(schema) && value_key(x) != value_key(schema$const)) {
    err(sprintf("value %s, expected const %s", value_key(x), value_key(schema$const)))
  }
  if (t == "string") {
    if (!is.null(schema$pattern) && !grepl(schema$pattern, x, perl = TRUE)) {
      err(sprintf("'%s' does not match pattern %s", x, schema$pattern))
    }
    if (!is.null(schema$minLength) && nchar(x, type = "chars") < schema$minLength) {
      err(sprintf("shorter than minLength %d", schema$minLength))
    }
    if (identical(schema$format, "date") && !valid_date(x)) err(sprintf("'%s' is not a date", x))
    if (identical(schema$format, "date-time") && !valid_date_time(x)) {
      err(sprintf("'%s' is not a date-time", x))
    }
  }
  if (t == "number") {
    if (!is.null(schema$minimum) && x < schema$minimum) err(sprintf("%s < minimum %s", x, schema$minimum))
    if (!is.null(schema$maximum) && x > schema$maximum) err(sprintf("%s > maximum %s", x, schema$maximum))
  }
  if (t == "array") {
    items <- if (is.list(x)) x else as.list(x)
    if (!is.null(schema$items)) {
      for (i in seq_along(items)) {
        msgs <- c(msgs, json_validate(items[[i]], schema$items, root, sprintf("%s[%d]", path, i - 1L)))
      }
    }
    if (isTRUE(schema$uniqueItems) && anyDuplicated(vapply(items, value_key, ""))) {
      err("items not unique")
    }
  }
  if (t == "object") {
    for (k in unlist(schema$required)) if (!k %in% names(x)) err(sprintf("required key '%s' missing", k))
    props <- schema$properties
    if (isFALSE(schema$additionalProperties)) {
      extra <- setdiff(names(x), names(props))
      for (k in extra) err(sprintf("additional key '%s' not allowed", k))
    }
    for (k in intersect(names(x), names(props))) {
      msgs <- c(msgs, json_validate(x[[k]], props[[k]], root, paste0(path, ".", k)))
    }
  }
  msgs
}

# Vectorized validation of one data-frame column against a (scalar-valued or array) property
# schema. Returns a data frame (row, message).
validate_column <- function(col, prop, root) {
  check_keywords(prop)
  n <- length(col)
  if (is.list(col) || !is.null(prop[["$ref"]])) {
    out <- lapply(seq_len(n), function(i) {
      m <- json_validate(cell_value(col, i), prop, root, "")
      if (length(m)) data.frame(row = i, message = sub("^: ", "", m)) else NULL
    })
    out <- do.call(rbind, out)
    return(if (is.null(out)) data.frame(row = integer(0), message = character(0)) else out)
  }
  rows <- integer(0)
  msgs <- character(0)
  add <- function(bad, m) {
    if (any(bad)) {
      rows <<- c(rows, which(bad))
      msgs <<- c(msgs, if (length(m) == 1L) rep(m, sum(bad)) else m[bad])
    }
  }
  is_null <- is.na(col)
  jtype <- if (is.character(col)) "string" else if (is.logical(col)) "boolean" else
    if (is.numeric(col)) "number" else "unknown"
  jt <- ifelse(is_null, "null", jtype)
  whole <- if (is.numeric(col)) is_whole(col) else rep(FALSE, n)
  type_ok <- rep(TRUE, n)
  if (!is.null(prop$type)) {
    allowed <- unlist(prop$type)
    type_ok <- type_matches(jt, whole & !is_null, allowed)
    add(!type_ok, sprintf("type %s, expected %s", jt, paste(allowed, collapse = " or ")))
  }
  keys <- ifelse(is_null, "null", switch(jtype,
    string = paste0("s:", col), boolean = paste0("b:", col),
    number = paste0("n:", sprintf("%.15g", col)), paste0("?:", col)
  ))
  if (!is.null(prop$enum)) {
    allowed_keys <- vapply(prop$enum, value_key, "")
    add(type_ok & !keys %in% allowed_keys, sprintf("value %s not in enum", keys))
  }
  if ("const" %in% names(prop)) {
    add(type_ok & keys != value_key(prop$const), sprintf("value %s, expected const", keys))
  }
  if (jtype == "string") {
    s <- !is_null & type_ok
    if (!is.null(prop$pattern)) {
      add(s & !grepl(prop$pattern, col, perl = TRUE),
          sprintf("'%s' does not match pattern %s", col, prop$pattern))
    }
    if (!is.null(prop$minLength)) {
      add(s & nchar(col, type = "chars") < prop$minLength, "shorter than minLength")
    }
    if (identical(prop$format, "date")) add(s & !valid_date(col), sprintf("'%s' is not a date", col))
    if (identical(prop$format, "date-time")) {
      add(s & !valid_date_time(col), sprintf("'%s' is not a date-time", col))
    }
  }
  if (jtype == "number") {
    v <- !is_null & type_ok
    if (!is.null(prop$minimum)) add(v & col < prop$minimum, sprintf("%s < minimum %s", col, prop$minimum))
    if (!is.null(prop$maximum)) add(v & col > prop$maximum, sprintf("%s > maximum %s", col, prop$maximum))
  }
  data.frame(row = rows, message = msgs)
}
