# Categorical, elasticity and quadratic benchmarks on the same five-year sample.
# Equations follow reconcile_regressions.R, preferred_extensions.R and quadratic_preferred.R.
suppressPackageStartupMessages({library(haven); library(fixest)})
script <- normalizePath(sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE)))
root <- dirname(dirname(script))
args <- commandArgs(trailingOnly = TRUE)
input <- if (length(args)) args[1] else file.path(root, "data/upper_tail_2021_2025.dta")
source(file.path(root, "replication/harmonize_occupation.R"))
out <- file.path(root, "replication/upper_tail_output")
dir.create(out, recursive = TRUE, showWarnings = FALSE)
setFixest_nthreads(1)
columns <- c("anio", "sector_hom_cod", "depto", "tamano_hom_cod", "formal", "mujer", "edad",
             "educ_hom_cod", "posicion_ocupacional", "posicion_ocupacional_label", "fex", "log_ingreso_hora_real")
d <- harmonize_occupation(read_dta(input, col_select = all_of(columns)))
d <- as.data.frame(d[d$occupation_harmonized_code %in% analysis_status_codes, ])
stopifnot(!anyNA(d), all(d$fex > 0), setequal(d$anio, 2021:2025),
          setequal(d$tamano_hom_cod, 1:10), all(d$formal %in% 0:1))
