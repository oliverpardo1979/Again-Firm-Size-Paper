"""Validate a fresh all-year reconstruction without importing an earlier audit.

Run only after rebuilding the annual records and converting them to Stata.
Outputs contain aggregate diagnostics and file hashes, never worker records.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
YEARS = list(range(2008, 2020)) + list(range(2021, 2026))
PAID = (1, 2, 3, 4, 5, 8, 9)
KEY = ['MES', 'DIRECTORIO', 'SECUENCIA_P', 'ORDEN']
DATA_LABEL = 'GEIH primary income, seven paid status categories, aligned occupation codes'
UPSTREAM_NINE = '0eede01ff59f0c439e4f5294484874b3588d90dc'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def compare_worker_records(baseline, rebuilt, n):
    rows = chunks = excluded = 0
    months = []
    with pd.read_stata(baseline, convert_categoricals=False, chunksize=100000) as original, \
            pd.read_stata(rebuilt, convert_categoricals=False, iterator=True) as replica:
        assert replica.data_label == DATA_LABEL
        for chunk in original:
            assert chunk.posicion_ocupacional.isin(range(1, 10)).all()
            months.append(chunk.assign(salaried=chunk.posicion_ocupacional.isin([1, 2, 3, 8]))
                          .groupby(['anio', 'MES']).agg(n=('fex', 'size'), annualized_workers=('fex', 'sum'),
                                                       salaried_n=('salaried', 'sum')))
            x = chunk.loc[chunk.posicion_ocupacional.isin(PAID)].reset_index(drop=True)
            excluded += len(chunk) - len(x)
            if len(x):
                y = replica.read(len(x)).reset_index(drop=True)
                pd.testing.assert_frame_equal(x, y, check_exact=False, rtol=1e-12, atol=1e-10)
                rows += len(x)
                chunks += 1
        assert next(iter(replica), pd.DataFrame()).empty, 'Extra records in the rebuilt input'
    assert rows == n
    totals = pd.concat(months).groupby(level=[0, 1]).sum().rename_axis(['year','month']).reset_index()
    return {'records_compared': rows, 'chunks_compared': chunks, 'excluded_from_baseline_before_record_comparison': excluded,
            'baseline_sha256': digest(baseline), 'all_columns_equal_rtol': 1e-12,
            'all_columns_equal_atol': 1e-10}, totals


def read_exclusions(records):
    frames = [pd.read_csv(records / f'unpaid_positive_{year}_private.csv') for year in YEARS]
    nonempty = [frame for frame in frames if len(frame)]
    cases = pd.concat(nonempty, ignore_index=True) if nonempty else frames[0].copy()
    assert cases.occupation.isin([6, 7]).all() and cases.salaried.eq(0).all()
    assert cases.weight.gt(0).all() and not cases.duplicated(['year'] + KEY).any()
    return cases


def project_coverage(published, coverage, cases):
    keys = ['year', 'month']
    expected = published.set_index(keys).sort_index().copy()
    actual = coverage.set_index(keys).sort_index()
    assert expected.index.is_unique and actual.index.equals(expected.index)
    removed = cases.rename(columns={'MES': 'month'}).groupby(keys).weight.agg(['size', 'sum'])
    if expected.n.sum() == actual.n.sum() + len(cases):
        expected.loc[removed.index, 'n'] -= removed['size']
        expected.loc[removed.index, 'annualized_workers'] -= removed['sum']
        source = 'Nine-code upstream coverage, projected to the seven included statuses'
    else:
        assert expected.n.sum() == actual.n.sum(), 'Comparator and rebuilt sample totals do not reconcile'
        source = 'Seven-status coverage'
    weight = 'annualized_workers'
    pd.testing.assert_frame_equal(actual.drop(columns=weight), expected.drop(columns=weight),
                                  check_exact=True, check_index_type=False)
    np.testing.assert_allclose(actual[weight], expected[weight], rtol=1e-12, atol=1e-10)
    return expected, source, float((actual[weight] - expected[weight]).abs().max())


def upstream_months(args, coverage, cases, comparator):
    """Use a provided upstream comparator before trying archived Git history."""
    upstream_n = int(coverage.n.sum() + len(cases))
    if args.upstream_coverage:
        evidence = pd.read_csv(args.upstream_coverage)
        source = 'Provided nine-code monthly coverage'
        file_hash = {'upstream_monthly_coverage_sha256': digest(args.upstream_coverage)}
    elif comparator.n.sum() == upstream_n:
        evidence = comparator
        source = 'Provided original Stata records' if args.baseline else 'Provided nine-code monthly coverage'
        file_hash = {} if args.baseline else {'upstream_monthly_coverage_sha256': digest(args.published_coverage)}
    else:
        published = 'replication/primary_income_output/monthly_coverage.csv'
        try:
            archived = subprocess.run(['git', '-C', str(ROOT), 'show', f'{UPSTREAM_NINE}:{published}'],
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
        except FileNotFoundError:
            archived = None
        if archived is None or archived.returncode:
            return {'nine_code_historical_monthly_check': 'Unavailable. Supply --upstream-coverage with the original '
                                                           'nine-code monthly_coverage.csv to run this comparison.',
                    'inferred_upstream_records_before_status_filter': upstream_n}
        evidence = pd.read_csv(io.BytesIO(archived.stdout))
        source = f'Published nine-code monthly coverage in {UPSTREAM_NINE}'
        file_hash = {'upstream_monthly_coverage_sha256': hashlib.sha256(archived.stdout).hexdigest()}
    assert evidence.n.sum() == upstream_n, 'The supplied upstream data must include the original nine statuses'
    _, _, error = project_coverage(evidence, coverage[evidence.columns], cases)
    return {'nine_code_historical_monthly_check': 'PASS', 'upstream_comparator': source, **file_hash,
            'nine_code_upstream_records': upstream_n, 'max_abs_upstream_projected_minus_rebuilt_workers': error}


def check_stata(coverage, rebuilt, cases):
    fields = ['anio', 'MES', 'posicion_ocupacional', 'sector_hom_cod', 'depto', 'fex']
    monthly, groups, occupations = [], [], set()
    with pd.read_stata(rebuilt, columns=fields, convert_categoricals=False, chunksize=100000) as chunks:
        assert chunks.data_label == DATA_LABEL, 'Input label does not identify the seven-status universe'
        for d in chunks:
            occupations.update(d.posicion_ocupacional.unique())
            assert d.posicion_ocupacional.isin(PAID).all() and d.fex.gt(0).all()
            monthly.append(d.groupby(['anio', 'MES']).fex.agg(['size', 'sum']))
            groups.append(d.groupby(['anio', 'sector_hom_cod', 'depto']).size())
    assert occupations == set(PAID)
    monthly = pd.concat(monthly).groupby(level=[0, 1]).sum()
    expected = coverage.set_index(['year', 'month']).sort_index()
    monthly.index.names = expected.index.names
    pd.testing.assert_index_equal(monthly.index, expected.index, exact=False)
    np.testing.assert_array_equal(monthly['size'], expected.n)
    np.testing.assert_allclose(monthly['sum'], expected.annualized_workers, rtol=1e-12, atol=1e-10)
    counts = pd.concat(groups).groupby(level=[0, 1, 2]).sum()
    evidence = cases.groupby(['year', 'sector', 'department', 'MES', 'occupation', 'size', 'formal']).weight.agg(
        excluded_n='size', excluded_worker_years='sum').reset_index()
    evidence['eligible_fe_n'] = [int(counts.get((r.year, r.sector, r.department), 0)) for r in evidence.itertuples()]
    feeders = cases.groupby(['year', 'sector', 'department']).size()
    before = counts.add(feeders.set_axis(feeders.index.set_names(counts.index.names)), fill_value=0)
    removed = cases.groupby(['year', 'occupation']).size().rename('excluded_n').reset_index()
    summary = {'records_checked': int(expected.n.sum()), 'estimation_observations': int(counts[counts.gt(1)].sum()),
               'eligible_singletons': int(counts.eq(1).sum()), 'upstream_singletons': int(before.eq(1).sum()),
               'excluded_by_year_and_status': removed.to_dict('records'),
               'max_abs_coverage_minus_stata_workers': float((monthly['sum']-expected.annualized_workers).abs().max())}
    return summary, evidence


def check_original_cases(cases, source_dir):
    """Verify the rare eligible-income exclusions in the original occupied modules and weight releases."""
    matched = 0
    for year, annual in cases.groupby('year'):
        # The nine-code upstream archive places every exclusion in the historical SAV release.
        assert year in (2008, 2009), 'Inspect the original occupied module for the new affected year'
        with zipfile.ZipFile(source_dir / f'Fex proyecciones CNPV 2018_{year}.zip') as weights:
            name, = [n for n in weights.namelist() if n.lower().endswith('.csv')]
            frame = pd.read_csv(weights.open(name), sep=';', dtype=str, encoding='utf-8-sig')
        frame.columns = frame.columns.str.upper().str.strip()
        for field in KEY + ['FEX_C18']:
            frame[field] = pd.to_numeric(frame[field].str.replace(',', '.', regex=False), errors='raise')
        joined = annual.merge(frame[KEY+['FEX_C18']], on=KEY, validate='one_to_one', how='left')
        np.testing.assert_allclose(joined.weight, joined.FEX_C18 / 12, rtol=1e-12)
        for month, selected in annual.groupby('MES'):
            archive = source_dir / f'SAV_GEIH_{year}_{month:02}.zip'
            with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(archive) as z:
                tmp = Path(tmp)
                members = [n for n in z.namelist() if n.lower().endswith('.sav') and re.search(r'(^|/| - )ocupados', n, re.I)
                           and any(t in n.lower() for t in ('cabecera', 'resto'))]
                assert len(members) == 2
                paths = []
                for i, member in enumerate(members):
                    path = tmp / f'occupied_{i}.sav'
                    path.write_bytes(z.read(member))
                    paths.append(str(path))
                # Only export exact keys to the temporary local join. The saved check contains aggregated counts.
                selected[KEY[1:]].to_csv(tmp/'keys.csv', index=False)
                source = """args <- commandArgs(TRUE)
