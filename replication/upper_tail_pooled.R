# Fit the paper's pooled models to the same recent workers under two definitions of the largest size.
args <- commandArgs(trailingOnly=TRUE)
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value=TRUE))
root <- dirname(dirname(normalizePath(script, winslash="/")))
input <- if (length(args)) args[1] else file.path(root,"data/upper_tail_2021_2025.dta")
out <- file.path(root,"replication/upper_tail_output")
private <- file.path(root,"build/upper_tail")
dir.create(out,recursive=TRUE,showWarnings=FALSE)
dir.create(private,recursive=TRUE,showWarnings=FALSE)
suppressPackageStartupMessages({library(haven); library(dplyr); library(fixest)})
source(file.path(root,"replication/status_pooled_wls.R"))
source(file.path(root,"replication/harmonize_occupation.R"))
setFixest_nthreads(2)
write_result <- function(x, filename, folder=out) {
  path <- file.path(folder,filename)
  pending <- tempfile(pattern=paste0(".",filename,"."),tmpdir=folder)
  on.exit(unlink(pending))
  con <- if (endsWith(filename,".gz")) gzfile(pending,"wt",encoding="UTF-8") else file(pending,"wt",encoding="UTF-8")
  tryCatch(write.csv(x,con,row.names=FALSE),finally=close(con))
  if (!file.rename(pending,path)) stop("Could not replace ",path)
}
keys <- c("anio","MES","DIRECTORIO","SECUENCIA_P","ORDEN")
cols <- c(keys,"depto","sector","edad","mujer","educacion","posicion_ocupacional",
          "posicion_ocupacional_label","formal","tamano_hom_cod","tamano_empresa","fex","horas","log_ingreso_hora_real")
raw <- harmonize_occupation(read_dta(input,col_select=all_of(cols)))
raw <- filter(raw,occupation_harmonized_code %in% analysis_status_codes)
sizes_detailed <- c("Solo","2-3","4-5","6-10","11-19","20-30","31-50","51-100","101-200","201+")
status_names <- setNames(c("Private-company employee","Government employee","Domestic worker",
                           "Own-account worker","Employer","Day laborer","Other"),analysis_status_codes)
stopifnot(!anyNA(raw), setequal(raw$anio,2021:2025), all(raw$edad>=15 & raw$edad<=120),
          all(raw$horas>0 & raw$horas<=168), all(is.finite(raw$log_ingreso_hora_real)),
          all(is.finite(raw$fex) & raw$fex>0), all(raw$formal %in% 0:1), all(raw$mujer %in% 0:1),
          n_distinct(raw$anio,raw$MES,raw$DIRECTORIO,raw$SECUENCIA_P,raw$ORDEN)==nrow(raw),
          all(raw$posicion_ocupacional==raw$occupation_harmonized_code),
          all(raw$tamano_hom_cod %in% seq_along(sizes_detailed)),
          all(sizes_detailed[raw$tamano_hom_cod]==raw$tamano_empresa))
# Positions are already harmonized in the published input schema.
raw <- raw %>% mutate(occupation=as.integer(posicion_ocupacional), occ=factor(occupation),
                      posicion_ocupacional_label=factor(posicion_ocupacional_label), educacion=factor(educacion),
                      sector=factor(sector), depto=factor(depto), anio=factor(anio), edad=as.numeric(edad), edad2=edad^2,
                      sector_depto=interaction(sector,depto,drop=TRUE), sector_depto_year=interaction(sector,depto,anio,drop=TRUE))
stopifnot(nrow(distinct(raw,occupation,posicion_ocupacional_label))==nlevels(raw$occ))
pre_n <- nrow(raw)
counts <- tabulate(as.integer(raw$sector_depto_year),nbins=nlevels(raw$sector_depto_year))
raw <- droplevels(raw[counts[as.integer(raw$sector_depto_year)]>1L,])
stopifnot(nrow(raw)==1679365L, sum(raw$anio=="2025")==341056L, all(table(raw$anio,raw$MES)>0))
education_reference <- grep("secundaria",levels(raw$educacion),value=TRUE,ignore.case=TRUE)
stopifnot(length(education_reference)==1L)
controls <- paste0("mujer + edad + edad2 + i(educacion,ref='",education_reference,"')")
clusterings <- c("Sector-department","Sector")

# Check against the independently adopted 2021-2025 observations and expansion weights.
published <- read.csv(file.path(root,"replication/status_output/cells_by_year.csv"))
published <- subset(published,anio %in% 2021:2025)
bridge <- raw %>% group_by(anio,occupation,size_id=pmin(tamano_hom_cod,9L),formal) %>%
  summarise(n=n(),workers=sum(fex),.groups="drop")
