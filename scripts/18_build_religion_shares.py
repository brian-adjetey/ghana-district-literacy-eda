"""Fetch GSS 2021 PHC religion counts and build five district religion shares."""

import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'data/raw/gss/step5_religion'
PROCESSED = ROOT / 'data/processed'
POPULATION_URL = 'https://statsbank.statsghana.gov.gh/api/v1/en/PHC%202021%20StatsBank/Population'
RELIGION_URL = POPULATION_URL + '/religion_table.px'
SHARES = {
    'Christian': 'pct_christian',
    'Islam': 'pct_islam',
    'Traditionalist': 'pct_traditionalist',
    'No Religion': 'pct_no_religion',
    'Other Religion': 'pct_other_religion',
}


def read_snapshot(name, request):
    path = RAW / name
    if not path.exists():
        with urlopen(request, timeout=60) as response:
            content = response.read()
        json.loads(content)
        path.write_bytes(content)
    return json.loads(path.read_bytes())


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    tree = read_snapshot('population_api_tree.json', POPULATION_URL)
    table = next(item for item in tree if item['id'] == 'religion_table.px')
    metadata = read_snapshot('religion_metadata.json', RELIGION_URL)
    values = {variable['code']: variable['values'] for variable in metadata['variables']}
    crosswalk = pd.read_csv(PROCESSED / 'district_crosswalk_sdd_gss.csv')
    districts = crosswalk['gss_name'].tolist()
    if len(districts) != 261 or not crosswalk['gss_name'].is_unique or not crosswalk['pcode'].is_unique:
        raise ValueError('Expected 261 unique GSS districts and district codes.')
    selections = {
        'Religious_Affiliation': values['Religious_Affiliation'],
        'Education': ['Total'],
        'Locality': ['All Locality Types'],
        'Geographic_Area': ['Ghana', *districts],
        'Sex': ['Both sexes'],
        'Age': ['All ages'],
    }
    for variable, chosen in selections.items():
        absent = set(chosen) - set(values[variable])
        if absent:
            raise ValueError(f'GSS {variable} is missing: {sorted(absent)}')

    query = [{'code': code, 'selection': {'filter': 'item', 'values': chosen}}
             for code, chosen in selections.items()]
    request_body = json.dumps({'query': query, 'response': {'format': 'json'}}).encode()
    request = Request(RELIGION_URL, data=request_body, headers={'Content-Type': 'application/json'})
    result = read_snapshot('religion_counts.json', request)
    query_path = RAW / 'religion_query.json'
    if not query_path.exists():
        query_path.write_bytes(request_body)
    elif query_path.read_bytes() != request_body:
        raise ValueError('The saved GSS query differs from the requested selections.')

    columns = [column['code'] for column in result['columns']]
    counts = pd.DataFrame([row['key'] + row['values'] for row in result['data']], columns=columns)
    counts['Population'] = pd.to_numeric(counts['Population'])
    counts = counts.pivot(index='Geographic_Area', columns='Religious_Affiliation', values='Population')
    if set(counts.index) != set(selections['Geographic_Area']) or counts.isna().any().any():
        raise ValueError('The GSS selection did not return every requested district/category cell.')
    denominations = set(values['Religious_Affiliation']) - {'Total', *SHARES}
    if not counts[sorted(denominations)].sum(axis=1).eq(counts['Christian']).all():
        raise ValueError('Christian subtotal does not equal the sum of its denominations.')
    if not counts[list(SHARES)].sum(axis=1).eq(counts['Total']).all() or not counts['Total'].gt(0).all():
        raise ValueError('The five religion categories must sum to each published positive total.')

    shares = counts[list(SHARES)].div(counts['Total'], axis=0).mul(100).rename(columns=SHARES)
    max_error = (shares.sum(axis=1) - 100).abs().max()
    if max_error >= 1e-10:
        raise ValueError(f'Religion shares differ from 100% by up to {max_error}.')
    district_shares = crosswalk[['pcode', 'gss_name']].merge(
        shares.drop(index='Ghana'), left_on='gss_name', right_index=True, validate='one_to_one')
    district_shares.drop(columns='gss_name').to_csv(PROCESSED / 'gss_religion_district.csv', index=False)
    checksums = RAW / 'SHA256SUMS.txt'
    entries = ''.join(f'{hashlib.sha256(path.read_bytes()).hexdigest()} *{path.name}\n'
                      for path in sorted(RAW.glob('*.json')))
    if not checksums.exists():
        checksums.write_text(entries, encoding='utf8')
    elif checksums.read_text(encoding='utf8') != entries:
        raise ValueError('Religion source snapshots do not match SHA256SUMS.txt.')
    print(f'{RELIGION_URL} (API tree last updated {table["updated"]})')
    print(f'All ages, both sexes, all localities, education total; Ghana total {counts.loc["Ghana", "Total"]:,}.')
    print(f'{len(district_shares)}/261 district matches; shares sum to 100% within {max_error:.2e} percentage points.')
    print(counts.loc['Ghana'].to_string())


if __name__ == '__main__':
    main()
