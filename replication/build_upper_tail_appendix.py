"""Typeset the upper-tail appendix from the long- and short-period regression outputs."""

import csv
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECENT = ROOT / 'replication/upper_tail_output'
FULL = ROOT / 'replication/status_output'
SECTIONS = ROOT / 'Paper/sections'
CLUSTER = 'Sector-department'
SIZES = ('Solo', '2-3', '4-5', '6-10', '11-19', '20-30', '31-50', '51-100', '101-200')
STATUS = {
    1: 'Private-sector employees', 2: 'Government employees', 3: 'Domestic workers',
    4: 'Own-account workers', 5: 'Employers', 6: 'Unpaid family workers',
    7: 'Unpaid workers in other households', 8: 'Day laborers', 9: 'Other workers',
}
FORMALITIES = ('Formal', 'Informal')
SMALL_FIRM = 'informal_own_to_formal_private_2_3'
SCENARIOS = {
    'formalize_same_size': 'Formalize at current size',
    'formal_to_top': 'Formal to formal top size',
    'informal_to_top': 'Informal to informal top size',
    'all_to_top_same_formality': 'All to top size, same formality',
    'combined_formal_top': 'All to formal top size',
    SMALL_FIRM: r'\shortstack[l]{Informal own-account to formal\\private employee, 2--3 workers}',
}


def read(directory, name):
    with (directory / f'{name}.csv').open(encoding='utf-8-sig', newline='') as file:
        return list(csv.DictReader(file))


def index(rows, *fields):
    result = {}
    for row in rows:
        key = tuple(row[field] for field in fields)
        if key in result:
            raise ValueError(f'Duplicate key {key} for {fields}')
        result[key] = row
    return result


def reported(row):
    if not row or row['premium'] in ('', 'NA', 'NaN'):
        return False
    if 'reportable' in row:
        return row['reportable'].lower() in ('true', '1')
    # Historical M0 aggregates all employment categories within each formality group.
    if row['model'] == 'M0':
        return True
    return (min(int(row['n_origin']), int(row['n_destination'])) >= 30
            and min(int(row['clusters_origin']), int(row['clusters_destination'])) >= 10
            and not (row['size'] == 'Solo' and row['occupation'] in ('2', '5')))


def number(value):
    x = float(value)
    if not math.isfinite(x):
        raise ValueError(f'Expected finite estimate, found {value}')
    return f'{x:.1f}' if abs(x) >= .05 else '0.0'


def interval(row, point='premium', low='ci_low', high='ci_high'):
    estimate, lower, upper = [float(row[k]) for k in (point, low, high)]
    if not lower <= estimate <= upper:
        raise ValueError(f'Invalid interval: {lower}, {estimate}, {upper}')
    return rf'\({number(estimate)}\;[{number(lower)},{number(upper)}]\)'


def contrast(row):
    return interval(row) if reported(row) else '--'


def line(values, end=r'\\'):
    return ' & '.join(values) + ' ' + end


def panel(title, columns):
    return rf'\addlinespace[.3em]\multicolumn{{{columns}}}{{l}}{{\textit{{{title}}}}}\\*'


def table(label, caption, spec, header, rows, notes, placement='!htbp'):
    return '\n'.join([rf'\begin{{table}}[{placement}]', r'\centering\footnotesize',
        rf'\caption{{{caption}}}\label{{tab:upper-tail-{label}}}',
        r'\setlength{\tabcolsep}{3.5pt}', rf'\begin{{tabular}}{{{spec}}}',
        r'\toprule', *header, r'\midrule', *rows, r'\bottomrule', r'\end{tabular}',
        r'\par\vspace{0.3em}\begin{minipage}{0.97\textwidth}\footnotesize',
        'Notes: ' + notes, r'\end{minipage}', r'\end{table}', ''])


