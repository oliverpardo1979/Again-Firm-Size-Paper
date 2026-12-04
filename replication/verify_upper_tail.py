"""Independent verification of the recent GEIH firm-size extension.

The estimation path joins P3069 directly from DANE's occupied-worker files
to the pre-extension annual individual records. The independent fits are
saved before comparing with estimates from the R production pipeline.
"""

import argparse
import json
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
from itertools import product
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from build_primary_input import ANALYSIS_STATUS_CODES, OCCUPATIONS, ROOT, SIZES
from scipy import sparse
from scipy.linalg import cho_factor, cho_solve
from scipy.stats import t
from verify_101_microdata import CONTROLS, EDU_CODES, contrasted, pool, vcovs
from verify_retained_records import check_person_files

YEARS = list(range(2021, 2026))
KEY = ['MES', 'DIRECTORIO', 'SECUENCIA_P', 'ORDEN']
RAW_FIELDS = KEY + ['P3069', 'FEX_C18', 'P6430', 'P6920']
COVARIATES = [
    'year',
    'sector',
    'department',
    'age',
    'education',
    'occupation',
    'female',
    'formal',
    'size',
    'weight',
    'log_primary',
]
LEVELS = {'collapsed': SIZES, 'detailed': [*SIZES[:-1], '101-200', '201+']}
STATUS_INDEX = {code: i for i, code in enumerate(ANALYSIS_STATUS_CODES)}
RAW_CELLS = np.array(list(product(ANALYSIS_STATUS_CODES, range(1, 11), range(2))))


def verify_year_input(year, records, archives, manifest, enriched=None):
    baseline = pd.read_csv(records / f'complete_{year}_private.csv', usecols=KEY + COVARIATES)
    baseline = baseline.loc[baseline.occupation.isin(ANALYSIS_STATUS_CODES)]
    if not baseline.year.eq(year).all() or baseline[KEY].duplicated().any():
        raise ValueError(f'Invalid original annual records in {year}')
    pieces, hashes = [], []
    for spec in manifest:
        if spec['year'] != year:
            continue
        path = archives / spec['filename']
        digest = sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(4 * 1024**2), b''):
                digest.update(block)
        if path.stat().st_size != spec['bytes'] or digest.hexdigest() != spec['sha256']:
            raise ValueError(f'Original DANE archive has unexpected size or checksum: {path.name}')
        hashes.append(spec['sha256'])
        with ExitStack() as stack:
            z = stack.enter_context(ZipFile(path))
            nested = [
                n
                for n in z.namelist()
                if Path(n).name.upper().startswith('CSV') and n.lower().endswith('.zip')
            ]
            if nested:
                if len(nested) != 1:
                    raise ValueError(f'Ambiguous CSV archive in {path.name}')
                z = stack.enter_context(ZipFile(BytesIO(z.read(nested[0]))))
            modules = [name for name in z.namelist() if Path(name).name.lower() == 'ocupados.csv']
            if not modules:
                raise ValueError(f'Missing occupied-worker file in {path.name}')
            for name in modules:
                with z.open(name) as stream:
                    header = stream.readline().decode('latin1')
                sep = max([';', ',', '\t'], key=header.count)
                with z.open(name) as stream:
                    selected = pd.read_csv(
                        stream,
                        sep=sep,
                        encoding='latin1',
                        dtype=str,
                        usecols=lambda h: h.strip('ï»¿').upper() in RAW_FIELDS,
                    )
                selected.columns = [c.strip('ï»¿').upper() for c in selected]
                for c in KEY:
                    selected[c] = pd.to_numeric(selected[c].str.replace(',', '', regex=False)).astype('int64')
                for c in ['P3069', 'P6430', 'P6920']:
                    selected[c] = pd.to_numeric(selected[c])
                w = selected.FEX_C18.str.strip()
                thousands = (
                    (w.str.contains('.', regex=False) & w.str.contains(',', regex=False))
                    | w.str.count(',').gt(1)
                ).fillna(False)
                w = w.where(~thousands, w.str.replace(',', '', regex=False))
                selected['FEX_C18'] = pd.to_numeric(w.str.replace(',', '.', regex=False))
                pieces.append(selected[RAW_FIELDS])
    if len(pieces) != 12:
        raise ValueError(f'Expected twelve occupied-worker modules for {year}, found {len(pieces)}')
    raw = pd.concat(pieces, ignore_index=True)
    if raw[KEY].duplicated().any() or set(raw.MES) != set(range(1, 13)):
        raise ValueError(f'Nonunique DANE person-months or incomplete year: {year}')
    data = baseline.merge(raw, how='left', on=KEY, validate='one_to_one', indicator=True)
    if not data._merge.eq('both').all():
        raise ValueError(f'Selected person-month absent from DANE archive in {year}')
    raw_size = data.P3069.to_numpy()
    if not (
        np.isin(raw_size, np.arange(1, 11)).all() and np.array_equal(np.minimum(9, raw_size), data['size'])
    ):
        raise ValueError(f'P3069 does not reproduce the pre-extension 101+ variable in {year}')
    np.testing.assert_allclose(data.FEX_C18 / 12, data.weight, rtol=1e-10, atol=1e-9)
    np.testing.assert_array_equal(data.P6430.replace({7: 8, 8: 9}), data.occupation)
    np.testing.assert_array_equal(data.P6920.map({1: 1, 2: 0}), data.formal)
    data['size'] = raw_size.astype(int)
    if enriched:
        production = pd.read_csv(enriched / f'complete_{year}_private.csv', usecols=KEY + COVARIATES)
        x = data.set_index(KEY, verify_integrity=True).sort_index()[COVARIATES]
        y = production.set_index(KEY, verify_integrity=True).sort_index()[COVARIATES]
        pd.testing.assert_index_equal(x.index, y.index, exact=False)
        np.testing.assert_allclose(x, y, rtol=1e-11, atol=1e-10, err_msg=f'Enriched records {year}')
    return data[KEY + COVARIATES], {
        'year': year,
        'archives_verified': len(hashes),
        'modules': len(pieces),
        'matched_rows': len(data),
        'unmatched_rows': 0,
        'original_weight_max_absolute_error': float((data.FEX_C18 / 12 - data.weight).abs().max()),
        'observations_101_200': int((raw_size == 9).sum()),
        'observations_201_plus': int((raw_size == 10).sum()),
    }