bridge <- merge(bridge,published,by=c("anio","occupation","size_id","formal"),all=TRUE,suffixes=c("","_published"))
stopifnot(!anyNA(bridge),all(bridge$n==bridge$n_published),max(abs(bridge$workers-bridge$workers_published))<1e-5)

# An observed M2 intercept must be linked to the normalization through fixed-effect groups.
connected_cells <- function(d, ref_cell) {
  pairs <- distinct(d,sector_depto_year,osf)
  memberships <- split(as.integer(pairs$osf),pairs$sector_depto_year)
  seen <- levels(d$osf)==ref_cell
  repeat {
    reach <- vapply(memberships,function(v) any(seen[v]),logical(1))
    next_seen <- seen
    next_seen[unlist(memberships[reach],use.names=FALSE)] <- TRUE
    if (identical(seen,next_seen)) break
    seen <- next_seen
  }
  sum(seen)
}

# Construct a linear-contrast vector for one size cell. Main effects constant within a comparison cancel.
profile <- function(model,fit,o,g,f,sizes,ref_id) {
  z <- setNames(numeric(length(fit$b)),names(fit$b))
  if (model=="M0") {
    if (g==ref_id) return(z)
    term <- paste0("tamano_empresa::",sizes[g])
    stopifnot(term %in% names(z))
    z[term] <- 1
    if (f==1L) {
      interaction_term <- intersect(c(paste0("formal:",term),paste0(term,":formal")),names(z))
      stopifnot(length(interaction_term)==1L)
      z[interaction_term] <- 1
    }
  } else {
    code <- sprintf("o%d_g%02d",o,g)
    normalization <- sprintf("o1_g%02d",ref_id)
    if (model=="M2") {
      code <- paste0(code,"_f",f)
      normalization <- paste0(normalization,"_f1")
    }
    if (code==normalization) return(z)
    term <- paste0(if (model=="M2") "osf::" else "os::",code)
    if (!term %in% names(z)) return(NULL)
    z[term] <- 1
  }
  z
}

inference <- function(fit,z,cl) {
  df <- if (cl=="Sector") fit$df_sector else fit$df
  value <- se <- NA_real_
  if (!is.null(z)) {
    V <- if (cl=="Sector") fit$V_sector else fit$V
    value <- sum(z*fit$b)
    variance <- as.numeric(crossprod(z,V %*% z))
    stopifnot(variance >= -1e-12)
    se <- sqrt(max(variance,0))
  }
  critical <- qt(.975,df)
  p <- if (is.finite(se) && se>0) 2*pt(abs(value/se),df,lower.tail=FALSE) else NA_real_
  data.frame(log_gap=value,se=se,df=df,p=p,premium=100*expm1(value),
             ci_low=100*expm1(value-critical*se),ci_high=100*expm1(value+critical*se))
}
endpoint <- function(support,o,g,f) {
  ix <- which(support$occupation==o & support$size_id==g & support$formal==f)
  if (!length(ix)) return(c(n=0,clusters=0))
  stopifnot(length(ix)==1L)
  c(n=support$n[ix],clusters=support$clusters_sd[ix])
}
valid_support <- function(a,b) min(a["n"],b["n"])>=30 && min(a["clusters"],b["clusters"])>=10

# Verify the absorbed effects on individuals and save fitted log income for the 2025 reassignments.
fitted_m2 <- function(d,model,ref_cell) {
  b <- model$b
  cell_coefs <- b[startsWith(names(b),"osf::")]
  cell_intercepts <- setNames(c(0,cell_coefs),c(ref_cell,sub("^osf::","",names(cell_coefs))))
  stopifnot(setequal(names(cell_intercepts),levels(d$osf)))
  linear <- unname(cell_intercepts[as.character(d$osf)]) + b["mujer"]*d$mujer + b["edad"]*d$edad + b["edad2"]*d$edad2
  for (term in names(b)[startsWith(names(b),"educacion::")]) {
    linear <- linear + b[term]*(d$educacion==sub("^educacion::","",term))
  }
  sums <- rowsum(cbind(w=d$fex,wres=d$fex*(d$log_ingreso_hora_real-linear)),d$sector_depto_year)
  effects <- sums[,"wres"]/sums[,"w"]
  eta <- linear+effects[as.character(d$sector_depto_year)]
  resid <- d$log_ingreso_hora_real-eta
  max_residual_mean <- function(group) {
    by_group <- rowsum(cbind(w=d$fex,wres=d$fex*resid),group)
    max(abs(by_group[,"wres"]/by_group[,"w"]))
  }
  check <- data.frame(fe_residual_mean=max_residual_mean(d$sector_depto_year),
                      osf_residual_mean=max_residual_mean(d$osf),
                      weighted_rmse_error=abs(sqrt(weighted.mean(resid^2,d$fex))-model$weighted_rmse))
  stopifnot(max(unlist(check))<1e-8,all(is.finite(eta)))
  fe <- distinct(d,sector_depto_year,sector,depto,anio)
  fe$fixed_effect <- effects[as.character(fe$sector_depto_year)]
  list(eta=unname(eta[d$anio=="2025"]),fe=select(fe,sector,depto,anio,fixed_effect),check=check)
}

