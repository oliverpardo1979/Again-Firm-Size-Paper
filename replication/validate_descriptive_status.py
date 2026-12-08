"""Check descriptive denominators, profiles and minimum-wage cells against annual person records."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from build_primary_input import ANALYSIS_STATUS_CODES, ROOT, SIZES, YEARS


def equal(a, b):
    np.testing.assert_allclose(a, b, rtol=1e-12, atol=1e-12, equal_nan=True)


def quantiles(values, weights):
    order = np.argsort(values)
    cdf = weights[order].cumsum()
    return values[order][np.searchsorted(cdf, cdf[-1]*np.array([.25, .5, .75]))]


def verify_size_profile(cells, people):
    assert cells.index.is_unique and set(cells.index) == set(SIZES)
    total_weight = people.weight.sum()
    for index, size in enumerate(SIZES, 1):
        group = people.loc[people['size'].eq(index)]
        row = cells.loc[size]
        mean = np.average(group.hourly, weights=group.weight) if len(group) >= 30 else np.nan
        equal([row.observations, row.workers, row.worker_share, row.mean_income],
              [len(group), group.weight.sum(), group.weight.sum()/total_weight, mean])


def verify_status(cells, totals, people, labels):
    assert set(totals.index) == set(labels.values()) | {'All workers'}
    assert len(cells) == len(labels)*len(SIZES)
    assert cells.index.is_unique and totals.index.is_unique
    for code, name in [(None, 'All workers'), *labels.items()]:
        g = people if code is None else people.loc[people.occupation.eq(code)]
        row = totals.loc[name]
        equal([row.observations, row.workers, row.employment_share, row.formal_share, row.mean_income],
              [len(g), g.weight.sum(), g.weight.sum()/people.weight.sum(),
               np.average(g.formal, weights=g.weight), np.average(g.hourly, weights=g.weight)])
        if code is not None:
            verify_size_profile(cells.loc[name], g)


def verify_minimum_wage(people, labels, tables):
    hourly = pd.read_csv(tables/'minimum_wage_bunching_2025.csv').set_index(['formality_en', 'firm_size'])
    monthly = pd.read_csv(tables/'minimum_wage_monthly_bunching_2025.csv').set_index(['formality_en', 'tamano_empresa'])
    status = pd.read_csv(tables/'minimum_wage_by_status_2025.csv').set_index(['formality_en', 'code'])
    assert len(hourly) == len(monthly) == 2*len(SIZES) and len(status) == 2*len(labels)
    hourly_minimum = 1423500*12/(45*52)
    for formal, panel in people.groupby('formal'):
        label = 'Formal workers' if formal else 'Informal workers'
        for group, g in panel.groupby('size'):
            weights = g.weight.to_numpy()
            key = label, SIZES[int(group)-1]
            for row, values in [(hourly.loc[key], g.hourly.to_numpy()/hourly_minimum),
                                (monthly.loc[key], g.primary_monthly.to_numpy()/1423500)]:
                equal([row.workers, row.share_within_formality], [weights.sum(), weights.sum()/panel.weight.sum()])
                equal([row.below_09, row.around_min, row.above_11],
                      [np.average(v, weights=weights) for v in (values < .9, (values >= .9) & (values <= 1.1), values > 1.1)])
                equal(row[['q25', 'median', 'q75']], quantiles(values, weights))
        for code, g in panel.groupby('occupation'):
            row = status.loc[(label, code)]
            assert row.status == labels[code]
            values = g.hourly.to_numpy()/hourly_minimum
            w = g.weight.to_numpy()
            equal([row.observations, row.workers, row.share_within_formality], [len(g), w.sum(), w.sum()/panel.weight.sum()])
            equal(row.around_min, np.average((values >= .9) & (values <= 1.1), weights=w) if len(g) >= 30 else np.nan)
            equal(row['median'], quantiles(values, w)[1] if len(g) >= 30 else np.nan)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--records', type=Path, default=ROOT/'data/primary_records')
    records = parser.parse_args().records
    tables = ROOT/'Paper/tables'
    labels = pd.read_csv(ROOT/'replication/employment_status_labels.csv').set_index('code').en.to_dict()
    assert set(labels) == set(ANALYSIS_STATUS_CODES)
    totals = pd.read_csv(tables/'descriptive_status_2008_2025.csv').set_index(['anio', 'status'])
    cells = pd.read_csv(tables/'descriptive_wage_by_status_year_size.csv').set_index(['anio', 'status', 'tamano_empresa'])
    by_formality = pd.read_csv(tables/'descriptive_wage_by_status_formality_year_size.csv').set_index(
        ['anio', 'status', 'formal_worker', 'tamano_empresa'])
    assert by_formality.index.is_unique and len(by_formality) == 2 * 2 * 2 * len(SIZES)
    annual = pd.read_csv(tables/'primary_income_descriptive_checks.csv').set_index('anio')
    assert annual.index.is_unique and set(annual.index) == set(YEARS)
    for year in YEARS:
        fields = ['occupation', 'size', 'formal', 'hours', 'weight', 'primary_monthly', 'price_factor']
        d = pd.read_csv(records/f'complete_{year}_private.csv', usecols=fields, float_precision='round_trip')
        assert set(d.occupation) == set(labels) and d.weight.gt(0).all()
        d['hourly'] = (12*d.primary_monthly)/(52*d.hours)*d.price_factor
        row = annual.loc[year]
        equal([row.observations, row.workers, row.mean_hourly, row.mean_weekly_hours, row.mean_monthly],
              [len(d), d.weight.sum(), np.average(d.hourly, weights=d.weight), np.average(d.hours, weights=d.weight),
               np.average(d.primary_monthly*d.price_factor, weights=d.weight)])
        if year in (2008, 2025):
            verify_status(cells.loc[year], totals.loc[year], d, labels)
            for code in (1, 4):
                for formal in (0, 1):
                    group = d.loc[d.occupation.eq(code) & d.formal.eq(formal)]
                    verify_size_profile(by_formality.loc[(year, labels[code], formal)], group)
        if year == 2025:
            verify_minimum_wage(d, labels, tables)
    print(f"Verified {len(YEARS)} annual populations, {len(totals)} status totals, {len(cells)} status–size cells, "
          f"{len(by_formality)} status–formality–size cells, "
          "and all hourly and monthly minimum-wage panels against annual GEIH records.")


if __name__ == '__main__':
    main()
