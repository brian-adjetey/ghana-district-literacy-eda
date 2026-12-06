"""Parse the 2020 GES/CSSPS register and place public SHS at GeoNames towns."""

from collections import defaultdict
import hashlib
from pathlib import Path
import re
import unicodedata
from urllib.request import urlopen
from zipfile import ZipFile

import geopandas as gpd
import pandas as pd
import pdfplumber
from shapely.geometry import Point


ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'data/raw/schools'
PROCESSED = ROOT / 'data/processed'
PDF_URL = (
    'https://mingycomputersgh.wordpress.com/wp-content/uploads/2020/09/'
    'new-2020-cssps-school-selection-register-updated-version.pdf'
)
PDF_NAME = 'ges_cssps_school_selection_register_2020.pdf'
GEONAMES_URL = 'https://download.geonames.org/export/dump/GH.zip'
GEONAMES_CACHE = ROOT / 'docs/audit_tables/step4_sources/GH.zip'
REGISTER_PAGES = {'A': (3, 5, 73), 'B': (6, 16, 232),
                  'C': (17, 29, 417), 'D': (30, 46, 722)}
CLIPPED_SERIALS = {18: 31, 21: 136, 24: 241, 27: 346, 31: 40, 32: 85}
REGION_NAMES = {'G. Accra': 'Greater Accra', 'U. East': 'Upper East', 'U. West': 'Upper West'}
GEONAMES_REGIONS = {
    '01': 'Greater Accra', '02': 'Ashanti', '04': 'Central', '05': 'Eastern',
    '06': 'Northern', '08': 'Volta', '09': 'Western', '10': 'Upper East',
    '11': 'Upper West', '12': 'Ahafo', '13': 'Bono', '14': 'Bono East',
    '15': 'North East', '16': 'Oti', '17': 'Savannah', '18': 'Western North',
}
# normalize listed district names to explicit 2021 crosswalk destinations
DISTRICT_NAMES = {
    ("Ahafo", "Tano North"): ("Ahafo", "Tano North Municipal"),
    ("Ahafo", "Tano South"): ("Ahafo", "Tano South Municipal"),
    ("Ashanti", "Ahafo Ano North"): ("Ashanti", "Ahafo Ano North Municipal"),
    ("Ashanti", "Asante Akim North"): ("Ashanti", "Asante Akim North Municipal"),
    ("Ashanti", "Asante Akim South"): ("Ashanti", "Asante Akim South Municipal"),
    ("Ashanti", "Bosomtwe"): ("Ashanti", "Bosomtwi"),
    ("Ashanti", "Ejura/Sekyedumase"): ("Ashanti", "Ejura Sekyedumase Municipal"),
    ("Ashanti", "Kumasi Metro"): ("Ashanti", "Kumasi Metropolitan"),
    ("Ashanti", "Kumasi Metro."): ("Ashanti", "Kumasi Metropolitan"),
    ("Ashanti", "Nkawie"): ("Ashanti", "Atwima Nwabiagya South Municipal"),
    ("Bono", "Berekum-Municipal"): ("Bono", "Berekum East Municipal"),
    ("Bono", "Sunyani West"): ("Bono", "Sunyani West Municipal"),
    ("Bono East", "Atebubu-Amantin"): ("Bono East", "Atebubu Amantin Municipal"),
    ("Bono East", "Kintampo North"): ("Bono East", "Kintampo North Municipal"),
    ("Bono East", "Nkoranza South"): ("Bono East", "Nkoranza South Municipal"),
    ("Bono East", "Techiman"): ("Bono East", "Techiman Municipal"),
    ("Central", "Ajumako/ Enyan/Esiam"): ("Central", "Ajumako Enyan Essiam"),
    ("Central", "Assin North Municipal"): ("Central", "Assin North"),
    ("Central", "Cape Coast Metro"): ("Central", "Cape Coast Metropolitan"),
    ("Central", "Ekumfi Central"): ("Central", "Ekumfi"),
    ("Central", "Twifo Hemang Lower Denkyira"): ("Central", "Twifo Heman Lower Denkyira"),
    ("Central", "Twifu Atti-Mokwaa"): ("Central", "Twifo Ati Morkwa"),
    ("Eastern", "Afram Plains (Kwahu North)"): ("Eastern", "Kwahu Afram Plains North"),
    ("Eastern", "Afram Plains (Kwahu South)"): ("Eastern", "Kwahu Afram Plains South"),
    ("Eastern", "Akwapim North"): ("Eastern", "Akwapim North Municipal"),
    ("Eastern", "Akwapim South"): ("Eastern", "Akwapim South Municipal"),
    ("Eastern", "Denkyembour"): ("Eastern", "Denkyembuor"),
    ("Eastern", "Kwaebibirem"): ("Eastern", "Kwaebibirem Municipal"),
    ("Eastern", "Kwahu South"): ("Eastern", "Kwahu South Municipal"),
    ("Eastern", "Lower Manya Krobo"): ("Eastern", "Lower Manya Krobo Municipal"),
    ("Eastern", "Nsawam Adoagyiri"): ("Eastern", "Nsawam Adoagyiri Municipal"),
    ("Eastern", "Yilo Krobo"): ("Eastern", "Yilo Krobo Municipal"),
    ("Greater Accra", "Ablekuma South"): ("Greater Accra", "Accra Metropolitan"),
    ("Greater Accra", "Ablekuma West"): ("Greater Accra", "Ablekuma West Municipal"),
    ("Greater Accra", "Accra Metro"): ("Greater Accra", "Accra Metropolitan"),
    ("Greater Accra", "Adentan"): ("Greater Accra", "Adentan Municipal"),
    ("Greater Accra", "Ashiaman Municipal"): ("Greater Accra", "Ashaiman Municipal"),
    ("Greater Accra", "Ga Central"): ("Greater Accra", "Ga Central Municipal"),
    ("Greater Accra", "Korley Klottey"): ("Greater Accra", "Korle Klottey Municipal"),
    ("Greater Accra", "Kpone Katamanso"): ("Greater Accra", "Kpone Katamanso Municipal"),
    ("Greater Accra", "La Nkwantanang Madina Munic."): ("Greater Accra", "La Nkwantanang Madina Municipal"),
    ("Greater Accra", "Okai Koi South"): ("Greater Accra", "Accra Metropolitan"),
    ("Greater Accra", "Tema Metro"): ("Greater Accra", "Tema Metropolitan"),
    ("North East", "East Mamprusi"): ("North East", "East Mamprusi Municipal"),
    ("North East", "Mamprugu Moaduri"): ("North East", "Mamprugu-Moagduri"),
    ("North East", "West Mamprusi"): ("North East", "West Mamprusi Municipal"),
    ("Northern", "Central Gonja"): ("Savannah", "Central Gonja"),
    ("Northern", "Gushegu"): ("Northern", "Gushegu Municipal"),
    ("Northern", "Kpandi"): ("Northern", "Kpandai"),
    ("Northern", "Nanumba North"): ("Northern", "Nanumba North Municipal"),
    ("Northern", "Sagnerigu"): ("Northern", "Sagnarigu Municipal"),
    ("Northern", "Tamale Metro"): ("Northern", "Tamale Metropolitan"),
    ("Oti", "Jasikan"): ("Oti", "Jasikan Municipal"),
    ("Oti", "Krachi East"): ("Oti", "Krachi East Municipal"),
    ("Oti", "Krachi West"): ("Oti", "Krachi West Municipal"),
    ("Oti", "Nkwanta North"): ("Oti", "Nkwanta North (Kpassa)"),
    ("Oti", "Nkwanta South"): ("Oti", "Nkwanta South Municipal"),
    ("Savannah", "East Gonja"): ("Savannah", "East Gonja Municipal"),
    ("Upper East", "Bolga East"): ("Upper East", "Bolgatanga East"),
    ("Upper East", "Builsa North"): ("Upper East", "Builsa North Municipal"),
    ("Upper East", "Kasena-Nankani Municipal"): ("Upper East", "Kassena-Nankana Municipal"),
    ("Upper East", "Kasena-Nankani West"): ("Upper East", "Kassena-Nankana West"),
    ("Upper West", "Bussie-Issa"): ("Upper West", "Daffiama-Bussie-Issa"),
    ("Upper West", "Jirapa"): ("Upper West", "Jirapa Municipal"),
    ("Upper West", "Lambusie-Karni"): ("Upper West", "Lambussie-Karni"),
    ("Upper West", "Lawra"): ("Upper West", "Lawra Municipal"),
    ("Upper West", "Nadowli"): ("Upper West", "Nadowli-Kaleo"),
    ("Upper West", "Nadowli/Kaleo"): ("Upper West", "Nadowli-Kaleo"),
    ("Upper West", "Nandom"): ("Upper West", "Nandom Municipal"),
    ("Upper West", "Sisala East"): ("Upper West", "Sissala East Municipal"),
    ("Upper West", "Sisala West"): ("Upper West", "Sissala West"),
    ("Volta", "Akatsi South"): ("Volta", "Akatsi South Municipal"),
    ("Volta", "Keta"): ("Volta", "Keta Municipal"),
    ("Volta", "Ketu North"): ("Volta", "Ketu North Municipal"),
    ("Volta", "Ketu South"): ("Volta", "Ketu South Municipal"),
    ("Volta", "Kpando"): ("Volta", "Kpando Municipal"),
    ("Western", "Ahanta West"): ("Western", "Ahanta West Municipal"),
    ("Western", "Ellembele"): ("Western", "Ellembelle"),
    ("Western", "Jomoro"): ("Western", "Jomoro Municipal"),
    ("Western", "Prestea Huni Valley"): ("Western", "Prestea/Huni Valley Municipal"),
    ("Western", "Sefwi Akontombra"): ("Western North", "Sefwi Akontombra"),
    ("Western", "Sekondi Takoradi Metro"): ("Western", "Sekondi Takoradi Metropolitan"),
    ("Western", "Wassa Amenfi East"): ("Western", "Wassa Amenfi East Municipal"),
    ("Western", "Wassa Amenfi West"): ("Western", "Wassa Amenfi West Municipal"),
    ("Western North", "Bibiani/Anhwiaso/ Bekwai"): ("Western North", "Bibiani Anhwiaso Bekwai Municipal"),
    ("Western North", "Juabeso"): ("Western North", "Juaboso"),
    ("Western North", "Sefwi Wiawso"): ("Western North", "Sefwi Wiawso Municipal"),
}
# identify the successor district for individual schools where the listed district split
SCHOOL_DISTRICTS = {
    "0050604": "Afigya Kwabre North",
    "0050704": "Afigya Kwabre South",
    "0050708": "Afigya Kwabre North",
    "0050203": "Atwima Nwabiagya South Municipal",
    "0050202": "Atwima Nwabiagya South Municipal",
    "0050204": "Atwima Nwabiagya South Municipal",
    "0050207": "Atwima Nwabiagya North",
    "0051603": "Juaben Municipal",
    "0051604": "Ejisu Municipal",
    "0051601": "Ejisu Municipal",
    "0051605": "Juaben Municipal",
    "0051606": "Ejisu Municipal",
    "0060403": "Pru West",
    "0060406": "Pru West",
    "0060401": "Pru East",
    "0021307": "Atiwa West",
    "0021601": "Atiwa East",
    "0021201": "Fanteakwa North",
    "0021202": "Fanteakwa South",
    "0021203": "Fanteakwa South",
    "0020101": "New Juaben North Municipal",
    "0020102": "New Juaben North Municipal",
    "0020103": "New Juaben South Municipal",
    "0020104": "New Juaben North Municipal",
    "0020105": "New Juaben North Municipal",
    "0020106": "New Juaben North Municipal",
    "0020108": "New Juaben North Municipal",
    "0020109": "New Juaben North Municipal",
    "0021301": "Abuakwa North Municipal",
    "0021302": "Abuakwa North Municipal",
    "0021303": "Abuakwa South Municipal",
    "0021305": "Abuakwa South Municipal",
    "0021313": "Abuakwa North Municipal",
    "0070501": "Anloga",
    "0070505": "Anloga",
    "0070511": "Anloga",
    "0070504": "Keta Municipal",
    "0070506": "Keta Municipal",
    "0070507": "Keta Municipal",
    "0070508": "Keta Municipal",
    "0041101": "Wassa East",
    "0040106": "Sekondi Takoradi Metropolitan",
    "0090106": "Garu",
    "0090103": "Tempane",
    "0080503": "Bunkpurugu-Nakpanduri",
    "0080502": "Bunkpurugu-Nakpanduri",
    "0081301": "Savelugu Municipal",
    "0081302": "Savelugu Municipal",
    "0010116": "Ledzokuku Municipal",
    "0010108": "Ledzokuku Municipal",
}
TOWN_NAMES = {
    ("Ashanti", "Oduom-Kumasi"): "Kumasi",
    ("Ashanti", "Gyinyase-Kumasi"): "Kumasi",
    ("Ashanti", "Santasi-Kumasi"): "Santasi",
    ("Ashanti", "Sofoline-Kumasi"): "Kumasi",
    ("Ashanti", "Kumasi - Stadium"): "Kumasi",
    ("Ashanti", "Tanoso-Kumasi"): "Tanoso",
    ("Ashanti", "Asem-Kumasi"): "Kumasi",
    ("Ashanti", "Asewase"): "Asawasi",
    ("Ashanti", "Bantama-Kumasi"): "Bantama",
    ("Ashanti", "Kumasi-Akwatia Line"): "Kumasi",
    ("Ashanti", "Ofoase Kokobin"): "Ofoase Kokoben",
    ("Ashanti", "Old Tafo, Kumasi"): "Tafo",
    ("Ashanti", "Old Tafo - Kumasi"): "Tafo",
    ("Ashanti", "Sekyedumase"): "Sekodumase",
    ("Bono", "Badu/Wenchi"): "Badu",
    ("Bono", "Odomase"): "Odumase",
    ("Bono East", "Offuman"): "Ofuman",
    ("Central", "Agona Nyakrom"): "Nyakrom",
    ("Central", "Twifo Praso"): "Twifu Praso",
    ("Eastern", "Achiase"): "Achiasi",
    ("Eastern", "Akim Aperade"): "Aperadi",
    ("Eastern", "Akoase, Nkawkaw"): "Akoasi",
    ("Eastern", "Atimpoku- Akosombo"): "Atimpoko",
    ("Eastern", "Larteh-Akwapim"): "Larteh",
    ("Eastern", "Obo-Kwahu"): "Obo",
    ("Greater Accra", "Tema Comm 4"): "Tema",
    ("Greater Accra", "Tema Comm 5"): "Tema",
    ("Eastern", "Asokore- Koforidua"): "Asokore",
    ("Eastern", "Ada/Koforidua"): "Koforidua",
    ("Upper East", "Zaare-Bolgatanga"): "Bolgatanga",
    ("Upper East", "Janania-Navrongo"): "Navrongo",
    ("Upper West", "Nadowli"): "Nadawli",
    ("Western", "Wasa Akropong"): "Wassa Akropon",
    ("Western", "Sekondi-Ketan"): "Sekondi",
    ("Western North", "Debiso Essiam"): "Debiso",
}