def within_year(d):
    """Build the within-sector/department Gram matrices and support from individual rows."""
    keep = d.groupby(['sector', 'department']).weight.transform('size').gt(1)
    data = d.loc[keep].copy().sort_values(['sector', 'department']).reset_index(drop=True)
    n = len(data)
    codes = (
        data.occupation.map(STATUS_INDEX).to_numpy(int) * 10 + data['size'].to_numpy(int) - 1
    ) * 2 + data.formal.to_numpy(int)
    cells = sparse.csr_matrix((np.ones(n), (np.arange(n), codes)), shape=(n, len(RAW_CELLS)))
    age = data.age.to_numpy() / 100
    controls = sparse.csr_matrix(
        np.column_stack(
            [data.female, age, age**2, *[data.education.eq(e) for e in EDU_CODES], data.log_primary]
        )
    )
    z = sparse.hstack([cells, controls], format='csr')
    w = data.weight.to_numpy()
    moments = {}
    data['cluster'] = data.sector.astype(int) * 1000 + data.department.astype(int)
    for key, idx in data.groupby(['sector', 'department'], sort=False).indices.items():
        rows = slice(idx[0], idx[-1] + 1)
        if len(idx) != idx[-1] - idx[0] + 1:
            raise ValueError('Noncontiguous fixed-effect group')
        x = z[rows]
        wx = x.multiply(w[rows, None])
        sums = np.asarray(wx.sum(axis=0)).ravel()
        gram = (x.T @ wx).toarray()
        raw = np.array([w[rows].sum(), sums[-1], gram[-1, -1]])
        gram -= np.outer(sums, sums) / raw[0]
        moments[tuple(int(v) for v in key)] = (gram, np.bincount(codes[rows], minlength=len(RAW_CELLS)), raw)
    data['weight_sq'] = w**2
    support = (
        data.groupby(['year', 'sector', 'cluster', 'occupation', 'size', 'formal'])
        .agg(n=('weight', 'size'), weight_sum=('weight', 'sum'), w2=('weight_sq', 'sum'))
        .reset_index()
    )
    return moments, support, len(d) - n


