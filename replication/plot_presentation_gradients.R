# The two slides use the same four panels and the same log-point scale within each row.
suppressPackageStartupMessages(library(ggplot2))
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
root <- dirname(dirname(normalizePath(script)))
replication <- file.path(root, "replication")
out <- file.path(root, "Slides", "generated")
dir.create(out, showWarnings = FALSE, recursive = TRUE)

pooled <- read.csv(file.path(replication, "status_output", "contrasts.csv"))
pooled <- subset(pooled, model == "M2" & reference == "101+" &
                   clustering == "Sector-department" & occupation %in% c(1, 4))
pooled$formal <- as.integer(pooled$formality == "Formal")
annual <- read.csv(file.path(replication, "time_output", "four_way_2025.csv"))
annual <- subset(annual, year == 2025 & as.logical(reportable) & occupation %in% c(1, 4))
columns <- c("occupation", "formal", "size", "log_gap", "se", "df", "premium", "ci_low", "ci_high")
estimates <- rbind(data.frame(pooled[columns], sample = "pooled"),
                   data.frame(annual[columns], sample = "2025"))

# Check both endpoints against the published confidence intervals in percent.
half_width <- qt(.975, estimates$df) * estimates$se
estimates$lower <- estimates$log_gap - half_width
estimates$upper <- estimates$log_gap + half_width
stopifnot(isTRUE(all.equal(100 * expm1(estimates$log_gap), estimates$premium)),
          isTRUE(all.equal(100 * expm1(estimates$lower), estimates$ci_low)),
          isTRUE(all.equal(100 * expm1(estimates$upper), estimates$ci_high)))

cells <- read.csv(file.path(replication, "status_output", "cells_pooled.csv"))
annual_cells <- read.csv(file.path(replication, "status_output", "cells_by_year.csv"))
counts <- rbind(data.frame(aggregate(n ~ occupation + formal, cells, sum), sample = "pooled"),
                data.frame(aggregate(n ~ occupation + formal, subset(annual_cells, anio == 2025), sum),
                           sample = "2025"))
counts <- subset(counts, occupation %in% c(1, 4))
counts$label <- paste0("N = ", format(counts$n, big.mark = ",", trim = TRUE, scientific = FALSE))

panel_labels <- function(d) {
  d$status <- factor(d$occupation, levels = c(1, 4),
                     labels = c("Private-sector\nemployees", "Own-account\nworkers"))
  d$formality <- factor(d$formal, levels = c(1, 0), labels = c("Formal", "Informal"))
  d
}
sizes <- c("Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100", "101+")
estimates <- panel_labels(estimates)
estimates$size <- factor(estimates$size, levels = sizes[sizes != "101+"])
counts <- panel_labels(counts)
stopifnot(all(table(estimates$status, estimates$formality, estimates$sample, estimates$size) == 1L),
          all(table(counts$status, counts$formality, counts$sample) == 1L))

for (period in c("pooled", "2025")) {
  d <- subset(estimates, sample == period)
  panels <- subset(counts, sample == period)
  plot <- ggplot(d, aes(x = size, y = log_gap)) +
    geom_blank(data = estimates, aes(y = lower)) +
    geom_blank(data = estimates, aes(y = upper)) +
    geom_hline(yintercept = 0, linewidth = .38, linetype = "dashed", colour = "grey45") +
    geom_errorbar(aes(ymin = lower, ymax = upper, colour = formality), width = .22, linewidth = .65) +
    geom_point(aes(colour = formality), size = 2.3) +
    annotate("point", x = "101+", y = 0, shape = 23, size = 2.5,
             fill = "grey50", colour = "grey30") +
    geom_text(data = panels, aes(x = -Inf, y = Inf, label = label), inherit.aes = FALSE,
              hjust = -.04, vjust = 1.15, size = 3.7, colour = "grey20") +
    facet_grid(rows = vars(status), cols = vars(formality), scales = "free_y", switch = "y") +
    scale_colour_manual(values = c(Formal = "#0072B2", Informal = "#B5500B"), guide = "none") +
    scale_x_discrete(limits = sizes, labels = function(x) sub("-", "\u2013", x),
                     expand = expansion(add = .48)) +
    scale_y_continuous(breaks = scales::breaks_pretty(n = 4),
                       expand = expansion(mult = c(.055, .20))) +
    labs(x = "Firm size (workers)", y = "Hourly earnings gap (log points, 101+ = 0)") +
    theme_classic(base_size = 14) +
    theme(panel.grid.major.y = element_line(colour = "grey90", linewidth = .30),
          axis.line.y = element_blank(), axis.ticks.y = element_blank(),
          axis.text = element_text(colour = "grey15"),
          axis.text.x = element_text(size = 11, angle = 30, hjust = 1),
          axis.title.y = element_text(margin = margin(r = 5)),
          strip.background = element_blank(), strip.placement = "outside",
          strip.text = element_text(face = "bold", size = 14),
          strip.text.y.left = element_text(angle = 0, hjust = 0),
          panel.spacing.x = grid::unit(.3, "in"), panel.spacing.y = grid::unit(.13, "in"),
          plot.margin = margin(4, 9, 3, 4))
  ggsave(file.path(out, paste0("status_gradient_", period, ".pdf")), plot,
         width = 10.5, height = 5.15, device = grDevices::cairo_pdf, bg = "white")
}