def name_key(name):
    text = unicodedata.normalize('NFKD', name.casefold())
    return ''.join(char for char in text if char.isalnum())


def read_register(path):
    rows = []
    with pdfplumber.open(path) as register:
        for category, (first, last, total) in REGISTER_PAGES.items():
            category_rows = []
            for page in register.pages[first - 1:last]:
                # remove the diagonal category watermark from the table text
                clean_page = page.filter(lambda obj: obj['object_type'] != 'char' or obj['matrix'][1] == 0)
                for row in clean_page.extract_table():
                    serial, region, district, code, school, town, gender = [
                        ' '.join((value or '').split()) for value in row[:7]]
                    # six continued pages clip the first serial; the visible code and rest of the row survive
                    if not serial and page.page_number in CLIPPED_SERIALS and code.isdigit() and school:
                        serial = str(CLIPPED_SERIALS[page.page_number])
                    if serial.isdigit():
                        category_rows.append((category, page.page_number, int(serial), code,
                                              school, region, district, town, gender))
            if [row[2] for row in category_rows] != list(range(1, total + 1)):
                raise ValueError(f'Category {category}: parsed sequence differs from the register.')
            rows.extend(category_rows)
    register_df = pd.DataFrame(rows, columns=['category', 'pdf_page', 'register_serial',
                                             'school_code', 'school', 'region_as_listed',
                                             'district_as_listed', 'town', 'gender'])
    # 9-series rows are the register's separately coded technical/vocational institutes
    schools = register_df.loc[~register_df['school_code'].str.startswith('9')].copy()
    if not schools['school_code'].str.fullmatch(r'0[0-9]{6}|').all():
        raise ValueError('Unexpected school code format.')
    a_b_schools = schools[schools['category'].isin(['A', 'B'])]
    if not a_b_schools['school_code'].is_unique or a_b_schools['school_code'].eq('').any():
        raise ValueError('Category A and B school codes must uniquely identify schools.')
    schools['region'] = schools['region_as_listed'].str.title().replace(REGION_NAMES)
    return schools.drop(columns='gender')


