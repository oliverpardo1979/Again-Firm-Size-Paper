"""Time-varying WLS size gradients, common and by employment status with or without formality."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.linalg import block_diag, cho_factor, cho_solve
from scipy.stats import f as fisher, t

from verify_101_microdata import (
    N_CELLS, PAID_STATUSES, ROOT, SIZES, YEARS, cell_id, collect_year, contrasted,
    design, fit, pool, stack_time_blocks, vcovs,
)

PERIODS = ('2008-2019', '2021-2025')
CLUSTER = 'Sector-department'


def common_model(year_blocks, by_year, n):
    """Only the eight size slopes vary with time. All other coefficients are shared."""
    periods = list(dict.fromkeys(by_year.values()))
    first_year = next(iter(year_blocks.values()))
    k_local = next(iter(first_year.values())).shape[0] - 1
    k = 8 * (len(periods) - 1) + k_local
    controls = np.arange(8 * len(periods), k)
    positions = {p: np.r_[8*j:8*(j+1), controls] for j, p in enumerate(periods)}
    hessian, rhs = np.zeros((k, k)), np.zeros(k)
    for year, blocks in year_blocks.items():
        idx = positions[by_year[year]]
        total = sum(blocks.values())
        hessian[np.ix_(idx, idx)] += total[:-1, :-1]
        rhs[idx] += total[:-1, -1]
    cholesky = cho_factor(hessian)
    beta = cho_solve(cholesky, rhs)
    keys = sorted(set().union(*year_blocks.values()))
    order = {key: i for i, key in enumerate(keys)}
    scores = np.zeros((len(keys), k))
    for year, blocks in year_blocks.items():
        idx = positions[by_year[year]]
        residual = np.r_[-beta[idx], 1]
        for key, block in blocks.items():
            scores[order[key], idx] += block[:-1] @ residual
    model = dict(groups=np.asarray(keys), beta=beta, influence=cho_solve(cholesky, scores.T).T,
                 stats={'n': n})
    identity = np.eye(k)
    return model, {p: identity[idx[:8]] for p, idx in positions.items()}


def wald(rows, beta, covariance, df):
    rows = np.atleast_2d(rows)
    delta = rows @ beta
    matrix = rows @ covariance @ rows.T
    q = len(delta)
    stat = float(delta @ np.linalg.solve(matrix, delta) / q)
    return dict(restrictions=q, F=stat, df=df, p=fisher.sf(stat, q, df))


def period_tests(early, late, model, group, a, b, covariance, df, tests):
    rows = []
    for size, x, y in zip(SIZES[:-1], a, b, strict=True):
        first = contrasted(model['beta'], covariance, x, df)
        last = contrasted(model['beta'], covariance, y, df)
        change = contrasted(model['beta'], covariance, y-x, df)
        pp = last['premium']-first['premium']
        gradient = (100+last['premium'])*y - (100+first['premium'])*x
        se_pp = np.sqrt(gradient @ covariance @ gradient)
        margin = t.ppf(.975, df)*se_pp
        rows.append(dict(group=group, size=size, early=first['premium'], late=last['premium'],
                         change_pp=pp, se_pp=se_pp, low_pp=pp-margin, high_pp=pp+margin, **change))
        for period, result in ((early, first), (late, last)):
            period.append(dict(group=group, size=size, **result))
    for label, selection in [('all eight sizes', slice(None)), ('11-100 together', slice(4, 8))]:
        tests.append(dict(group=group, test=label,
                          **wald((b-a)[selection], model['beta'], covariance, df)))
    return rows


def employment_gaps_2025(annual_fits, *, by_formality):
    """Use the 2025 coefficients and their block of the all-year clustered covariance."""
    joint = stack_time_blocks(annual_fits)
    covariance, df = vcovs(joint)[CLUSTER]
    last = annual_fits[-1]
    k = len(last['beta'])
    V = covariance[-k:, -k:]
    rows = []
    for o in PAID_STATUSES:
        cells = slice(cell_id(o, 1, 0), cell_id(o, 9, 1) + 1)
        counts = last['counts'][:, cells].reshape(-1, len(SIZES), 2)
        for formal in ((0, 1) if by_formality else (None,)):
            # Sum workers inside each cluster before counting distinct clusters.
            group = counts.sum(axis=2) if formal is None else counts[:, :, formal]
            ns = group.sum(axis=0)
            clusters = np.count_nonzero(group, axis=0)
            f = 0 if formal is None else formal  # Both design rows coincide when formality is omitted.
            reference = last['cell_values'][cell_id(o, 9, f)]
            for j, size in enumerate(SIZES[:-1]):
                row = dict(year=2025, occupation=o)
                if by_formality:
                    row['formal'] = formal
                row.update(size=size, n_size=ns[j], n_ref=ns[-1],
                           clusters_size=clusters[j], clusters_ref=clusters[-1],
                           reportable=(min(ns[j], ns[-1]) >= 30 and min(clusters[j], clusters[-1]) >= 10
                                       and not (j == 0 and o in (2, 5))))
                if min(ns[j], ns[-1]) > 0:
                    z = last['cell_values'][cell_id(o, j+1, f)] - reference
                    row.update(contrasted(last['beta'], V, z, df))
                rows.append(row)
    return joint, pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--records', type=Path, default=ROOT/'data/primary_records')
    parser.add_argument('--out', type=Path, default=ROOT/'replication/time_output')
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    _, common_basis = design('common', np.ones(N_CELLS))
    projection = block_diag(common_basis, 1.)
    year_blocks, annual_fits, annual_status, pooled = {}, [], [], [{}, {}]
    for year in YEARS:
        groups, _ = collect_year(args.records, year)
        year_blocks[year] = {key: projection.T @ val[0] @ projection for key, val in groups.items()}
        annual_fits.append(fit(groups, 'M2'))
        annual_status.append(fit(groups, 'M1_no_formality'))
        pool(pooled[int(year >= 2021)], groups)
        print(f'{year}: {annual_fits[-1]["stats"]["n"]:,} observations', flush=True)
    period_fits = [fit(blocks, 'M2') for blocks in pooled]
    n = sum(m['stats']['n'] for m in annual_fits)
    assert n == sum(m['stats']['n'] for m in period_fits) == 5_426_172
    model, vectors = common_model(year_blocks, {y: y for y in YEARS}, n)
    V, df = vcovs(model)[CLUSTER]
    inference = []
    def record(name, fit):
        inference.append(dict(model=name, n=fit['stats']['n'], slopes=len(fit['beta']),
                              clusters=len(fit['groups']), df=len(fit['groups'])-1))
    record('Common annual', model)
    annual = [dict(year=y, size=s, **contrasted(model['beta'], V, z, df))
              for y, rows in vectors.items() for s, z in zip(SIZES[:-1], rows, strict=True)]
    pd.DataFrame(annual).to_csv(args.out/'common_annual.csv', index=False)
    tests = [dict(group='Common', test='2008 vs 2025, all eight sizes',
                  **wald(vectors[2025]-vectors[2008], model['beta'], V, df))]
    tests.append(dict(group='Common', test='Equal size gaps in all years',
                      **wald(np.vstack([vectors[y]-vectors[2008] for y in YEARS[1:]]), model['beta'], V, df)))
    period_common, z = common_model(year_blocks, {y: PERIODS[int(y >= 2021)] for y in YEARS}, n)
    record('Common periods', period_common)
    V, df = vcovs(period_common)[CLUSTER]
    early, late = [], []
    changes = period_tests(early, late, period_common, 'Common', *z.values(), V, df, tests)

    # A block-diagonal normal equation still has off-diagonal cluster covariance.
    joint = stack_time_blocks(period_fits)
    record('Four-way periods', joint)
    V, df = vcovs(joint)[CLUSTER]
    groups = []
    for formal, name in [(0, 'Private informal'), (1, 'Private formal')]:
        contrasts = []
        for m in period_fits:
            cells = m['cell_values']
            contrasts.append(np.stack([cells[cell_id(1, g, formal)] - cells[cell_id(1, 9, formal)]
                                       for g in range(1, 9)]))
        first, last = np.split(block_diag(*contrasts), 2)
        groups.append(last-first)
        changes.extend(period_tests(early, late, joint, name, first, last, V, df, tests))
    tests.append(dict(group='Private informal minus formal', test='51-100 change',
                      **wald(groups[0][-1] - groups[1][-1], joint['beta'], V, df)))
    tests.append(dict(group='Private informal minus formal', test='11-100 changes',
                      **wald((groups[0]-groups[1])[4:], joint['beta'], V, df)))
    profiles = pd.concat([pd.DataFrame(x).assign(period=p) for x, p in zip([early, late], PERIODS)])
    profiles.to_csv(args.out/'period_profiles.csv', index=False)
    pd.DataFrame(changes).to_csv(args.out/'period_changes.csv', index=False)
    pd.DataFrame(tests).to_csv(args.out/'joint_tests.csv', index=False)

    status_joint, status_rows = employment_gaps_2025(annual_status, by_formality=False)
    record('Year by status by size', status_joint)
    status_rows.to_csv(args.out/'status_size_2025.csv', index=False)
    full, four_way = employment_gaps_2025(annual_fits, by_formality=True)
    record('Four-way annual', full)
    pd.DataFrame(inference).to_csv(args.out/'inference.csv', index=False)
    four_way.to_csv(args.out/'four_way_2025.csv', index=False)

    # Verify the recent and annual blocks against independently estimated fixest models.
    annual_r = pd.read_csv(ROOT/'replication/status_output/annual_profiles.csv').query(
        "year==2025 and reference=='101+'")
    joint_rows = four_way.dropna(subset=['log_gap'])
    match = joint_rows.merge(annual_r, on=['occupation', 'formal', 'size'], validate='one_to_one')
    assert len(match) == len(joint_rows) == len(annual_r)
    annual_df = annual_r.df.unique().item()
    last = annual_fits[-1]
    def correction(n, k, df):
        return (n-1)/(n-k-1) * (df+1)/df
    ratio = np.sqrt(correction(n, len(full['beta']), len(full['groups'])-1)
                    / correction(last['stats']['n'], len(last['beta']), annual_df))
    np.testing.assert_allclose(match.log_gap_x, match.log_gap_y, atol=1e-8)
    np.testing.assert_allclose(match.se_x, match.se_y * ratio, atol=1e-8)
    recent = pd.read_csv(ROOT/'replication/upper_tail_output/pooled_contrasts.csv').query(
        "classification=='collapsed' and model=='M2' and occupation==1 and clustering==@CLUSTER")
    recent = recent.assign(group='Private ' + recent.formality.str.lower())
    check = pd.DataFrame(late).merge(recent, on=['size', 'group'], validate='one_to_one')
    assert len(check) == 16
    np.testing.assert_allclose(check.log_gap_x, check.log_gap_y, atol=1e-8)
    pooled_common, z = common_model(year_blocks, {y: 'Pooled' for y in YEARS}, n)
    bench = pd.read_csv(ROOT/'replication/regression_output/contrasts.csv')
    print('Static common gradient verification:', flush=True)
    profile = z['Pooled'] @ pooled_common['beta']
    V, _ = vcovs(pooled_common)[CLUSTER]
    ses = np.sqrt(np.diag(z['Pooled'] @ V @ z['Pooled'].T))
    selected = bench.query("model=='geo_common4' and reference=='101+'").set_index('size').loc[SIZES[:-1]]
    np.testing.assert_allclose(profile, selected.estimate, atol=1e-8)
    np.testing.assert_allclose(ses, selected['std.error'], atol=1e-8)
    pd.DataFrame([dict(year=y, n=m['stats']['n'], clusters=len(m['groups']))
                  for y, m in zip(YEARS, annual_fits)]).to_csv(args.out/'sample.csv', index=False)
    print(f"PASS: {n:,} observations, {len(full['groups'])} joint clusters, "
          f"{status_rows.log_gap.count()} status and {len(match)} formality-specific 2025 contrasts.")


if __name__ == '__main__':
    main()
