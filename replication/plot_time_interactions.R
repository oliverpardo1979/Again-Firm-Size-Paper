library(ggplot2)
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value=TRUE))
root <- dirname(dirname(normalizePath(script)))
out <- file.path(root,"replication/time_output")
fig <- file.path(root,"Paper/figures")
sizes <- c("Solo","2-3","4-5","6-10","11-19","20-30","31-50","51-100","101+")
size_factor <- function(x) factor(x, levels=sizes, labels=sub("-", "\u2013", sizes))
base <- theme_classic(base_size=11) +
  theme(panel.grid.major.y=element_line(colour="grey92",linewidth=.25),
        strip.background=element_blank(),strip.text=element_text(face="bold"),
        axis.line.y=element_blank(),axis.ticks.y=element_blank(),
        legend.position="bottom",legend.title=element_blank())

annual <- read.csv(file.path(out,"common_annual.csv"))
annual$size <- size_factor(annual$size)
annual$period <- annual$year >= 2021
p <- ggplot(annual,aes(year,premium,group=period)) +
  geom_hline(yintercept=0,colour="grey50",linetype="dashed",linewidth=.35) +
  geom_ribbon(aes(ymin=ci_low,ymax=ci_high),fill="#B7CDD6",alpha=.75) +
  geom_line(colour="#25556A",linewidth=.55) + geom_point(colour="#25556A",size=.95) +
  facet_wrap(~size,nrow=2) +
  scale_x_continuous(breaks=c(2008,2016,2025)) +
  labs(x="Survey year",y="Hourly earnings gap relative to 101+ (%)") + base +
  theme(panel.spacing.x=grid::unit(.24,"in"))
ggsave(file.path(fig,"common_gradient_by_year.pdf"),p,width=9.2,height=4.6,device=cairo_pdf)

counts <- read.csv(file.path(root,"replication/status_output/cells_by_year.csv"))
counts <- aggregate(n ~ occupation + formal, subset(counts,anio==2025),sum)
status <- read.csv(file.path(out,"status_size_2025.csv"))
status <- subset(status,as.logical(reportable))
dictionary <- read.csv(file.path(root,"replication/employment_status_labels.csv"))
panels <- merge(aggregate(n ~ occupation,counts,sum),dictionary,by.x="occupation",by.y="code")
panels <- panels[panels$occupation %in% status$occupation,]
panels <- panels[order(-panels$n),]
panel_labels <- sprintf("%s (N = %s)",panels$en,format(panels$n,big.mark=",",trim=TRUE))
status$panel <- factor(status$occupation,levels=panels$occupation,labels=panel_labels)
status$size <- size_factor(status$size)
refs <- data.frame(panel=factor(panel_labels,levels=panel_labels),size=size_factor("101+"),premium=0)
p <- ggplot(status,aes(size,premium)) +
  geom_hline(yintercept=0,colour="grey50",linetype="dashed",linewidth=.35) +
  geom_errorbar(aes(ymin=ci_low,ymax=ci_high),width=.22,linewidth=.5,colour="#25556A") +
  geom_point(size=2,colour="#25556A") +
  geom_point(data=refs,shape=23,fill="grey55",colour="grey35",size=2) +
  facet_wrap(~panel,ncol=2,axes="all_x") + scale_x_discrete(drop=FALSE) +
  labs(x="Firm size (workers)",y="Hourly earnings gap relative to 101+ (%)") +
  base + theme(axis.text.x=element_text(angle=32,hjust=1),strip.text=element_text(size=10))
ggsave(file.path(fig,"status_size_2025.pdf"),p,width=9.2,height=5.1,device=cairo_pdf)

d <- read.csv(file.path(out,"four_way_2025.csv"))
d <- subset(d, occupation %in% c(1,4) & as.logical(reportable))
stopifnot(nrow(d)==32L)
anchors <- unique(d[c("occupation","formal")])
anchors$size <- "101+"
anchors$premium <- 0
status_names <- c("1"="Private-sector employees","4"="Own-account workers")
labels <- vapply(names(status_names),function(o) {
  n <- subset(counts, occupation==as.integer(o))
  sprintf("%s\nFormal N = %s    Informal N = %s",status_names[o],
          format(n$n[n$formal==1],big.mark=","),format(n$n[n$formal==0],big.mark=","))
}, character(1))
format_groups <- function(x) {
  x$size <- size_factor(x$size)
  x$group <- factor(x$formal,c(1,0),c("Formal","Informal"))
  x$status <- factor(labels[as.character(x$occupation)], levels=unname(labels))
  x
}
d <- format_groups(d)
anchors <- format_groups(anchors)
pd <- position_dodge(width=.38)
p <- ggplot(d,aes(size,premium,colour=group,shape=group)) +
  geom_hline(yintercept=0,linetype="dashed",colour="grey50",linewidth=.35) +
  geom_errorbar(aes(ymin=ci_low,ymax=ci_high),position=pd,width=.21,linewidth=.48) +
  geom_point(position=pd,size=2) +
  geom_point(data=anchors,position=pd,size=2) +
  facet_wrap(~status,nrow=1) + scale_x_discrete(drop=FALSE) +
  scale_colour_manual(values=c(Formal="#0072B2",Informal="#B5500B")) +
  scale_shape_manual(values=c(Formal=16,Informal=17)) +
  labs(x="Firm size (workers)",y="Hourly earnings gap relative to 101+ (%)") +
  base + theme(axis.text.x=element_text(angle=32,hjust=1),strip.text=element_text(size=10))
ggsave(file.path(fig,"four_way_2025.pdf"),p,width=9.2,height=4.2,device=cairo_pdf)