def match_districts(schools, crosswalk):
    by_name = {}
    for row in crosswalk.itertuples(index=False):
        for name in (row.district, row.gss_name):
            key = (row.region, name_key(name))
            if key in by_name and by_name[key] != row.pcode:
                raise ValueError(f'Ambiguous crosswalk name: {key}')
            by_name[key] = row.pcode

    matches = []
    matched_regions = []
    for row in schools.itertuples(index=False):
        listed = (row.region, row.district_as_listed)
        region, district = DISTRICT_NAMES.get(listed, listed)
        district = SCHOOL_DISTRICTS.get(row.school_code, district)
        code = by_name.get((region, name_key(district)))
        if code is None and (row.school_code in SCHOOL_DISTRICTS or listed in DISTRICT_NAMES):
            raise ValueError(f'Explicit district map has no crosswalk target: {region}, {district}')
        matches.append(code)
        matched_regions.append(region if code else row.region)
    schools['pcode'] = matches
    schools['district_region'] = matched_regions


def read_towns(path):
    places = defaultdict(dict)
    with ZipFile(path) as archive, archive.open('GH.txt') as source:
        for raw in source:
            row = raw.decode('utf8').rstrip('\n').split('\t')
            identifier, name, ascii_name, alternates, latitude, longitude, feature_class = row[:7]
            region = GEONAMES_REGIONS.get(row[10])
            if feature_class != 'P' or region is None:
                continue
            for named in {name, ascii_name, *alternates.split(',')} - {''}:
                places[(region, name_key(named))][identifier] = (
                    name, float(latitude), float(longitude), row[7])
    return places


