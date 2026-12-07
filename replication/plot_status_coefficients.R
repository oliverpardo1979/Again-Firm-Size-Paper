# Plot the within-status, within-formality size contrasts from the pooled M2 fit.
suppressPackageStartupMessages(library(ggplot2))
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
root <- dirname(dirname(normalizePath(script)))
input <- file.path(root, "replication")
labels <- read.csv(file.path(input, "employment_status_labels.csv"))
fits <- read.csv(file.path(input, "status_output", "contrasts.csv"))
fits <- subset(fits, model == "M2" & reference == "101+" & clustering == "Sector-department")
sizes <- c("Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100")
groups <- c("Formal", "Informal")
stopifnot(all(table(factor(fits$occupation, levels = labels$code),
                    factor(fits$size, levels = sizes),
                    factor(fits$formality, levels = groups)) == 1))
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
ylim <- range(c(0, fits$lower, fits$upper), finite = TRUE)
colors <- c(Formal = "#0072B2", Informal = "#B5500B")
for (group in groups) {
  estimates <- subset(fits, formality == group & is.finite(log_gap))
  anchor <- unique(estimates["status"])
  anchor$size <- factor("101+", levels = size_levels)
  anchor$log_gap <- 0
  chart <- ggplot(estimates, aes(x = size, y = log_gap)) +
    geom_hline(yintercept = 0, linetype = "dashed", colour = "grey50", linewidth = .35) +
    geom_errorbar(aes(ymin = lower, ymax = upper),
                  width = .17, linewidth = .43, colour = colors[[group]], na.rm = TRUE) +
    geom_point(aes(shape = check_solo, fill = small), size = 2, stroke = .65,
               colour = colors[[group]], na.rm = TRUE) +
    geom_point(data = anchor, shape = 23, size = 2.2, fill = "grey55", colour = "grey35") +
    facet_wrap(~status, ncol = 2, axes = "all_x", drop = FALSE) +
    scale_x_discrete(limits = size_levels) +
    scale_y_continuous(limits = ylim, breaks = scales::breaks_width(.5)) +
    scale_shape_manual(values = c("FALSE" = 21, "TRUE" = 24), guide = "none") +
    scale_fill_manual(values = c("FALSE" = colors[[group]], "TRUE" = "white"), guide = "none") +
    labs(title = paste(group, "workers"), x = "Firm size (workers)",
         y = "Difference in log hourly labor income relative to 101+",
         caption = paste("Bars show 95% confidence intervals. Diamonds mark the reference group.",
                         "Open symbols mark comparisons with fewer than 30 observations\nor fewer than 10 clusters at either size. Triangles mark government employees and employers reporting solo work.")) +
    theme_classic(base_size = 11) +
    theme(strip.background = element_blank(), strip.text = element_text(face = "bold"),
          panel.grid.major.y = element_line(colour = "grey92", linewidth = .25),
          panel.spacing.x = grid::unit(.32, "in"), panel.spacing.y = grid::unit(.18, "in"),
          axis.line.y = element_blank(), axis.ticks.y = element_blank(),
          axis.text = element_text(colour = "grey15"),
          axis.text.x = element_text(size = 8.5, angle = 32, hjust = 1),
          plot.caption = element_text(hjust = 0, size = 9, margin = margin(t = 8)),
          plot.caption.position = "plot")
  ggsave(file.path(root, "Paper", "figures", paste0("m2_coefficients_", tolower(group), ".pdf")),
         chart, device = grDevices::cairo_pdf, width = 8.6, height = 9.1, bg = "white")
}
