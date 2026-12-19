# Validates one dataset build directory (datasets.md §8) without running any analysis. Run from
# analysis/ by the lead (never by a builder: it reads $NSR_DATA_DIR) with
#
#   make e1-validate DATASET=<build dir> [LEVEL=build|inputs]
#
# read_dataset() then validate_dataset(paper = 1) with the provenance paths resolved against
# NSR_DATA_DIR, passed explicitly as the data root. LEVEL (default build): "build" checks the
# build's own files (SHA256SUMS, provenance.json.sha256, grain files, the build's copies of the
# run index and allocation list against provenance); "inputs" also every raw input hash, which
# needs read access to the root-owned raw runs (the dataset build checks them when it builds).
# Prints the build ID, the level and the number of problems, then at most 20 problems (grain,
# row, column, message: identifiers, enums and counts, no subject text); exit status 1 if the
# build does not validate. Inputs (from the Makefile): E1_DATASET, E1_CALLER_DIR,
# NSR_DATA_DIR, VALIDATE_LEVEL.

for (f in sort(list.files("R", pattern = "[.]R$", full.names = TRUE))) sys.source(f, envir = globalenv())

caller <- Sys.getenv("E1_CALLER_DIR", "..")
resolve <- function(p) {
  if (!nzchar(p)) return(p)
  p <- path.expand(p)
  if (startsWith(p, "/")) p else file.path(caller, p)
}
dataset_dir <- resolve(Sys.getenv("E1_DATASET"))
data_root <- resolve(Sys.getenv("NSR_DATA_DIR"))
level <- Sys.getenv("VALIDATE_LEVEL", "build")
if (!nzchar(dataset_dir) || !dir.exists(dataset_dir)) {
  stop("e1-validate: DATASET=<build dir> is required and must be a directory", call. = FALSE)
}
if (!nzchar(data_root)) stop("e1-validate: NSR_DATA_DIR is required", call. = FALSE)
repo <- normalizePath("..")
# Hashes are reported by validate_dataset() as problems, so the reader does not stop on them.
ds <- read_dataset(dataset_dir, verify_hashes = FALSE, data_root = data_root)
res <- validate_dataset(ds, file.path(repo, "analysis", "sap", "schemas"), paper = 1L,
                        level = level)
p <- res$problems
cat(sprintf("e1-validate: build %s, phase %s, level %s, data root %s: %s (%d problems)\n",
            format(ds$provenance$build_id), format(ds$provenance$phase), res$level,
            attr(ds, "data_root"), if (res$valid) "VALID" else "INVALID", nrow(p)))
if (nrow(p)) {
  h <- utils::head(p, 20L)
  cat(sprintf("  [%s row %s %s] %s\n", h$grain, h$row, h$column, h$message), sep = "")
  if (nrow(p) > 20L) cat(sprintf("  ... %d more\n", nrow(p) - 20L))
}
quit(status = if (res$valid) 0L else 1L)