def match_towns(schools, towns, boundaries):
    points = []
    for row in schools.itertuples(index=False):
        name = TOWN_NAMES.get((row.district_region, row.town), row.town)
        candidates = list(towns.get((row.district_region, name_key(name)), {}).items())
        geometry = boundaries.get(row.pcode)
        inside = [(key, point) for key, point in candidates
                  if geometry is not None and geometry.covers(Point(point[2], point[1]))]
        pool = inside or candidates
        canonical = [pair for pair in pool if name_key(pair[1][0]) == name_key(name)]
        pool = canonical or pool
        capitals = [pair for pair in pool if pair[1][3] in {'PPLC', 'PPLA', 'PPLA2'}]
        pool = capitals or pool
        if len(pool) != 1:
            reason = 'ambiguous regional town' if candidates else 'no regional town match'
            points.append(('', '', None, None, reason))
            continue
        identifier, (town, latitude, longitude, _) = pool[0]
        placement = 'within matched district' if inside else (
            'regional match; no district polygon' if geometry is None else 'regional match outside matched polygon')
        points.append((identifier, town, latitude, longitude, placement))
    columns = ['geonames_id', 'geonames_town', 'latitude', 'longitude', 'placement']
    schools[columns] = pd.DataFrame(points, index=schools.index, columns=columns)


