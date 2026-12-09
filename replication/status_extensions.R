args <- commandArgs(trailingOnly = TRUE)
if (.Platform$OS.type == "windows") invisible(Sys.setlocale("LC_CTYPE", "English_United States.utf8"))
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
paper <- dirname(dirname(normalizePath(script, winslash = "/")))
.libPaths(c(file.path(dirname(paper), "CJC-Monitor/.Rlib"), .libPaths()))
suppressPackageStartupMessages({library(haven); library(dplyr); library(fixest)})
source(file.path(paper, "replication/harmonize_occupation.R"))
setFixest_nthreads(1)
out <- if (length(args) >= 2L) args[2] else file.path(paper, "replication/status_output")
dir.create(out, recursive=TRUE, showWarnings=FALSE)
cache <- file.path(paper, "build/status_extensions")
dir.create(cache, recursive = TRUE, showWarnings = FALSE)
input <- if (length(args)) args[1] else file.path(paper, "data/GEIH_primary_income_2008_2025.dta")
input_md5 <- unname(tools::md5sum(input))
provenance <- readLines(file.path(out, "provenance.txt"))
stopifnot(paste("Input MD5:",input_md5) %in% provenance)
write_csv <- function(x, name) {
  path <- file.path(out, paste0(name, ".csv"))
  if (name == "endpoint_covariances") {
    con <- gzfile(paste0(path, ".gz"), "wt")
    on.exit(close(con))
    write.csv(x, con, row.names = FALSE)
  } else write.csv(x, path, row.names = FALSE)
}
sizes <- c("Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100", "101+")
reference_id <- match("101+", sizes)
reference_cell <- "o1_g09_f1"
cols <- c("anio", "depto", "edad", "sector", "tamano_empresa", "educacion", "posicion_ocupacional",
  "posicion_ocupacional_label", "mujer", "formal", "fex", "horas", "log_ingreso_hora_real")
message("Reading current primary-income data")
d <- read_dta(input, col_select = all_of(cols))
stopifnot(identical(attr(d,"label"), analysis_input_label), nrow(d) == 5426314L)
d <- harmonize_occupation(d) %>%
  mutate(across(c(anio, depto, sector, educacion), factor), edad = as.numeric(edad), edad2 = edad^2,
    tamano_empresa = factor(tamano_empresa, levels = sizes), occupation = occupation_harmonized_code,
    size_id = as.integer(tamano_empresa), osf = factor(sprintf("o%d_g%02d_f%d", occupation, size_id, formal)),
    sector_depto = interaction(sector, depto, drop = TRUE), sector_depto_year = interaction(sector, depto, anio, drop = TRUE))
counts <- tabulate(as.integer(d$sector_depto_year), nbins = nlevels(d$sector_depto_year))
d <- droplevels(d[counts[as.integer(d$sector_depto_year)] > 1L, ])
stopifnot(nrow(d) == 5426172L, !anyNA(d), all(d$horas > 0), setequal(d$occupation, analysis_status_codes))
edu <- grep("secundaria", levels(d$educacion), value = TRUE, ignore.case = TRUE)
controls <- paste0("mujer + edad + edad2 + i(educacion, ref = '", edu, "')")
pooled <- readRDS(file.path(out, "models.rds"))$M2
stopifnot(pooled$n == nrow(d))

# Recover absorbed FE from weighted residual means without materializing a large dummy matrix.
b <- pooled$b
cell_value <- setNames(c(0, b[startsWith(names(b), "osf::")]),
  c(pooled$reference, sub("^osf::", "", names(b)[startsWith(names(b), "osf::")])))