d$sector <- factor(d$sector_hom_cod)
d$sd <- interaction(d$sector, d$depto, drop = TRUE)
d$sy <- interaction(d$sector, d$anio, drop = TRUE)
d$dy <- interaction(d$depto, d$anio, drop = TRUE)
d$sdy <- interaction(d$sd, d$anio, drop = TRUE)
cell <- as.integer(d$sdy)
d <- droplevels(d[tabulate(cell)[cell] > 1L, ])
d$edu <- factor(d$educ_hom_cod)
d$occ <- factor(d$posicion_ocupacional)
d$edad2 <- d$edad^2
sizes8 <- c("Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100")
values8 <- c(1, 2.5, 4.5, 8, 15, 25, 40.5, 75.5)
primary_controls <- "mujer + edad + edad2 + i(edu, ref = '4')"
full_controls <- paste(primary_controls, "+ i(occ, ref = '1') | sdy")
fit <- function(rhs, clustering, second = FALSE) {
  message(classification, "  ", rhs)
  cl <- if (clustering == "Sector") ~sector else ~sd
  raw <- feols(as.formula(paste("log_ingreso_hora_real ~", rhs)), data = d,
               weights = ~fex, vcov = cl, mem.clean = TRUE, notes = FALSE)
  stopifnot(nobs(raw) == nrow(d))
  result <- list(b = coef(raw), V = vcov(raw), df = degrees_freedom(raw, "t"),
                 n = nobs(raw), r2 = as.numeric(r2(raw, "r2")))
  if (second) {
    result$V_sector <- vcov(raw, vcov = ~sector)
    result$df_sector <- degrees_freedom(raw, "t", vcov = ~sector)
  }
  result
}
unit <- function(m, term) {
  pos <- match(term, names(m$b)); stopifnot(!is.na(pos))
  a <- numeric(length(m$b)); a[pos] <- 1; a
}
profile <- function(m, size, formal) {
  key <- paste0("firm::", size)
  v <- unit(m, key)
  if (formal) v <- v + unit(m, paste0("formal:", key))
  v
}
contrast <- function(m, a) {
  b <- sum(a*m$b); se <- sqrt(drop(crossprod(a, m$V %*% a)))
  stopifnot(is.finite(se), se > 0)
  interval <- b + c(-1, 1)*qt(.975, m$df)*se
  data.frame(estimate = b, se = se, p = 2*pt(-abs(b/se), m$df), lower = interval[1],
             upper = interval[2], df = m$df)
}
wald_quadratic <- function(model, assigned, sizes, top) {
  x <- log(assigned[-length(assigned)]); z <- log(top)
  polynomial <- cbind(x-z, x^2-z^2)
  orthogonal <- t(qr.Q(qr(polynomial), complete = TRUE)[, 3:length(x), drop = FALSE])
  stopifnot(max(abs(orthogonal %*% polynomial)) < 1e-10)
  maps <- lapply(c(Informal = FALSE, Formal = TRUE), function(f) {
    design <- t(vapply(head(sizes, -1), function(size) profile(model, size, f), numeric(length(model$b))))
    orthogonal %*% design
  })
  maps$Joint <- rbind(maps$Informal, maps$Formal)
  rows <- list()
  for (group in names(maps)) for (cl in c("Sector-department", "Sector")) {
    A <- maps[[group]]
    V <- if (cl == "Sector") model$V_sector else model$V
    df <- if (cl == "Sector") model$df_sector else model$df
    h <- drop(A %*% model$b); covariance <- A %*% V %*% t(A)
    q <- nrow(A); stopifnot(qr(covariance)$rank == q)
    Fstat <- sum(h * solve(covariance, h))/q
    rows[[length(rows)+1L]] <- data.frame(classification = classification, top = top, group = group,
      clustering = cl, Fstat = Fstat, df_num = q, df_den = df, p = pf(Fstat, q, df, lower.tail = FALSE))
  }
  do.call(rbind, rows)
}
write_rows <- function(rows, name) {
  write.csv(do.call(rbind, rows), file.path(out, paste0("benchmark_", name, ".csv")), row.names = FALSE)
}
models <- gaps <- elast <- quadratic <- tests <- list()
for (classification in c("collapsed", "detailed")) {
  split <- classification == "detailed"
  sizes <- c(sizes8, if (split) c("101-200", "201+") else "101+")
  k <- length(sizes); ref <- sizes[k]
  d$firm <- factor(pmin(d$tamano_hom_cod, k), levels = seq_len(k), labels = sizes)
  indicator <- sprintf("i(firm, ref = '%s')", ref)
  base <- paste(indicator, "+", primary_controls, "+ formal")
  interacted <- paste(indicator, "* formal +", primary_controls)
  rhs <- c(raw = indicator, sector_year = paste(indicator, "| sy"),
           worker = paste(indicator, "+", primary_controls, "| sy"),
           formality = paste(base, "| sy"),
           geo_common_1 = paste(base, "| sy"), geo_common_2 = paste(base, "| sy + dy"),
           geo_common_3 = paste(base, "| sdy"), geo_common_4 = paste(base, "+ i(occ, ref = '1') | sdy"),
           geo_interacted_1 = paste(interacted, "| sy"), geo_interacted_2 = paste(interacted, "| sy + dy"),
           geo_interacted_3 = paste(interacted, "| sdy"), M0 = paste(interacted, "+ i(occ, ref = '1') | sdy"))
  for (model in names(rhs)) {
    cl <- if (model %in% c("raw", "sector_year", "worker", "formality")) "Sector" else "Sector-department"
    m <- fit(rhs[model], cl, second = model == "M0")
    models[[length(models)+1L]] <- data.frame(classification = classification, reference = ref,
      model = model, formula = unname(rhs[model]), clustering = cl, n = m$n, r2 = m$r2)
    groups <- if (startsWith(model, "geo_interacted_") || model == "M0") c("Formal", "Informal") else "Common"
    if (model == "raw") {
      means <- tapply(d$fex*d$log_ingreso_hora_real, d$firm, sum) / tapply(d$fex, d$firm, sum)
      for (size in head(sizes, -1)) {
        estimate <- sum(m$b * profile(m, size, FALSE))
        stopifnot(abs(estimate - (means[size]-means[ref])) < 1e-9)
      }
    }
    for (group in groups) for (size in head(sizes, -1)) {
      gaps[[length(gaps)+1L]] <- cbind(classification = classification, reference = ref, model = model,
        group = group, size = size, clustering = cl, contrast(m, profile(m, size, group == "Formal")))
    }
    if (model == "M0") m0 <- m
    invisible(gc())
  }
  assignments <- if (split) c(201, 250, 300) else c(101, 150, 250)
  for (top in assignments) {
    assigned <- c(values8, if (split) 150.5, top)
    d$z <- log(assigned[as.integer(d$firm)]); d$z2 <- d$z^2
    slopes <- c(Raw = "z", Adjusted = paste("z + formal +", full_controls),
                Interacted = paste("z * formal +", full_controls))
    for (spec in names(slopes)) {
      m <- fit(slopes[[spec]], "Sector-department")
      directions <- list(Common = unit(m, "z"))
      if (spec == "Interacted") {
        diff <- unit(m, "z:formal")
        directions <- list(Informal = unit(m, "z"), Formal = unit(m, "z") + diff, Formal_minus_informal = diff)
      }
      for (group in names(directions)) elast[[length(elast)+1L]] <- cbind(classification = classification,
        reference = ref, top = top, model = spec, group = group, n = m$n, contrast(m, directions[[group]]))
    }
    m <- fit(paste("(z + z2) * formal +", full_controls), "Sector-department")
    for (group in c("Formal", "Informal")) {
      a <- unit(m, "z"); b <- unit(m, "z2")
      if (group == "Formal") { a <- a + unit(m, "z:formal"); b <- b + unit(m, "z2:formal") }
      for (j in seq_len(k-1L)) {
        z <- log(assigned[j]); v <- (z-log(top))*a + (z^2-log(top)^2)*b
        quadratic[[length(quadratic)+1L]] <- cbind(classification = classification, reference = ref,
          top = top, group = group, size = sizes[j], assigned = assigned[j], n = m$n, contrast(m, v))
      }
    }
    tests[[length(tests)+1L]] <- wald_quadratic(m0, assigned, sizes, top)
    invisible(gc())
  }
}
write_rows(models, "models")
write_rows(gaps, "contrasts")
write_rows(elast, "elasticities")
write_rows(quadratic, "quadratic")
write_rows(tests, "quadratic_tests")
