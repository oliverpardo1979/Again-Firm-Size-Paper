# Independent person-level checks on the annual common and two-period regressions.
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
cat("PASS: independent fixest estimates, clustered standard errors and joint annual/period tests.\n")
