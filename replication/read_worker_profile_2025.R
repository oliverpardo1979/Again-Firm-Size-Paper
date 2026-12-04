# The public primary-income file retains person keys. Detailed activity comes
# from the original occupied-person modules, linked by primary_worker_profiles.py.
read_worker_profile_2025 <- function(input, fields, detail) {
  available <- names(haven::read_dta(input, n_max = 0))
  keys <- c("MES", "DIRECTORIO", "SECUENCIA_P", "ORDEN")
  from_archive <- !detail %in% available
  cols <- c(fields, if (from_archive) keys else detail)
  data <- haven::read_dta(input, col_select = all_of(cols)) %>%
    filter(anio == 2025) %>% harmonize_occupation() %>%
    filter(occupation_harmonized_code %in% analysis_status_codes)
  if (from_archive) {
    path <- file.path(paper, "data/activity_audit/worker_activities_2025_private.csv")
    if (!file.exists(path)) stop("Run primary_worker_profiles.py on the annual records to recover the 2025 activity codes.")
    activity <- read.csv(path, colClasses = c(rama4d_clase = "character"), fileEncoding = "UTF-8")
    rows <- select(activity, all_of(c(keys, detail)))
    stopifnot(!anyDuplicated(data[keys]), !anyDuplicated(rows[keys]),
              nrow(anti_join(data[keys], rows[keys], by = keys)) == 0L)
    data <- left_join(data, rows, by = keys, relationship = "one-to-one")
  }
  data
}
