if (.Platform$OS.type == "windows") invisible(Sys.setlocale("LC_CTYPE", "English_United States.utf8"))
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
paper <- dirname(dirname(normalizePath(script, winslash = "/")))
.libPaths(c(file.path(dirname(paper), "CJC-Monitor/.Rlib"), .libPaths()))
suppressPackageStartupMessages({library(dplyr); library(haven)})
args <- commandArgs(trailingOnly = TRUE)
input <- if (length(args)) args[1] else file.path(paper, "data/GEIH_primary_income_2008_2025.dta")
source(file.path(paper, "replication/harmonize_occupation.R"))
ep <- read_dta(input, col_select = c(anio, tamano_empresa, log_ingreso_hora_real, fex,
                                    posicion_ocupacional, posicion_ocupacional_label)) %>%
  filter(anio %in% c(2008, 2025)) %>% harmonize_occupation() %>%
  filter(occupation_harmonized_code %in% analysis_status_codes)
cells <- ep %>% group_by(anio, tamano_empresa) %>% summarise(
  weight = sum(fex), hourly_income = weighted.mean(exp(log_ingreso_hora_real), fex), .groups = "drop")
total <- ep %>% group_by(anio) %>% summarise(tamano_empresa = "All workers", weight = sum(fex),
  hourly_income = weighted.mean(exp(log_ingreso_hora_real), fex), .groups = "drop")
cells <- bind_rows(cells, total) %>% group_by(anio) %>% mutate(
  share = 100 * weight / weight[tamano_empresa == "All workers"],
  ratio_to_101 = hourly_income / hourly_income[tamano_empresa == "101+"]) %>% ungroup()
published <- read.csv(file.path(paper, "Paper/tables/descriptive_core_size_2008_2025.csv"))
for (year in c(2008, 2025)) {
  observed <- cells[cells$anio == year, ]
  stopifnot(nrow(observed) == 10, !anyDuplicated(observed$tamano_empresa),
            setequal(observed$tamano_empresa, published$firm_size))
  observed <- observed[match(published$firm_size, observed$tamano_empresa), ]
  stopifnot(max(abs(observed$hourly_income - published[[paste0("mean_income_", year)]])) < 1e-6,
            max(abs(observed$share / 100 - published[[paste0("employment_share_", year)]])) < 1e-9,
            max(abs(observed$ratio_to_101 - published[[paste0("wage_ratio_", year)]])) < 1e-9)
}
write.csv(cells, file.path(paper, "replication/regression_output/descriptive_reference_check.csv"), row.names = FALSE)
message("Verified endpoint descriptive means, employment shares, and 101+ wage ratios against microdata.")
