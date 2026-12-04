if (.Platform$OS.type == "windows") invisible(Sys.setlocale("LC_CTYPE","English_United States.utf8"))
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value=TRUE))
paper <- dirname(dirname(normalizePath(script,winslash="/")))
.libPaths(c(file.path(dirname(paper),"CJC-Monitor/.Rlib"),.libPaths()))
suppressPackageStartupMessages({library(ggplot2);library(dplyr)})
out <- file.path(paper,"replication/status_output")
sizes <- c("Solo","2-3","4-5","6-10","11-19","20-30","31-50","51-100","101+")
dictionary <- read.csv(file.path(paper,"replication/employment_status_labels.csv"))
statuses <- setNames(dictionary$en, dictionary$code)
gap_axis <- "Hourly income relative to 101+ (%)"
theme_paper <- theme_classic(base_size=14) +
  theme(legend.position="bottom",strip.background=element_rect(fill="white",color="gray40"),
        strip.text=element_text(face="bold",size=13),axis.text.x=element_text(angle=40,hjust=1))
palette <- c(Formal="#0072B2",Informal="#D55E00")
dodge <- position_dodge(width=.24)
save_plot <- function(p,name,height=5) {
  ggsave(file.path(paper,"Paper/figures",paste0(name,"_en.png")),p,width=10,height=height,dpi=300,bg="white")
}

# Show the fixed zero only in groups with at least one reportable contrast.
with_anchor <- function(data, groups) {
  zero <- data %>% group_by(across(all_of(groups))) %>% slice_head(n=1) %>% ungroup() %>%
    mutate(size="101+",premium=0,ci_low=NA_real_,ci_high=NA_real_)
  bind_rows(data,zero) %>% mutate(size=factor(size,levels=sizes))
}
supported <- function(data) {
  data %>% filter(n_origin >= 30,n_destination >= 30,clusters_origin >= 10,clusters_destination >= 10,
                  !(occupation %in% c(2,5) & size == "Solo"),is.finite(premium))
}
contrasts <- read.csv(file.path(out,"contrasts.csv"))
stopifnot(all(contrasts$reference == "101+"),
          setequal(contrasts$occupation[contrasts$model=="M2"],dictionary$code))
pooled <- contrasts %>% filter(model=="M2",clustering=="Sector-department") %>% supported() %>%
  mutate(status=factor(statuses[as.character(occupation)],levels=unname(statuses)),
         formality=factor(formality,levels=c("Formal","Informal"))) %>%
  with_anchor(c("occupation","formality"))

d <- pooled %>% filter(occupation %in% c(1,4))
profile <- ggplot(d,aes(size,premium,color=formality,shape=formality,group=formality)) +
  geom_hline(yintercept=0,linetype="dashed",color="gray50") +
  geom_errorbar(aes(ymin=ci_low,ymax=ci_high),width=.13,alpha=.65,position=dodge,na.rm=TRUE) +
  geom_line(linewidth=.65,position=dodge) + geom_point(size=2.3,position=dodge) +
  facet_wrap(~status,nrow=1) + scale_x_discrete(limits=sizes) +
  scale_color_manual(values=palette) + scale_shape_manual(values=c(16,17)) +
  labs(x="Firm size",y=gap_axis,color=NULL,shape=NULL) + theme_paper
save_plot(profile,"status_formality_premiums")

extra <- pooled %>% filter(occupation %in% c(2,3,5,8))
missing <- data.frame(status=factor(setdiff(unname(statuses[c("2","3","5","8")]),as.character(extra$status)),
                                   levels=levels(pooled$status)))
