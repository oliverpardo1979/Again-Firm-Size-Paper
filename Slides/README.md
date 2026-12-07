# Academic presentation

The English presentation has 15 slides for a 20-minute talk. Open
[presentacion_javeriana.pdf](presentacion_javeriana.pdf) for the version to project.
In Overleaf, compile the root file `presentacion_javeriana.tex`. The final slide
contains the conclusions and can stay on screen for questions.

| Slides | Discussion | Time |
| --- | --- | --- |
| 1–3 | Motivation, Eslava and Meléndez, and preview of results | 3 min |
| 4–6 | GEIH sample, the three classifications, and the three wage specifications | 4 min |
| 7–9 | Common size gap, interaction with formality, and triple interaction | 5 min |
| 10–11 | Earlier Colombian evidence and the international elasticity benchmark | 2½ min |
| 12–14 | Reallocation to 101+ in 2025 and the Colombia–US productivity comparison | 4½ min |
| 15 | Conclusions | 1 min |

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
