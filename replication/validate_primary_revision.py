"""Reconcile the seven-status sample with the earlier nine-code primary-income adoption audit.

With an external audit, its 2025 worker file and estimates are additional comparators.
By default the pinned adoption snapshots already in the Git history supply the comparisons.
Use validate_reconstruction.py to verify every person against the source reconstruction.
"""
import argparse
import io
import json
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

from validate_reconstruction import KEY, YEARS, project_coverage, read_exclusions

ROOT = Path(__file__).resolve().parents[1]
PRIOR = '0eede01ff59f0c439e4f5294484874b3588d90dc'


def prior_csv(path):
    try:
        data = subprocess.check_output(['git', '-C', str(ROOT), 'show', f'{PRIOR}:replication/{path}'],
                                       stderr=subprocess.PIPE)
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        raise SystemExit('The historical check needs the supplied private audit directory or a Git checkout '
                         f'containing {PRIOR}. Run validate_reconstruction.py for the present input.') from exc
    return pd.read_csv(io.BytesIO(data))


def compare(name, current, expected, keys, columns):
    merged = current.merge(expected, on=keys, suffixes=('_new', '_audit'), how='outer',
                           validate='one_to_one', indicator=True)
    if not len(merged) or not merged._merge.eq('both').all():
        raise ValueError(f'Non-matching comparison keys in {name}')
    rows = []
    for col in columns:
        left, right = merged[col+'_new'], merged[col+'_audit']
        np.testing.assert_allclose(left, right, rtol=1e-8, atol=1e-7, err_msg=name)
        rows.append(dict(exercise=name, field=col, rows=len(merged), maximum_error=(left-right).abs().max()))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('audit', type=Path, nargs='?', help='Private original primary-income audit, if supplied')
    parser.add_argument('--downloads', type=Path, help='Optional original download manifests to compare')
    parser.add_argument('--records', type=Path, default=ROOT/'data/primary_records')
    parser.add_argument('--output', type=Path, default=ROOT/'build/primary_revision_comparison')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    coverage = pd.concat([pd.read_csv(args.records/f'coverage_{year}.csv') for year in YEARS], ignore_index=True)
    cases = read_exclusions(args.records)
    prior_coverage = (pd.read_csv(args.audit/'monthly_coverage.csv') if args.audit else
                      prior_csv('primary_income_output/monthly_coverage.csv'))
    expected, source, difference = project_coverage(prior_coverage, coverage, cases)
    if not (len(expected) == 204 and prior_coverage.n.sum() == coverage.n.sum()+len(cases)):
        raise ValueError('Expected the original nine-code primary-income audit')
    affected = set(cases.year)
    columns = ['estimate', 'se', 'p_value', 'premium', 'ci_low', 'ci_high']
    rename = {'std.error':'se', 'p.value':'p_value'}
    rel = 'salaried_extensions_output/annual_profiles.csv'
    # The optional salaried replication files can remain a historical snapshot. Its salaried
    # population is common to both universes. Annual all-worker rows are common in unaffected years.
    annual = pd.read_csv(ROOT/'replication'/rel).rename(columns=rename).query("reference == 'Solo'")
    approved = (pd.read_csv(args.audit/'annual_profiles.csv') if args.audit else
                prior_csv(rel).rename(columns=rename).query("reference == 'Solo'"))
    def invariant(frame):
        return frame.loc[frame['sample'].eq('Salaried') | (frame['sample'].eq('All') & ~frame.year.isin(affected))]
    checks = compare('Salaried annual profiles and unaffected all-worker years', invariant(annual), invariant(approved),
                     ['sample','year','size','group'], columns)
    rel = 'salaried_output/contrasts.csv'
    pooled = pd.read_csv(ROOT/'replication'/rel).rename(columns=rename)
    archived = (pd.read_csv(args.audit/'contrasts.csv').query("model == 'preferred'") if args.audit else
                prior_csv(rel).rename(columns=rename))
    where = "sample == 'Salaried' and clustering == 'Sector-department'"
    checks += compare('Salaried pooled contrasts', pooled.query(where), archived.query(where),
                      ['sample','reference','size','group','clustering'], columns)
    if args.audit:
        checks += compare('Public 2025 reconstruction', pd.read_csv(args.records/'complete_2025_private.csv'),
                          pd.read_csv(args.audit/'complete_2025_private.csv'), KEY,
                          ['age','weight','hours','primary_monthly','log_primary','occupation','formal','size'])
    if args.downloads:
        collected = {}
        for name in ('download_manifest.json', 'download_empalme_manifest.json', 'download_sav_manifest.json'):
            for row in json.loads((args.downloads/name).read_text()):
                collected[row['path'].replace('\\', '/').rsplit('/', 1)[-1]] = row.get('sha256')
        adopted = json.loads((ROOT/'replication/primary_income_output/raw_source_manifest.json').read_text())
        for row in adopted:
            assert collected[row['filename']] == row['sha256'], row['filename']
    checks.append(dict(exercise=source, field='annualized_workers', rows=len(expected), maximum_error=difference))
    pd.DataFrame(checks).to_csv(args.output/'primary_revision_checks.csv', index=False)
    print(f'{len(expected)} months, {int(prior_coverage.n.sum()):,} original workers, {len(cases)} excluded, '
          f'{int(coverage.n.sum()):,} seven-status records. Checked {len(checks)} comparison fields.')


if __name__ == '__main__':
    main()
