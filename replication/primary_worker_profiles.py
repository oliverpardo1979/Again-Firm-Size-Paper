"""Check detailed 2025 activities against the corrected, keyed sample."""
from pathlib import Path
import argparse
import re
import numpy as np
import pandas as pd
import geih_public_reader as src
from build_primary_input import ANALYSIS_STATUS_CODES

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('records', type=Path)
args = parser.parse_args()
out = ROOT / 'replication/formal_solo_output'
out.mkdir(exist_ok=True)
cache = ROOT / 'data/activity_audit'
cache.mkdir(exist_ok=True)
fields = set(src.KEY + ['RAMA4D_R4', 'P6430', 'FEX_C18'])
parts = []
for archive, z in src.archive_stream(2025):
    members = [n for n in z.namelist() if n.lower().endswith('.csv') and
               re.search(r'(^|/| - )ocupados', n, re.I)]
    assert members, archive
    for member in members:
        part = src.read_module(z, member, wanted=fields)
        assert set(part.columns) == fields, (archive, member)
        parts.append(part)
raw = pd.concat(parts, ignore_index=True)
assert len(parts) == 12 and set(raw.MES) == set(range(1, 13)) and not raw.duplicated(src.KEY).any()
d = pd.read_csv(args.records / 'complete_2025_private.csv')
d = d.loc[d.occupation.isin(ANALYSIS_STATUS_CODES)].merge(
    raw, on=src.KEY, how='left', validate='one_to_one', indicator=True)
assert set(d.occupation) == set(ANALYSIS_STATUS_CODES) and d._merge.eq('both').all()
assert d.P6430.replace({7: 8, 8: 9}).eq(d.occupation).all()
np.testing.assert_allclose(d.FEX_C18/12, d.weight, rtol=1e-12)
d['activity'] = d.RAMA4D_R4.where(d.RAMA4D_R4.gt(0))

# Preserve the original paper's CIIU Rev. 4 categories for the large-unit diagnostic.
# https://github.com/Kin-George/CJC-Monitor/blob/03e47b027b34be05815af35bdebbae31580bf97b/Code/GEIH_Bases/CreacionPanelLimpio2008-2025_2.do#L541-L684
groups = pd.read_csv(ROOT / 'replication/ciiu4_subactivities_2025.csv')
divisions = groups.assign(divisions=groups.divisions.str.split()).explode('divisions')
division_names = divisions.set_index(divisions.divisions.astype(int), verify_integrity=True).subrama_det
activity_rows = d[src.KEY].astype('int64').copy()
activity_rows['rama4d_clase'] = d.activity.astype('Int64').astype('string').str.zfill(4)
activity_rows['subrama_det'] = (d.activity // 100).map(division_names)
activity_rows.to_csv(cache / 'worker_activities_2025_private.csv', index=False)
solo = d.loc[d.formal.eq(1) & d['size'].eq(1)].copy()
rows = []
for higher, group in solo.groupby(solo.education.eq(6)):
    rows.append(dict(higher_education=higher, observations=len(group),
        own_account_pct=100*np.average(group.occupation.eq(4), weights=group.weight),
        mean_hourly_income_2025_cop=np.average(np.exp(group.log_primary), weights=group.weight),
        share_of_formal_solo_pct=100*group.weight.sum()/solo.weight.sum()))
pd.DataFrame(rows).to_csv(out / 'education_profiles_2025.csv', index=False)
high = solo.loc[solo.education.eq(6)]
activities = high.groupby('activity').agg(observations=('weight', 'size'), workers=('weight', 'sum'))
activities['share_of_higher_education_formal_solo_pct'] = 100*activities.workers/high.weight.sum()
selected = activities.loc[[6910, 6920]].reset_index().rename(columns={'activity': 'code'})
assert selected.observations.ge(20).all()
selected['activity'] = ['Legal services', 'Accounting, auditing and tax consultancy']
selected.drop(columns='workers').to_csv(out / 'selected_activities_2025.csv', index=False)
pd.DataFrame([
    dict(check='All current records matched public person keys', passed=True),
    dict(check='The seven harmonized employment codes and annualized survey weights agree with the public records', passed=True),
    dict(check='Legal and accounting services are the top two activities',
         passed=activities.workers.rank(ascending=False).loc[[6910, 6920]].tolist() == [1, 2]),
]).to_csv(out / 'checks.csv', index=False)
print(pd.DataFrame(rows).to_string(index=False))
print(selected.drop(columns='workers').to_string(index=False))
print('Ranks among activities:', activities.workers.rank(ascending=False).loc[[6910, 6920]].tolist())
