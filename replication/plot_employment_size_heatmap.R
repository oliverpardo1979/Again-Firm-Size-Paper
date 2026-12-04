# Firm size within status in employment and formality in the 2025 estimation sample.
suppressPackageStartupMessages({
  library(dplyr)
  library(ggplot2)
})
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
root <- dirname(dirname(normalizePath(script)))
source_dir <- file.path(root, "replication/status_output")
cells <- read.csv(file.path(source_dir, "cells_by_year.csv")) %>% filter(anio == 2025)
sizes <- c("Solo", "2–3", "4–5", "6–10", "11–19", "20–30", "31–50", "51–100", "101+")
dictionary <- read.csv(file.path(root, "replication/employment_status_labels.csv"))
statuses <- setNames(dictionary$en, dictionary$code)
wrapped <- c("1", "2", "4")
statuses[wrapped] <- sub(" ", "\n", statuses[wrapped], fixed = TRUE)
stopifnot(!anyNA(cells), !anyDuplicated(cells[c("occupation", "formal", "size_id")]),
          setequal(cells$occupation, dictionary$code), all(cells$formal %in% 0:1),
          all(cells$size_id %in% seq_along(sizes)), all(cells$n >= 0), all(cells$workers >= 0),
          all((cells$n > 0) == (cells$workers > 0)))

# workers already contains the sum of FEX_C18/12. Keep only groups with positive totals.
groups <- cells %>% group_by(occupation, formal) %>%
  summarise(workers = sum(workers), .groups = "drop") %>% filter(workers > 0)
order_by_workers <- groups %>% group_by(occupation) %>%
  summarise(total = sum(workers), .groups = "drop") %>% arrange(desc(total)) %>% pull(occupation)
groups <- groups %>% mutate(
  status = factor(statuses[as.character(occupation)], levels = statuses[as.character(order_by_workers)]),
  formality = factor(formal, levels = 0:1, labels = c("Informal", "Formal")),
  worker_label = format(round(workers), big.mark = ",", trim = TRUE))

# The blank survey cells must occupy the same columns as the observed ones.
grid <- merge(groups, data.frame(size_id = seq_along(sizes)), by = NULL)
tiles <- cells %>% select(occupation, formal, size_id, cell_workers = workers) %>%
  right_join(grid, by = c("occupation", "formal", "size_id")) %>%
  mutate(share = 100 * cell_workers / workers,
         share = if_else(is.na(share) | share == 0, NA_real_, share),
         label = case_when(is.na(share) ~ "–", share < 0.1 ~ "<0.1", TRUE ~ sprintf("%.1f", share)),
         ink = case_when(is.na(share) ~ "grey45", share >= 62 ~ "white", TRUE ~ "black"))
row_sums <- tiles %>% group_by(occupation, formal) %>% summarise(pct = sum(share, na.rm = TRUE), .groups = "drop")
population <- read.csv(file.path(source_dir, "income_population.csv"))
stopifnot(all(abs(row_sums$pct - 100) < 1e-10), sum(cells$n) == population$n,
          isTRUE(all.equal(sum(groups$workers), population$workers)))

p <- ggplot(tiles, aes(size_id, formality)) +
  geom_tile(aes(fill = share), width = 1, height = 1, colour = "white", linewidth = .22) +
  geom_text(aes(label = label, colour = ink), family = "serif", size = 2.9) +
  geom_text(data = groups, aes(x = 11.2, y = formality, label = worker_label),
            inherit.aes = FALSE, family = "serif", size = 2.9, hjust = 1) +
  facet_grid(rows = vars(status), scales = "free_y", space = "free_y", switch = "y") +
  scale_x_continuous(position = "top", limits = c(.5, 11.23), breaks = c(seq_along(sizes), 10.55),
                     labels = c(sizes, "Workers"), expand = expansion(0)) +
  scale_y_discrete(expand = expansion(0)) +
  scale_fill_gradient(low = "grey97", high = "grey19", limits = c(0, 100), na.value = "white", guide = "none") +
  scale_colour_identity() +
  theme_void(base_family = "serif", base_size = 9) +
  theme(strip.placement = "outside",
        strip.text.y.left = element_text(angle = 0, hjust = 0, size = 9, lineheight = .92, margin = margin(r = 6)),
        strip.switch.pad.grid = grid::unit(0, "pt"),
        axis.text.y.left = element_text(hjust = 0, size = 8.4, colour = "black", margin = margin(r = 5)),
        axis.text.x.top = element_text(colour = "black", margin = margin(b = 3)),
        axis.line.x.top = element_line(colour = "grey45", linewidth = .3),
        panel.spacing.y = grid::unit(3.4, "pt"), plot.margin = margin(4, 1, 2, 1))

ggsave(file.path(root, "Paper/figures/firm_size_by_status_formality_2025_en.pdf"), p,
       width = 6.5, height = 3.5, device = grDevices::cairo_pdf, bg = "white")
