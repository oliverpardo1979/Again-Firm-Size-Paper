# Exact WLS for the pooled specifications when the individual dummy matrix
# would exceed available RAM. Each original observation contributes its
# expansion-weighted moments within its sector-department-year fixed effect.
status_moments <- function(d, education_reference) {
  cells <- levels(d$osf)
  education_levels <- setdiff(levels(d$educacion), education_reference)
  n_cells <- length(cells)
  n_controls <- 3L + length(education_levels)
  p <- n_cells + n_controls + 1L
  controls_y <- (n_cells+1L):p
  ws <- d$fex / 1000
  y <- d$log_ingreso_hora_real
  sectors <- character(nlevels(d$sector_depto))
  cluster_rows <- split(seq_len(nrow(d)), d$sector_depto, drop=TRUE)
  moments <- vector("list", length(cluster_rows))
  for (j in seq_along(cluster_rows)) {
    ix <- cluster_rows[[j]]
    sectors[j] <- as.character(d$sector[ix[1L]])
    education <- vapply(education_levels, function(level) as.numeric(d$educacion[ix] == level), numeric(length(ix)))
    z <- cbind(d$mujer[ix], d$edad[ix]/100, d$edad2[ix]/10000, education, y[ix])
    q <- matrix(0, p, p)
    for (part in split(seq_along(ix), d$anio[ix], drop=TRUE)) {
      w <- ws[ix[part]]
      x <- z[part,,drop=FALSE]
      wx <- w * x
      by_cell <- rowsum(cbind(w,wx), as.integer(d$osf[ix[part]]), reorder=FALSE)
      active <- as.integer(rownames(by_cell))
      diag_slice <- cbind(active,active)
      q[diag_slice] <- q[diag_slice] + by_cell[,1L]
      q[active,controls_y] <- q[active,controls_y,drop=FALSE] + by_cell[,-1L,drop=FALSE]
      q[controls_y,active] <- t(q[active,controls_y,drop=FALSE])
      q[controls_y,controls_y] <- q[controls_y,controls_y,drop=FALSE] + crossprod(x,wx)
      sums <- numeric(p)
      sums[active] <- by_cell[,1L]
      sums[controls_y] <- colSums(wx)
      q <- q - tcrossprod(sums)/sum(w)
    }
    moments[[j]] <- q
  }

  # Evaluate the original fixest formula on a basis for the exact design:
  # one row per observed cell, followed by probes for each worker control.
  # No model coefficient or covariance is taken from these rows.
  proto <- as.data.frame(d[match(cells,d$osf), ])
  proto$mujer <- 0
  proto$edad <- 0
  proto$edad2 <- 0
  proto$educacion[] <- education_reference
  probes <- proto[rep(1L, n_controls), ]
  probes$mujer[1L] <- 1
  probes$edad[2L] <- 100
  probes$edad2[3L] <- 10000
  probes$educacion[3L+seq_along(education_levels)] <- education_levels
  template <- rbind(proto, probes)
  template$sector_depto_year <- factor(1L)
  list(q=moments, aggregate=Reduce("+",moments), sectors=sectors,
       weight=sum(ws), total_ss=sum(ws*(y-weighted.mean(y,ws))^2),
       n=nrow(d), n_cells=n_cells, template=template)
}

fit_status_moments <- function(rhs, moments) {
  template <- moments$template
  m <- nrow(template)
  design_sample <- template[rep(seq_len(m),2L), ]
  design_sample$log_ingreso_hora_real <- rep(c(0,1),each=m)
  design_fit <- feols(as.formula(paste("log_ingreso_hora_real ~",rhs)),
                      data=design_sample, notes=FALSE, warn=FALSE)
  design <- model.matrix(design_fit,type="rhs")[seq_len(m),,drop=FALSE]
  probe_rows <- (moments$n_cells+1L):m
  design[probe_rows, ] <- sweep(design[probe_rows,,drop=FALSE],2L,design[1L,],"-")
  names_x <- colnames(design)
  scale <- setNames(rep(1,ncol(design)),names_x)
  scale[c("edad","edad2")] <- c(100,10000)
  design <- sweep(design,2L,scale,"/")
  x <- seq_len(m)
  y <- m+1L
  q <- moments$aggregate
  information <- crossprod(design,q[x,x] %*% design)
  bread <- chol2inv(chol(information))
  xy <- crossprod(design,q[x,y])
  beta <- bread %*% xy
  fitted_design <- design %*% beta
  scores <- t(vapply(moments$q,function(block)
    as.numeric(crossprod(design,block[x,y] - block[x,x] %*% fitted_design)),
    numeric(length(beta))))
  n <- moments$n
  k <- length(beta)
  covariance <- function(s) {
    g <- nrow(s)
    # All absorbed FE are nested in both clustering definitions. The
    # fixest small-sample adjustment counts the common intercept once.
    V <- tcrossprod(bread %*% crossprod(s),bread) * (n-1)/(n-k-1) * g/(g-1)
    V <- V / outer(scale,scale)
    dimnames(V) <- list(names_x,names_x)
    (V+t(V))/2
  }
  sector_scores <- rowsum(scores,moments$sectors,reorder=FALSE)
  rss <- q[y,y] - sum(beta*xy)
  list(b=setNames(as.numeric(beta)/scale,names_x),V=covariance(scores),
       V_sector=covariance(sector_scores),df=nrow(scores)-1L,df_sector=nrow(sector_scores)-1L,
       n=n,dropped=design_fit$collin.var,r2=1-rss/moments$total_ss,
       within_r2=1-rss/q[y,y],weighted_rmse=sqrt(rss/moments$weight))
}