def model_design(classification, model, group_counts):
    top = len(LEVELS[classification])
    occ, raw_size, formal = RAW_CELLS.T
    size = np.minimum(raw_size, top)
    counts = group_counts.reshape(len(group_counts), len(STATUS_INDEX), 10, 2)
    if top == 9:
        counts = np.concatenate([counts[:, :, :8], counts[:, :, 8:].sum(axis=2, keepdims=True)], axis=2)
    observed = counts.sum(axis=0)
    terms = {}
    if model == 'M0':
        for g in range(1, top):
            terms['tamano_empresa::' + LEVELS[classification][g - 1]] = size == g
        terms['formal'] = formal
        for o in ANALYSIS_STATUS_CODES:
            if o != 3 and observed[STATUS_INDEX[o]].sum():
                terms['posicion_ocupacional_label::' + OCCUPATIONS[o - 1]] = occ == o
        for g in range(1, top):
            terms['formal:tamano_empresa::' + LEVELS[classification][g - 1]] = (size == g) & (formal == 1)
    elif model == 'M1':
        for o, g in product(ANALYSIS_STATUS_CODES, range(1, top + 1)):
            if (o, g) != (1, top) and observed[STATUS_INDEX[o], g - 1].sum():
                terms[f'os::o{o}_g{g:02}'] = (occ == o) & (size == g)
        for o in ANALYSIS_STATUS_CODES:
            if observed[STATUS_INDEX[o], :, 1].sum():
                terms[f'occ::{o}:formal'] = (occ == o) & (formal == 1)
    elif model == 'M2':
        for o, g, f in product(ANALYSIS_STATUS_CODES, range(1, top + 1), [0, 1]):
            if (o, g, f) != (1, top, 1) and observed[STATUS_INDEX[o], g - 1, f]:
                terms[f'osf::o{o}_g{g:02}_f{f}'] = (occ == o) & (size == g) & (formal == f)
    else:
        raise ValueError(model)
    design = np.zeros((len(RAW_CELLS) + len(CONTROLS), len(terms) + len(CONTROLS)))
    design[: len(RAW_CELLS), : len(terms)] = np.column_stack(list(terms.values()))
    design[len(RAW_CELLS) :, len(terms) :] = np.eye(len(CONTROLS))
    return design, list(terms) + CONTROLS, counts


def fit(groups, classification, model):
    total = sum(block[0] for block in groups.values())
    group_counts = np.stack([block[1] for block in groups.values()])
    design, names, counts = model_design(classification, model, group_counts)
    gram = design.T @ total[:-1, :-1] @ design
    xy = design.T @ total[:-1, -1]
    identified = np.diag(gram) > 1e-9
    design = design[:, identified]
    names = [term for term, use in zip(names, identified) if use]
    chol = cho_factor(gram[np.ix_(identified, identified)])
    coefficient = cho_solve(chol, xy[identified])
    residual = np.r_[-design @ coefficient, 1]
    score = np.stack([design.T @ (block[0][:-1] @ residual) for block in groups.values()])
    influence = cho_solve(chol, score.T).T
    sse = total[-1, -1] - xy[identified] @ coefficient
    raw = sum(block[2] for block in groups.values())
    scales = np.array([100 if name == 'edad' else 10000 if name == 'edad2' else 1 for name in names])
    stats = {
        'n': int(counts.sum()),
        'coefficients': len(names),
        'r2': 1 - sse / (raw[2] - raw[1] ** 2 / raw[0]),
        'within_r2': 1 - sse / total[-1, -1],
        'weighted_rmse': np.sqrt(sse / raw[0]),
        'worker_years': raw[0],
        'clusters_sd': len(groups),
        'clusters_sector': len({key[0] for key in groups}),
    }
    vectors = design[: len(RAW_CELLS)].reshape(len(STATUS_INDEX), 10, 2, len(names))
    return {
        'names': names,
        'classification': classification,
        'model': model,
        'counts': counts,
        'cell': vectors,
        'beta': coefficient / scales,
        'influence': influence / scales,
        'groups': np.array(list(groups)),
        'stats': stats,
    }


