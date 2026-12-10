#!/usr/bin/env Rscript
# Sandboxed R verification entrypoint for QuantR Studio
# Usage: Rscript --vanilla /opt/quantr/run_verify.R <script_path> <mode: syntax|execute>

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 1) {
  cat("ERROR: Missing script path argument.\n", file = stderr())
  quit(status = 2)
}

script_path <- args[[1]]
mode <- if (length(args) >= 2) tolower(args[[2]]) else "syntax"

if (!file.exists(script_path)) {
  cat(sprintf("ERROR: Script file not found: %s\n", script_path), file = stderr())
  quit(status = 2)
}

# Step 1: Parse / syntax validation
parsed <- tryCatch(
  parse(file = script_path, keep.source = TRUE),
  error = function(e) {
    cat(sprintf("SYNTAX_ERROR: %s\n", conditionMessage(e)), file = stderr())
    quit(status = 10)
  }
)

if (mode == "syntax") {
  cat(sprintf("SYNTAX_OK: Parsed %d top-level R expression(s) cleanly.\n", length(parsed)))
  quit(status = 0)
}

# Step 2: Dry-run execution inside isolated working directory
grDevices::pdf(NULL)
on.exit(try(grDevices::dev.off(), silent = TRUE), add = TRUE)

exec_env <- new.env(parent = globalenv())

tryCatch(
  {
    for (i in seq_along(parsed)) {
      eval(parsed[[i]], envir = exec_env)
    }
    cat(sprintf("\nEXECUTION_OK: Completed %d top-level R expression(s) without error.\n", length(parsed)))
    quit(status = 0)
  },
  error = function(e) {
    cat(sprintf("RUNTIME_ERROR: %s\n", conditionMessage(e)), file = stderr())
    quit(status = 20)
  }
)