def period_table(old, recent, stats):
    rows = []
    for title, occ, groups in (
        ('All employment categories', 0, [('M0', f) for f in FORMALITIES]),
        (STATUS[1], 1, [('M1', 'Common within status'), ('M2', 'Formal'), ('M2', 'Informal')]),
        (STATUS[4], 4, [('M1', 'Common within status'), ('M2', 'Formal'), ('M2', 'Informal')]),
    ):
        rows.append(panel(title, 5))
        for model, formality in groups:
            name = 'M1, both groups' if model == 'M1' else f'{model}, {formality.lower()}'
            cells = []
            for size in ('Solo', '11-19'):
                key = (model, str(occ), formality, '101+', size, CLUSTER)
                cells.extend([contrast(old.get(key)), contrast(recent.get(('collapsed', *key)))])
            rows.append(line([name, *cells]))
    n_full = int(index(read(FULL, 'model_statistics'), 'model')[('M2',)]['n'])
    n_recent = int(stats[('collapsed', 'M2')]['n'])
    return table('period', 'Earnings relative to 101+ across estimation periods (\\%)', 'lrrrr', [
        line(['', r'\multicolumn{2}{c}{Solo}', r'\multicolumn{2}{c}{11--19 workers}']),
        r'\cmidrule(lr){2-3}\cmidrule(lr){4-5}',
        line(['Model and group', '2008--25', '2021--25', '2008--25', '2021--25'])], rows,
        f'The two periods use the same nine firm-size categories, the same 101+ reference, and {n_full:,} and {n_recent:,} observations, respectively. The longer sample omits 2020. '
        r'Entries are percentage differences in real hourly labor income, with 95 percent sector-department-clustered confidence intervals in brackets. The formal and informal rows compare workers within the same formality group. M1 imposes a common size profile within each employment category. The two estimation periods overlap.')


def support_table(cells, tests, size_sample):
    rows = []
    empty = []
    for occ, name in STATUS.items():
        counts = []
        n_records = 0
        for size in ('101-200', '201+'):
            for formal in ('1', '0'):
                c = cells[('detailed', str(occ), formal, size)]
                n_records += int(c['n'])
                counts.append(f"{int(c['n']):,}/{int(c['clusters_sd']):,}")
        if not n_records:
            empty.append(name.lower())
            continue
        test = tests.get(('detailed', 'M2', str(occ), '101-200', '201+', CLUSTER))
        p = '--'
        if test and test['reportable'].lower() in ('true', '1'):
            p = r'\(<0.001\)' if float(test['p']) < .001 else f"{float(test['p']):.3f}"
        top = [r for r in size_sample if r['year'] == '2025' and int(float(r['occupation'])) == occ
               and r['size'] in ('9', '10')]
        total = sum(float(r['workers']) for r in top)
        share = number(100 * sum(float(r['workers']) for r in top if r['size'] == '10') / total) if total else '--'
        rows.append(line([name, *counts, p, share]))
    return table('support', 'Observations and clusters in the two largest size categories, 2021--2025', 'lrrrrrr', [
        line(['', r'\multicolumn{2}{c}{101--200 workers}', r'\multicolumn{2}{c}{201+ workers}', '', '']),
        r'\cmidrule(lr){2-3}\cmidrule(lr){4-5}',
        line(['Status in employment', 'Formal', 'Informal', 'Formal', 'Informal', r'\(p_{F-I}\)', r'\shortstack{201+ share\\in 2025 (\%)}'])], rows,
        r'Counts are observations/distinct sector-department clusters. The \(p\)-value tests equality of formal and informal M2 log-wage gaps using sector-department clustering and the support conditions of Table~\ref{tab:upper-tail-profiles}. The share is the GEIH-weighted percentage of 101+ workers in 201+ in 2025 within each employment category. Dashes mark unavailable estimates. '
        + ('Rows with no observations in either size are omitted (' + ' and '.join(empty) + ').' if empty else ''))