cells <- statistics <- coefficients <- covariances <- contrasts <- equality <- validation <- effects <- list()
private_2025 <- raw %>% filter(anio=="2025") %>%
  select(all_of(keys),sector,depto,occupation,size=tamano_hom_cod,formal,fex,horas,log_ingreso_hora_real)
stopifnot(anyDuplicated(private_2025[keys])==0L)

for (classification in c("collapsed","detailed")) {
  detailed <- classification=="detailed"
  sizes <- if (detailed) sizes_detailed else c(sizes_detailed[1:8],"101+")
  ref_id <- length(sizes)
  ref_size <- sizes[ref_id]
  ref_os <- sprintf("o1_g%02d",ref_id)
  ref_cell <- paste0(ref_os,"_f1")
  d <- raw %>% mutate(size_id=if (detailed) as.integer(tamano_hom_cod) else pmin(as.integer(tamano_hom_cod),9L),
                      tamano_empresa=factor(sizes[size_id],levels=sizes),
                      os=factor(sprintf("o%d_g%02d",occupation,size_id)),
                      osf=factor(sprintf("o%d_g%02d_f%d",occupation,size_id,formal)))
  connected <- connected_cells(d,ref_cell)
  stopifnot(connected==nlevels(d$osf),all(table(d$anio,d$tamano_empresa)>0))
  cell_data <- d %>% group_by(occupation,size_id,formal) %>%
    summarise(n=n(),weight_sum=sum(fex),clusters_sd=n_distinct(sector_depto),clusters_sector=n_distinct(sector),
              years=n_distinct(anio),kish_n=sum(fex)^2/sum(fex^2),.groups="drop")
  grid <- expand.grid(occupation=analysis_status_codes,size_id=seq_along(sizes),formal=0:1)
  cells[[classification]] <- left_join(grid,cell_data,by=c("occupation","size_id","formal")) %>%
    mutate(across(c(n,weight_sum,clusters_sd,clusters_sector,years,kish_n),~coalesce(.x,0)),
           classification=classification,status=unname(status_names[as.character(occupation)]),size=sizes[size_id]) %>%
    select(classification,occupation,status,formal,size_id,size,everything())
  stopifnot(sum(cell_data$n)==nrow(d),abs(sum(cell_data$weight_sum)-sum(d$fex))<1e-5)
  supports <- list(
    M0=d %>% group_by(size_id,formal) %>% summarise(n=n(),clusters_sd=n_distinct(sector_depto),.groups="drop") %>% mutate(occupation=0L),
    M1=d %>% group_by(occupation,size_id) %>% summarise(n=n(),clusters_sd=n_distinct(sector_depto),.groups="drop") %>% mutate(formal=-1L),
    M2=cell_data)
  specifications <- c(M0=paste0("i(tamano_empresa,ref='",ref_size,"') * formal + i(posicion_ocupacional_label) + ",controls," | sector_depto_year"),
                      M1=paste0("i(os,ref='",ref_os,"') + i(occ,formal) + ",controls," | sector_depto_year"),
                      M2=paste0("i(osf,ref='",ref_cell,"') + ",controls," | sector_depto_year"))
  message("Fitting M0, M1 and M2 with ",ref_size," as the size reference")
  moments <- status_moments(d,education_reference)
  for (model in names(specifications)) {
    tag <- paste(classification,model)
    fit <- fit_status_moments(specifications[[model]],moments)
    stopifnot(fit$n==nrow(d),fit$df==nlevels(d$sector_depto)-1L,fit$df_sector==nlevels(d$sector)-1L)
    statistics[[tag]] <- data.frame(classification=classification,model=model,n=fit$n,n_singletons=pre_n-fit$n,
      worker_years=sum(d$fex),fe_groups=nlevels(d$sector_depto_year),clusters_sd=fit$df+1L,clusters_sector=fit$df_sector+1L,
      coefficients=length(fit$b),r2=fit$r2,within_r2=fit$within_r2,weighted_rmse=fit$weighted_rmse)
    coefficients[[tag]] <- data.frame(classification=classification,model=model,term=names(fit$b),coefficient=unname(fit$b))
    for (cl in clusterings) {
      V <- if (cl=="Sector") fit$V_sector else fit$V
      v <- as.data.frame(as.table(V),stringsAsFactors=FALSE)
      names(v) <- c("term1","term2","covariance")
      covariances[[paste(tag,cl)]] <- cbind(classification=classification,model=model,clustering=cl,v)
    }
    support <- supports[[model]]
    for (o in if (model=="M0") 0L else analysis_status_codes) for (f in if (model=="M1") -1L else 0:1) {
      src <- endpoint(support,o,ref_id,f)
      base <- profile(model,fit,o,ref_id,f,sizes,ref_id)
      label <- if (o==0L) "Common profile" else unname(status_names[as.character(o)])
      for (g in seq_len(ref_id-1L)) {
        dst <- endpoint(support,o,g,f)
        target <- profile(model,fit,o,g,f,sizes,ref_id)
        z <- if (is.null(base) || is.null(target) || min(src["n"],dst["n"])==0) NULL else target-base
        flag <- if (min(src["n"],dst["n"])==0) "Empty endpoint" else if (is.null(z)) "Collinear contrast" else
          if (min(src["n"],dst["n"])<30) "Under 30 observations at endpoint" else if (min(src["clusters"],dst["clusters"])<10)
            "Under 10 clusters at endpoint" else if (g==1L && o %in% c(2L,5L)) "Uninterpreted solo classification" else "No small-cell flag"
        for (cl in clusterings) {
          contrasts[[length(contrasts)+1L]] <- cbind(classification=classification,model=model,occupation=o,status=label,
            formality=if (f<0) "Common within status" else if (f==1L) "Formal" else "Informal",
            reference=ref_size,size=sizes[g],clustering=cl,n_origin=unname(src["n"]),n_destination=unname(dst["n"]),
            clusters_origin=unname(src["clusters"]),clusters_destination=unname(dst["clusters"]),flag=flag,
            reportable=flag=="No small-cell flag",inference(fit,z,cl))
        }
      }
    }
    if (model=="M2") {
      predicted <- fitted_m2(d,fit,ref_cell)
      private_2025[[paste0("eta_",classification)]] <- predicted$eta
      effects[[classification]] <- cbind(classification=classification,predicted$fe)
      validation[[classification]] <- cbind(classification=classification,connected_cells=connected,
        bridge_count_error=max(abs(bridge$n-bridge$n_published)),
        bridge_workers_error=max(abs(bridge$workers-bridge$workers_published)),predicted$check)
      if (detailed) for (o in analysis_status_codes) {
        gap <- lapply(0:1,function(f) {
          a <- profile(model,fit,o,9L,f,sizes,ref_id); b <- profile(model,fit,o,ref_id,f,sizes,ref_id)
          if (!is.null(a) && !is.null(b)) a-b
        })
        z <- if (is.null(gap[[1]]) || is.null(gap[[2]])) NULL else gap[[2]]-gap[[1]]
        ok <- !is.null(z) && all(vapply(0:1,function(f)
          valid_support(endpoint(support,o,9L,f),endpoint(support,o,ref_id,f)),logical(1)))
        for (cl in clusterings) {
          e <- inference(fit,z,cl); q <- qt(.975,e$df)
          equality[[length(equality)+1L]] <- data.frame(classification=classification,model=model,occupation=o,
            status=unname(status_names[as.character(o)]),size=sizes[9L],reference=ref_size,clustering=cl,log_difference=e$log_gap,se=e$se,
            df=e$df,p=e$p,ci_low_log=e$log_gap-q*e$se,ci_high_log=e$log_gap+q*e$se,reportable=ok)
        }
      }
    }
  }
}
stats <- bind_rows(statistics)
stopifnot(n_distinct(stats$n)==1L,n_distinct(stats$fe_groups)==1L,n_distinct(stats$worker_years)==1L,
          all(stats$weighted_rmse[stats$classification=="detailed"]<=stats$weighted_rmse[stats$classification=="collapsed"]+1e-10))
write_result(stats,"pooled_statistics.csv")
write_result(bind_rows(cells),"pooled_cells.csv")
write_result(bind_rows(coefficients),"pooled_coefficients.csv")
write_result(bind_rows(covariances),"pooled_covariances.csv.gz")
write_result(bind_rows(contrasts),"pooled_contrasts.csv")
write_result(bind_rows(equality),"pooled_formality_tests.csv")
write_result(bind_rows(validation),"pooled_validation.csv")
write_result(bind_rows(effects),"pooled_fixed_effects.csv.gz",private)
write_result(private_2025,"fitted_2025.csv.gz",private)
print(stats)
message("PASS: common person sample, survey weights, fixed effects, size-cell connectivity and individual fitted values")