stopifnot(identical(pooled$reference, reference_cell))
xb <- unname(cell_value[as.character(d$osf)])
for (term in c("mujer", "edad", "edad2")) xb <- xb + b[term]*d[[term]]
for (term in names(b)[startsWith(names(b), "educacion::")]) xb <- xb + b[term]*(as.character(d$educacion) == sub("^educacion::", "", term))
stopifnot(!anyNA(xb))
fe_num <- rowsum(d$fex*(d$log_ingreso_hora_real-xb), d$sector_depto_year, reorder = FALSE)
fe_den <- rowsum(d$fex, d$sector_depto_year, reorder = FALSE)
fe <- setNames(as.numeric(fe_num/fe_den), rownames(fe_num))
eta <- xb + fe[as.character(d$sector_depto_year)]
rmse <- sqrt(weighted.mean((d$log_ingreso_hora_real-eta)^2, d$fex))
old_stats <- read.csv(file.path(out, "model_statistics.csv"))
stopifnot(abs(rmse-old_stats$weighted_rmse[old_stats$model == "M2"]) < 1e-9)
write_csv(data.frame(weighted_rmse = rmse, error = rmse-old_stats$weighted_rmse[old_stats$model == "M2"]), "prediction_check")
t <- d[as.character(d$anio) == "2025", ]
t$eta <- eta[as.character(d$anio) == "2025"]
rm(xb, eta, fe_num, fe_den); invisible(gc())
t$origin <- as.character(t$osf)
t$baseline <- exp(t$eta)*t$horas
t$observed <- exp(t$log_ingreso_hora_real)*t$horas
support <- d %>% group_by(sector, depto, occupation, size_id, formal) %>%
  summarise(npooled = n(), n2025 = sum(anio == "2025"), .groups = "drop")
key <- function(s, dep, o, g, f) paste(s, dep, o, g, f, sep = "|")
support$key <- with(support, key(sector, depto, occupation, size_id, formal))
origin <- t %>% group_by(occupation, size_id, formal, origin) %>%
  summarise(n = n(), workers = sum(fex), predicted_income = sum(fex*baseline), observed_income = sum(fex*observed), .groups = "drop")
write_csv(origin, "income_origin_aggregates")
write_csv(data.frame(n = nrow(t), workers = sum(t$fex), informal_workers = sum(t$fex[t$formal == 0]),
  predicted_income = sum(t$fex*t$baseline)), "income_population")

# The occupational comparison uses the jointly estimated cell intercepts, including their
# common normalization. The reference intercept has zero variance and covariance.
cell_cov <- matrix(0, length(cell_value), length(cell_value), dimnames = list(names(cell_value), names(cell_value)))
terms_osf <- names(b)[startsWith(names(b), "osf::")]
cells_osf <- sub("^osf::", "", terms_osf)
cell_cov[cells_osf, cells_osf] <- pooled$V[terms_osf, terms_osf]
critical <- qt(.975, pooled$df)
own <- filter(origin, occupation == 4L) %>%
  transmute(size_id, size = sizes[size_id], formal, own = origin, n_own_2025 = n, own_workers = workers)
private <- filter(origin, occupation == 1L) %>%
  transmute(size_id, formal, private = origin, n_private_2025 = n)
pairs <- left_join(own, private, by = c("size_id", "formal"))
stopifnot(!anyNA(pairs), all(pairs$own %in% names(cell_value)), all(pairs$private %in% names(cell_value)))
log_gap <- unname(cell_value[pairs$private] - cell_value[pairs$own])
gap_se <- sqrt(diag(cell_cov)[pairs$private] + diag(cell_cov)[pairs$own] -
               2 * cell_cov[cbind(pairs$private, pairs$own)])
pairs$gap_pct <- 100 * expm1(log_gap)
pairs$ci_low <- 100 * expm1(log_gap - critical * gap_se)
pairs$ci_high <- 100 * expm1(log_gap + critical * gap_se)
write_csv(pairs, "own_account_private_cells")

# Uncertainty is conditional on baseline predicted income, hours, weights and assignment.
# A cell's gradient adds income entering as a destination and subtracts income leaving as an origin.
occupational_change <- function(group, selected, moved, mult, dest, rule) {
  mass <- t$fex * t$baseline
  total <- sum(mass[selected])
  change <- 100 * sum(mass[selected] * (mult[selected] - 1)) / total
  active <- selected & moved
  cf_mass <- 100 * mass[active] * mult[active] / total
  levels <- names(cell_value)
  incoming <- tapply(cf_mass, factor(dest[active], levels = levels), sum, default = 0)
  outgoing <- tapply(cf_mass, factor(t$origin[active], levels = levels), sum, default = 0)
  gradient <- as.numeric(incoming - outgoing)
  se <- sqrt(drop(crossprod(gradient, cell_cov %*% gradient)))
  data.frame(support = rule, group = group, n = sum(selected), workers = sum(t$fex[selected]),
             moved_n = sum(active), moved_workers = sum(t$fex[active]), baseline_income = total,
             gain_pct = change, ci_low = change - critical * se, ci_high = change + critical * se)
}

