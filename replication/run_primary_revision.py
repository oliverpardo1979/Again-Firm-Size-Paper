"""Refresh empirical outputs in dependency order using the corrected local input."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--rscript', default=shutil.which('Rscript') or r'C:\Program Files\R\R-4.5.2\bin\Rscript.exe')
parser.add_argument('--suite', choices=('primary', 'upper-tail', 'worker-profiles'), default='primary')
parser.add_argument('--start', help='Resume at this script within the selected suite')
parser.add_argument('--records', type=Path, default=ROOT / 'data/primary_records',
                    help='Complete annual person records for the time interactions, upper tail and 2025 activity profiles')
args = parser.parse_args()
primary_steps = [
    'reconcile_regressions.R', 'update_regression_tables.py',
    'preferred_extensions.R', 'build_preferred_tables.py',
    'income_counterfactuals.R', 'build_counterfactual_tables.py',
    'quadratic_preferred.R', 'build_quadratic_tables.py',
    'inference_audit_prepare.py', 'build_inference_tables.py',
    'plot_reconciled_regressions.R', 'plot_preferred_extensions.R',
    'plot_quadratic_preferred.R',
    'descriptive_statistics.R', 'minimum_wage_distributions.R',
    'update_descriptive_assets.py', 'check_descriptive_reference.R', 'plot_sector_income.R',
    'plot_status_formality_income.R',
    'status_interactions.R', 'status_extensions.R',
    'build_status_tables.py', 'plot_status_results.R', 'plot_status_coefficients.R',
    'plot_employment_size_heatmap.R', 'validate_status_results.py',
    'time_interactions.py', 'validate_time_interactions.R', 'build_time_tables.py',
    'plot_time_interactions.R',
]
upper_tail_steps = [
    'prepare_upper_tail.py', 'upper_tail_pooled.R', 'upper_tail_dynamics.R',
    'upper_tail_benchmarks.R', 'upper_tail_scenarios.py', 'verify_upper_tail.py',
    'build_upper_tail_benchmarks.py', 'build_upper_tail_appendix.py', 'plot_upper_tail.R',
]
worker_profile_steps = ['primary_worker_profiles.py', 'audit_formal_solo_education.R',
                        'audit_own_account_large_firms.R']
steps = {'primary': primary_steps, 'upper-tail': upper_tail_steps, 'worker-profiles': worker_profile_steps}[args.suite]
if args.start:
    if args.start not in steps:
        parser.error(f'{args.start} is not in the {args.suite} suite')
    steps = steps[steps.index(args.start):]
raw_dir = os.environ.get('GEIH_RAW_DIR')
if set(steps) & {'prepare_upper_tail.py', 'verify_upper_tail.py', 'primary_worker_profiles.py'} and not raw_dir:
    parser.error('Set GEIH_RAW_DIR to the directory containing the DANE archives.')
log_directories = {'primary': 'primary_revision_logs', 'upper-tail': 'upper_tail_logs',
                   'worker-profiles': 'worker_profile_logs'}
logs = ROOT / 'build' / log_directories[args.suite]
logs.mkdir(parents=True, exist_ok=True)
for step in steps:
    command = ([args.rscript, '--vanilla'] if step.endswith('.R') else [sys.executable])
    command.append(str(ROOT / 'replication' / step))
    if step in ('prepare_upper_tail.py', 'time_interactions.py'):
        command.extend(['--records', str(args.records.resolve())])
    if step == 'primary_worker_profiles.py':
        command.append(str(args.records.resolve()))
    if step == 'verify_upper_tail.py':
        command.extend(['--raw-dir', str(Path(raw_dir).resolve()),
                        '--baseline-records', str(args.records.resolve())])
    print('Running ' + step, flush=True)
    with (logs / (step + '.log')).open('w', encoding='utf-8') as log:
        result = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        print((logs / (step + '.log')).read_text(encoding='utf-8', errors='replace')[-12000:])
        raise SystemExit(result.returncode)
    print('Completed ' + step, flush=True)
