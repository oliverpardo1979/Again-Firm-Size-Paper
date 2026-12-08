# Independent person-level checks on the time-interacted regressions.
library(haven)
library(fixest)
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value=TRUE))
root <- dirname(dirname(normalizePath(script)))
source(file.path(root, "replication/harmonize_occupation.R"))
out <- file.path(root, "replication/time_output")
expected <- read.csv(file.path(out, "period_changes.csv"))
info <- read.csv(file.path(out, "inference.csv"))
args <- commandArgs(trailingOnly=TRUE)
input <- if (length(args)) args[1] else file.path(root, "data/GEIH_primary_income_2008_2025.dta")
cols <- c("anio","edad","depto","sector","tamano_empresa","tamano_hom_cod","educacion",
          "posicion_ocupacional","posicion_ocupacional_label","mujer","formal","fex","log_ingreso_hora_real")
d <- harmonize_occupation(read_dta(input, col_select=all_of(cols)))
d$cl <- interaction(d$sector,d$depto,drop=TRUE)
d$fe <- interaction(d$cl,d$anio,drop=TRUE)
d <- d[tabulate(d$fe)[d$fe] > 1L, ]
d$post <- as.integer(d$anio >= 2021)
d$size <- factor(d$tamano_empresa)
d$occ <- factor(d$occupation_harmonized_code)
d$edu <- factor(d$educacion)
d$age <- as.numeric(d$edad)/100
d$age2 <- d$age^2
stopifnot(nrow(d)==5426172L)
setFixest_nthreads(2)
fit <- feols(log_ingreso_hora_real ~ i(size,ref="101+") + i(size,post,ref="101+") +
               mujer + age + age2 + i(edu) + formal + i(occ) | fe,
             data=d,weights=~fex,vcov=~cl,fixef.rm="none",mem.clean=TRUE)
b <- coef(fit)
V <- vcov(fit)
common <- subset(expected, group=="Common")
terms <- paste0("size::",common$size,":post")
stopifnot(all(terms %in% names(b)), max(abs(b[terms]-common$log_gap)) < 1e-7,
          max(abs(sqrt(diag(V))[terms]-common$se)) < 1e-7)
joint <- read.csv(file.path(out,"joint_tests.csv"))
check <- function(name, test, h, v) {
  q <- length(h)
  stat <- drop(crossprod(h,solve(v,h)))/q
  want <- joint[joint$group == name & joint$test == test, ]
  stopifnot(nrow(want)==1L, abs(stat-want$F)<1e-5)
}
check("Common","all eight sizes",b[terms],V[terms,terms])
rm(fit); invisible(gc())
# In the annual model, absorb the unrestricted size effects in the intervening
# years. Keeping the two endpoint designs explicit gives an independent Wald test.
d$early_year <- as.integer(d$anio==2008)
d$late_year <- as.integer(d$anio==2025)
other_size <- ifelse(d$early_year+d$late_year>0,9L,as.integer(d$tamano_hom_cod))
d$other_sizes <- interaction(d$anio,other_size,drop=TRUE)
fit <- feols(log_ingreso_hora_real ~ i(size,early_year,ref="101+") + i(size,late_year,ref="101+") +
               mujer + age + age2 + i(edu) + formal + i(occ) | fe + other_sizes,
             data=d,weights=~fex,vcov=~cl,fixef.rm="none",fixef.tol=1e-9,mem.clean=TRUE)
joint_vcov <- function(fit, model, terms) {
  m <- info[info$model == model,]
  stopifnot(nrow(m)==1L,nobs(fit)==m$n)
  base <- vcov(fit,ssc=ssc(K.adj=FALSE,G.adj=FALSE))[terms,terms,drop=FALSE]
  base * (m$n-1)/(m$n-m$slopes-1)*m$clusters/(m$clusters-1)
}
annual <- read.csv(file.path(out,"common_annual.csv"))
rows <- subset(annual,year %in% c(2008,2025))
terms <- paste0("size::",rows$size,ifelse(rows$year==2008,":early_year",":late_year"))
b <- coef(fit)[terms]
V <- joint_vcov(fit,"Common annual",terms)
stopifnot(max(abs(b-rows$log_gap))<1e-6, max(abs(sqrt(diag(V))-rows$se))<1e-6)
Z <- cbind(-diag(8),diag(8))
check("Common","2008 vs 2025, all eight sizes",drop(Z %*% b),Z %*% V %*% t(Z))
rm(fit); invisible(gc())
# Absorb every status-size-formality-period cell, merging sizes 8 and 9
# for private employees; four explicit coefficients recover their gaps.
private <- as.integer(d$occ == "1")
split_size <- as.integer(d$tamano_hom_cod)
target <- private == 1 & split_size == 8L
split_size[target] <- 9L
d$cell <- interaction(d$post,d$occ,split_size,d$formal,drop=TRUE)
d$education_period <- interaction(d$edu,d$post,drop=TRUE)
d$ie <- as.integer(target & d$formal==0 & d$post==0)
d$il <- as.integer(target & d$formal==0 & d$post==1)
d$fe0 <- as.integer(target & d$formal==1 & d$post==0)
d$fl <- as.integer(target & d$formal==1 & d$post==1)
fit <- feols(log_ingreso_hora_real ~ ie + il + fe0 + fl + mujer + age + age2 +
               mujer:post + age:post + age2:post | fe + cell + education_period,
             data=d,weights=~fex,vcov=~cl,fixef.rm="none",fixef.tol=1e-9,mem.clean=TRUE)
