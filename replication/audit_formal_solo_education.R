args <- commandArgs(trailingOnly = TRUE)
if (.Platform$OS.type == "windows") invisible(Sys.setlocale("LC_CTYPE", "English_United States.utf8"))
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
paper <- dirname(dirname(normalizePath(script, winslash = "/")))
cjc <- file.path(dirname(paper), "CJC-Monitor")
.libPaths(c(file.path(cjc, ".Rlib"), .libPaths()))
suppressPackageStartupMessages({library(haven); library(dplyr)})
source(file.path(paper, "replication/harmonize_occupation.R"))
source(file.path(paper, "replication/read_worker_profile_2025.R"))
input <- if (length(args)) args[1] else file.path(paper, "data/GEIH_primary_income_2008_2025.dta")
out <- file.path(paper, "replication/formal_solo_output")
dir.create(out, recursive = TRUE, showWarnings = FALSE)
cols <- c("anio", "formal", "tamano_empresa", "educacion", "sector",
  "posicion_ocupacional", "posicion_ocupacional_label", "mujer", "fex",
  "ingreso_hora_real", "log_ingreso_hora_real")
d <- read_worker_profile_2025(input, cols, "rama4d_clase") %>%
  filter(formal == 1, tamano_empresa == "Solo",
    is.finite(log_ingreso_hora_real), is.finite(ingreso_hora_real),
    !is.na(educacion), !is.na(sector), !is.na(mujer), is.finite(fex), fex > 0) %>%
  mutate(higher_education = educacion == "Superior o universitaria",
    own_account = occupation_harmonized_code == 4L)
stopifnot(all(d$own_account == (d$posicion_ocupacional_label == "Trabajador por cuenta propia")))
profiles <- d %>% group_by(higher_education) %>% summarise(
  observations = n(), weight = sum(fex),
  own_account_pct = 100 * weighted.mean(own_account, fex),
  mean_hourly_income_2025_cop = weighted.mean(ingreso_hora_real, fex), .groups = "drop") %>%
  mutate(share_of_formal_solo_pct = 100 * weight / sum(weight)) %>% select(-weight)
higher <- d %>% filter(higher_education)
activities <- data.frame(code = c("6910", "6920"),
  activity = c("Legal services", "Accounting, auditing and tax consultancy"))
activities$observations <- vapply(activities$code,
  function(code) sum(higher$rama4d_clase == code, na.rm = TRUE), integer(1))
activities$share_of_higher_education_formal_solo_pct <- vapply(activities$code,
  function(code) 100 * sum(higher$fex[!is.na(higher$rama4d_clase) & higher$rama4d_clase == code]) /
    sum(higher$fex), numeric(1))
stopifnot(all(activities$observations >= 20))
# Independently compare the public-record calculations with Stata-file income,
# expansion factors and the keyed original economic activity.
worker_profiles <- read.csv(file.path(out, "education_profiles_2025.csv"))
worker_profiles <- worker_profiles[match(profiles$higher_education, as.logical(worker_profiles$higher_education)), ]
numeric_fields <- setdiff(names(profiles), "higher_education")
verified_activities <- read.csv(file.path(out, "selected_activities_2025.csv"))
verified_activities <- verified_activities[match(activities$code, verified_activities$code), ]
checks <- read.csv(file.path(out, "checks.csv"))
stopifnot(nrow(profiles) == 2, all(as.logical(checks$passed)),
  max(abs(as.matrix(profiles[numeric_fields])-as.matrix(worker_profiles[numeric_fields]))) < 1e-8,
  all(activities$observations == verified_activities$observations),
  max(abs(activities$share_of_higher_education_formal_solo_pct -
          verified_activities$share_of_higher_education_formal_solo_pct)) < 1e-8,
  abs(sum(profiles$share_of_formal_solo_pct)-100) < 1e-8)
print(profiles)
print(activities)
message("Verified the education, activity, hourly-income and employment-share profiles against the public records.")
