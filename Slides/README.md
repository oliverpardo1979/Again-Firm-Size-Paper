# Academic presentation

The English presentation has 32 slides, including the title and contents. Open
[presentacion_javeriana.pdf](presentacion_javeriana.pdf) for the version to project.
In Overleaf, compile the root file `presentacion_javeriana.tex`. The final slide
contains the conclusions and can stay on screen for questions.

| Slides | Discussion | Suggested time |
| --- | --- | --- |
| 1–2 | Title and contents | ½ min |
| 3–4 | Motivation and preview of results | 2½ min |
| 5–8 | Data, the GEIH sample, employment shares, and observed hourly earnings | 3 min |
| 9–14 | Pooled size gradients and their extensions with survey year | 5½ min |
| 15–18 | Common and formality-specific gradients and literature comparisons | 4 min |
| 19–25 | The solo earnings gap and size coefficients by employment category and formality | 5½ min |
| 26–28 | Evolution of the common gradient and 2025 size gaps by employment category, pooling and separating formal and informal workers | 3 min |
| 29–31 | Illustrative reallocation and the Colombia–US productivity comparison | 3 min |
| 32 | Conclusions | 1 min |

The contents slide links to the six main sections. Each substantive slide
uses the section name as its title, with the specific question or finding
underneath when needed. Text-only slides use bullet points.

## Data and interpretation

The main size comparisons use 101+ workers as the reference. M0 interacts firm
size with pension contribution status. M2 interacts size, pension contributions,
and status in employment in one regression. The common-gradient benchmark
also includes the full controls.

Data uses the paper's table of employment shares and mean hourly earnings by
firm size in 2008 and 2025, its figure of hourly earnings by size and formality,
and its 2025 heatmap of firm size by employment category and formality.
These estimates use GEIH expansion weights and express hourly income in 2025
Colombian pesos. Results then shows the common-gradient regression table,
the formality figure, the elasticity table, and the solo panel of the
status-in-employment table. The next figure shows the size coefficients before
adjusting for pension contributions. The following two give the formal and
informal estimates from M2. Each figure spans two slides. The first slide shows
private employees, government employees, domestic workers, and own-account
workers. The second shows employers, day laborers, and other workers.

The 2025 employment-category figure pools pension contributors and
noncontributors in one year-by-status-by-size regression. The adjacent
four-way figure separates them. The appendix table places the two models'
2025 estimates and pointwise 95% intervals side by side.

The reallocation slide presents the paper's full 2025 scenario table. The
19.7% size-only comparison below it combines the formal-to-formal 101+
and informal-to-informal 101+ assignments. These groups are disjoint and both
gains use the same baseline income for all workers. The joint assignment to
formal 101+ jobs comes directly from its own scenario. The OECD comparison
uses GDP per hour at purchasing power parity in 2024 and assumes that output
per hour would rise in proportion to predicted labor income.

## Compiling and updating

From the repository root:

```sh
latexmk -pdf -outdir=build main.tex
python replication/build_presentation_assets.py
latexmk -pdf -outdir=build presentacion_javeriana.tex
python replication/validate_presentation.py --render
cp build/presentacion_javeriana.pdf Slides/presentacion_javeriana.pdf
```

The optional appendix includes all figures and tables from the current paper,
including the formal and informal coefficients for all seven employment
categories. To append it in Overleaf, uncomment the definition of
`\showpaperappendix` near the end of `presentacion_javeriana.tex`. From the
command line, compile a separate copy with:

```sh
latexmk -pdf -usepretex -pretex='\def\showpaperappendix{1}' -jobname=presentacion_con_anexo -outdir=build/talk-backup presentacion_javeriana.tex
```

The exporter reads the current manuscript, its compiled labels and the saved
income results. For the displayed equations, it copies the mathematical
expressions directly from the manuscript. The validator checks the projected
figure crops, their survey counts and the PDF contents links when run with
`--render`. All TeX inputs needed by Overleaf are committed. The older
manual backup files are retained as sources for earlier versions of the talk.
