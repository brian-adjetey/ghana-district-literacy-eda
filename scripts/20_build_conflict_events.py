"""Extract pre-census Ghana events from UCDP GED and count them by district."""

import argparse
import hashlib
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'data/raw/conflict'
DISTRICT_TABLE = ROOT / 'data/processed/ghana_conflict_events_district.csv'
BOUNDARIES = ROOT / 'data/raw/boundaries/gha_admin2.geojson'
AUDIT = ROOT / 'docs/audit_tables/step8_conflict_source.json'
VERSION = '26.1'
SOURCE_URL = 'https://ucdp.uu.se/downloads/ged/ged261-csv.zip'
SOURCE_SHA256 = '8c941d84954e555ee2e54f40fa04d9203bf1e2f962203d0a9930966c4947c667'
CENSUS_NIGHT = '2021-06-27'
EVENT_COLUMNS = ['id', 'country', 'year', 'date_start', 'date_end', 'where_prec',
                 'latitude', 'longitude', 'best']


def sha256(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def save_raw(path, text):
    if path.exists():
        if path.read_bytes() != text.encode('utf-8'):
            raise ValueError(f'Saved raw snapshot differs: {path}')
    else:
        path.write_bytes(text.encode('utf-8'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, help=f'Official UCDP GED ZIP from {SOURCE_URL}')
    archive = parser.parse_args().archive
    if sha256(archive) != SOURCE_SHA256:
        raise ValueError('The UCDP archive SHA-256 differs from the audited release.')

    ged = pd.read_csv(archive, compression='zip', usecols=EVENT_COLUMNS)
    ghana = ged.loc[ged['country'].eq('Ghana'), EVENT_COLUMNS]
    in_window = ghana.loc[ghana['year'].between(1989, 2021)]
    end_dates = pd.to_datetime(in_window['date_end'], errors='raise')
    events = in_window.loc[end_dates.lt(CENSUS_NIGHT)].sort_values('id')
    if end_dates.isna().any() or not events['id'].is_unique:
        raise ValueError('Expected dated Ghana events with unique UCDP IDs.')
    if not events['where_prec'].between(1, 7).all() or not events['best'].ge(0).all():
        raise ValueError('An event has an invalid geographic precision or best fatality estimate.')

    # codes above 2 represent locations too broad for a district assignment
    low_precision = events.loc[events['where_prec'].gt(2)]
    eligible = events.loc[events['where_prec'].le(2)]
    if not (eligible['longitude'].between(-180, 180) & eligible['latitude'].between(-90, 90)).all():
        raise ValueError('An eligible event has invalid coordinates.')
    polygons = gpd.read_file(BOUNDARIES)[['adm2_pcode', 'geometry']].rename(
        columns={'adm2_pcode': 'pcode'})
    crosswalk = pd.read_csv(ROOT / 'data/processed/district_crosswalk_sdd_gss.csv')
    if len(polygons) != 260 or not polygons['pcode'].is_unique or not polygons.geometry.is_valid.all():
        raise ValueError('Expected 260 valid district polygons with unique codes.')
    if set(crosswalk['pcode']) - set(polygons['pcode']) != {'GH1099'} or len(crosswalk) != 261:
        raise ValueError('Expected Guan to be the sole census district without a polygon.')

    # keep one polygon match per point and report points outside all polygons
    points = gpd.GeoDataFrame(eligible, crs='EPSG:4326',
                              geometry=gpd.points_from_xy(eligible['longitude'], eligible['latitude']))
    spatial = points.to_crs(polygons.crs).sjoin(polygons, how='left', predicate='within')
    if spatial['id'].duplicated().any():
        raise ValueError('A Ghana event matched multiple district polygons.')
    matched = spatial.loc[spatial['pcode'].notna()]
    counts = matched.groupby('pcode').agg(events=('id', 'size'), fatalities_best=('best', 'sum'))
    district = counts.reindex(polygons['pcode'].sort_values(), fill_value=0)
    district['any_event'] = district['events'].gt(0)

    RAW.mkdir(exist_ok=True)
    extract = RAW / 'ucdp_ged_v26_1_ghana_1989_2021.csv'
    save_raw(extract, events.to_csv(index=False, lineterminator='\n'))
    save_raw(RAW / 'SHA256SUMS.txt', f'{sha256(extract)}  {extract.name}\n')
    district.to_csv(DISTRICT_TABLE, lineterminator='\n')

    audit = {
        'dataset': 'UCDP Georeferenced Event Dataset (GED) Global',
        'version': VERSION,
        'url': SOURCE_URL,
        'codebook': 'https://ucdp.uu.se/downloads/ged/ged261.pdf',
        'licence': 'CC BY 4.0',
        'licence_url': 'https://creativecommons.org/licenses/by/4.0/',
        'archive_sha256': SOURCE_SHA256,
        'extract_sha256': sha256(extract),
        'district_table_sha256': sha256(DISTRICT_TABLE),
        'boundaries_sha256': sha256(BOUNDARIES),
        'ghana_events_in_release': len(ghana),
        'events_in_window': len(events),
        'census_night': CENSUS_NIGHT,
        'last_event_end_date': end_dates.loc[events.index].max().date().isoformat(),
        'low_precision_events': len(low_precision),
        'low_precision_by_code': low_precision['where_prec'].value_counts().sort_index().to_dict(),
        'eligible_events': len(eligible),
        'eligible_without_polygon': len(eligible) - len(matched),
        'assigned_events': len(matched),
        'districts_with_polygon': len(district),
        'districts_with_events': int(district['any_event'].sum()),
        'districts_without_polygon': ['GH1099'],
    }
    AUDIT.write_text(json.dumps(audit, indent=2) + '\n', encoding='utf-8')
    print(f'Ghana: {len(events)} pre-census events, {len(low_precision)} excluded for low precision, '
          f'{len(matched)} assigned across {district["any_event"].sum()} districts.')


if __name__ == '__main__':
    main()