def canonical_coordinates(m):
    """Map cell intercepts to private formal 11–19 for the nonlinear PSD repair."""
    counts = m['counts'].sum(axis=0)
    base = m['cell'][0, 4, 1]
    return [m['cell'][o, g, f] - base for o, g, f in zip(*np.nonzero(counts)) if (o, g, f) != (0, 4, 1)]


def multiway(m, transform):
    covariance = vcovs(m)
    df = min(covariance['Sector'][1], covariance['Department'][1])

    def by(cl):
        matrix, degrees = covariance[cl]
        return matrix * degrees / (degrees + 1)

    raw = (by('Sector') + by('Department') - by('Sector-department')) * (df + 1) / df
    change = np.stack(transform)
    canonical = change @ raw @ change.T
    values, vectors = np.linalg.eigh((canonical + canonical.T) / 2)
    if values.min() <= 0:
        canonical = (vectors * np.maximum(values, 1e-16)) @ vectors.T
    inverse = np.linalg.inv(change)
    covariance['Sector and department'] = (inverse @ canonical @ inverse.T, df)
    return covariance


def annual_cov(m):
    control_rows = np.eye(len(m['beta']))[[m['names'].index(c) for c in CONTROLS if c in m['names']]]
    return multiway(m, canonical_coordinates(m) + list(control_rows))


def contrast_profiles(m, covariance, include_missing=False):
    model = m['model']
    levels = LEVELS[m['classification']]
    top = len(levels) - 1
    for o in [0] if model == 'M0' else ANALYSIS_STATUS_CODES:
        ix = 0 if model == 'M0' else STATUS_INDEX[o]
        for f in [0] if model == 'M1' else [0, 1]:
            formality = 'Common within status' if model == 'M1' else ['Informal', 'Formal'][f]
            for g in range(top):
                if model == 'M0':
                    n = m['counts'][:, :, :, f].sum(axis=1)
                elif model == 'M1':
                    n = m['counts'][:, ix].sum(axis=-1)
                else:
                    n = m['counts'][:, ix, :, f]
                empty = (n[:, [g, top]].sum(axis=0) == 0).any()
                if empty and not include_missing:
                    continue
                z = m['cell'][ix, g, f] - m['cell'][ix, top, f]
                support = {
                    'n_origin': n[:, top].sum(),
                    'n_destination': n[:, g].sum(),
                    'clusters_origin': np.count_nonzero(n[:, top]),
                    'clusters_destination': np.count_nonzero(n[:, g]),
                }
                for cl, (v, df) in covariance.items():
                    result = {'df': df} if empty else contrasted(m['beta'], v, z, df)
                    yield dict(
                        classification=m['classification'],
                        model=model,
                        occupation=o,
                        formal=f,
                        formality=formality,
                        reference=levels[-1],
                        size=levels[g],
                        clustering=cl,
                        **support,
                        **result,
                    )


def endpoint_change(early, late):
    k0, k1 = len(early['beta']), len(late['beta'])
    keys = np.unique(np.vstack([early['groups'], late['groups']]), axis=0)
    order = {tuple(key): i for i, key in enumerate(keys)}
    scores = np.zeros((len(keys), k0 + k1))
    for m, cols in [(early, slice(0, k0)), (late, slice(k0, None))]:
        scores[[order[tuple(key)] for key in m['groups']], cols] = m['influence']
    beta = np.r_[early['beta'], late['beta']]
    joint = {
        'beta': beta,
        'influence': scores,
        'groups': keys,
        'stats': {'n': early['stats']['n'] + late['stats']['n']},
    }
    transform = [np.r_[v, np.zeros(k1)] for v in canonical_coordinates(early)]
    transform.extend(np.r_[np.zeros(k0), v] for v in canonical_coordinates(late))
    for term in CONTROLS:
        first = np.zeros(len(beta))
        if term in early['names']:
            first[early['names'].index(term)] = 1
            transform.append(first)
        if term in late['names']:
            post = -first
            post[k0 + late['names'].index(term)] = 1
            transform.append(post)
    cov = multiway(joint, transform)
    levels = LEVELS[early['classification']]
    top = len(levels) - 1
    for o, g, f in product(range(len(STATUS_INDEX)), range(top), [0, 1]):
        if any((m['counts'][:, o, [g, top], f].sum(axis=0) == 0).any() for m in [early, late]):
            continue
        a = early['cell'][o, g, f] - early['cell'][o, top, f]
        b = late['cell'][o, g, f] - late['cell'][o, top, f]
        p0 = 100 * np.expm1(a @ early['beta'])
        p1 = 100 * np.expm1(b @ late['beta'])
        for cl, (v, df) in cov.items():
            var_early = a @ v[:k0, :k0] @ a
            var_late = b @ v[k0:, k0:] @ b
            covariance_years = a @ v[:k0, k0:] @ b
            yield dict(
                classification=early['classification'],
                occupation=ANALYSIS_STATUS_CODES[o],
                formal=f,
                reference=levels[top],
                size=levels[g],
                clustering=cl,
                premium_2021=p0,
                premium_2025=p1,
                change_pp=p1 - p0,
                var_log_2021=var_early,
                var_log_2025=var_late,
                cov_log_2021_2025=covariance_years,
                **contrasted(beta, v, np.r_[-a, b], df),
            )


