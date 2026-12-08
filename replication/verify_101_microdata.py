"""Independent, memory-bounded WLS fits from the reconstructed annual GEIH records.

Each retained sector-department-year contributes a weighted, within-group Gram
matrix of the observed employment cells, worker controls and outcome. Only
these cross-products and cell counts are pooled. No published estimates or
tables are estimation inputs. The cluster sandwich follows the finite-sample
adjustment in inference_audit_prepare.py.

Run after reconstructing the annual files. To also reconcile every estimable
contrast against fresh outputs of the R replication scripts, use:
    OPENBLAS_NUM_THREADS=1 python replication/verify_101_microdata.py --compare replication/status_output
"""
import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.linalg import cho_factor, cho_solve
from scipy.stats import t

from build_primary_input import ANALYSIS_STATUS_CODES as PAID_STATUSES, EDUCATION, OCCUPATIONS, ROOT, SIZES, YEARS

CELLS = np.array(list(itertools.product(range(1, 10), range(1, 10), range(2))))
N_CELLS = len(CELLS)
EDU_CODES = [3, 5, 1, 9, 2, 6]  # Basic secondary education is the reference.
CONTROLS = ['mujer', 'edad', 'edad2', *['educacion::' + EDUCATION[e] for e in EDU_CODES]]
DIM = N_CELLS + len(CONTROLS) + 1  # The last column is log hourly income.
COLUMNS = ['year', 'sector', 'department', 'occupation', 'size', 'formal',
           'female', 'age', 'education', 'weight', 'log_primary']


def cell_id(occupation, size, formal):
    return (occupation - 1) * 18 + (size - 1) * 2 + formal


def collect_year(directory, year):
    d = pd.read_csv(directory / f'complete_{year}_private.csv', usecols=COLUMNS)
    if not (d.year.eq(year).all() and d.notna().all().all() and d.weight.gt(0).all()
            and d.occupation.isin(PAID_STATUSES).all() and d['size'].between(1, 9).all()
            and d.formal.isin([0, 1]).all() and d.education.isin(EDUCATION.keys()).all()):
        raise ValueError(f'Invalid analysis records in {year}')
    coverage = pd.read_csv(directory / f'coverage_{year}.csv')
    if not (coverage.year.eq(year).all() and sorted(coverage.month) == list(range(1, 13))
            and len(d) == coverage.n.sum()):
        raise ValueError(f'Annual records and monthly eligible sample counts differ in {year}')
    groups = {}
    for key, group in d.groupby(['sector', 'department'], sort=False):
        if len(group) == 1:  # Match the singleton rule for the absorbed fixed effect.
            continue
        key = tuple(map(int, key))
        w = group.weight.to_numpy()
        age = group.age.to_numpy() / 100  # Scale the two polynomial columns for the solve.
        other = np.column_stack([group.female, age, age**2,
                                 *[group.education.eq(e) for e in EDU_CODES],
                                 group.log_primary])
        weighted = w[:, None] * other
        cell = cell_id(group.occupation.to_numpy(int), group['size'].to_numpy(int),
                       group.formal.to_numpy(int))
        counts = np.bincount(cell, minlength=N_CELLS)
        cw = np.bincount(cell, weights=w, minlength=N_CELLS)
        # Indicators from different cells never co-occur in an individual row.
        cross = np.stack([np.bincount(cell, weights=v, minlength=N_CELLS)
                          for v in weighted.T], axis=1)
        q = np.empty((DIM, DIM))
        q[:N_CELLS, :N_CELLS] = np.diag(cw)
        q[:N_CELLS, N_CELLS:] = cross
        q[N_CELLS:, :N_CELLS] = cross.T
        q[N_CELLS:, N_CELLS:] = other.T @ weighted
        totals = np.r_[cw, weighted.sum(axis=0)]
        raw = np.array([w.sum(), totals[-1], q[-1, -1]])
        q -= np.outer(totals, totals) / raw[0]
        groups[key] = (q, counts, raw)
    return groups, len(d)