own_account <- t$occupation == 4L
informal_own <- own_account & t$formal == 0L
small_size <- match("2-3", sizes)
stopifnot(!is.na(small_size))
small_destinations_2025 <- t %>%
  filter(occupation == 1L, formal == 1L, size_id == small_size) %>%
  group_by(sector, depto) %>%
  summarise(records = n(), workers = sum(fex), .groups = "drop")
scenario_defs <- list(formalize_same_size = list(g = t$size_id, f = rep(1L,nrow(t))),
  formal_to_101 = list(g = ifelse(t$formal == 1, 9L, t$size_id), f = t$formal),
  informal_to_101 = list(g = ifelse(t$formal == 0, 9L, t$size_id), f = t$formal),
  all_to_101_same_formality = list(g = rep(reference_id, nrow(t)), f = t$formal),
  combined_formal_101 = list(g = rep(9L,nrow(t)), f = rep(1L,nrow(t))),
  own_account_to_private = list(o = ifelse(own_account, 1L, t$occupation), g = t$size_id, f = t$formal),
  informal_own_to_formal_private_2_3 = list(o = ifelse(informal_own, 1L, t$occupation),
    g = ifelse(informal_own, small_size, t$size_id), f = ifelse(informal_own, 1L, t$formal)))
reported_support <- setNames(rep("unrestricted", length(scenario_defs)), names(scenario_defs))
results <- list(); diagnostics <- list(); breakdown <- list()
groups <- list(workforce = rep(TRUE, nrow(t)), own_account = own_account,
               informal_own_account = informal_own, formal_own_account = own_account & t$formal == 1L)
occupational_groups <- list(own_account_to_private = names(groups),
                            informal_own_to_formal_private_2_3 = c("workforce", "informal_own_account"))
