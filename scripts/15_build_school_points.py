"""Build the Manful (2025), footnote 7 fallback with GeoNames town points.

No complete official category register was verified on 2026-12-01. This is the
thirteen historic leading schools named in that footnote, not all Category A
schools and not a verified current classification. Coordinates describe towns,
not campuses; PRESEC uses its present Legon location rather than old Odumase.
Sources are cached outside immutable data/raw; reruns use those snapshots.
"""
import hashlib
import io
import json
from pathlib import Path
import re
import urllib.request
import zipfile

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / 'docs/audit_tables/step4_sources'
CACHE.mkdir(exist_ok=True)
ARTICLE = ('https://www.cambridge.org/core/journals/african-studies-review/article/'
           'building-classes-secondary-schools-and-sociopolitical-stratification-in-ghana/'
           'CD94CB56D5EF0212AFE0494BCEB9D8A8')
GEONAMES = 'https://download.geonames.org/export/dump/GH.zip'
CHECKED = '2026-12-01'
for filename, url in [('manful2025.html', ARTICLE), ('GH.zip', GEONAMES)]:
    path = CACHE / filename
    if not path.exists():
        with urllib.request.urlopen(url, timeout=60) as response:
            path.write_bytes(response.read())

# footnote 7 names this exact historical group, not the full category register
html = (CACHE / 'manful2025.html').read_text(encoding='utf8')
if 'The 1952 Annual Colonial Report listed thirteen' not in html:
    raise ValueError('The cached article does not contain the verified list')
schools = [
    ('Aburi Girls\' Secondary School', 'Aburi', 'Eastern', '2306119'),
    ('Accra Academy', 'Accra', 'Greater Accra', '2306104'),
    ('Adisadel College', 'Cape Coast', 'Central', '2302357'),
    ('St Augustine\'s College', 'Cape Coast', 'Central', '2302357'),
    ('Holy Child High School', 'Cape Coast', 'Central', '2302357'),
    ('Mfantsipim School', 'Cape Coast', 'Central', '2302357'),
    ('St Monica\'s Senior High School', 'Mampong (Ashanti)', 'Ashanti', '2298264'),
    ('Presbyterian Boys\' Secondary School (formerly Odumase)', 'Legon', 'Greater Accra', '2298423'),
    ('Wesley Girls\' High School', 'Cape Coast', 'Central', '2302357'),
    ('Mawuli School', 'Ho', 'Volta', '2300379'),
    ('Prempeh College', 'Kumasi', 'Ashanti', '2298890'),
    ('Tamale Secondary School', 'Tamale', 'Northern', '2294877'),
    ('Achimota College', 'Accra', 'Greater Accra', '2306104'),
]
with zipfile.ZipFile(io.BytesIO((CACHE / 'GH.zip').read_bytes())) as archive:
    points = {row[0]: row for line in archive.read('GH.txt').decode('utf8').splitlines()
              if (row := line.split('\t'))}
rows = []
for school, town, region, identifier in schools:
    point = points[identifier]
    if point[6] != 'P' or point[8] != 'GH':
        raise ValueError('Expected a populated place in Ghana: ' + identifier)
    # compare names with punctuation removed; PRESEC is named historically
    school_in_article = 'Odumase Secondary School' if school.startswith('Presbyterian') else school
    normalized = re.sub(r'[^a-z0-9 ]', '', school_in_article.lower())
    article_text = re.sub(r'[^a-z0-9 ]', '', re.sub('<[^>]+>', '', html).lower())
    if normalized.replace('s ', ' ') not in article_text.replace('s ', ' '):
        raise ValueError('School name not found in article: ' + school)
    source = f'GeoNames town-level point, not campus; https://www.geonames.org/{identifier}/ ; {GEONAMES}; accessed {CHECKED}; CC BY 4.0'
    rows.append([school, town, region, float(point[4]), float(point[5]), source,
                 f'{ARTICLE}#fn7; published 2025-08-06; accessed {CHECKED}; historic 13-school subset, not a current complete Category A register'])
df = pd.DataFrame(rows, columns=['school', 'town', 'region', 'latitude', 'longitude', 'coordinate_source', 'list_source'])
df.to_csv(ROOT / 'data/processed/ghana_category_a_schools.csv', index=False)
receipt = {
    'accessed': CHECKED, 'list_source': ARTICLE, 'published': '2025-08-06',
    'scope': 'Manful footnote 7: thirteen historic leading schools; Category A fallback only',
    'official_register_verified': False, 'schools': len(df),
    'north': int(df.region.isin(['Northern', 'Savannah', 'North East', 'Upper East', 'Upper West']).sum()),
    'coordinate_precision': 'town level; shared towns overlap; not campus locations',
    'town_checks': {
        'Aburi': 'https://aburigirls.edu.gh/',
        'Mampong (Ashanti)': 'https://asantemampongedu.org/schools.php',
        'Legon (PRESEC relocated from Odumase)': 'https://odadee75.org/about/'
    },
    'official_sources_checked': [
        {'url': 'https://ges.gov.gh/wp-content/uploads/2020/09/COMPUTERIZED-SCHOOL-SELECTION-AND-PLACEMENT-SYSTEM.pdf',
         'result': 'Returned GES home HTML, not a school category register'},
        {'url': 'https://ges.gov.gh/school-directory.php', 'result': 'Browser fetch timed out'},
        {'url': 'https://www.freeshs.gov.gh/p/25/school-selection-guidelines',
         'result': 'Indexed guidance explains categories; full page fetch timed out; no full register verified'}
    ],
    'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in CACHE.iterdir() if p.is_file()}
}
(ROOT / 'docs/audit_tables/step4_school_sources.json').write_text(json.dumps(receipt, indent=2), encoding='utf8')
print(f'Built {len(df)} historic-school town points: {receipt["north"]} north, {len(df) - receipt["north"]} elsewhere.')