def profiles_table(recent):
    rows = [panel('Common profile across employment categories (M0)', 4)]
    for size in SIZES:
        result = [contrast(recent.get(('detailed', 'M0', '0', f, '201+', size, CLUSTER))) for f in FORMALITIES]
        rows.append(line([size.replace('-', '--'), '--', *result]))
    excluded = []
    for occ, name in STATUS.items():
        details = []
        for size in SIZES:
            result = [contrast(recent.get(('detailed', model, str(occ), f, '201+', size, CLUSTER)))
                      for model, f in [('M1', 'Common within status'), ('M2', 'Formal'), ('M2', 'Informal')]]
            if result != ['--'] * 3:
                details.append(line([size.replace('-', '--'), *result]))
        if details:
            rows.extend([panel(name, 4), *details])
        else:
            excluded.append(name.lower())
    absent = ', '.join(excluded[:-1]) + ', or ' + excluded[-1] if len(excluded) > 1 else ''.join(excluded)
    if absent:
        absent = ' No size comparison meets the reporting conditions for ' + absent + '.'
    caption = r'\caption{Pooled earnings profiles relative to 201+, 2021--2025 (\%)}\label{tab:upper-tail-profiles}\\'
    head = line(['Firm size', 'M1', 'Formal', 'Informal'])
    notes = (r'The last two columns report M0 in the first panel and M2 in employment panels. Brackets are 95 percent sector-department-clustered intervals. '
             r'Each endpoint requires 30 observations and 10 clusters, counting both formality groups together in M1. As in Table~\ref{tab:status-premiums}, solo comparisons for government employees and employers are omitted. Rows with no reportable comparison are omitted.' + absent)
    return '\n'.join([r'\begingroup\footnotesize\setlength{\tabcolsep}{4pt}', r'\begin{longtable}{lrrr}', caption,
                      r'\toprule', head, r'\midrule\endfirsthead',
                      r'\multicolumn{4}{c}{Table \thetable\ (continued)}\\', r'\toprule', head, r'\midrule\endhead',
                      r'\bottomrule\endfoot', r'\bottomrule',
                      r'\multicolumn{4}{@{}p{0.94\textwidth}@{}}{Notes: '+notes+r'}\\\endlastfoot',
                      *rows, r'\end{longtable}\endgroup', ''])


def dynamic_table(annual, changes):
    rows = []
    groups = [('1', '1'), ('1', '0'), ('4', '1'), ('4', '0')]
    panels = [
        ('split', True, '101--200 relative to 201+ in both employment categories', range(2021, 2026)),
        ('split', False, '11--19 (private employees) or solo (own-account workers) relative to 201+', range(2021, 2026)),
        ('collapsed', False, 'The same 11--19 and solo comparisons relative to 101+', (2021, 2025)),
    ]
    for specification, upper_only, title, years in panels:
        rows.append(panel(title, 5))
        ref = '201+' if specification == 'split' else '101+'
        keys = [(specification, occ, formal, ref, '101-200' if upper_only else ('11-19' if occ == '1' else 'Solo'), CLUSTER)
                for occ, formal in groups]
        for year in years:
            rows.append(line([str(year), *[contrast(annual.get((str(year), *key))) for key in keys]]))
        rows.append(line(['2025/2021 change', *[contrast(changes.get(key)) for key in keys]]))
    return table('dynamics', 'Annual M2 earnings gaps and the change from 2021 to 2025 (\\%)', 'lrrrr', [
        line(['', r'\multicolumn{2}{c}{Private-sector employees}', r'\multicolumn{2}{c}{Own-account workers}']),
        r'\cmidrule(lr){2-3}\cmidrule(lr){4-5}', line(['', 'Formal', 'Informal', 'Formal', 'Informal'])], rows,
        r'Each annual estimate compares earnings with the reference in the same year, employment category and formality group. The change row reports the percentage change in that earnings ratio, \(100[\exp(\widehat\delta_{2025}-\widehat\delta_{2021})-1]\), from a joint fit allowing coefficients to differ by year. Brackets give 95 percent sector-department-clustered intervals. Each size must have at least 30 observations in at least 10 clusters in the year shown and in both years for a change. A dash marks insufficient support. Replication files supply all five annual estimates in the last panel and endpoint tests under four clustering procedures.', placement='!ht')


