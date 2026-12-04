# Annual M2 profiles and jointly estimated 2021/2025 changes in the redesigned GEIH.
args <- commandArgs(trailingOnly = TRUE)
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
root <- dirname(dirname(normalizePath(script, winslash = "/")))
input <- if (length(args)) args[1] else file.path(root, "data/upper_tail_2021_2025.dta")
out <- if (length(args) >= 2L) args[2] else file.path(root, "replication/upper_tail_output")
dir.create(out, recursive = TRUE, showWarnings = FALSE)
cache <- file.path(root, "build/upper_tail_dynamics")
dir.create(cache, recursive = TRUE, showWarnings = FALSE)
.libPaths(c(file.path(dirname(root), "CJC-Monitor/.Rlib"), .libPaths()))
suppressPackageStartupMessages({library(haven); library(dplyr); library(fixest)})
source(file.path(root, "replication/harmonize_occupation.R"))
setFixest_nthreads(2)
write_csv <- function(x, name) write.csv(x, file.path(out, paste0(name, ".csv")), row.names = FALSE)
years <- 2021:2025
endpoints <- range(years)
split_sizes <- c("Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100", "101-200", "201+")
size_sets <- list(split = split_sizes, collapsed = c(split_sizes[1:8], "101+"))
clusters <- list(`Sector-department` = ~sector_depto, Sector = ~sector,
                 Department = ~depto, `Sector and department` = ~sector+depto)
input_hash <- unname(tools::md5sum(input))
cols <- c("anio", "depto", "sector", "edad", "educacion", "mujer", "formal", "fex",
          "posicion_ocupacional", "posicion_ocupacional_label", "tamano_hom_cod", "tamano_empresa",
          "log_ingreso_hora_real")
message("Reading original upper-tail size codes and the manuscript's primary-income records")
data <- harmonize_occupation(read_dta(input, col_select = all_of(cols)))
data <- filter(data, occupation_harmonized_code %in% analysis_status_codes)
stopifnot(setequal(data$anio, years), all(data$fex > 0), !anyNA(data), setequal(data$formal, 0:1),
          setequal(data$tamano_hom_cod, 1:10), all(data$tamano_empresa == split_sizes[data$tamano_hom_cod]))
data <- transmute(data, anio = as.integer(anio), depto = factor(depto), sector = factor(sector),
                  occupation = occupation_harmonized_code, formal = as.integer(formal), raw_size = as.integer(tamano_hom_cod),
                  edad = as.numeric(edad), edad2 = edad^2, educacion = factor(educacion), mujer, fex, log_ingreso_hora_real,
                  sector_depto = interaction(sector, depto, drop = TRUE),
                  sector_depto_year = interaction(sector, depto, anio, drop = TRUE))
sample_counts <- count(data, anio, name = "n_before_singletons")
counts <- tabulate(as.integer(data$sector_depto_year), nbins = nlevels(data$sector_depto_year))
data <- droplevels(data[counts[as.integer(data$sector_depto_year)] > 1L, ])
edu <- grep("secundaria", levels(data$educacion), value = TRUE, ignore.case = TRUE)
stopifnot(length(edu) == 1L)
controls <- paste0("mujer + edad + edad2 + i(educacion, ref = '", edu, "')")
cell_id <- function(o, g, f) sprintf("o%d_g%02d_f%d", o, g, f)

# The published two-way sensitivity fixes negative eigenvalues in a specific
# coefficient basis. The sandwich itself transforms linearly, the eigenvalue
# correction does not. Map the raw sandwich to that basis before the fix.
change_basis <- function(terms, from, to) {
  is_cell <- grepl("^(osf|cell_year)::", terms)
  prefixes <- sub("o[1-9]_g[0-9]{2}_f[01]$", "", terms[is_cell])
  new_terms <- terms
  swapped <- is_cell & endsWith(terms, to)
  new_terms[swapped] <- sub(paste0(to, "$"), from, terms[swapped])
  map <- matrix(0, length(terms), length(terms), dimnames = list(new_terms, terms))
  shared <- intersect(new_terms, terms)
  map[cbind(match(shared, new_terms), match(shared, terms))] <- 1
  anchor <- match(paste0(prefixes, to), terms)
  stopifnot(!anyNA(anchor))
  map[cbind(which(is_cell), anchor)] <- -1
  map
}