p <- ggplot(extra,aes(size,premium,color=formality,shape=formality,group=formality)) +
  geom_hline(data=distinct(extra,status),aes(yintercept=0),linetype="dashed",color="gray50") +
  geom_errorbar(aes(ymin=ci_low,ymax=ci_high),width=.12,alpha=.65,position=dodge,na.rm=TRUE) +
  geom_point(size=2.3,position=dodge) +
  geom_text(data=missing,aes(x="11-19",y=0,label="Insufficient observations in 101+"),
            inherit.aes=FALSE,size=3.8) +
  facet_wrap(~status,ncol=2,scales="free_y") + scale_x_discrete(limits=sizes) +
  scale_y_continuous(breaks=function(limits) if (diff(limits)<.2) numeric() else scales::breaks_pretty()(limits)) +
  scale_color_manual(values=palette) + scale_shape_manual(values=c(16,17)) +
  labs(x="Firm size",y=gap_axis,color=NULL,shape=NULL) + theme_paper
save_plot(p,"status_other_profiles",8)

m0 <- contrasts %>% filter(model=="M0",clustering=="Sector-department") %>%
  mutate(formality=factor(formality,levels=c("Formal","Informal"))) %>% with_anchor("formality")
p <- ggplot(m0,aes(size,premium)) + geom_hline(yintercept=0,linetype="dashed",color="gray50") +
  geom_errorbar(aes(ymin=ci_low,ymax=ci_high),width=.12,color="gray45",na.rm=TRUE) +
  geom_line(aes(group=formality),color="#0072B2") + geom_point(color="#0072B2",size=2.3) +
  facet_wrap(~formality,nrow=1) + scale_x_discrete(limits=sizes) +
  labs(x="Firm size",y=gap_axis) + theme_paper
save_plot(p,"status_M0_comparison")

annual <- read.csv(file.path(out,"annual_profiles.csv")) %>% filter(occupation %in% c(1,4)) %>% supported() %>%
  mutate(status=factor(statuses[as.character(occupation)],levels=unname(statuses[c("1","4")])),
         formality=factor(formal,levels=1:0,labels=c("Formal","Informal")))
stopifnot(all(annual$reference == "101+"))
ep <- annual %>% filter(year %in% c(2008,2025)) %>% mutate(year=factor(year)) %>%
  with_anchor(c("year","occupation","formality"))
p <- ggplot(ep,aes(size,premium,color=year,shape=year,group=year)) +
  geom_hline(yintercept=0,linetype="dashed",color="gray50") +
  geom_errorbar(aes(ymin=ci_low,ymax=ci_high),width=.12,alpha=.65,position=dodge,na.rm=TRUE) +
  geom_line(linewidth=.65,position=dodge) + geom_point(size=2.2,position=dodge) +
  facet_grid(status~formality) + scale_x_discrete(limits=sizes) +
  scale_color_manual(values=c(`2008`="#D55E00",`2025`="#0072B2")) + scale_shape_manual(values=c(1,16)) +
  labs(x="Firm size",y=gap_axis,color=NULL,shape=NULL) + theme_paper
save_plot(p,"status_endpoints",8)

an <- annual %>% filter((occupation==1 & size=="11-19") | (occupation==4 & size=="Solo")) %>%
  mutate(status=factor(ifelse(occupation==1,"Private-sector employees\n11–19 workers","Own-account workers\nSolo"),
                       levels=c("Private-sector employees\n11–19 workers","Own-account workers\nSolo"))) %>%
  arrange(status,formality,year) %>% group_by(status,formality) %>%
  mutate(segment=cumsum(year-lag(year,default=first(year))>1)) %>% ungroup()
p <- ggplot(an,aes(year,premium,group=segment)) +
  geom_hline(yintercept=0,linetype="dashed",color="gray50") +
  geom_ribbon(aes(ymin=ci_low,ymax=ci_high),fill="#0072B2",alpha=.15) +
  geom_line(color="#0072B2",linewidth=.7) + geom_point(color="#0072B2",size=2.2) +
  facet_grid(status~formality) + scale_x_continuous(breaks=c(2008,2013,2019,2025)) +
  labs(x="Year",y=gap_axis) + theme_paper + theme(axis.text.x=element_text(angle=0,hjust=.5))
save_plot(p,"status_dynamics",7.5)