def formality_tests(m, covariance):
    for o in range(len(STATUS_INDEX)):
        empty = (m['counts'][:, o, 8:10, :].sum(axis=0) == 0).any()
        z = m['cell'][o, 8, 1] - m['cell'][o, 9, 1] - (m['cell'][o, 8, 0] - m['cell'][o, 9, 0])
        for cl, (v, df) in covariance.items():
            if empty:
                yield {
                    'classification': 'detailed',
                    'occupation': ANALYSIS_STATUS_CODES[o],
                    'size': '101-200',
                    'reference': '201+',
                    'clustering': cl,
                    'df': df,
                }
                continue
            stat = contrasted(m['beta'], v, z, df)
            ci = t.ppf(0.975, df) * stat['se']
            yield {
                'classification': 'detailed',
                'occupation': ANALYSIS_STATUS_CODES[o],
                'size': '101-200',
                'reference': '201+',
                'clustering': cl,
                'log_difference': stat['log_gap'],
                'se': stat['se'],
                'df': df,
                'p': stat['p'],
                'ci_low_log': stat['log_gap'] - ci,
                'ci_high_log': stat['log_gap'] + ci,
            }


def cell_support(support, cl):
    levels = LEVELS[cl]
    grid = pd.MultiIndex.from_product(
        [ANALYSIS_STATUS_CODES, range(1, len(levels) + 1), [0, 1]], names=['occupation', 'size_id', 'formal']
    )
    x = support.assign(size_id=support['size'].clip(upper=len(levels)), department=support.cluster % 1000)
    table = (
        x.groupby(grid.names)
        .agg(
            n=('n', 'sum'),
            weight_sum=('weight_sum', 'sum'),
            w2=('w2', 'sum'),
            years=('year', 'nunique'),
            clusters_sd=('cluster', 'nunique'),
            clusters_sector=('sector', 'nunique'),
            departments=('department', 'nunique'),
        )
        .reindex(grid, fill_value=0)
        .reset_index()
    )
    table['kish_n'] = (table.weight_sum**2 / table.w2.where(table.w2.gt(0))).fillna(0)
    table['size'] = table.size_id.map(dict(enumerate(levels, 1)))
    table['adequate_support'] = table.n.ge(30) & table.clusters_sd.ge(10)
    return table.drop(columns='w2').assign(classification=cl)


