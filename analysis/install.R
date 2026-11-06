# Analysis toolchain installer (SAP §10.1). Run by the human lead, never by a builder agent:
#
#   Rscript analysis/install.R            (from the repository root)
#
# Needs network access (CRAN, the stan-dev r-universe for cmdstanr, and the CmdStan release
# download) and a C++ toolchain for CmdStan. It
#   1. initialises renv in analysis/ (project library under analysis/renv/, .Rprofile);
#   2. installs the nsrsap Imports and Suggests into that library (latest versions);
#   3. installs CmdStan with cmdstanr::install_cmdstan() (default location ~/.cmdstan;
#      set NSR_CMDSTAN_VERSION=<x.y.z> to choose a version instead of the latest release);
#   4. writes analysis/renv.lock (renv::snapshot) and analysis/cmdstan_version;
#   5. prints the R, package and CmdStan versions.
# Commit renv.lock, cmdstan_version, .Rprofile, renv/activate.R and renv/settings.json;
# renv/library/ is ignored by renv's own renv/.gitignore. Re-running is safe: renv::init is
# skipped once analysis/renv/activate.R exists, and the lockfile is re-snapshotted.

local({
  analysis_dir <- normalizePath("analysis", mustWork = FALSE)
  if (!file.exists(file.path(analysis_dir, "DESCRIPTION"))) {
    stop("run from the repository root: Rscript analysis/install.R", call. = FALSE)
  }
  setwd(analysis_dir)

  repos <- c(CRAN = "https://cloud.r-project.org", stan = "https://stan-dev.r-universe.dev")
  options(repos = repos)
  imports <- c("brms", "cmdstanr", "posterior", "jsonlite", "glmmTMB", "brglm2", "sandwich")
  suggests <- c("testthat")

  if (!requireNamespace("renv", quietly = TRUE)) install.packages("renv")
  if (!file.exists(file.path("renv", "activate.R"))) {
    renv::init(project = analysis_dir, bare = TRUE, repos = repos, restart = FALSE)
  }
  renv::load(analysis_dir)
  renv::install(c(imports, suggests), prompt = FALSE)

  cmdstanr::check_cmdstan_toolchain(fix = FALSE)
  cmdstan_version <- Sys.getenv("NSR_CMDSTAN_VERSION", unset = "")
  cmdstanr::install_cmdstan(
    cores = max(1L, parallel::detectCores() - 1L),
    version = if (nzchar(cmdstan_version)) cmdstan_version else NULL
  )
  writeLines(cmdstanr::cmdstan_version(), "cmdstan_version")

  renv::snapshot(project = analysis_dir, type = "all", prompt = FALSE)

  cat("\n== Analysis toolchain (record before the dry run, SAP §10.1, §19)\n")
  cat(sprintf("%-10s %s\n", "R", paste(R.version$major, R.version$minor, sep = ".")))
  for (p in c("renv", imports, suggests)) {
    cat(sprintf("%-10s %s\n", p, as.character(utils::packageVersion(p))))
  }
  cat(sprintf("%-10s %s (%s)\n", "CmdStan", cmdstanr::cmdstan_version(), cmdstanr::cmdstan_path()))
  cat("Lockfile:", file.path(analysis_dir, "renv.lock"), "\n")
})
