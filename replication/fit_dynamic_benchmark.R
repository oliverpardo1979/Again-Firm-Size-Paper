# Exact weighted least squares for year-specific size indicators and common
# worker slopes. Within each sector-year, only the eight size columns of
# that year are nonzero. Center and accumulate the small blocks directly.
fit_dynamic_benchmark <- function(d, sizes, education_ref, rhs, sample_hash) {
  ref <- "101+"
  groups <- setdiff(sizes, ref)
  years <- levels(d$anio)
  education <- setdiff(levels(d$educacion), education_ref)
  controls <- c("mujer", "edad", "edad2", paste0("educacion::", education), "formal")
  terms <- c(unlist(lapply(years, function(year) {
    paste0("anio::", year, ":tamano_empresa::", groups)
  })), controls)
  k <- length(terms)
  by_sector <- array(0, c(k + 1, k + 1, nlevels(d$sector)))
  tss <- sum(d$fex * (d$log_ingreso_hora_real - weighted.mean(d$log_ingreso_hora_real, d$fex))^2)
  for (ix in split(seq_len(nrow(d)), d$sector_year, drop = TRUE)) {
    stopifnot(length(ix) > 1L)
    year <- as.integer(d$anio[ix[1]])
    sector <- as.integer(d$sector[ix[1]])
    # Scale the two age columns before solving the normal equations.
    size <- d$tamano_empresa[ix]
    schooling <- d$educacion[ix]
    X <- cbind(vapply(groups, function(g) size == g, logical(length(ix))),
      d$mujer[ix], d$edad[ix] / 100, d$edad2[ix] / 10000,
      vapply(education, function(e) schooling == e, logical(length(ix))),
      d$formal[ix], d$log_ingreso_hora_real[ix])
    w <- d$fex[ix]
    mean <- as.vector(crossprod(w, X)) / sum(w)
    q <- crossprod(sweep(X, 2, mean) * sqrt(w))
    columns <- c((year - 1L) * length(groups) + seq_along(groups),
      length(groups) * length(years) + seq_along(controls), k + 1L)
    by_sector[columns, columns, sector] <- by_sector[columns, columns, sector] + q
  }
  total <- apply(by_sector, c(1, 2), sum)
  idx <- seq_len(k)
  bread <- chol2inv(chol(total[idx, idx]))
  beta <- as.vector(bread %*% total[idx, k + 1L])
  scores <- vapply(seq_len(nlevels(d$sector)), function(g) {
    by_sector[idx, k + 1L, g] - as.vector(by_sector[idx, idx, g] %*% beta)
  }, numeric(k))
  # All sector-year effects are nested in the inference clusters. fixest
  # counts one absorbed intercept in its default finite-sample correction.
  G <- ncol(scores)
  n <- nrow(d)
  V <- tcrossprod(bread %*% scores) * G / (G - 1) * (n - 1) / (n - k - 1)
  sse <- total[k + 1L, k + 1L] - sum(beta * total[idx, k + 1L])
  scales <- setNames(rep(1, k), terms)
  scales[c("edad", "edad2")] <- c(100, 10000)
  V <- V / outer(scales, scales)
  names(beta) <- terms
  dimnames(V) <- list(terms, terms)
  list(b = beta / scales, V = V, n = n, r2 = 1 - sse/tss, df = G - 1,
    rhs = rhs, cluster = "~sector", sample_hash = sample_hash)
}

# A two-year fit with the original dense formula is small enough to retain
# an independent check of the common slopes and the full cluster covariance.
check_dynamic_benchmark <- function(d, sizes, education_ref, rhs) {
  endpoints <- droplevels(d[as.character(d$anio) %in% c("2008", "2025"), ])
  direct <- feols(as.formula(paste("log_ingreso_hora_real ~", rhs)), data = endpoints,
    weights = ~fex, cluster = ~sector, lean = TRUE, mem.clean = TRUE)
  blocked <- fit_dynamic_benchmark(endpoints, sizes, education_ref, rhs, NULL)
  stopifnot(identical(names(blocked$b), names(coef(direct))), nobs(direct) == blocked$n)
  checks <- data.frame(n = blocked$n, coefficient_error = max(abs(coef(direct) - blocked$b)),
    covariance_error = max(abs(vcov(direct) - blocked$V)),
    r2_error = abs(unname(fitstat(direct, "r2")[[1]]) - blocked$r2))
  stopifnot(max(checks[, -1]) < 1e-7)
  checks
}