terms <- c("ie","il","fe0","fl")
V <- joint_vcov(fit,"Four-way periods",terms)
b <- coef(fit)[terms]
Z <- rbind(c(-1,1,0,0),c(0,0,-1,1))
rows <- expected[match(c("Private informal 51-100","Private formal 51-100"),
                       paste(expected$group, expected$size)),]
stopifnot(max(abs(drop(Z %*% b)-rows$log_gap)) < 1e-6,
          max(abs(sqrt(diag(Z %*% V %*% t(Z)))-rows$se)) < 1e-6)
z <- Z[1,]-Z[2,]
check("Private informal minus formal","51-100 change",sum(z*b),matrix(drop(z %*% V %*% z)))
rm(fit); invisible(gc())

# In the three-way model the entire design is interacted with year, including X.
# Refit its year blocks from the Stata microdata and reconstruct the joint CR1
# correction from the ranks of those fits. The 2025 contrast has zero loadings
# on every other year's coefficients.
status <- read.csv(file.path(out,"status_size_2025.csv"))
stopifnot(nrow(status)==56L, !anyDuplicated(status[c("occupation","size")]), all(status$year==2025))
total_rank <- 0L
total_n <- 0L
for (year in sort(unique(d$anio))) {
  dy <- d[d$anio==year,c("occ","size","mujer","age","age2","edu","fe","cl","fex","log_ingreso_hora_real")]
  dy$os <- factor(paste(dy$occ,dy$size,sep="_"))
  annual_status <- feols(log_ingreso_hora_real ~ i(os,ref="1_101+") + mujer + age + age2 + i(edu) | fe,
                         data=dy,weights=~fex,vcov=~cl,fixef.rm="none",mem.clean=TRUE)
  total_rank <- total_rank + length(coef(annual_status))
  total_n <- total_n + nobs(annual_status)
}
stopifnot(year==2025)
G <- length(unique(d$cl))
stats <- subset(info,model=="Year by status by size")
stopifnot(nrow(stats)==1L, stats$slopes==total_rank, stats$n==total_n, stats$clusters==G)

n_cell <- table(dy$os)
g_cell <- tapply(as.integer(dy$cl),dy$os,function(x) length(unique(x)))
cell_counts <- function(counts,keys) {
  values <- as.integer(counts[keys])
  replace(values,is.na(values),0L)
}
origin <- paste(status$occupation,status$size,sep="_")
ref <- paste(status$occupation,"101+",sep="_")
stopifnot(all(cell_counts(n_cell,origin)==status$n_size), all(cell_counts(n_cell,ref)==status$n_ref),
          all(cell_counts(g_cell,origin)==status$clusters_size), all(cell_counts(g_cell,ref)==status$clusters_ref))
observed <- status$n_size>0 & status$n_ref>0
supported <- pmin(status$n_size,status$n_ref)>=30 & pmin(status$clusters_size,status$clusters_ref)>=10 &
  !(status$size=="Solo" & status$occupation %in% c(2,5))
stopifnot(all(as.logical(status$reportable)==supported), all(is.finite(status$log_gap)==observed))
b <- coef(annual_status)
V <- vcov(annual_status,ssc=ssc(K.adj=FALSE,G.adj=FALSE)) * G/(G-1) * (total_n-1)/(total_n-total_rank-1)
ci <- qt(.975,G-1)
for (j in which(observed)) {
  z <- setNames(numeric(length(b)),names(b))
  term <- paste0("os::",origin[j])
  stopifnot(term %in% names(b))
  z[term] <- 1
  if (ref[j]!="1_101+") {
    term <- paste0("os::",ref[j])
    stopifnot(term %in% names(b))
    z[term] <- -1
  }
  gap <- sum(z*b)
  se <- sqrt(drop(z %*% V %*% z))
  bounds <- 100*expm1(gap+c(-1,1)*ci*se)
  stopifnot(abs(gap-status$log_gap[j])<1e-7, abs(se-status$se[j])<1e-7,
            max(abs(bounds-c(status$ci_low[j],status$ci_high[j])))<1e-5)
}
cat("PASS: independent fixest estimates, clustered standard errors and joint annual/period tests.\n")
cat(sprintf("2025 year-by-status-by-size: %d estimable gaps, %d reported, %d clusters, %d joint slopes.\n",
            sum(observed),sum(supported),G,total_rank))
