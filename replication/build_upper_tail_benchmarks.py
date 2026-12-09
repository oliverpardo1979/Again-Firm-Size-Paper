"""Validate M0 against the pooled estimator and typeset the five-year benchmarks."""
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'replication/upper_tail_output'
SEC = ROOT / 'Paper/sections'


def read(name):
    with (OUT / (name + '.csv')).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def select(rows, **keys):
    matches = [row for row in rows if all(row[key] == str(value) for key, value in keys.items())]
    if len(matches) != 1:
        raise ValueError(f'Expected one row for {keys}, found {len(matches)}')
    return matches[0]


def percent(log_gap):
    return 100 * math.expm1(float(log_gap))


def pvalue(x):
    return '$<0.001$' if float(x) < .001 else f'{float(x):.3f}'


def compare(gaps, models, elasticities, quadratics, tests):
    pooled = read('pooled_contrasts')
    stats = read('pooled_statistics')
    errors = dict(log_gap=0.0, se=0.0, p=0.0, ci_low=0.0, ci_high=0.0)
    total = 0
    for row in gaps:
        if row['model'] != 'M0':
            continue
        fitted = select(pooled, classification=row['classification'], model='M0', size=row['size'],
                        reference=row['reference'], formality=row['group'], clustering=row['clustering'])
        values = dict(log_gap=float(row['estimate']), se=float(row['se']), p=float(row['p']),
                      ci_low=percent(row['lower']), ci_high=percent(row['upper']))
        assert int(row['df']) == int(fitted['df'])
        for key, value in values.items():
            errors[key] = max(errors[key], abs(value - float(fitted[key])))
        total += 1
    assert total == 34 and max(errors.values()) < 1e-6, errors
    counts = {int(x['n']) for x in models + elasticities + quadratics + stats}
    assert len(counts) == 1 and len(models) == 24
    for classification in ('collapsed', 'detailed'):
        sequence = ['raw', 'sector_year', 'worker', 'formality', 'geo_common_2',
                    'geo_common_3', 'geo_common_4', 'M0']
        r2 = [float(select(models, classification=classification, model=m)['r2']) for m in sequence]
        assert all(b + 1e-10 >= a for a, b in zip(r2, r2[1:]))
        assert abs(r2[-1] - float(select(stats, classification=classification, model='M0')['r2'])) < 1e-9
    for row in tests:
        restrictions = (6 if row['classification'] == 'collapsed' else 7) * (2 if row['group'] == 'Joint' else 1)
        assert int(row['df_num']) == restrictions and int(row['df_den']) >= restrictions
    slopes = {(r['classification'], r['top'], r['model']) for r in elasticities}
    curves = {(r['classification'], r['top']) for r in quadratics}
    assert len(tests) == 36 and len(slopes) == 18 and len(curves) == 6
    return {'pooled_M0_contrasts_checked': total, 'same_estimation_sample_n': counts.pop(),
            'native_fixest_categorical_models': len(models), 'elasticity_models': len(slopes),
            'quadratic_models': len(curves), 'quadratic_Wald_tests': len(tests), 'maximum_absolute_errors': errors}


def line(*cells):
    return ' & '.join(cells) + r' \\'


def main():
    models = read('benchmark_models')
    gaps = read('benchmark_contrasts')
    elasticities = read('benchmark_elasticities')
    quadratics = read('benchmark_quadratic')
    tests = read('benchmark_quadratic_tests')
    checks = compare(gaps, models, elasticities, quadratics, tests)
    text = [r'\begin{table}[!htbp]', r'\centering\small',
            r'\caption{Firm-size benchmarks with two definitions of large firms, 2021--2025}',
            r'\label{tab:upper-tail-benchmarks}', r'\begin{tabular}{@{}lrrr@{}}', r'\toprule',
            r'\multicolumn{4}{l}{\textit{Hourly income gaps across specifications (\%)}} \\',
            line('Specification', 'Solo/101+', 'Solo/201+', '101--200/201+'), r'\midrule']
    for label, model, group in (
            ('Size indicators only', 'raw', 'Common'),
            ('Worker controls, activity--year effects', 'worker', 'Common'),
            ('Add formality', 'formality', 'Common'),
            ('Full controls, common size profile', 'geo_common_4', 'Common'),
            ('M0, formal', 'M0', 'Formal'), ('M0, informal', 'M0', 'Informal')):
        row = [label]
        for classification, size in [('collapsed', 'Solo'), ('detailed', 'Solo'), ('detailed', '101-200')]:
            estimate = select(gaps, classification=classification, model=model, group=group, size=size)['estimate']
            row.append(f'{percent(estimate):.1f}')
        text.append(line(*row))
    text.extend([r'\midrule', r'\multicolumn{4}{l}{\textit{Models using assigned firm sizes}} \\',
                 line('Top group', '101+', '201+', '201+'),
                 line('Assumed workers per top-category firm', '150', '250', '201, 300'), r'\midrule'])
    for label, group, model in [('Raw elasticity', 'Common', 'Raw'), ('Adjusted common elasticity', 'Common', 'Adjusted'),
                                ('Formal elasticity', 'Formal', 'Interacted'), ('Informal elasticity', 'Informal', 'Interacted'),
                                ('Quadratic test, jointly ($p$)', 'Joint', 'Quadratic')]:
        values = []
        for classification, top in [('collapsed', 150), ('detailed', 250), ('detailed', 201), ('detailed', 300)]:
            if model == 'Quadratic':
                row = select(tests, classification=classification, top=top, group='Joint', clustering='Sector-department')
                values.append(pvalue(row['p']))
            else:
                row = select(elasticities, classification=classification, model=model, top=top, group=group)
                values.append(f"{float(row['estimate']):.3f}")
        text.append(line(label, values[0], values[1], values[2] + ', ' + values[3]))
    text.extend([r'\bottomrule', r'\end{tabular}', r'\par\vspace{0.3em}', r'\begin{minipage}{0.97\textwidth}\footnotesize',
        'Notes: All specifications use the same ' + f"{checks['same_estimation_sample_n']:,}" + ' observations and GEIH weights. '
        'The denominator for each percentage gap is hourly income in the size group after the slash. '
        'In the upper panel, the first three rows cluster by economic activity (17 clusters) and the full-control rows cluster by activity--region (556 clusters). All lower-panel models use the latter clustering. Full controls include worker characteristics, formality, status in employment, '
        'and activity--region--year fixed effects. M0 interacts size with formality. In the lower panel, the '
        'closed 101--200 category is assigned its midpoint of 150.5 workers. The last column reports estimates '
        'in the order of its two assignments. The Wald test compares the formal and informal M0 profiles jointly '
        'with quadratic functions of log assigned size, using activity--region clustering.',
        r'\end{minipage}', r'\end{table}', ''])
    (SEC / 'upper_tail_benchmarks_table.tex').write_text('\n'.join(text), encoding='utf-8')
    (OUT / 'benchmark_validation.json').write_text(json.dumps(checks, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(checks, indent=2))


if __name__ == '__main__':
    main()