fit_model <- function(dat, spec, year, joint = FALSE) {
  ref <- cell_id(1, length(size_sets[[spec]]), 1)
  if (joint) {
    dat$post <- as.integer(dat$anio == endpoints[2])
    dat$cell_year <- factor(paste0("y", dat$anio, "_", dat$osf))
    omitted <- paste0("'y", endpoints, "_", ref, "'", collapse = ", ")
    rhs <- paste0("i(cell_year, ref = c(", omitted, ")) + ", controls,
                  " + mujer:post + edad:post + edad2:post + i(educacion, post, ref = '", edu, "')")
  } else {
    rhs <- paste0("i(osf, ref = '", ref, "') + ", controls)
  }
  formula <- paste0("log_ingreso_hora_real ~ ", rhs, " | sector_depto_year")
  signature <- list(input = input_hash, formula = formula, year = year, n = nrow(dat),
                    fixest = as.character(packageVersion("fixest")), version = 1L)
  path <- file.path(cache, paste0(spec, "_", year, ".rds"))
  previous <- if (file.exists(path)) readRDS(path) else NULL
  if (!is.null(previous) && identical(previous$signature, signature)) return(previous$model)
  message("Estimating ", spec, " M2 in ", year, " on ", nrow(dat), " workers")
  fit <- feols(as.formula(formula), data = dat, weights = ~fex, vcov = ~sector_depto, mem.clean = TRUE)
  stopifnot(nobs(fit) == nrow(dat))
  b <- coef(fit)
  V <- lapply(clusters, function(cl) vcov(fit, vcov = cl, attr = TRUE))
  dfs <- vapply(V, function(v) as.numeric(attr(v, "df.t")), numeric(1))
  two_way <- "Sector and department"
  raw <- vcov(fit, vcov = clusters[[two_way]], vcov_fix = FALSE)
  canonical <- cell_id(1, 5, 1)
  forward <- change_basis(names(b), ref, canonical)
  inverse <- change_basis(rownames(forward), canonical, ref)
  stopifnot(identical(rownames(inverse), names(b)), all(inverse %*% forward == diag(length(b))))
  canonical_raw <- forward %*% raw %*% t(forward)
  eig <- eigen(canonical_raw, symmetric = TRUE)
  corrected <- if (all(eig$values > 0)) canonical_raw else
    tcrossprod(sweep(eig$vectors, 2, pmax(1e-16, eig$values), "*"), eig$vectors)
  V[[two_way]] <- inverse %*% corrected %*% t(inverse)
  model <- list(b = b, V = V, dfs = dfs, n = nobs(fit), dropped = fit$collin.var, reference_cell = ref,
                formula = formula, min_two_way_eigenvalue = min(eig$values),
                n_sector = nlevels(dat$sector), n_department = nlevels(dat$depto),
                n_cluster = nlevels(dat$sector_depto), n_fixed_effects = nlevels(dat$sector_depto_year))
  saveRDS(list(signature = signature, model = model), path)
  model
}

cell_support <- function(dat, spec, year) {
  sizes <- size_sets[[spec]]
  x <- dat %>% group_by(occupation, formal, size_id) %>%
    summarise(n = n(), workers = sum(fex), clusters = n_distinct(sector_depto),
              sectors = n_distinct(sector), departments = n_distinct(depto),
              kish_n = sum(fex)^2/sum(fex^2), .groups = "drop")
  grid <- expand.grid(occupation = analysis_status_codes, formal = 0:1, size_id = seq_along(sizes))
  left_join(grid, x, by = c("occupation", "formal", "size_id")) %>%
    mutate(across(c(n, workers, clusters, sectors, departments, kish_n), ~coalesce(.x, 0)),
           specification = spec, year = year, size = sizes[size_id],
           adequate_support = n >= 30 & clusters >= 10)
}

profile_pairs <- function(cells, reference) {
  base <- cells %>% filter(size == reference, n > 0) %>%
    select(occupation, formal, reference = size, reference_id = size_id, n_origin = n,
           workers_origin = workers, clusters_origin = clusters, origin_adequate = adequate_support)
  cells %>% filter(size != reference, n > 0) %>%
    select(occupation, formal, size_id, size, n_destination = n, workers_destination = workers,
           clusters_destination = clusters, destination_adequate = adequate_support) %>%
    inner_join(base, by = c("occupation", "formal")) %>%
    mutate(reportable = origin_adequate & destination_adequate) %>%
    select(-origin_adequate, -destination_adequate) %>% arrange(occupation, formal, size_id)
}

