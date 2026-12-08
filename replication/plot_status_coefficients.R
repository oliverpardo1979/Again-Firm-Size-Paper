# Plot within-status size contrasts before adjusting for formality and separately by formality in M2.
suppressPackageStartupMessages(library(ggplot2))
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
root <- dirname(dirname(normalizePath(script)))
input <- file.path(root, "replication")
labels <- read.csv(file.path(input, "employment_status_labels.csv"))
fits <- read.csv(file.path(input, "status_output", "contrasts.csv"))
fits <- subset(fits, model %in% c("M1_no_formality", "M2") & reference == "101+" & clustering == "Sector-department")
sizes <- c("Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100")
groups <- c("Formal", "Informal")
pooled <- "Common within status"
cells <- read.csv(file.path(input, "status_output", "cells_pooled.csv"))
cells$status <- labels$en[match(cells$occupation, labels$code)]
cells$formality <- factor(cells$formal, levels = c(1, 0), labels = groups)
panel_counts <- aggregate(n ~ status + formality, data = cells, FUN = sum)
pooled_counts <- aggregate(n ~ status, data = cells, FUN = sum)
pooled_counts$formality <- pooled
panel_counts <- rbind(panel_counts, pooled_counts)
stopifnot(all(table(factor(fits$occupation, levels = labels$code),
                    factor(fits$size, levels = sizes),
                    factor(fits$formality, levels = c(pooled, groups))) == 1))
fits$status <- factor(labels$en[match(fits$occupation, labels$code)], levels = labels$en)
size_levels <- c(sub("-", "\u2013", sizes), "101+")
fits$size <- factor(sub("-", "\u2013", fits$size), levels = size_levels)
fits$small <- with(fits, pmin(n_origin, n_destination) < 30 |
                         pmin(clusters_origin, clusters_destination) < 10)
fits$check_solo <- fits$size == "Solo" & fits$occupation %in% c(2, 5)
half_width <- qt(0.975, fits$df) * fits$se
fits$lower <- fits$log_gap - half_width
fits$upper <- fits$log_gap + half_width
# These are the same contrasts and limits shown in percentage units in the tables.
stopifnot(isTRUE(all.equal(100 * expm1(fits$lower), fits$ci_low)),
          isTRUE(all.equal(100 * expm1(fits$upper), fits$ci_high)))
colors <- c("Common within status" = "#334F5C", Formal = "#0072B2", Informal = "#B5500B")
pension_note <- c("Common within status" = "The regression pools pension contributors and noncontributors.",
                  Formal = "Workers in this figure report contributing to a pension.",
                  Informal = "Workers in this figure report no current pension contributions.")
for (group in c(pooled, groups)) {
  counts <- subset(panel_counts, formality == group)
  stopifnot(setequal(counts$status, labels$en))
  n_label <- format(counts$n, big.mark = ",", scientific = FALSE, trim = TRUE)
  panel_titles <- setNames(sprintf("%s (N = %s)", counts$status, n_label), counts$status)
  estimates <- subset(fits, formality == group & is.finite(log_gap))
  # Use the pooled fit's limits for its plot and common limits across the two M2 plots.
  limits <- fits[fits$model %in% unique(estimates$model), ]
  title <- if (group == pooled) "All workers, without a pension contribution control" else paste(group, "workers")
  scale_note <- "Vertical scales vary by status in employment."
  if (group != pooled) scale_note <- paste(scale_note, "For each panel, the scale is the same in both figures.")
  anchor <- unique(estimates["status"])
  anchor$size <- factor("101+", levels = size_levels)
  anchor$log_gap <- 0
  chart <- ggplot(estimates, aes(x = size, y = log_gap)) +
    geom_blank(data = limits, aes(y = lower)) +
    geom_blank(data = limits, aes(y = upper)) +
    geom_hline(yintercept = 0, linetype = "dashed", colour = "grey50", linewidth = .35) +
    geom_errorbar(aes(ymin = lower, ymax = upper),
                  width = .26, linewidth = .43, colour = colors[[group]], na.rm = TRUE) +
    geom_point(aes(shape = check_solo, fill = small), size = 1.2, stroke = .4,
               colour = colors[[group]], na.rm = TRUE) +
    geom_point(data = anchor, shape = 23, size = 2.2, fill = "grey55", colour = "grey35") +
    facet_wrap(~status, ncol = 2, scales = "free_y", axes = "all", drop = FALSE,
               labeller = labeller(status = as_labeller(panel_titles))) +
    scale_x_discrete(limits = size_levels) +
    scale_y_continuous(breaks = scales::breaks_pretty(n = 5)) +
    scale_shape_manual(values = c("FALSE" = 21, "TRUE" = 24), guide = "none") +
    scale_fill_manual(values = c("FALSE" = colors[[group]], "TRUE" = "white"), guide = "none") +
    labs(title = title, x = "Firm size (workers)",
         y = "Difference in log hourly labor income relative to 101+",
         caption = paste(paste("N is the unweighted count across all firm sizes, including 101+.", pension_note[[group]]),
                         scale_note,
                         "Bars show 95% confidence intervals. Diamonds mark 101+. Triangles mark government employees and employers reporting solo work.",
                         "Open symbols mark comparisons with fewer than 30 observations or fewer than 10 clusters at either size.",
                         sep = "\n")) +
    theme_classic(base_size = 11) +
    theme(strip.background = element_blank(), strip.text = element_text(face = "bold"),
          panel.grid.major.y = element_line(colour = "grey92", linewidth = .25),
          panel.spacing.x = grid::unit(.32, "in"), panel.spacing.y = grid::unit(.18, "in"),
          axis.line.y = element_blank(), axis.ticks.y = element_blank(),
          axis.text = element_text(colour = "grey15"),
          axis.text.x = element_text(size = 8.5, angle = 32, hjust = 1),
          plot.caption = element_text(hjust = 0, size = 9, margin = margin(t = 8)),
          plot.caption.position = "plot")
  filename <- if (group == pooled) "status_size_no_formality.pdf" else paste0("m2_coefficients_", tolower(group), ".pdf")
  ggsave(file.path(root, "Paper", "figures", filename),
         chart, device = grDevices::cairo_pdf, width = 8.6, height = 9.25, bg = "white")
}
