"""Recover P3069 for the 2021–2025 manuscript sample without changing its eligibility."""
import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

import geih_public_reader as geih
from build_primary_input import ANALYSIS_STATUS_CODES, ROOT, SIZES, stata_frame

YEARS = range(2021, 2026)
LABELS = SIZES[:-1] + ['101-200', '201+']
AUDIT = ROOT / 'replication/upper_tail_output'


def check_archives():
    manifest = json.loads((ROOT / 'replication/primary_income_output/raw_source_manifest.json').read_text())
    entries = {r['filename']: r for r in manifest if r['year'] in YEARS}
    files = [p for year in YEARS for p in geih.files_for(year)]
    assert {p.name for p in files} == set(entries)
    for path in files:
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        assert digest == entries[path.name]['sha256'], f'Unexpected archive content: {path.name}'
    return len(files)


def original_responses(year):
    columns = set(geih.KEY) | {'P3069', 'FEX_C18'}
    modules = []
    for archive, z in geih.archive_stream(year):
        members = [n for n in z.namelist() if n.lower().endswith('.csv')
                   and re.search(r'(^|/| - )ocupados', n, re.I)]
        assert members, archive
        for name in members:
            x = geih.read_module(z, name, wanted=columns)
            assert set(x.columns) == columns, (archive, name)
            modules.append(x)
    responses = pd.concat(modules, ignore_index=True)
    assert not responses.duplicated(geih.KEY).any()
    return responses


def restore_year(year, records, coverage):
    original = original_responses(year)
    x = pd.read_csv(records / f'complete_{year}_private.csv')
    x = x.loc[x.occupation.isin(ANALYSIS_STATUS_CODES)]
    assert x.year.eq(year).all() and set(x.MES) == set(range(1, 13))
    x = x.merge(original, on=geih.KEY, how='left', validate='one_to_one', sort=False)
    assert x.P3069.isin(range(1, 11)).all() and x.FEX_C18.gt(0).all()
    assert x.P3069.clip(upper=9).eq(x['size']).all(), 'Person-level 101+ recode mismatch'
    np.testing.assert_allclose(x.FEX_C18 / 12, x.weight, rtol=1e-12, atol=1e-12)
    x['size'] = x.pop('P3069').astype('int8')
    x.drop(columns='FEX_C18', inplace=True)
    monthly = []
    for month, group in x.groupby('MES'):
        published = coverage.loc[(year, month)]
        assert len(group) == published.n
        assert group.salaried.sum() == published.salaried_n
        np.testing.assert_allclose(group.weight.sum(), published.annualized_workers, rtol=1e-12)
        row = {'year': year, 'month': int(month), 'n': len(group), 'annualized_workers': group.weight.sum()}
        for code, tag in ((9, '101_200'), (10, '201_plus')):
            top = group.loc[group['size'].eq(code)]
            assert len(top) > 0
            row['n_' + tag] = len(top)
            row['annualized_workers_' + tag] = top.weight.sum()
        monthly.append(row)
    return x, monthly


def estimation_cells(x):
    group_n = x.groupby(['year', 'sector', 'department']).weight.transform('size')
    return (x.loc[group_n.gt(1)].groupby(['year', 'occupation', 'formal', 'size']).weight
            .agg(n='size', workers='sum').reset_index())


def check_and_publish_cells(cells):
    keys = ['year', 'occupation', 'formal', 'size']
    collapsed = cells.assign(size=cells['size'].clip(upper=9)).groupby(keys)[['n', 'workers']].sum()
    previous = pd.read_csv(ROOT / 'replication/status_output/cells_by_year.csv')
    previous = previous.rename(columns={'anio': 'year', 'size_id': 'size'})
    previous = previous.loc[previous.year.isin(YEARS)].set_index(keys).sort_index()
    assert len(collapsed) == len(previous)
    pd.testing.assert_index_equal(collapsed.index, previous.index, exact=False)
    np.testing.assert_array_equal(collapsed.n, previous.n)
    np.testing.assert_allclose(collapsed.workers, previous.workers, rtol=1e-12)
    cells.to_csv(AUDIT / 'sample_size_cells.csv', index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--records', type=Path, default=ROOT / 'data/primary_records')
    parser.add_argument('--detail-records', type=Path, default=ROOT / 'build/upper_tail_records')
    parser.add_argument('--output', type=Path, default=ROOT / 'data/upper_tail_2021_2025.dta')
    args = parser.parse_args()
    if args.records.resolve() == args.detail_records.resolve():
        parser.error('The detailed records require a separate output directory.')
    sources = check_archives()
    coverage = pd.read_csv(ROOT / 'replication/primary_income_output/monthly_coverage.csv').set_index(['year', 'month'])
    frames, months, cells = [], [], []
    args.detail_records.mkdir(parents=True, exist_ok=True)
    for year in YEARS:
        x, monthly = restore_year(year, args.records, coverage)
        target = args.detail_records / f'complete_{year}_private.csv'
        temporary = target.with_suffix('.tmp')
        x.to_csv(temporary, index=False)
        temporary.replace(target)
        frames.append(stata_frame(x, LABELS))
        cells.append(estimation_cells(x))
        months.extend(monthly)
        print(f'{year}: {len(x):,} eligible records from 12 months', flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix('.tmp')
    pd.concat(frames, ignore_index=True).to_stata(
        temporary, write_index=False, version=118,
        data_label='GEIH primary income, 2021-2025 P3069, aligned occupation codes')
    temporary.replace(args.output)
    AUDIT.mkdir(parents=True, exist_ok=True)
    check_and_publish_cells(pd.concat(cells, ignore_index=True))
    pd.DataFrame(months).to_csv(AUDIT / 'sample_monthly.csv', index=False)
    print(f'{sources} DANE archive hashes verified. Wrote {args.output}', flush=True)


if __name__ == '__main__':
    main()
