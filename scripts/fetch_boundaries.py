# download ocha cod-ab boundaries without replacing existing raw files
# hdx succeeded for this project; use geoboundaries only if hdx is unavailable

from datetime import date
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

OUT = Path(__file__).resolve().parent.parent / "data/raw/boundaries"
OUT.mkdir(parents=True, exist_ok=True)
API = "https://data.humdata.org/api/3/action/package_show?id=cod-ab-gha"


def save_new(name, payload):
    path = OUT / name
    if path.exists():
        print(f"{name}: already exists; skipped")
        return
    path.write_bytes(payload)
    with (OUT / "SHA256SUMS.txt").open("a", encoding="utf8") as stream:
        stream.write(f"{hashlib.sha256(payload).hexdigest()} *{name}\n")
    print(f"{name}: {len(payload)} bytes")


if __name__ == "__main__":
    # reuse saved metadata on repeat runs
    snapshots = sorted(OUT.glob("hdx_metadata_*.json"))
    if snapshots:
        metadata = snapshots[-1].read_bytes()
    else:
        with urllib.request.urlopen(API, timeout=60) as response:
            metadata = response.read()
        save_new(f"hdx_metadata_{date.today().isoformat()}.json", metadata)
    package = json.loads(metadata)["result"]
    resource = next(row for row in package["resources"] if row["format"] == "GeoJSON")
    archive = OUT / "gha_admin_boundaries.geojson.zip"
    if not archive.exists():
        with urllib.request.urlopen(resource["url"], timeout=120) as response:
            save_new(archive.name, response.read())
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        save_new("gha_admin2.geojson", bundle.read("gha_admin2.geojson"))
    source = (f"Dataset: https://data.humdata.org/dataset/cod-ab-gha\nAPI: {API}\n"
              f"Download: {resource['url']}\nRetrieved: {date.today().isoformat()}\n"
              f"Licence: {package['license_title']} (https://creativecommons.org/licenses/by/3.0/igo/)\n"
              "OCHA COD-AB Ghana, version 01; 260 ADM2 polygons, boundary vintage 2021-03-10.\n"
              "GeoBoundaries fallback not used: HDX succeeded.\n")
    save_new("SOURCE.txt", source.encode("utf8"))