occupation_results <- list()
for (sc in names(scenario_defs)) {
  a <- scenario_defs[[sc]]
  dest_o <- if (is.null(a$o)) t$occupation else a$o
  dest <- sprintf("o%d_g%02d_f%d", dest_o, a$g, a$f)
  move <- dest != t$origin
  stopifnot(all(dest %in% names(cell_value)))
  idx <- match(key(t$sector,t$depto,dest_o,a$g,a$f),support$key)
  np <- ifelse(is.na(idx),0,support$npooled[idx]); nt <- ifelse(is.na(idx),0,support$n2025[idx])
  denom_w <- sum(t$fex[move])
  diagnostics[[sc]] <- data.frame(scenario = sc, intended_workers = denom_w,
    absent_pooled_pct = 100*sum(t$fex[move & np==0])/denom_w,
    absent_2025_pct = 100*sum(t$fex[move & nt==0])/denom_w,
    under30_2025_pct = 100*sum(t$fex[move & nt<30])/denom_w,
    reported_support = reported_support[[sc]])
  rules <- list(unrestricted = rep(TRUE,nrow(t)), pooled_n30 = np >= 30, target_n30 = nt >= 30)
  if (sc %in% names(occupational_groups)) {
    orig_idx <- match(key(t$sector,t$depto,t$occupation,t$size_id,t$formal), support$key)
    stopifnot(!anyNA(orig_idx), all(support$n2025[orig_idx] > 0))
    rules$both_present_2025 <- nt > 0
    rules$both_pooled_n30 <- np >= 30 & support$npooled[orig_idx] >= 30
    rules$both_2025_n30 <- nt >= 30 & support$n2025[orig_idx] >= 30
  }
  for (rule in names(rules)) {
    allow <- rules[[rule]]
    final <- ifelse(allow,dest,t$origin)
    moved <- final != t$origin
    mult <- exp(cell_value[final]-cell_value[t$origin])
    if (sc %in% names(occupational_groups)) {
      occupation_results[[sc]][[rule]] <- bind_rows(lapply(occupational_groups[[sc]], function(group)
        occupational_change(group, groups[[group]], moved, mult, final, rule)))
    }
    for (method in c("predicted","observed")) {
      y <- if (method == "predicted") t$baseline else t$observed
      gain <- 100*sum(t$fex*y*(mult-1))/sum(t$fex*y)
      mover_gain <- if(any(moved)) 100*sum((t$fex*y*(mult-1))[moved])/sum((t$fex*y)[moved]) else NA_real_
      # Check aggregation by origin-destination independently.
      check <- data.frame(origin=t$origin,dest=final,mass=t$fex*y) %>% group_by(origin,dest) %>% summarise(mass=sum(mass),.groups="drop")
      agg <- 100*sum(check$mass*expm1(cell_value[check$dest]-cell_value[check$origin]))/sum(check$mass)
      stopifnot(abs(agg-gain)<1e-9)
      results[[length(results)+1L]] <- data.frame(scenario=sc,support=rule,method=method,
        gain_pct=gain,mover_gain_pct=mover_gain,workers=sum(t$fex),moved_workers=sum(t$fex[moved]),
        moved_pct=100*sum(t$fex[moved])/sum(t$fex),aggregation_error=agg-gain)
    }
    if(rule == reported_support[[sc]]) breakdown[[sc]] <- t %>% mutate(mult=mult,moved=moved) %>% group_by(occupation) %>%
      summarise(workers=sum(fex),moved_workers=sum(fex[moved]),baseline_income=sum(fex*baseline),
        gain_pct=100*sum(fex*baseline*(mult-1))/sum(fex*baseline),
        contribution_pp=100*sum(fex*baseline*(mult-1))/sum(t$fex*t$baseline),.groups="drop") %>% mutate(scenario=sc)
  }
}
write_csv(bind_rows(results),"income_scenarios")
write_csv(bind_rows(diagnostics),"income_support")
write_csv(bind_rows(breakdown),"income_by_status")
write_csv(bind_rows(occupation_results$own_account_to_private), "own_account_private_scenarios")
write_csv(bind_rows(occupation_results$informal_own_to_formal_private_2_3), "informal_own_to_formal_private_2_3")
message("M2 income scenarios completed")
print(bind_rows(results) %>% filter(method == "predicted", support == reported_support[scenario] |
  (scenario == "informal_own_to_formal_private_2_3" & support == "both_present_2025")))
rm(t,support,origin); invisible(gc())
d <- select(d, anio, sector, depto, occupation, size_id, formal, osf, mujer, edad, edad2,
            educacion, sector_depto, sector_depto_year, log_ingreso_hora_real, fex)