def pool(into, year):
    for key, values in year.items():
        if key in into:
            for target, add in zip(into[key], values):
                target += add
        else:
            into[key] = tuple(v.copy() for v in values)


def design(model, count):
    occ, size, formal = CELLS.T
    observed = count > 0
    terms = {}
    if model in ('common', 'M0'):
        for g in range(1, 9):
            terms['tamano_empresa::' + SIZES[g-1]] = size == g
        terms['formal'] = formal
        for o in [8, 1, 2, 9, 5, 4]:  # Omit domestic employees, as in the R formula.
            if np.any(observed & (occ == o)):
                terms['posicion_ocupacional_label::' + OCCUPATIONS[o-1]] = occ == o
        if model == 'M0':
            for g in range(1, 9):
                terms['formal:tamano_empresa::' + SIZES[g-1]] = (size == g) & (formal == 1)
    elif model in ('M1_no_formality', 'M1'):
        for o, g in itertools.product(PAID_STATUSES, range(1, 10)):
            mask = (occ == o) & (size == g)
            if (o, g) != (1, 9) and np.any(observed & mask):
                terms[f'os::o{o}_g{g:02}'] = mask
        if model == 'M1':
            for o in PAID_STATUSES:
                mask = (occ == o) & (formal == 1)
                if np.any(observed & mask):
                    terms[f'occ::{o}:formal'] = mask
    elif model == 'M2':
        for j in np.flatnonzero(observed):
            o, g, f = CELLS[j]
            if (o, g, f) != (1, 9, 1):
                terms[f'osf::o{o}_g{g:02}_f{f}'] = np.arange(N_CELLS) == j
    else:
        raise ValueError(model)
    matrix = np.zeros((DIM-1, len(terms) + len(CONTROLS)))
    matrix[:N_CELLS, :len(terms)] = np.column_stack(list(terms.values()))
    matrix[N_CELLS:, len(terms):] = np.eye(len(CONTROLS))
    return list(terms) + CONTROLS, matrix


def fit(groups, model):
    counts = np.stack([v[1] for v in groups.values()])
    names, x = design(model, counts.sum(axis=0))
    total = sum(v[0] for v in groups.values())
    n = counts.sum()
    # Regroup the saturated cells under each model's restrictions on the same sample.
    hessian = x.T @ total[:-1, :-1] @ x
    rhs = x.T @ total[:-1, -1]
    identified = np.diag(hessian) > 1e-9
    names = [term for term, keep in zip(names, identified) if keep]
    x = x[:, identified]
    hessian = hessian[np.ix_(identified, identified)]
    rhs = rhs[identified]
    cholesky = cho_factor(hessian)
    beta = cho_solve(cholesky, rhs)
    response = np.r_[-x @ beta, 1]
    scores = np.stack([(v[0][:-1] @ response) @ x for v in groups.values()])
    influence = cho_solve(cholesky, scores.T).T
    raw = sum(v[2] for v in groups.values())
    sse = total[-1, -1] - rhs @ beta
    # Undo age scaling for comparisons with fixest's coefficient coordinates.
    scale = np.array([100. if t == 'edad' else 10000. if t == 'edad2' else 1. for t in names])
    beta /= scale
    influence /= scale
    stats = dict(n=int(n), coefficients=len(beta), weighted_rmse=np.sqrt(sse/raw[0]),
                 r2=1-sse/(raw[2]-raw[1]**2/raw[0]), within_r2=1-sse/total[-1, -1])
    return dict(names=names, cell_values=x[:N_CELLS], beta=beta, influence=influence,
                groups=np.array(list(groups)), counts=counts, stats=stats)