def estimate(records, output):
    pooled, endpoints, individual_support = {}, {}, []
    pooled_rows, annual_rows, change_rows, coefficients, covariances, tests, stats, cells = (
        [] for _ in range(8)
    )
    singletons = fe_groups = 0
    for year, records_year in records:
        groups, support, skipped = within_year(records_year)
        individual_support.append(support)
        singletons += skipped
        fe_groups += len(groups)
        for cl in LEVELS:
            m = fit(groups, cl, 'M2')
            v = annual_cov(m)
            for row in contrast_profiles(m, v):
                row['year'] = year
                annual_rows.append(row)
            if year in (2021, 2025):
                endpoints[cl, year] = m
        pool(pooled, groups)
        print(f'{year}: {len(records_year) - skipped:,} estimation observations', flush=True)
    population = pd.concat(individual_support, ignore_index=True)
    cell_years = []
    for cl in LEVELS:
        cells.append(cell_support(population, cl))
        for year in YEARS:
            cell_years.append(cell_support(population[population.year.eq(year)], cl).assign(year=year))
        change_rows.extend(endpoint_change(endpoints[cl, 2021], endpoints[cl, 2025]))
        for model in ['M0', 'M1', 'M2']:
            m = fit(pooled, cl, model)
            v = {k: p for k, p in vcovs(m).items() if k != 'Department'}
            stats.append(
                dict(
                    classification=cl, model=model, n_singletons=singletons, fe_groups=fe_groups, **m['stats']
                )
            )
            pooled_rows.extend(contrast_profiles(m, v, include_missing=True))
            if cl == 'detailed' and model == 'M2':
                tests.extend(formality_tests(m, v))
            coefficients.extend(
                {'classification': cl, 'model': model, 'term': n, 'coefficient': b}
                for n, b in zip(m['names'], m['beta'])
            )
            for cluster, (matrix, _) in v.items():
                frame = pd.DataFrame(
                    matrix,
                    index=pd.Index(m['names'], name='term1'),
                    columns=pd.Index(m['names'], name='term2'),
                )
                covariances.append(
                    frame.stack()
                    .rename('covariance')
                    .reset_index()
                    .assign(classification=cl, model=model, clustering=cluster)
                )
    annual_support = pd.concat(cell_years, ignore_index=True)
    annual = pd.DataFrame(annual_rows)
    cg = ['classification', 'year', 'occupation', 'formal']
    sizes = annual_support[cg + ['size', 'weight_sum']]
    annual = annual.merge(
        sizes.rename(columns={'weight_sum': 'workers_destination'}), on=cg + ['size'], validate='many_to_one'
    )
    annual = annual.merge(
        sizes.rename(columns={'weight_sum': 'workers_origin', 'size': 'reference'}),
        on=cg + ['reference'],
        validate='many_to_one',
    )
    annual['reportable'] = is_supported(annual)
    changes = pd.DataFrame(change_rows)
    key = ['classification', 'occupation', 'formal', 'size', 'reference', 'clustering']
    for yr in (2021, 2025):
        sup = annual.loc[
            annual.year.eq(yr), key + SUPPORT + ['workers_origin', 'workers_destination', 'reportable']
        ]
        changes = changes.merge(
            sup.rename(columns={c: c + '_' + str(yr) for c in sup if c not in key}),
            on=key,
            validate='one_to_one',
        )
    changes['reportable'] = changes.reportable_2021 & changes.reportable_2025
    pooled_frame = pd.DataFrame(pooled_rows)
    pooled_frame['reportable'] = is_supported(pooled_frame) & ~(
        pooled_frame.occupation.isin([2, 5]) & pooled_frame['size'].eq('Solo')
    )
    tests_frame = pd.DataFrame(tests)
    adequate = (
        pooled_frame.query('classification == "detailed" and model == "M2" and size == "101-200"')
        .groupby(['occupation', 'clustering'])
        .reportable.agg(['all', 'count'])
    )
    adequate['reportable_check'] = adequate['all'] & adequate['count'].eq(2)
    tests_frame = tests_frame.merge(
        adequate.reportable_check.rename('reportable'),
        how='left',
        on=['occupation', 'clustering'],
        validate='one_to_one',
    )
    tests_frame['reportable'] = tests_frame.reportable.eq(True)
    outputs = {
        'pooled_contrasts': pooled_frame,
        'pooled_statistics': pd.DataFrame(stats),
        'pooled_coefficients': pd.DataFrame(coefficients),
        'pooled_cells': pd.concat(cells, ignore_index=True),
        'pooled_formality_tests': tests_frame,
        'annual_profiles': annual,
        'dynamic_endpoint_changes': changes,
        'annual_cell_support': annual_support,
    }
    for name, frame in outputs.items():
        frame.to_csv(output / (name + '.csv'), index=False)
    pd.concat(covariances, ignore_index=True).to_csv(output / 'pooled_covariances.csv.gz', index=False)