# Represent every estimable within-status/formality size comparison on the
# actual coefficient vector. Empty or aliased cells cannot enter a contrast.
profile_design <- function(m, pairs, year = NULL) {
  prefix <- if (is.null(year)) "osf::" else paste0("cell_year::y", year, "_")
  a <- cell_id(pairs$occupation, pairs$size_id, pairs$formal)
  r <- cell_id(pairs$occupation, pairs$reference_id, pairs$formal)
  ia <- match(paste0(prefix, a), names(m$b))
  ir <- match(paste0(prefix, r), names(m$b))
  valid <- (a == m$reference_cell | !is.na(ia)) & (r == m$reference_cell | !is.na(ir))
  Z <- matrix(0, nrow(pairs), length(m$b))
  Z[cbind(which(!is.na(ia)), ia[!is.na(ia)])] <- 1
  Z[cbind(which(!is.na(ir)), ir[!is.na(ir)])] <- -1
  list(valid = valid, Z = Z)
}

estimate <- function(m, Z, cl) {
  log_gap <- drop(Z %*% m$b)
  variance <- rowSums((Z %*% m$V[[cl]]) * Z)
  stopifnot(all(variance >= -1e-10))
  se <- sqrt(pmax(variance, 0))
  df <- m$dfs[[cl]]
  q <- qt(.975, df)
  data.frame(clustering = cl, log_gap, se, df, p = 2*pt(-abs(log_gap/se), df),
             premium = 100*expm1(log_gap), ci_low = 100*expm1(log_gap-q*se), ci_high = 100*expm1(log_gap+q*se))
}

support <- fits <- annual <- stats <- list()
model_stats <- function(m, spec, period, before) data.frame(
  specification = spec, period, n_before_singletons = before, n = m$n, singletons_removed = before-m$n,
  coefficients = length(m$b), fixed_effects = m$n_fixed_effects, sector_departments = m$n_cluster,
  sectors = m$n_sector, departments = m$n_department, dropped = paste(m$dropped, collapse = ","),
  min_raw_two_way_eigenvalue = m$min_two_way_eigenvalue, formula = m$formula)
prepare <- function(dat, spec) {
  dat <- droplevels(dat)
  dat$size_id <- pmin(dat$raw_size, length(size_sets[[spec]]))
  dat$osf <- factor(cell_id(dat$occupation, dat$size_id, dat$formal))
  dat
}
for (year in years) {
  for (spec in names(size_sets)) {
    key <- paste(spec, year)
    dat <- prepare(data[data$anio == year, ], spec)
    m <- fit_model(dat, spec, year)
    fits[[key]] <- m
    stats[[key]] <- model_stats(m, spec, as.character(year), sample_counts$n_before_singletons[sample_counts$anio == year])
    cells <- cell_support(dat, spec, year)
    support[[key]] <- cells
    pairs <- profile_pairs(cells, tail(size_sets[[spec]], 1))
    des <- profile_design(m, pairs)
    pairs <- pairs[des$valid, ]
    Z <- des$Z[des$valid, , drop = FALSE]
    annual[[key]] <- bind_rows(lapply(names(clusters), function(cl)
      cbind(specification = spec, year = year, pairs, estimate(m, Z, cl))))
    rm(dat)
    invisible(gc())
  }
}
annual <- bind_rows(annual)
support <- bind_rows(support)
bridge <- filter(annual, specification == "collapsed", clustering == "Sector-department")
published <- filter(read.csv(file.path(root, "replication/status_output/annual_profiles.csv")), year %in% years)
keys <- c("year", "occupation", "formal", "size", "reference")
stopifnot(!anyDuplicated(bridge[keys]), !anyDuplicated(published[keys]),
          !nrow(anti_join(bridge, published, by = keys)), !nrow(anti_join(published, bridge, by = keys)))
comparison <- inner_join(bridge, published, by = keys, suffix = c("_new", "_published"))
bridge_cols <- c("n_origin", "n_destination", "clusters_origin", "clusters_destination", "df",
                 "log_gap", "se", "p", "premium", "ci_low", "ci_high")
check <- bind_rows(lapply(bridge_cols, function(nm) {
  a <- comparison[[paste0(nm, "_new")]]
  b <- comparison[[paste0(nm, "_published")]]
  tol <- if (nm %in% c("premium", "ci_low", "ci_high")) 1e-5 else 1e-7
  data.frame(quantity = nm, annual_contrasts = length(a), max_error = max(abs(a-b)), tolerance = tol)
}))
stopifnot(all(check$max_error <= check$tolerance))
write_csv(annual, "annual_profiles")
write_csv(support, "annual_cell_support")
write_csv(check, "annual_collapsed_published_check")
message("PASS: all ", nrow(bridge), " collapsed annual profiles match the manuscript")