keys <- read.csv(args[1])
raw <- do.call(rbind, lapply(args[-(1:2)], function(p) {
  x <- as.data.frame(haven::read_sav(p))
  names(x) <- toupper(names(x))
  x[,c(names(keys), 'P6430', 'P6870', 'P6920', 'P6800', 'DPTO', 'P6500', 'P6590S1', 'P6600S1', 'P6750')]
}))
write.csv(merge(keys,raw,by=names(keys)),args[2],row.names=FALSE)
"""
                subprocess.run(['Rscript', '--vanilla', '-e', source, str(tmp/'keys.csv'), str(tmp/'matches.csv'),
                                *paths], check=True)
                raw = selected.merge(pd.read_csv(tmp/'matches.csv'), on=KEY[1:], validate='one_to_one', how='left')
            for name, original in [('occupation','P6430'), ('department','DPTO'), ('hours','P6800'), ('size','P6870')]:
                np.testing.assert_array_equal(raw[name], raw[original])
            np.testing.assert_array_equal(raw.formal, raw.P6920.eq(1))
            components = raw[['P6500','P6590S1','P6600S1','P6750']].replace({98: np.nan, 99: np.nan})
            np.testing.assert_allclose(raw.primary_monthly, components.sum(axis=1, min_count=1))
            matched += len(raw)
    assert matched == len(cases)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--records', type=Path, required=True)
    parser.add_argument('--rebuilt', type=Path, required=True)
    comparator = parser.add_mutually_exclusive_group(required=True)
    comparator.add_argument('--baseline', type=Path, help='Previously adopted Stata input for a record-by-record check')
    comparator.add_argument('--published-coverage', type=Path, help='Previously published monthly_coverage.csv')
    parser.add_argument('--source-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--upstream-coverage', type=Path,
                        help='Original nine-code monthly coverage, when its pinned Git revision is unavailable')
    parser.add_argument('--private-case-check', type=Path,
                        help='Optional local-only path in build/ for detailed exclusion cell diagnostics')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    coverage, attrition, annual = [], [], []
    for year in YEARS:
        c = pd.read_csv(args.records / f'coverage_{year}.csv')
        a = pd.read_csv(args.records / f'attrition_{year}.csv')
        v = json.loads((args.records / f'validation_{year}.json').read_text())
        assert len(c) == 12 and set(c.month) == set(range(1, 13)), year
        assert c.year.eq(year).all() and c.n.sum() == v['n'], year
        assert c.salaried_n.sum() == v['salaried_n'], year
        assert np.isclose(c.annualized_workers.sum(), v['workers'], rtol=1e-12), year
        assert a.step.iloc[-1] == 'eligible_employment_status' and a.remaining.iloc[-1] == v['n'], year
        assert v['minimum_age'] >= 15 and v['weight_divisor'] == 12, year
        coverage.append(c)
        attrition.append(a)
        annual.append({k: v[k] for k in ('year', 'n', 'salaried_n', 'workers',
                                        'minimum_age', 'weight_variable', 'weight_method')})
    coverage = pd.concat(coverage, ignore_index=True)
    assert len(coverage) == 204 and not coverage.duplicated(['year', 'month']).any()
    cases = read_exclusions(args.records)
    attrition = pd.concat(attrition, ignore_index=True)
    restricted = attrition.loc[attrition.step.eq('eligible_employment_status')].set_index('year')
    np.testing.assert_array_equal(restricted.removed, cases.groupby('year').size().reindex(restricted.index, fill_value=0))
    stata, private_cells = check_stata(coverage, args.rebuilt, cases)
    if args.private_case_check:
        private_path = args.private_case_check.resolve()
        if not private_path.is_relative_to((ROOT/'build').resolve()):
            parser.error('Detailed exclusion diagnostics belong in the local build/ directory')
        private_path.parent.mkdir(parents=True, exist_ok=True)
        private_cells.to_csv(private_path, index=False)
    original_cases = check_original_cases(cases, args.source_dir)
    coverage.to_csv(args.output / 'monthly_coverage.csv', index=False)
    attrition.to_csv(args.output / 'sample_attrition.csv', index=False)
    pd.DataFrame(annual).to_csv(args.output / 'annual_reconstruction.csv', index=False)
    # These are the three selection cross-tabs reported in the original integral audit.
    selection = pd.concat([pd.read_csv(args.records/f'income_selection_{year}.csv')
                           for year in (2017, 2019, 2025)], ignore_index=True)
    assert not selection.duplicated(['year', 'salaried', 'formal', 'size', 'income_status']).any()
    selection.to_csv(args.output / 'income_selection_diagnostics.csv', index=False)

    if args.baseline:
        comparison, comparator = compare_worker_records(args.baseline, args.rebuilt, int(coverage.n.sum()))
        assert comparison['excluded_from_baseline_before_record_comparison'] in (0, len(cases))
    else:
        comparator = pd.read_csv(args.published_coverage)
        expected, source, error = project_coverage(comparator, coverage, cases)
        comparison = {'comparison': source, 'source_coverage_sha256': digest(args.published_coverage),
                      'monthly_count_fields': list(expected.drop(columns='annualized_workers')),
                      'max_abs_comparator_minus_reconstructed_workers': error}
    files = []
    manifest_path = ROOT / 'replication/primary_income_output/raw_source_manifest.json'
    manifest = json.loads(manifest_path.read_text())
    expected_hashes = {r['filename']: r.get('sha256') for r in manifest}
    for path in sorted(args.source_dir.glob('*.zip')):
        sha = digest(path)
        expected = expected_hashes.get(path.name)
        if expected:
            assert sha == expected, path.name
        files.append({'filename': path.name, 'bytes': path.stat().st_size,
                      'sha256': sha, 'matched_download_manifest': bool(expected)})
    assert files, 'No original archives found'
    assert set(expected_hashes).issubset({x['filename'] for x in files}), 'Missing required source archives'
    pd.DataFrame(files).to_csv(args.output / 'source_archive_hashes.csv', index=False)
    historical = upstream_months(args, coverage, cases, comparator)
    summary = {**comparison, **stata, **historical, 'estimated_population_codes': list(PAID),
               'original_occupation_income_and_weights_verified': original_cases,
               'months_rebuilt': len(coverage), 'years_rebuilt': YEARS,
               'rebuilt_sha256': digest(args.rebuilt),
               'source_archives': len(files),
               'note': 'Stata file byte hashes can differ because of creation timestamps.'}
    (args.output / 'reconstruction_validation.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
