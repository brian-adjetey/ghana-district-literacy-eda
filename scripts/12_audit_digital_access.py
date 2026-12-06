"""Reconstruct public aggregate ICT shares and compare them with SDD."""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
crosswalk_df = pd.read_csv(ROOT / 'data/processed/district_crosswalk_sdd_gss.csv')
columns = ['smartphone_ownership_6plus', 'internet_use_6plus', 'mobile_money_use_6plus']
sdd_df = pd.read_csv(ROOT / 'data/processed/sdd_districts_extracted.csv', usecols=['pcode'] + columns)
digital_df = crosswalk_df.copy()
specifications = [
    ('gss_digital_smartphone.csv', 'Own_smartphone', ['Yes'], columns[0]),
    ('gss_digital_internet.csv', 'Used_none', ['No'], columns[1]),
    ('gss_digital_mobile_money.csv', 'Usedphone_financial', ['Mobile money only', 'Both mobile money and other financial transaction'], columns[2]),
]
details = []
summary = []
for filename, category, categories, variable in specifications:
    table_df = pd.read_csv(ROOT / 'data/raw/gss' / filename)
    counts_df = table_df.pivot(index='Geographic_Area', columns=category, values=table_df.columns[-1])
    percentage = (100 * counts_df[categories].sum(axis=1) / counts_df['Total']).round(1)
    digital_df[variable] = digital_df['gss_name'].map(percentage)
    comparison_df = digital_df[['pcode', variable]].merge(sdd_df[['pcode', variable]], on='pcode', suffixes=('_gss', '_sdd'))
    comparison_df['difference'] = comparison_df[variable + '_gss'] - comparison_df[variable + '_sdd']
    comparison_df['variable'] = variable
    details.append(comparison_df.rename(columns={variable + '_gss': 'gss', variable + '_sdd': 'sdd'}))
    summary.append({'variable': variable, 'source': filename, 'compared': int(comparison_df['difference'].notna().sum()),
                    'exact_matches_rounded': int(comparison_df['difference'].eq(0).sum()),
                    'matches_within_0.15pp': int(comparison_df['difference'].abs().le(0.15).sum()),
                    'max_absolute_difference': float(comparison_df['difference'].abs().max())})
digital_df.to_csv(ROOT / 'data/processed/gss_digital_access_rebuilt.csv', index=False)
pd.concat(details).to_csv(ROOT / 'docs/audit_tables/digital_district_comparison.csv', index=False)
pd.DataFrame(summary).to_csv(ROOT / 'docs/audit_tables/digital_match_summary.csv', index=False)
# check the broader category without relabelling it as mobile money
broader_share = (100 * counts_df['Used mobile phone for financial transaction'] / counts_df['Total']).round(1)
broader_df = crosswalk_df[['pcode', 'gss_name']].merge(sdd_df[['pcode', 'mobile_money_use_6plus']], on='pcode')
broader_df['gss_any_phone_transaction'] = broader_df['gss_name'].map(broader_share)
broader_df['difference'] = broader_df['gss_any_phone_transaction'] - broader_df['mobile_money_use_6plus']
broader_df.to_csv(ROOT / 'docs/audit_tables/digital_sdd_broader_transaction_check.csv', index=False)
print(pd.DataFrame(summary).to_string(index=False))