def scenarios_table(data, small_firm_support):
    rows = []
    local_label = r'\quad\textit{Local destination observed}'
    assignments = [(sc, name, small_firm_support if sc == SMALL_FIRM else 'unrestricted')
                   for sc, name in SCENARIOS.items()]
    assignments.append((SMALL_FIRM, local_label, 'both_present_2025'))
    for cls, label in [('collapsed', 'Top category of 101+ workers'), ('detailed', 'Top category of 201+ workers')]:
        rows.append(panel(label, 6))
        for scenario, name, rule in assignments:
            base = data[(cls, scenario, rule, 'predicted')]
            obs = data[(cls, scenario, rule, 'observed')]
            additional = ['--', '--'] if scenario == SMALL_FIRM else [
                number(data[(cls, scenario, screen, 'predicted')]['gain_all_pct'])
                for screen in ('pooled_n30', 'target_n30')]
            rows.append(line([name, number(base['effective_movers_share_pct']), interval(base, 'gain_all_pct','ci_low_pct','ci_high_pct'), *additional, number(obs['gain_all_pct'])]))
    return table('scenarios', 'Illustrative income changes in 2025 using the 2021--2025 M2 estimates (\\%)', 'lrrrrr', [
        line(['', '', r'\multicolumn{3}{c}{Predicted baseline income}', r'\shortstack{Observed}']),
        r'\cmidrule(lr){3-5}',
        line(['Assignment', 'Movers', 'All', r'\shortstack{Pooled\\\(n\geq30\)}', r'\shortstack{2025\\\(n\geq30\)}','baseline'])], rows,
        r'Both panels use the same 2025 workers, hours, and expansion weights. Movers gives the share of workers reassigned and All gives the change in total predicted weekly income. The last column uses observed baseline earnings. For size and formalization assignments, the two count columns require 30 observations of the destination job in the same sector and department over the indicated period. The small-firm assignment includes all informal own-account workers. Its indented row requires at least one destination employee in the same sector and department in 2025. Brackets give 95 percent delta-method intervals clustered by sector-department, conditional on baseline earnings, hours, weights, and assignments.')


def main():
    keys = ('model', 'occupation', 'formality', 'reference', 'size', 'clustering')
    old = index(read(FULL, 'contrasts'), *keys)
    recent = index(read(RECENT, 'pooled_contrasts'), 'classification', *keys)
    support = index(read(FULL, 'income_support'), 'scenario')
    dynamic_keys = ('specification', 'occupation', 'formal', 'reference', 'size', 'clustering')
    tables = {
        'period': period_table(old, recent, index(read(RECENT, 'pooled_statistics'), 'classification', 'model')),
        'support': support_table(index(read(RECENT, 'pooled_cells'), 'classification', 'occupation', 'formal', 'size'),
                                 index(read(RECENT, 'pooled_formality_tests'), 'classification', 'model', 'occupation', 'size', 'reference', 'clustering'),
                                 read(RECENT, 'sample_size_cells')),
        'profiles': profiles_table(recent),
        'dynamics': dynamic_table(index(read(RECENT, 'annual_profiles'), 'year', *dynamic_keys),
                                  index(read(RECENT, 'dynamic_endpoint_changes'), *dynamic_keys)),
        'scenarios': scenarios_table(index(read(RECENT, 'scenario_results'), 'classification', 'scenario', 'rule', 'method'),
                                     support[(SMALL_FIRM,)]['reported_support']),
    }
    for name, contents in tables.items():
        (SECTIONS / f'upper_tail_{name}_table.tex').write_text(contents, encoding='utf-8')


if __name__ == '__main__':
    main()
