"""Check annual person files against a prior run, allowing CSV serialization to vary."""

from hashlib import file_digest

import pandas as pd


def check_person_files(current_file, archived_sha256, expected_rows, prior_file=None):
    with current_file.open('rb') as stream:
        current_hash = file_digest(stream, 'sha256').hexdigest()
    result = {'current_sha256': current_hash, 'archived_sha256': archived_sha256,
              'matches_archived_bytes': current_hash == archived_sha256}
    if prior_file is None:
        return result
    with prior_file.open('rb') as stream:
        prior_hash = file_digest(stream, 'sha256').hexdigest()
    if current_hash != prior_hash:
        keys = ['MES', 'DIRECTORIO', 'SECUENCIA_P', 'ORDEN']
        current, prior = [pd.read_csv(path).set_index(keys, verify_integrity=True).sort_index().sort_index(axis=1)
                          for path in (current_file, prior_file)]
        if len(current) != expected_rows:
            raise ValueError(f'Unexpected number of records in {current_file.name}')
        pd.testing.assert_index_equal(current.index, prior.index, exact=False)
        pd.testing.assert_frame_equal(current, prior, check_dtype=False, check_exact=False, rtol=1e-11, atol=1e-10)
    result['prior_file_comparison'] = 'identical bytes' if current_hash == prior_hash else 'equal records by key'
    result['prior_file_rows_checked'] = int(expected_rows)
    return result