SUPPORT = ['n_origin', 'n_destination', 'clusters_origin', 'clusters_destination']


def is_supported(x):
    return (
        x.n_origin.ge(30) & x.n_destination.ge(30) & x.clusters_origin.ge(10) & x.clusters_destination.ge(10)
    )


def compare(scratch, production, source_summary, report):
    profile_keys = ['classification', 'occupation', 'formal', 'size', 'reference', 'clustering']
    pooled_keys = ['classification', 'model', 'occupation', 'formality', 'size', 'reference', 'clustering']
    cell_keys = ['classification', 'occupation', 'formal', 'size', 'size_id']
    numeric = ['log_gap', 'se', 'df', 'p', 'premium', 'ci_low', 'ci_high']
    checks = {}
    tests = [
        ('pooled_coefficients', ['classification', 'model', 'term'], ['coefficient'], None),
        (
            'pooled_covariances',
            ['classification', 'model', 'clustering', 'term1', 'term2'],
            ['covariance'],
            None,
        ),
        (
            'pooled_statistics',
            ['classification', 'model'],
            [
                'n',
                'coefficients',
                'n_singletons',
                'fe_groups',
                'clusters_sd',
                'clusters_sector',
                'worker_years',
                'r2',
                'within_r2',
                'weighted_rmse',
            ],
            None,
        ),
        (
            'pooled_cells',
            cell_keys,
            ['n', 'years', 'clusters_sd', 'clusters_sector', 'weight_sum', 'kish_n'],
            None,
        ),
        ('pooled_contrasts', pooled_keys, numeric + SUPPORT + ['reportable'], 'log_gap'),
        (
            'pooled_formality_tests',
            ['classification', 'occupation', 'size', 'reference', 'clustering'],
            ['log_difference', 'se', 'df', 'p', 'ci_low_log', 'ci_high_log', 'reportable'],
            'log_difference',
        ),
        (
            'annual_profiles',
            profile_keys + ['year'],
            numeric + SUPPORT + ['workers_origin', 'workers_destination', 'reportable'],
            None,
        ),
        (
            'dynamic_endpoint_changes',
            profile_keys,
            numeric
            + [
                'premium_2021',
                'premium_2025',
                'change_pp',
                'reportable',
                'var_log_2021',
                'var_log_2025',
                'cov_log_2021_2025',
            ]
            + [
                t + '_' + str(y)
                for y in (2021, 2025)
                for t in SUPPORT + ['workers_origin', 'workers_destination']
            ],
            None,
        ),
        (
            'annual_cell_support',
            cell_keys + ['year'],
            [
                'n',
                'weight_sum',
                'clusters_sd',
                'clusters_sector',
                'kish_n',
                'departments',
                'adequate_support',
            ],
            None,
        ),
    ]
    for name, keys, cols, predicate in tests:
        ext = '.csv.gz' if name == 'pooled_covariances' else '.csv'
        direct = pd.read_csv(scratch / (name + ext))
        official = pd.read_csv(production / (name + ext))
        if 'specification' in official:
            official['classification'] = official.specification.replace({'split': 'detailed'})
        if name == 'annual_cell_support':
            official = official.rename(
                columns={'workers': 'weight_sum', 'clusters': 'clusters_sd', 'sectors': 'clusters_sector'}
            )
        excluded = 0
        if predicate:
            d = direct.set_index(keys, verify_integrity=True).sort_index()
            r = official.set_index(keys, verify_integrity=True).sort_index()
            pd.testing.assert_index_equal(d.index, r.index)
            pd.testing.assert_series_equal(d[predicate].isna(), r[predicate].isna())
            missing = r[predicate].isna()
            pd.testing.assert_frame_equal(d.loc[missing, cols].isna(), r.loc[missing, cols].isna())
            columns = ['df', 'reportable'] + ([*SUPPORT] if name == 'pooled_contrasts' else [])
            np.testing.assert_array_equal(
                d.loc[missing, columns].astype(float), r.loc[missing, columns].astype(float)
            )
            direct = direct.loc[direct[predicate].notna()]
            missing = official[predicate].isna()
            if official.loc[missing, 'reportable'].any() or official.loc[missing, 'se'].notna().any():
                raise ValueError(f'Empty contrast has a test or reportable flag in {name}')
            excluded = int(missing.sum())
            official = official.loc[~missing]
        x = direct.set_index(keys, verify_integrity=True).sort_index()[cols]
        y = official.set_index(keys, verify_integrity=True).sort_index()[cols]
        pd.testing.assert_index_equal(x.index, y.index)
        if x.isna().any().any() or y.isna().any().any():
            raise ValueError(f'Incomplete numerical output: {name}')
        a, b = x.astype(float), y.astype(float)
        np.testing.assert_allclose(a, b, rtol=1e-7, atol=1e-8, err_msg=name)
        checks[name] = {
            'rows': len(x),
            'excluded_unestimable_rows': excluded,
            'max_absolute_error': (a - b).abs().max().to_dict(),
        }
    historical = pd.read_csv(ROOT / 'replication/status_output/annual_profiles.csv')
    historical = historical[historical.year.isin(YEARS)]
    recent = pd.read_csv(scratch / 'annual_profiles.csv').query(
        'classification == "collapsed" and clustering == "Sector-department"'
    )
    keys = ['year', 'occupation', 'formal', 'size', 'reference']
    x = recent.set_index(keys, verify_integrity=True).sort_index()[numeric + SUPPORT]
    y = historical.set_index(keys, verify_integrity=True).sort_index()[numeric + SUPPORT]
    pd.testing.assert_index_equal(x.index, y.index)
    np.testing.assert_allclose(x, y, rtol=1e-7, atol=1e-8, err_msg='Earlier manuscript annual regressions')
    checks['published_101_annual_bridge'] = {
        'rows': len(x),
        'max_absolute_error': (x - y).abs().max().to_dict(),
    }
    result = {
        'result': 'PASS',
        'years': YEARS,
        'reference_by_classification': {'collapsed': '101+', 'detailed': '201+'},
        'inputs': source_summary,
        'method': 'Independent individual WLS with weighted sector-department-year centering',
        'relative_tolerance': 1e-7,
        'absolute_tolerance': 1e-8,
        'checks': checks,
    }
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print('Independent input and regression validation passed.', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        '--raw-dir',
        required=True,
        type=Path,
        help='Original 2021–2025 DANE archives from the source manifest',
    )
    p.add_argument(
        '--baseline-records',
        required=True,
        type=Path,
        help='Original annual complete_YEAR_private.csv records with 101+',
    )
    p.add_argument(
        '--enriched',
        type=Path,
        default=ROOT / 'build/upper_tail_records',
        help='Yearly records prepared for the R fit',
    )
    p.add_argument('--production', type=Path, default=ROOT / 'replication/upper_tail_output')
    p.add_argument('--prior-enriched', type=Path,
                   help='Optional earlier P3069 person files to compare by individual key and all columns')
    p.add_argument('--work', type=Path, default=ROOT / 'build/upper_tail_independent')
    p.add_argument(
        '--report', type=Path, default=ROOT / 'replication/upper_tail_output/independent_validation.json'
    )
    args = p.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((ROOT / 'replication/primary_income_output/raw_source_manifest.json').read_text())
    retained = pd.read_csv(args.production / 'retained_records.csv').set_index('year', verify_integrity=True)
    if set(retained.index) != set(YEARS) or not retained.before_sha256.eq(retained.after_sha256).all():
        raise ValueError('Incomplete before/after record identity for the five P3069 years')
    source = []

    def records():
        for year in YEARS:
            d, audit = verify_year_input(year, args.baseline_records, args.raw_dir, manifest, args.enriched)
            if len(d) != retained.at[year, 'matched_observations']:
                raise ValueError(f'Person count differs from the verified seven-status file for {year}')
            name = f'complete_{year}_private.csv'
            audit['record_identity'] = check_person_files(args.enriched / name, retained.at[year, 'after_sha256'],
                len(d), args.prior_enriched / name if args.prior_enriched is not None else None)
            source.append(audit)
            yield year, d

    estimate(records(), args.work)
    compare(args.work, args.production, source, args.report)


if __name__ == '__main__':
    main()
