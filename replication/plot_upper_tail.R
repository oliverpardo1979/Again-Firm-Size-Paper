# M2 hourly income in firms with 101–200 workers relative to 201+.
library(ggplot2)
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
root <- dirname(dirname(normalizePath(script)))
results <- read.csv(file.path(root, "replication/upper_tail_output/pooled_contrasts.csv"))
rows <- subset(results, classification == "detailed" & model == "M2" & size == "101-200" &
                 reference == "201+" & clustering == "Sector-department" & reportable)
stopifnot(nrow(rows) > 0, !anyDuplicated(rows[c("occupation", "formality")]),
          all(is.finite(rows$ci_low) & is.finite(rows$ci_high)),
          all(rows$ci_low <= rows$premium & rows$premium <= rows$ci_high))

statuses <- c("Private-sector employees", "Government employees", "Domestic workers",
              "Own-account workers", "Employers", "Unpaid family workers",
              "Unpaid workers in other households", "Day laborers", "Other workers")
included <- rev(sort(unique(rows$occupation)))
rows$row <- match(rows$occupation, included) + ifelse(rows$formality == "Formal", .12, -.12)
rows$formality <- factor(rows$formality, levels = c("Formal", "Informal"))
p <- ggplot(rows, aes(premium, row, colour = formality, shape = formality)) +
  geom_vline(xintercept = 0, linetype = "dashed", colour = "grey45", linewidth = .45) +
  geom_segment(aes(x = ci_low, xend = ci_high, yend = row), linewidth = .72) +
  geom_point(size = 2.8) +
  scale_x_continuous(breaks = scales::breaks_width(10)) +
  scale_y_continuous(breaks = seq_along(included), labels = statuses[included],
                     expand = expansion(add = .45)) +
  scale_colour_manual(values = c(Formal = "#0072B2", Informal = "#D55E00")) +
  scale_shape_manual(values = c(Formal = 16, Informal = 17)) +
  labs(x = "Hourly income in firms with 101–200 workers relative to 201+ (%)",
       y = NULL, colour = NULL, shape = NULL) +
  theme_classic(base_size = 12) +
  theme(legend.position = "bottom", legend.margin = margin(t = 0),
        panel.grid.major.y = element_line(colour = "grey91", linewidth = .35),
        axis.line.y = element_blank(), axis.ticks.y = element_blank(),
        axis.text = element_text(colour = "grey15"),
        axis.title.x = element_text(margin = margin(t = 7)))
ggsave(file.path(root, "Paper/figures/upper_tail_101_200_vs_201_en.pdf"),
       p, width = 8, height = 1.6 + .47 * length(included),
       device = grDevices::cairo_pdf, bg = "white")
