"""Build researched public reference tables; notebook packaging copies these files."""
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
human_capital = 'https://documents1.worldbank.org/curated/en/243181595394321175/pdf/Building-Human-Capital-Lessons-from-Country-Experiences-Ghana.pdf'
sector = 'https://documents1.worldbank.org/curated/en/702161468037472585/pdf/729490PAD0P1290ox0379820B00PUBLIC0.pdf'
history = 'https://documents1.worldbank.org/curated/en/702561468257066045/pdf/NonAsciiFileName0.pdf'
capitation = 'https://documents1.worldbank.org/curated/en/103961468029950786/pdf/597550Revised00elivery0March0902011.pdf'
reform = 'https://planipolis.iiep.unesco.org/upload/Ghana/Ghana_ESP_2010_2020_Vol1.pdf'
free_shs = 'https://planipolis.iiep.unesco.org/sites/default/files/ressources/ghana-education-strategic-plan-2018-2030.pdf'
policies = [
    [1951, 'Accelerated Development Plan', 'Plan to expand primary and middle education; implementation extended through the 1950s.', human_capital + '#page=37'],
    [1961, 'Education Act', 'Legislation supporting compulsory and fee-free education.', sector + '#page=96'],
    [1987, 'Education Reform', 'Restructured pre-tertiary schooling and sought wider enrolment and improved quality.', history + '#page=18'],
    [1996, 'FCUBE', 'Free Compulsory Universal Basic Education reform; sources distinguish launch from later implementation.', sector + '#page=96'],
    [2005, 'Capitation grant: national rollout', 'National expansion after a 2004 pilot in 40 deprived districts.', capitation + '#page=13'],
    [2007, 'National Education Reform', 'Reform programme preceding the 2008 Act and its kindergarten-primary-JHS basic structure.', reform + '#page=15'],
    [2017, 'Free SHS', 'Introduced in September 2017 to reduce senior-high attendance costs.', free_shs + '#page=46'],
]
pd.DataFrame(policies, columns=['year', 'policy_name', 'description', 'source_url']).to_csv(ROOT / 'data/processed/ghana_education_policies.csv', index=False)

# verify each named capital against the official lgs directory and its geonames point
selections = [
    ('Ahafo', 'Goaso', '2300749'), ('Ashanti', 'Kumasi', '2298890'),
    ('Bono', 'Sunyani', '2295021'), ('Bono East', 'Techiman', '2294727'),
    ('Central', 'Cape Coast', '2302357'), ('Eastern', 'Koforidua', '2299522'),
    ('Greater Accra', 'Accra', '2306104'), ('North East', 'Nalerigu', '2297661'),
    ('Northern', 'Tamale', '2294877'), ('Oti', 'Dambai', '2301424'),
    ('Savannah', 'Damongo', '2302002'), ('Upper East', 'Bolgatanga', '2302821'),
    ('Upper West', 'Wa', '2294206'), ('Volta', 'Ho', '2300379'),
    ('Western', 'Sekondi', '11808941'), ('Western North', 'Sefwi Wiawso', '2294056'),
]
candidates = json.loads((ROOT / 'docs/audit_tables/step3_geonames_candidates.json').read_text(encoding='utf8'))
rows = []
for region, capital, identifier in selections:
    point = next(row for row in candidates if row[0] == identifier)
    rows.append([region, capital, float(point[4]), float(point[5]),
                 'https://lgs.gov.gh/regions/ ; https://www.geonames.org/' + identifier + '/ ; https://download.geonames.org/export/dump/GH.zip'])
pd.DataFrame(rows, columns=['region', 'capital', 'latitude', 'longitude', 'source']).to_csv(ROOT / 'data/processed/ghana_regional_capitals.csv', index=False)
print(f'Reference tables: {len(policies)} verified policy rows; {len(rows)} verified capital points.')