def vcovs(model):
    keys = model['groups']
    scores = model['influence']
    n = model['stats']['n']
    k = len(model['beta'])
    out = {}
    for name, cluster in [('Sector-department', keys), ('Sector', keys[:, :1]),
                          ('Department', keys[:, 1:])]:
        levels, ix = np.unique(cluster, axis=0, return_inverse=True)
        g = len(levels)
        by_cluster = np.zeros((g, k))
        np.add.at(by_cluster, ix, scores)
        factor = (n-1)/(n-k-1) * g/(g-1)  # Fixed effects are nested in the clusters.
        out[name] = (factor * (by_cluster.T @ by_cluster), g-1)
    return out


def contrasted(beta, covariance, z, df):
    estimate = z @ beta
    se = np.sqrt(max(0., z @ covariance @ z))
    if se <= 0:
        raise ValueError('Nonpositive contrast standard error')
    cv = t.ppf(.975, df)
    return dict(log_gap=estimate, se=se, df=df, p=2*t.sf(abs(estimate/se), df),
                premium=100*np.expm1(estimate), ci_low=100*np.expm1(estimate-cv*se),
                ci_high=100*np.expm1(estimate+cv*se))


def contrast_rows(fit, model, covariance):
    n = fit['counts']
    common_within_status = model in ('M1_no_formality', 'M1')
    for o in ([0] if model == 'M0' else PAID_STATUSES):
        for f in ([0] if common_within_status else [0, 1]):
            formality = 'Common within status' if common_within_status else ['Informal', 'Formal'][f]
            for g in range(1, 9):
                top, numerator = [cell_id(o or 1, s, f) for s in (9, g)]
                if common_within_status:
                    n0, n1 = n[:, top:top+2].sum(axis=1), n[:, numerator:numerator+2].sum(axis=1)
                elif model == 'M2':
                    n0, n1 = n[:, top], n[:, numerator]
                else:
                    n0 = n1 = None
                if n0 is not None and min(n0.sum(), n1.sum()) == 0:
                    continue
                z = fit['cell_values'][numerator] - fit['cell_values'][top]
                for cl, (v, df) in covariance.items():
                    row = dict(model=model, occupation=o, formality=formality, reference='101+',
                               size=SIZES[g-1], clustering=cl)
                    if n0 is not None:
                        row.update(n_origin=n0.sum(), n_destination=n1.sum(),
                                   clusters_origin=np.count_nonzero(n0),
                                   clusters_destination=np.count_nonzero(n1))
                    yield {**row, **contrasted(fit['beta'], v, z, df)}


def stack_time_blocks(models):
    """Combine disjoint time blocks of a fully interacted model, aligning cluster scores."""
    beta = np.concatenate([m['beta'] for m in models])
    keys = np.unique(np.vstack([m['groups'] for m in models]), axis=0)
    order = {tuple(key): i for i, key in enumerate(keys)}
    influences = np.zeros((len(keys), len(beta)))
    offset = 0
    for model in models:
        cols = slice(offset, offset + len(model['beta']))
        rows = [order[tuple(key)] for key in model['groups']]
        influences[rows, cols] = model['influence']
        offset = cols.stop
    return dict(groups=keys, beta=beta, influence=influences,
                stats={'n': sum(m['stats']['n'] for m in models)})