fit_model <- function(name, rhs, dat, joint = FALSE) {
  path <- file.path(cache,paste0(name,".rds"))
  signature <- list(version=2L,md5=input_md5,rhs=rhs,n=nrow(dat),fixest=as.character(packageVersion("fixest")),joint=joint)
  saved <- if(file.exists(path)) readRDS(path) else NULL
  if(!is.null(saved) && identical(saved$signature,signature)) return(saved$model)
  message("Estimating ", name, " on ", nrow(dat), " observations")
  m <- feols(as.formula(paste("log_ingreso_hora_real ~",rhs)),data=dat,weights=~fex,cluster=~sector_depto,mem.clean=TRUE)
  cls <- list(`Sector-department`=~sector_depto)
  if (joint) cls <- c(cls, list(Sector=~sector,Department=~depto,`Sector and department`=~sector+depto))
  V <- lapply(cls,function(cl) vcov(m,vcov=cl))
  dfs <- sapply(cls,function(cl) degrees_freedom(m,"t",vcov=cl))
  ans <- list(b=coef(m),V=V,dfs=dfs,n=nobs(m),dropped=m$collin.var)
  if (joint) ans$raw_two_way <- vcov(m, vcov=~sector+depto, vcov_fix=FALSE)
  saveRDS(list(signature=signature,model=ans),path)
  rm(m); invisible(gc()); ans
}
vec <- function(m,o,g,f,year=NULL) {
  code <- sprintf("o%d_g%02d_f%d",o,g,f)
  prefix <- if(is.null(year)) "osf::" else "cell_year::"
  if(!is.null(year)) code <- paste0("y",year,"_",code)
  z <- setNames(numeric(length(m$b)),names(m$b))
  base <- if(is.null(year)) reference_cell else paste0("y",year,"_",reference_cell)
  if(code==base) return(z)
  term <- paste0(prefix,code)
  if(!term %in% names(m$b)) return(NULL)
  z[term] <- 1; z
}
diffvec <- function(m,o,g,f,ref,year=NULL) {
  a<-vec(m,o,g,f,year); b<-vec(m,o,ref,f,year)
  if(is.null(a)||is.null(b)) NULL else a-b
}
estimate <- function(m,z,cl="Sector-department") {
  if(is.null(z)) return(NULL)
  est <- sum(z*m$b); se<-sqrt(max(0,drop(t(z)%*%m$V[[cl]]%*%z))); df<-m$dfs[cl]; q<-qt(.975,df)
  data.frame(log_gap=est,se=se,p=2*pt(abs(est/se),df,lower.tail=FALSE),df=unname(df),
    premium=100*expm1(est),ci_low=100*expm1(est-q*se),ci_high=100*expm1(est+q*se))
}
rhs <- paste0("i(osf, ref = '",reference_cell,"') + ",controls," | sector_depto_year")
annual <- list(); fits <- list()
for(yr in levels(d$anio)) {
  dat <- droplevels(d[d$anio==yr,])
  m <- fit_model(paste0("year",yr),rhs,dat); fits[[yr]] <- m
  ref <- reference_id
  cell_counts <- dat %>% group_by(occupation, formal, size_id) %>%
    summarise(n = n(), clusters = n_distinct(sector_depto), .groups="drop")
  cell_counts$key <- with(cell_counts, sprintf("o%d_g%02d_f%d", occupation, size_id, formal))
  for(o in analysis_status_codes) for(f in 0:1) for(g in setdiff(seq_along(sizes),ref)) {
    z<-diffvec(m,o,g,f,ref); e<-estimate(m,z)
    if(is.null(e)) next
    origin <- match(sprintf("o%d_g%02d_f%d",o,ref,f),cell_counts$key)
    target <- match(sprintf("o%d_g%02d_f%d",o,g,f),cell_counts$key)
    stopifnot(!is.na(origin), !is.na(target))
    annual[[length(annual)+1L]]<-cbind(year=as.integer(yr),occupation=o,formal=f,reference=sizes[ref],size=sizes[g],
      n_origin=cell_counts$n[origin],n_destination=cell_counts$n[target],
      clusters_origin=cell_counts$clusters[origin],clusters_destination=cell_counts$clusters[target],e)
  }
  write_csv(bind_rows(annual),"annual_profiles")
  rm(dat); invisible(gc())
}
ep<-droplevels(d[as.character(d$anio)%in%c("2008","2025"),]); rm(d); invisible(gc())
ep$post<-as.integer(ep$anio=="2025")
ep$cell_year<-factor(paste0("y",ep$anio,"_",ep$osf))
erhs<-paste0("i(cell_year,ref=c('y2008_", reference_cell, "','y2025_", reference_cell, "')) + ",controls,
  " + mujer:post + edad:post + edad2:post + i(educacion,post,ref='",edu,"') | sector_depto_year")
em<-fit_model("endpoints",erhs,ep,joint=TRUE)

# An eigenvalue repair of an indefinite two-way sandwich depends on its coordinates.
# Apply the original fixest repair in a fixed set of coordinates and express that
# covariance in the reported 101+ coefficients. Verify the raw, uncorrected
# sandwich and the point estimates under both actual fits before using the repair.
cov_reference <- "o1_g05_f1"
canonical <- fit_model("endpoint_covariance_reference",gsub(reference_cell,cov_reference,erhs,fixed=TRUE),ep,joint=TRUE)
transform <- matrix(0,length(em$b),length(canonical$b),dimnames=list(names(em$b),names(canonical$b)))
for (term in rownames(transform)) {
  if (!startsWith(term,"cell_year::")) {
    transform[term,term] <- 1
    next
  }
  year <- sub("^cell_year::(y[0-9]{4})_.*", "\\1", term)
  anchor <- paste0("cell_year::",year,"_",reference_cell)
  if (term %in% colnames(transform)) transform[term,term] <- 1
  else stopifnot(term == paste0("cell_year::",year,"_",cov_reference))
  transform[term,anchor] <- -1
}
stopifnot(max(abs(em$b - transform %*% canonical$b)) < 1e-7)
mapped_raw <- transform %*% canonical$raw_two_way %*% t(transform)
raw_error <- max(abs(em$raw_two_way - mapped_raw))
stopifnot(raw_error < 1e-7)
fixed_two_way <- transform %*% canonical$V[["Sector and department"]] %*% t(transform)
write_csv(data.frame(raw_covariance_error=raw_error,
  coordinate_repair_difference=max(abs(em$V[["Sector and department"]]-fixed_two_way))),
  "endpoint_covariance_check")
