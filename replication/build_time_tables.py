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


def four_way():
    d = pd.read_csv(DATA/'four_way_2025.csv').set_index(['occupation','size','formal'])
    labels = pd.read_csv(ROOT/'replication/employment_status_labels.csv').set_index('code').en
    heading = line(['Firm size',r'Formal (\%)',r'95\% CI',r'Informal (\%)',r'95\% CI'])
    text = [r'\begingroup\small',r'\begin{longtable}{lrrrr}',
            r'\caption{Hourly earnings gaps relative to 101+ within employment groups in 2025}'
            r'\label{tab:four-way-2025}\\',
            r'\toprule',heading,r'\midrule\endfirsthead',r'\toprule',heading,r'\midrule\endhead',
            r'\bottomrule\endfoot']
    for code, label in labels.items():
        group = d.loc[code]
        if not group.reportable.any():
            continue
        text.append(r'\multicolumn{5}{l}{\textit{' + label + r'}}\\*')
        for size in SIZES[:-1]:
            pair = group.loc[size]
            if not pair.reportable.any():
                continue
            row = [size.replace('-','--')]
            for formal in [1,0]:
                x = pair.loc[formal]
                row.extend([f'{x.premium:.1f}',bracket(x.ci_low,x.ci_high)] if x.reportable else ['--','--'])
            text.append(line(row))
        text.append(r'\addlinespace')
    text.extend([r'\end{longtable}',
                 r'\noindent\footnotesize Notes: Gaps compare each size with 101+ in the same employment category and formality group in 2025. '
                 r'Gaps and pointwise 95 percent interval endpoints apply \(100[\exp(x)-1]\) to the log contrast and its \(t_{558}\) limits from the joint year-interacted fit. '
                 r'The covariance clusters observations in the same economic activity and region across years. Each reported pair of sizes has at least 30 observations in at least 10 clusters at each size in 2025. '
                 r'Solo comparisons for government employees and employers follow the exclusion used in Table~\ref{tab:status-premiums}. '
                 r'No comparison meets the reporting criteria for domestic workers, employers or other workers. Dashes indicate insufficient support.',
                 r'\endgroup'])
    return text


if __name__ == '__main__':
    for name, content in [('common_time_periods',common()),('four_way_2025',four_way())]:
        (SECTIONS/f'{name}_table.tex').write_text('\n'.join(content)+'\n', encoding='utf-8')