def endpoint_changes(early, late):
    """Fit the joint endpoint equations, retaining shared cluster scores."""
    k0, k1 = len(early['beta']), len(late['beta'])
    joint = stack_time_blocks([early, late])
    beta = joint['beta']
    covariance = vcovs(joint)
    # fixest uses the minimum cluster count for the three multiway sandwich terms.
    df = min(covariance['Sector'][1], covariance['Department'][1])
    raw = sum(sign * v * d/(d+1) for sign, (v, d) in
              [(1, covariance['Sector']), (1, covariance['Department']),
               (-1, covariance['Sector-department'])]) * (df+1)/df

    # The published multiway sensitivity uses fixest's eigenvalue repair in
    # the historical 11–19 cell coordinates and common-plus-post worker slopes.
    # This nonlinear correction must precede re-expression with 101+.
    transform = []
    for step, model in enumerate([early, late]):
        cell = model['cell_values']
        ref = cell_id(1, 5, 1)
        for j in np.flatnonzero(model['counts'].sum(axis=0)):
            if j != ref:
                z = cell[j] - cell[ref]
                transform.append(np.r_[z, np.zeros(k1)] if step == 0 else np.r_[np.zeros(k0), z])
    for term in CONTROLS:
        if term not in early['names']:
            if term in late['names']:
                raise ValueError(f'Unexpected new endpoint control: {term}')
            continue
        first = np.zeros(k0+k1)
        first[early['names'].index(term)] = 1
        transform.append(first)
        if term in late['names']:
            diff = -first.copy()
            diff[k0 + late['names'].index(term)] = 1
            transform.append(diff)
    transform = np.stack(transform)
    vp = transform @ raw @ transform.T
    eigenvalues, vectors = np.linalg.eigh((vp + vp.T)/2)
    if eigenvalues.min() <= 0:
        vp = (vectors * np.maximum(eigenvalues, 1e-16)) @ vectors.T
    inverse = np.linalg.inv(transform)
    covariance['Sector and department'] = (inverse @ vp @ inverse.T, df)
    for o, f, g in itertools.product(PAID_STATUSES, range(2), range(1, 9)):
        top, num = cell_id(o, 9, f), cell_id(o, g, f)
        if any((m['counts'][:, [top, num]].sum(axis=0) == 0).any() for m in [early, late]):
            continue
        a = early['cell_values'][num] - early['cell_values'][top]
        b = late['cell_values'][num] - late['cell_values'][top]
        diff = np.r_[-a, b]
        for clustering, (v, df) in covariance.items():
            yield dict(occupation=o, formal=f, reference='101+', size=SIZES[g-1],
                       clustering=clustering, premium_2008=100*np.expm1(a @ early['beta']),
                       premium_2025=100*np.expm1(b @ late['beta']),
                       **contrasted(beta, v, diff, df))