em$V[["Sector and department"]] <- fixed_two_way
changes<-list();checks<-list()
ref <- reference_id
for(o in analysis_status_codes) for(f in 0:1) for(g in setdiff(seq_along(sizes),ref)) {
  early<-diffvec(em,o,g,f,ref,2008);late<-diffvec(em,o,g,f,ref,2025)
  if(is.null(early)||is.null(late)) next
  for(yr in c(2008,2025)) {
    z<-if(yr==2008)early else late
    zz<-diffvec(fits[[as.character(yr)]],o,g,f,ref)
    if(is.null(zz)) next
    checks[[length(checks)+1L]]<-data.frame(year=yr,occupation=o,formal=f,reference=sizes[ref],size=sizes[g],
      error=sum(z*em$b)-sum(zz*fits[[as.character(yr)]]$b))
  }
  for(cl in names(em$V)) changes[[length(changes)+1L]]<-cbind(occupation=o,formal=f,reference=sizes[ref],size=sizes[g],clustering=cl,
    premium_2008=100*expm1(sum(early*em$b)),premium_2025=100*expm1(sum(late*em$b)),estimate(em,late-early,cl))
}
checks<-bind_rows(checks);stopifnot(max(abs(checks$error))<1e-7)
write_csv(checks,"endpoint_replication_check")
write_csv(bind_rows(changes),"endpoint_changes")
write_csv(data.frame(term=names(em$b),coefficient=em$b),"endpoint_coefficients")
cv<-bind_rows(lapply(names(em$V),function(cl){v<-as.data.frame(as.table(em$V[[cl]]));names(v)<-c("term1","term2","covariance");cbind(clustering=cl,v)}))
write_csv(cv,"endpoint_covariances")
writeLines(c(paste("Input MD5:",input_md5),paste("R:",R.version.string),paste("fixest:",packageVersion("fixest")),
  "M2 dynamics: separate annual observed status-size-formality cell intercepts and all worker-control slopes.",
  "All size gaps compare the indicated group with 101+ within year, employment status and formality.",
  "The joint two-way covariance retains the historical fixest eigenvalue repair in fixed coordinates and is expressed on the 101+ basis.",
  "Endpoint tests: joint 2008/2025 regression retaining cross-year cluster covariance, with four clustering procedures.",
  "M2 scenarios: same 2025 workers, weights, hours, covariates, pooled coefficients and absorbed FE. The small-firm scenario assigns only informal own-account workers to formal private salaried jobs in firms of 2-3 workers. The fixed-size, fixed-formality occupational comparison is retained separately.",
  sprintf("Published small-firm assignment (unrestricted): all 2025 informal own-account workers. Local check (both_present_2025): at least one surveyed worker already in the destination job in the same sector and department in 2025. The %d observed destination workers represent %.0f workers in %d sector-department cells.", sum(small_destinations_2025$records), sum(small_destinations_2025$workers), nrow(small_destinations_2025)),
  "Predicted baseline reconstructed using weighted within-FE residual means and verified against pooled M2 RMSE.",
  "No unavailable pooled destination cell is assigned a coefficient. All actual 2025 destinations must exist.",
  "Support restrictions leave ineligible movers at origin and keep the entire workforce denominator.",
  "Percentage changes compare weighted predicted weekly income totals. A common retransformation factor cancels."),file.path(out,"extension_provenance.txt"))
message("PASS: M2 scenario aggregation and annual/joint endpoint equality")
