"""Search public boundary editions for Guan; preserve all existing raw files.

Run before 08_build_notebook.py. Network responses are cached for reproducibility;
use --refresh to repeat the search with new dated cache files. No polygon is cut,
invented, repaired, or substituted for an existing district.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import urllib.parse
import urllib.request
import zipfile

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString
from shapely.ops import polygonize, unary_union

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'docs/audit_tables'
CACHE = OUT / 'guan_search_sources'
RAW = ROOT / 'data/raw/boundaries'
CACHE.mkdir(parents=True, exist_ok=True)
parser = argparse.ArgumentParser()
parser.add_argument('--refresh', action='store_true')
args = parser.parse_args()
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
attempts = []
candidates = []


def fetch(label, url, data=None):
    snapshots = sorted(CACHE.glob(f'{label}_*.bin'))
    if snapshots and not args.refresh:
        path = snapshots[-1]
        payload = path.read_bytes()
        cached = True
    else:
        request = urllib.request.Request(url, data=data, headers={'User-Agent': 'Ghana-literacy-coursework/1.0'})
        with urllib.request.urlopen(request, timeout=40) as response:
            payload = response.read()
        path = CACHE / f'{label}_{stamp}.bin'
        path.write_bytes(payload)
        cached = False
    record = {'url': url, 'cache': path.relative_to(ROOT).as_posix(),
              'sha256': hashlib.sha256(payload).hexdigest(), 'cached': cached}
    return payload, record


def inspect(label, frame, record, licence, licence_url):
    text_cols = frame.select_dtypes(include=['object', 'str']).columns
    hits = pd.Series(False, index=frame.index)
    for col in text_cols:
        hits |= frame[col].astype(str).str.contains(r'\bGuan\b|^GH1099$', case=False, regex=True)
    selected = frame.loc[hits].copy()
    record.update(source=label, polygon_count=len(frame), guan_hits=len(selected),
                  licence=licence, licence_url=licence_url, outcome='inspected')
    attempts.append(record)
    # exclude non-polygon or wrongly named records; keep evidence of every hit
    for index, row in selected.iterrows():
        if row.geometry is not None and row.geometry.geom_type in ['Polygon', 'MultiPolygon']:
            candidates.append((label, frame.loc[[index]].copy(), record))


# check fresh hdx metadata rather than equating a review date with a new edition
try:
    payload, record = fetch('hdx_metadata', 'https://data.humdata.org/api/3/action/package_show?id=cod-ab-gha')
    package = json.loads(payload)['result']
    resources = [r for r in package['resources'] if str(r.get('format', '')).lower() == 'geojson']
    for number, resource in enumerate(resources):
        payload, download = fetch(f'hdx_geojson_{number}', resource['url'])
        if zipfile.is_zipfile(io.BytesIO(payload)):
            with zipfile.ZipFile(io.BytesIO(payload)) as bundle:
                names = [n for n in bundle.namelist() if 'admin2' in n.lower() and n.endswith('.geojson')]
                for name in names:
                    frame = gpd.read_file(io.BytesIO(bundle.read(name)))
                    inspect('HDX COD-AB', frame, {**download, 'metadata': record, 'member': name},
                            package['license_title'], 'https://creativecommons.org/licenses/by/3.0/igo/')
        else:
            inspect('HDX COD-AB', gpd.read_file(io.BytesIO(payload)), download,
                    package['license_title'], 'https://creativecommons.org/licenses/by/3.0/igo/')
except Exception as error:
    attempts.append({'source': 'HDX COD-AB', 'outcome': 'unavailable', 'error': str(error)})

try:
    payload, meta = fetch('geoboundaries_metadata', 'https://www.geoboundaries.org/api/current/gbOpen/GHA/ADM2/')
    metadata = json.loads(payload)
    payload, record = fetch('geoboundaries_geojson', metadata['gjDownloadURL'])
    inspect('geoBoundaries gbOpen current', gpd.read_file(io.BytesIO(payload)),
            {**record, 'metadata': meta, 'boundary_year': metadata.get('boundaryYearRepresented')},
            metadata['boundaryLicense'], metadata.get('licenseDetail', 'https://www.geoboundaries.org/'))
except Exception as error:
    attempts.append({'source': 'geoBoundaries', 'outcome': 'unavailable', 'error': str(error)})

try:
    payload, record = fetch('gadm41', 'https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_GHA_2.json')
    inspect('GADM 4.1 ADM2', gpd.read_file(io.BytesIO(payload)), record,
            'GADM: academic and other non-commercial use; redistribution restrictions apply',
            'https://gadm.org/license.html')
except Exception as error:
    attempts.append({'source': 'GADM 4.1', 'outcome': 'unavailable', 'error': str(error)})

# search administrative relations in the Guan/Oti vicinity, at any admin level
query = '[out:json][timeout:25];relation["boundary"="administrative"]["name"~"Guan",i](6,-1,9,2);out geom;'
for server in ['https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter']:
    try:
        payload, record = fetch('osm_' + urllib.parse.urlparse(server).hostname.replace('.', '_'),
                                server, urllib.parse.urlencode({'data': query}).encode())
        result = json.loads(payload)
        record.update(source='OpenStreetMap Overpass', query=query, relation_count=len(result['elements']),
                      licence='ODbL 1.0; attribution OpenStreetMap contributors',
                      licence_url='https://www.openstreetmap.org/copyright')
        rows = []
        for relation in result['elements']:
            tags = relation.get('tags', {})
            if not re.fullmatch(r'Guan(?: District)?', tags.get('name', ''), flags=re.I):
                continue
            outer_lines, inner_lines = [], []
            for member in relation.get('members', []):
                coords = [(p['lon'], p['lat']) for p in member.get('geometry', [])]
                if len(coords) >= 2:
                    (inner_lines if member.get('role') == 'inner' else outer_lines).append(LineString(coords))
            outer = list(polygonize(unary_union(outer_lines)))
            if outer:
                geom = unary_union(outer)
                inner = list(polygonize(unary_union(inner_lines))) if inner_lines else []
                if inner:
                    geom = geom.difference(unary_union(inner))
                rows.append({'name': tags.get('name'), 'osm_relation': relation['id'],
                             'admin_level': tags.get('admin_level'), 'geometry': geom})
        if rows:
            inspect('OpenStreetMap', gpd.GeoDataFrame(rows, crs='EPSG:4326'), record,
                    record['licence'], record['licence_url'])
        else:
            record.update(outcome='no reconstructable Guan polygon', guan_hits=0)
            attempts.append(record)
        break
    except Exception as error:
        attempts.append({'source': 'OpenStreetMap Overpass', 'url': server,
                         'outcome': 'unavailable', 'error': str(error)})

# retain and measure any candidate against every unchanged polygon in equal-area metres
base = gpd.read_file(RAW / 'gha_admin2.geojson').to_crs('EPSG:6933')
parent = base.loc[base['adm2_name'].str.contains('Hohoe', case=False)].copy()
assert len(parent) == 1, 'identify the parent district before checking candidate overlap'
checks = []
accepted_path = None
for number, (label, candidate, source) in enumerate(candidates, start=1):
    slug = re.sub('[^a-z0-9]+', '_', label.lower()).strip('_')
    target = RAW / f'guan_candidate_{slug}_{source["sha256"][:12]}_{number}.geojson'
    if not target.exists():
        candidate.to_crs('EPSG:4326').to_file(target, driver='GeoJSON')
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    provenance = target.with_suffix('.source.json')
    if not provenance.exists():
        provenance.write_text(json.dumps({'source': source, 'retrieved_utc': stamp,
                                         'sha256': digest}, indent=2) + '\n', encoding='utf8')
    for path in [target, provenance]:
        line = f'{hashlib.sha256(path.read_bytes()).hexdigest()} *{path.name}'
        manifest = RAW / 'SHA256SUMS.txt'
        if line not in manifest.read_text(encoding='utf8'):
            with manifest.open('a', encoding='utf8') as stream:
                stream.write(line + '\n')
    projected = candidate.to_crs(base.crs)
    geometry = projected.geometry.iloc[0]
    valid = bool(geometry.is_valid and not geometry.is_empty)
    overlap = base.geometry.intersection(geometry).area
    parent_overlap = float(parent.geometry.iloc[0].intersection(geometry).area)
    # positive-area overlap disqualifies an addition; touching borders are allowed
    compatible = valid and bool((overlap == 0).all())
    check = {'source': label, 'path': target.relative_to(ROOT).as_posix(), 'sha256': digest,
             'valid': valid, 'candidate_area_sqkm': float(geometry.area / 1e6),
             'parent_pcode': parent['adm2_pcode'].iloc[0], 'parent_name': parent['adm2_name'].iloc[0],
             'parent_overlap_sqkm': parent_overlap / 1e6,
             'parent_overlap_pct_candidate': 100 * parent_overlap / geometry.area,
             'total_overlap_sqkm': float(overlap.sum() / 1e6),
             'overlapping_pcodes': base.loc[overlap.gt(0), 'adm2_pcode'].tolist(),
             'compatible_without_editing_other_polygons': compatible}
    checks.append(check)
    if compatible and accepted_path is None:
        accepted_path = check['path']

report = {'search_utc': stamp, 'attempts': attempts, 'candidate_checks': checks,
          'parent': parent[['adm2_pcode', 'adm2_name']].iloc[0].to_dict(),
          'accepted_candidate': accepted_path,
          'map_polygon_count': 261 if accepted_path else 260,
          'outcome': 'compatible Guan candidate found' if accepted_path else 'no compatible Guan polygon found in the sources checked',
          'limits': 'Search coverage is limited to the listed sources and successful requests; unavailable sources are not evidence of absence. Existing 260 polygons are unchanged. Guan remains in every statistical table.'}
(OUT / 'guan_boundary_search.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
lines = ['# Guan boundary search', '', f'Search UTC: {stamp}', '', '| Source | Result |', '|---|---|']
for row in attempts:
    detail = row.get('error') or f"{row.get('polygon_count', row.get('relation_count', 0))} features; {row.get('guan_hits', 0)} Guan polygons"
    lines.append(f"| {row['source']} | {row['outcome']}: {detail} |")
lines += ['', report['outcome'] + '.', '', 'Parent in the 260-edition: ' + parent['adm2_name'].iloc[0] + ' (' + parent['adm2_pcode'].iloc[0] + ').']
for check in checks:
    lines += ['', f"Candidate {check['path']}: {check['parent_overlap_sqkm']:.6f} km² overlaps the parent ({check['parent_overlap_pct_candidate']:.4f}% of candidate); total overlap {check['total_overlap_sqkm']:.6f} km². Compatible: {check['compatible_without_editing_other_polygons']}."]
if not checks:
    lines += ['', 'No candidate geometry was found, so candidate–parent overlap cannot be measured.']
lines += ['', report['limits'], '', 'Full request URLs, response caches, SHA256 and licences are in [the JSON receipt](audit_tables/guan_boundary_search.json).']
(ROOT / 'docs/GUAN_BOUNDARY_SEARCH.md').write_text('\n'.join(lines) + '\n', encoding='utf8')
print(json.dumps(report, indent=2))