def compare_production(direct, official):
    """Join on contrast definitions, then check complete cases and published units."""
    summaries = {}
    pooled_keys = ['model', 'occupation', 'formality', 'size', 'reference', 'clustering']
    year_keys = ['year', 'occupation', 'formal', 'size', 'reference']
    changes_keys = ['occupation', 'formal', 'size', 'reference', 'clustering']
    results = ['log_gap', 'se', 'df', 'p', 'ci_low', 'ci_high', 'premium']
    support = ['n_origin', 'n_destination', 'clusters_origin', 'clusters_destination']
    checks = [('contrasts', pooled_keys, results+support), ('annual_profiles', year_keys, results+support),
              ('endpoint_changes', changes_keys, results + ['premium_2008', 'premium_2025']),
              ('model_statistics', ['model'], ['n', 'coefficients', 'r2', 'within_r2', 'weighted_rmse']),
              ('coefficients', ['model', 'term'], ['coefficient']),
              ('covariances', ['model', 'clustering', 'term1', 'term2'], ['covariance'])]
    for table, keys, fields in checks:
        def extract(directory):
            source = directory / (table + '.csv')
            if not source.exists():
                source = source.with_suffix('.csv.gz')
            frame = pd.read_csv(source, usecols=keys+fields)
            if 'log_gap' in fields:
                frame = frame.loc[frame.log_gap.notna()]
            missing = frame[fields].isna()
            if table == 'contrasts':
                common = frame.model.eq('M0')
                if frame.loc[common, support].notna().any().any():
                    raise ValueError('M0 has a common profile across all employment categories.')
                missing.loc[common, support] = False
            if missing.any().any():
                raise ValueError(f'Missing results for an estimable row in {directory}/{table}')
            return frame.set_index(keys, verify_integrity=True).sort_index()[fields]

        x, y = extract(direct), extract(official)
        pd.testing.assert_index_equal(x.index, y.index)
        error = (x-y).abs().max()
        # Percent endpoints magnify errors relative to logs for large ratios.
        np.testing.assert_allclose(x, y, rtol=1e-7, atol=1e-8, equal_nan=True, err_msg=table)
        summaries[table] = dict(rows=len(x), maximum_absolute_error=error.to_dict())
    annual = pd.read_csv(direct / 'annual_statistics.csv').set_index('year')
    if list(annual.index) != YEARS:
        raise ValueError('Incomplete annual sample for the production comparison')
    result = dict(result='PASS', years=YEARS, reference='101+', employment_status_codes=PAID_STATUSES,
                  records=int(annual.raw_records.sum()), estimation_observations=int(annual.n.sum()),
                  relative_tolerance=1e-7, absolute_tolerance=1e-8,
                  comparison='Independent WLS from annual individual records against R estimates',
                  checks=summaries)
    out = direct / 'production_validation.json'
    out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--records', type=Path, default=ROOT / 'data/primary_records')
    p.add_argument('--out', type=Path, default=ROOT / 'build/verify_101_microdata')
    p.add_argument('--years', type=int, nargs='+', choices=YEARS, default=YEARS)
    p.add_argument('--compare', type=Path, help='directory containing fresh 101+ R model outputs')
    args = p.parse_args()
    if len(set(args.years)) != len(args.years):
        p.error('Specify each year once.')
    args.years.sort()
    if args.compare and args.years != YEARS:
        p.error('The comparison with the manuscript requires the complete period.')
    args.out.mkdir(exist_ok=True, parents=True)
    groups, annual, annual_stats, endpoints = {}, [], [], {}
    for year in args.years:
        raw, n = collect_year(args.records, year)
        fit_year = fit(raw, 'M2')
        cov_year = vcovs(fit_year)
        for row in contrast_rows(fit_year, 'M2', {'Sector-department': cov_year['Sector-department']}):
            row['year'] = year
            row['formal'] = int(row['formality'] == 'Formal')
            annual.append(row)
        annual_stats.append(dict(year=year, raw_records=n, **fit_year['stats']))
        pool(groups, raw)
        if year in (2008, 2025):
            endpoints[year] = fit_year
        print(f'{year} M2, {fit_year["stats"]["n"]:,} estimation observations', flush=True)
        del raw, fit_year
    pd.DataFrame(annual).to_csv(args.out / 'annual_profiles.csv', index=False)
    pd.DataFrame(annual_stats).to_csv(args.out / 'annual_statistics.csv', index=False)
    if set(endpoints) == {2008, 2025}:
        changes = endpoint_changes(endpoints[2008], endpoints[2025])
        pd.DataFrame(changes).to_csv(args.out / 'endpoint_changes.csv', index=False)
    rows, stats, coefficients, covariances = [], [], [], []
    for name in ['M0', 'M1_no_formality', 'M1', 'M2']:
        m = fit(groups, name)
        if m['stats']['n'] != sum(r['n'] for r in annual_stats):
            raise ValueError('Unexpected estimation sample')
        v = {s: item for s, item in vcovs(m).items() if s != 'Department'}
        rows.extend(contrast_rows(m, name, v))
        stats.append(dict(model=name, **m['stats']))
        coefficients.extend(dict(model=name, term=term, coefficient=b)
                            for term,b in zip(m['names'], m['beta']))
        for clustering, (matrix, _) in v.items():
            frame = pd.DataFrame(matrix, index=pd.Index(m['names'], name='term1'),
                                 columns=pd.Index(m['names'], name='term2'))
            covariances.append(frame.stack().rename('covariance').reset_index()
                               .assign(model=name, clustering=clustering))
    pd.DataFrame(rows).to_csv(args.out / 'contrasts.csv', index=False)
    pd.DataFrame(stats).to_csv(args.out / 'model_statistics.csv', index=False)
    pd.DataFrame(coefficients).to_csv(args.out / 'coefficients.csv', index=False)
    pd.concat(covariances, ignore_index=True).to_csv(args.out / 'covariances.csv.gz', index=False)
    print(json.dumps(stats, indent=2), flush=True)
    if args.compare:
        compare_production(args.out, args.compare)


if __name__ == '__main__':
    main()
