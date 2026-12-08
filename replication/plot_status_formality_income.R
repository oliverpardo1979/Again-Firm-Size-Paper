# Mean hourly labor income by size within the two largest categories of status in employment.
script <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
root <- dirname(dirname(normalizePath(script)))
.libPaths(c(file.path(dirname(root), "CJC-Monitor/.Rlib"), .libPaths()))
suppressPackageStartupMessages({ library(ggplot2); library(scales) })

cells <- read.csv(file.path(root, "Paper/tables/descriptive_wage_by_status_formality_year_size.csv"))
sizes <- c("Solo", "2-3", "4-5", "6-10", "11-19", "20-30", "31-50", "51-100", "101+")
statuses <- c("Private-sector employees", "Own-account workers")
cells$size <- factor(cells$tamano_empresa, levels = sizes)
cells$status <- factor(cells$status, levels = statuses)
cells$year <- factor(cells$anio, levels = c(2008, 2025))
cells$formality <- factor(cells$formal_worker, levels = c(1, 0), labels = c("Formal", "Informal"))
stopifnot(all(table(cells$status, cells$formality, cells$year, cells$size) == 1L),
          all(is.finite(cells$mean_income) == (cells$observations >= 30L)))
solo_n <- with(cells, observations[anio == 2008 & status == statuses[1] & formal_worker == 1 & size == "Solo"])
upper <- 5000 * ceiling(max(cells$mean_income, na.rm = TRUE) / 5000)
colors <- c("2008" = "#D55E00", "2025" = "#0072B2")

for (lang in c("en", "es")) {
  es <- lang == "es"
  row_labels <- if (es) c("Asalariados del\nsector privado", "Trabajadores por\ncuenta propia") else
    c("Private-sector\nemployees", "Own-account\nworkers")
  col_labels <- if (es) c("Formales", "Informales") else c("Formal", "Informal")
  share_title <- if (es) "Porcentaje del empleo en cada panel y año" else "Employment share within panel and year"
  note <- if (es) {
    sprintf("Los promedios usan los factores de expansión de la GEIH y requieren al menos 30 observaciones.\nEn 2008, %d asalariados formales del sector privado declararon trabajar solos.", solo_n)
  } else {
    sprintf("Means use GEIH expansion weights and require at least 30 observations.\nIn 2008, %d formal private-sector employees reported working alone.", solo_n)
  }
  chart <- ggplot(cells, aes(size, mean_income, group = year, colour = year)) +
    geom_line(aes(linetype = year), linewidth = .62, na.rm = TRUE) +
    geom_point(aes(size = worker_share, fill = year), shape = 21, stroke = .62, na.rm = TRUE) +
    facet_grid(rows = vars(status), cols = vars(formality), switch = "y",
               labeller = labeller(status = setNames(row_labels, statuses),
                                   formality = setNames(col_labels, levels(cells$formality)))) +
    scale_colour_manual(NULL, values = colors) +
    scale_fill_manual(NULL, values = c("2008" = "white", "2025" = colors[["2025"]])) +
    scale_linetype_manual(NULL, values = c("2008" = "dashed", "2025" = "solid")) +
    scale_size_area(name = share_title, limits = c(0, 1), max_size = 7.1,
                    breaks = c(.1, .4, .8), labels = label_percent()) +
    scale_x_discrete(labels = function(x) sub("-", "–", x), expand = expansion(add = .45)) +
    scale_y_continuous(limits = c(0, upper), breaks = seq(0, upper, 5000),
                       labels = label_number(accuracy = 1, big.mark = if (es) "." else ",",
                                             decimal.mark = if (es) "," else "."),
                       expand = expansion(mult = c(0, .035))) +
    labs(x = if (es) "Tamaño de empresa (trabajadores)" else "Firm size (workers)",
         y = if (es) "Ingreso laboral promedio por hora (pesos de 2025)" else "Mean hourly labor income (2025 COP)",
         caption = note) +
    guides(colour = guide_legend(order = 1, override.aes = list(size = 3)),
           linetype = guide_legend(order = 1), fill = guide_legend(order = 1),
           size = guide_legend(order = 2, override.aes = list(colour = "grey25", fill = "white", linetype = 0))) +
    theme_classic(base_size = 12) +
    theme(panel.grid.major.y = element_line(colour = "grey90", linewidth = .3),
          axis.line.y = element_blank(), axis.ticks.y = element_blank(),
          axis.text = element_text(colour = "grey15"), axis.text.x = element_text(size = 10, angle = 30, hjust = 1),
          axis.title.y = element_text(margin = margin(r = 7)), axis.title.x = element_text(margin = margin(t = 8)),
          strip.background = element_blank(), strip.placement = "outside",
          strip.text = element_text(face = "bold", size = 12), strip.text.y.left = element_text(angle = 0, hjust = 0),
          panel.spacing.x = grid::unit(.32, "in"), panel.spacing.y = grid::unit(.1, "in"),
          legend.position = "bottom", legend.box = "horizontal", legend.box.just = "left",
          legend.text = element_text(size = 10), legend.title = element_text(size = 10),
          legend.key.width = grid::unit(18, "pt"), legend.spacing.x = grid::unit(16, "pt"),
          legend.margin = margin(2, 3, 2, 3), legend.box.margin = margin(t = 3),
          plot.caption.position = "plot", plot.caption = element_text(hjust = 0, size = 9.2, colour = "grey28",
                                                                     margin = margin(t = 3)),
          plot.margin = margin(5, 14, 8, 10))
  ggsave(file.path(root, "Paper/figures", paste0("income_by_size_status_formality_", lang, ".pdf")),
         chart, device = grDevices::cairo_pdf, width = 10.8, height = 6, bg = "white")
}
