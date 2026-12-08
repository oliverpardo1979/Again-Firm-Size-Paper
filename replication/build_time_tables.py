"""Typeset the period comparison and the reportable 2025 employment-group estimates."""
import pandas as pd

from build_primary_input import ROOT, SIZES

DATA = ROOT/'replication/time_output'
SECTIONS = ROOT/'Paper/sections'


def line(values):
    return ' & '.join(values) + r' \\'


def bracket(low, high):
    return rf'\([{low:.1f},\,{high:.1f}]\)'


def pvalue(p):
    return r'\(<0.001\)' if p < .001 else f'{p:.3f}'


def common():
    d = pd.read_csv(DATA/'period_changes.csv').query("group=='Common'")
    test = pd.read_csv(DATA/'joint_tests.csv').query("group=='Common' and test=='all eight sizes'").iloc[0]
    text = [r'\begin{table}[!htbp]', r'\centering\small',
            r'\caption{The common hourly earnings gap relative to 101+ across two periods}',
            r'\label{tab:common-time-periods}', r'\begin{tabular}{lrrrrr}', r'\toprule',
            line(['Firm size',r'2008--2019 (\%)',r'2021--2025 (\%)','Change (pp)',r'95\% CI (pp)',r'\(p\)']),
            r'\midrule']
    for row in d.itertuples():
        text.append(line([row.size.replace('-','--'),f'{row.early:.1f}',f'{row.late:.1f}',
                          f'{row.change_pp:.1f}',bracket(row.low_pp,row.high_pp),pvalue(row.p)]))
    test_p = 'p<0.001' if test.p < .001 else f'p={test.p:.3f}'
    text.extend([r'\bottomrule\end{tabular}',r'\par\smallskip\begin{minipage}{0.96\textwidth}\footnotesize',
                 r'Notes: Both periods use 101+ as the reference. Changes are later minus earlier, in percentage points (pp). '
                 r'Intervals use the delta method with the full covariance across periods. Scores are summed over all years within each economic activity--region cell (559 clusters). '
                 r'Two-sided \(t_{558}\) tests compare log gaps. The joint test of equality across all eight sizes gives '
                 + rf'\(F_{{8,558}}={test.F:.2f}\), \({test_p}\).',r'\end{minipage}',r'\end{table}'])
    return text


def annual_employment():
    pooled = pd.read_csv(DATA/'status_size_2025.csv').set_index(['occupation','size'])
    split = pd.read_csv(DATA/'four_way_2025.csv').set_index(['occupation','size','formal'])
    labels = pd.read_csv(ROOT/'replication/employment_status_labels.csv').set_index('code').en
    heading = line(['Firm size','Formal and informal','Formal','Informal'])
    text = [r'\begingroup\small',r'\setlength{\LTcapwidth}{.94\textwidth}',
            r'\setlength{\LTpre}{.3\baselineskip}\setlength{\LTpost}{.3\baselineskip}',
            r'\begin{longtable}{lrrr}',
            r'\caption{Hourly earnings gaps relative to 101+ by status in employment in 2025 (\%)}'
            r'\label{tab:four-way-2025}\\',
            r'\toprule',heading,r'\midrule\endfirsthead',r'\toprule',heading,r'\midrule\endhead',
            r'\bottomrule\endfoot']
    for code, label in labels.items():
        if not (pooled.loc[code].reportable.any() or split.loc[code].reportable.any()):
            continue
        text.append(r'\multicolumn{4}{l}{\textit{' + label + r'}}\\*')
        for size in SIZES[:-1]:
            cells = [pooled.loc[(code,size),:], split.loc[(code,size,1),:], split.loc[(code,size,0),:]]
            if not any(x.reportable for x in cells):
                continue
            row = [size.replace('-','--')]
            for x in cells:
                row.append(rf'\({x.premium:.1f}\;[{x.ci_low:.1f},\,{x.ci_high:.1f}]\)' if x.reportable else '--')
            text.append(line(row))
        text.append(r'\addlinespace')
    text.extend([r'\end{longtable}',
                 r'\noindent\footnotesize Notes: The first column of estimates pools pension contributors and noncontributors in Equation~(\ref{eq:status-size-year}). '
                 r'The other columns hold contribution status fixed in Equation~(\ref{eq:preferred-dynamics}). '
                 r'The reference group consists of workers in 101+ firms with the same status in employment. Brackets give pointwise 95 percent intervals calculated by transforming the \(t_{558}\) limits of each log gap. '
                 r'Standard errors are clustered by economic activity--region across years. Each size needs at least 30 observations in at least 10 clusters in 2025. '
                 r'Dashes mark insufficient support. The 101+ sample has two domestic workers, twelve employers and three other workers.',
                 r'\endgroup'])
    return text


if __name__ == '__main__':
    for name, content in [('common_time_periods',common()),('four_way_2025',annual_employment())]:
        (SECTIONS/f'{name}_table.tex').write_text('\n'.join(content)+'\n', encoding='utf-8')