def save_raw_inputs():
    RAW.mkdir(parents=True, exist_ok=True)
    pdf_path = RAW / PDF_NAME
    if not pdf_path.exists():
        with urlopen(PDF_URL, timeout=60) as response:
            content = response.read()
        if not content.startswith(b'%PDF'):
            raise ValueError('Register URL did not return a PDF.')
        pdf_path.write_bytes(content)
    towns_path = RAW / 'geonames_ghana_step4_snapshot.zip'
    if not towns_path.exists():
        towns_path.write_bytes(GEONAMES_CACHE.read_bytes())
    checksums = RAW / 'SHA256SUMS.txt'
    entries = ''.join(f'{hashlib.sha256(path.read_bytes()).hexdigest()} *{path.name}\n'
                      for path in (pdf_path, towns_path))
    if not checksums.exists():
        checksums.write_text(entries, encoding='utf8')
    elif checksums.read_text(encoding='utf8') != entries:
        raise ValueError('School source snapshots do not match SHA256SUMS.txt.')
    return pdf_path, towns_path


def main():
    pdf_path, towns_path = save_raw_inputs()
    schools = read_register(pdf_path)
    crosswalk = pd.read_csv(PROCESSED / 'district_crosswalk_sdd_gss.csv')
    match_districts(schools, crosswalk)
    shapes = gpd.read_file(ROOT / 'data/raw/boundaries/gha_admin2.geojson').to_crs(4326)
    match_towns(schools, read_towns(towns_path), shapes.set_index('adm2_pcode').geometry.to_dict())
    schools.to_csv(PROCESSED / 'ghana_shs_categories.csv', index=False)

    print('Explicit listed district name map (region, listed name → crosswalk name):')
    for (region, listed), (matched_region, matched) in sorted(DISTRICT_NAMES.items()):
        print(f'{region} | {listed} → {matched_region} | {matched}')
    for school_code, matched in sorted(SCHOOL_DISTRICTS.items()):
        source = schools.loc[schools['school_code'].eq(school_code)].iloc[0]
        print(f'{source.region} | {source.district_as_listed} | {school_code} → {matched}')
    print('Unmatched listed districts by category:')
    print(schools.loc[schools['pcode'].isna(), ['category', 'region', 'district_as_listed']]
          .value_counts(dropna=False).to_string())
    print('District match and town placement counts by category:')
    print(schools.groupby('category').agg(rows=('school', 'size'), district_matches=('pcode', 'count'),
                                         placed=('latitude', 'count')).to_string())


if __name__ == '__main__':
    main()