changes <- agreement <- list()
for (spec in names(size_sets)) {
  dat <- prepare(data[data$anio %in% endpoints, ], spec)
  m <- fit_model(dat, spec, "2021-2025 endpoints", joint = TRUE)
  stats[[paste(spec, "endpoints")]] <- model_stats(m, spec, "2021+2025",
    sum(sample_counts$n_before_singletons[sample_counts$anio %in% endpoints]))
  pairs_by_year <- lapply(endpoints, function(y) {
    cells <- filter(support, specification == spec, year == y)
    pairs <- profile_pairs(cells, tail(size_sets[[spec]], 1))
    joint <- profile_design(m, pairs, y)
    annual_fit <- fits[[paste(spec, y)]]
    separate <- profile_design(annual_fit, pairs)
    stopifnot(identical(joint$valid, separate$valid))
    active <- joint$valid
    a <- drop(joint$Z[active, , drop = FALSE] %*% m$b)
    b <- drop(separate$Z[active, , drop = FALSE] %*% annual_fit$b)
    list(pairs = pairs[active, ], Z = joint$Z[active, , drop = FALSE], log_gap = a,
         check = data.frame(specification = spec, year = y, contrasts = length(a), max_error = max(abs(a-b))))
  })
  agreement[[spec]] <- bind_rows(lapply(pairs_by_year, "[[", "check"))
  early <- pairs_by_year[[1]]
  late <- pairs_by_year[[2]]
  keys <- c("occupation", "formal", "reference", "size", "reference_id", "size_id")
  early$pairs$early_index <- seq_len(nrow(early$pairs))
  late$pairs$late_index <- seq_len(nrow(late$pairs))
  pairs <- inner_join(early$pairs, late$pairs, by = keys, suffix = c("_2021", "_2025"))
  E <- early$Z[pairs$early_index, , drop = FALSE]
  L <- late$Z[pairs$late_index, , drop = FALSE]
  pairs$premium_2021 <- 100*expm1(early$log_gap[pairs$early_index])
  pairs$premium_2025 <- 100*expm1(late$log_gap[pairs$late_index])
  pairs <- mutate(pairs, change_pp = premium_2025-premium_2021, reportable = reportable_2021 & reportable_2025) %>%
    select(-early_index, -late_index)
  changes[[spec]] <- bind_rows(lapply(names(clusters), function(cl) {
    v <- m$V[[cl]]
    var_2021 <- rowSums((E %*% v) * E)
    var_2025 <- rowSums((L %*% v) * L)
    cov_2021_2025 <- rowSums((E %*% v) * L)
    change <- estimate(m, L-E, cl)
    stopifnot(max(abs(change$se^2-(var_2021+var_2025-2*cov_2021_2025))) < 1e-9)
    cbind(specification = spec, pairs, var_log_2021 = var_2021, var_log_2025 = var_2025,
          cov_log_2021_2025 = cov_2021_2025, change)
  }))
  rm(dat)
  invisible(gc())
}
agreement <- bind_rows(agreement)
stopifnot(all(agreement$max_error < 1e-7))
write_csv(bind_rows(changes), "dynamic_endpoint_changes")
write_csv(agreement, "dynamic_endpoint_annual_check")
write_csv(bind_rows(stats), "dynamic_models")
writeLines(c(paste("Input:", basename(input)), paste("Input MD5:", input_hash), paste("R:", R.version.string),
             paste("fixest:", packageVersion("fixest")),
             "M2 fits observed employment status x formality x size cell intercepts with GEIH expansion weights.",
             "All annual fits include common sex, age, age-squared and education controls and sector-department-year fixed effects.",
             "Joint 2021/2025 fits interact the cell intercepts and all worker controls with year. Fixed effects remain year-specific.",
             "All size contrasts are within occupation and formality, relative to 201+ in split fits and 101+ in collapsed fits.",
             "Log-gap standard errors, two-sided t tests and transformed 95% intervals use the reported clustering and finite-sample df.",
             "Two-way cluster covariances use the same eigenvalue correction as status_extensions.R in fixed 11-19 formal private employee coordinates.",
             "Endpoint premium and CIs are 100*(exp(2025 log gap - 2021 log gap)-1); change_pp is the difference in annual percentage gaps.",
             "counts, workers, and sector-department clusters come from the estimation sample, after removing singleton fixed effects.",
             "origin denotes the reference category and destination the displayed size. reportable requires N>=30 and >=10 sector-department clusters in each cell at each relevant date.",
             "Empty or unidentified contrasts are omitted; all cells including empty ones appear in annual_cell_support.csv."),
           file.path(out, "dynamic_provenance.txt"))
message("PASS: separate annual and joint endpoint estimates agree for both upper-tail specifications")
