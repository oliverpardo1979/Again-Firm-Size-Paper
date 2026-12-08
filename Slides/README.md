# Academic presentation

The English presentation has 16 main slides and 12 backup slides in the same PDF. Open
[presentacion_javeriana.pdf](presentacion_javeriana.pdf) for the version to project.
In Overleaf, compile the root file `presentacion_javeriana.tex`. The thank-you
slide follows the conclusions and includes Oliver Pardo's email and QR codes for
the Centro Javeriano de Competitividad and his personal website.

| Slides | Discussion | Suggested time |
| --- | --- | --- |
| 1–2 | Title and contents | ½ min |
| 3–4 | Motivation and preview of results | 2½ min |
| 5–8 | Data, the GEIH sample, employment shares, and observed hourly earnings | 3 min |
| 9–12 | Common gradient, gradients by formality, and results for private-sector employees and own-account workers | 9 min |
| 13–14 | Illustrative reallocation and the Colombia–US productivity comparison | 3 min |
| 15–16 | Conclusions and thank you | 1 min |
| Backup 1–12 | 2025 gradients, the annual common gradient, then equations and results for the seven categories of status in employment | As needed |

The contents slide links to the six main sections. Each substantive slide
uses the section name as its title, with the specific question or finding
underneath when needed. Text-only slides use bullet points.

## Data and interpretation

The main size comparisons use 101+ workers as the reference. M0 interacts firm
size with pension contribution status. M2 interacts size, pension contributions,
and status in employment in one regression. The common-gradient benchmark
also includes the full controls.

Data uses the paper's table of employment shares and mean hourly earnings by
firm size in 2008 and 2025 and its 2025 heatmap of firm size by status in
employment and formality. Slide 8 compares mean hourly earnings across firm
sizes in 2008 and 2025 for formal and informal private-sector employees and
own-account workers. The all-worker comparison is in the optional appendix.
These estimates use GEIH expansion weights and express hourly income in 2025
Colombian pesos. The common-gradient table comes first, followed by the
formality figure. Slide 12 shows the paper's pooled M2 coefficients. The first
backup slide shows the 2025 coefficients from the four-way regression. Both use the layout of
slide 8. Rows identify private-sector employees and own-account workers, and
columns distinguish formal and informal workers. Each panel's N counts survey
responses across all firm sizes, including 101+. The coefficients and pointwise
95% intervals are in log points relative to 101+, on the same scale for each
status in employment across both slides.

The backup in `Slides/status_backup.tex` follows the thank-you slide in every
build. Its second slide shows the common hourly earnings gap between each
firm-size category and 101+ in each survey year. The remaining slides cover
the full equations, pooled gradients for the seven categories
with and without a formality interaction, and the 2025 figure for categories
with sufficient observations. The optional paper appendix also tabulates the
2025 estimates and their pointwise 95% intervals.

The reallocation slide presents four pooled M2 assignments for 2025. Informal
workers take formal jobs at their current firm size, formal workers move to
formal 101+ jobs, informal workers move to informal 101+ jobs, or everyone
works formally in a 101+ firm. Each assignment preserves status in employment.
The 19.7% size-only comparison combines the unrounded gains
in rows two and three, which share the same all-worker income baseline. The
optional paper appendix contains the full scenario table. The OECD comparison
uses GDP per hour at purchasing power parity in 2024 and assumes that output
per hour would rise in proportion to predicted labor income.

## Compiling and updating

From the repository root:

```sh
latexmk -pdf -outdir=build main.tex
python replication/build_presentation_assets.py
Rscript replication/plot_presentation_gradients.R
latexmk -pdf -outdir=build presentacion_javeriana.tex
python replication/validate_presentation.py --render
cp build/presentacion_javeriana.pdf Slides/presentacion_javeriana.pdf
```

The optional appendix includes all figures and tables from the current paper,
including the formal and informal coefficients for all seven categories of status in employment. To append it in Overleaf, uncomment the definition of
`\showpaperappendix` near the end of `presentacion_javeriana.tex`. From the
command line, compile a separate copy with:

```sh
latexmk -pdf -usepretex -pretex='\def\showpaperappendix{1}' -jobname=presentacion_con_anexo -outdir=build/talk-backup presentacion_javeriana.tex
```

The exporter reads the current manuscript, its compiled labels and the saved
income results. It copies the manuscript equations, using `τ` as the survey-year
index in the annual common-gradient equation. To show that equation and its figure in the main talk,
uncomment the marked block in `Slides/main_results.tex`. The validator checks the projected
figures, their panel counts and the PDF contents links when run with
`--render`. All TeX inputs needed by Overleaf are committed. The older
manual backup files are retained as sources for earlier versions of the talk.
