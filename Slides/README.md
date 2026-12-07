# Academic presentation

The English presentation has 16 slides for a 20-minute talk, including the title and contents. Open
[presentacion_javeriana.pdf](presentacion_javeriana.pdf) for the version to project.
In Overleaf, compile the root file `presentacion_javeriana.tex`. The final slide
contains the conclusions and can stay on screen for questions.

| Slides | Discussion | Time |
| --- | --- | --- |
| 1–2 | Title and contents | ½ min |
| 3 | Motivation | 1½ min |
| 4 | Review of Results | 1 min |
| 5–7 | Methodology, including the GEIH sample and the three wage specifications | 4 min |
| 8–12 | Results on wage gaps and comparison with the literature | 7½ min |
| 13–15 | Results on reallocation and the Colombia–US productivity gap | 4½ min |
| 16 | Conclusions | 1 min |

The contents slide links to the five main sections. Each substantive slide
uses the section name as its title, with the specific question or finding
underneath when needed. Text-only slides use bullet points.

## Data and interpretation

The main size comparisons use 101+ workers as the reference. M0 interacts firm
size with pension contribution status. M2 interacts size, pension contributions,
and status in employment in one regression. The common-gradient benchmark
also includes the full controls.

The reallocation slide uses the pooled M2 estimates and the survey weights
for the 2025 population. Its size-only row combines the formal-to-formal 101+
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
income results. All TeX inputs needed by Overleaf are committed. The older
manual backup files are retained as sources for earlier versions of the talk.
