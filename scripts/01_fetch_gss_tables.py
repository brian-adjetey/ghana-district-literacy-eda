# fetch the official GSS 2021 PHC tables that SDD Ghana cites as its sources
# read-only: this script only downloads tables and saves them to data/raw/gss
# source: GSS StatsBank PxWeb API, https://statsbank.statsghana.gov.gh

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import pandas as pd

BASE = "https://statsbank.statsghana.gov.gh/api/v1/en/PHC%202021%20StatsBank/"
OUT = Path(__file__).resolve().parent.parent / "data" / "raw" / "gss"
OUT.mkdir(parents=True, exist_ok=True)


def fetch_table(table_path, selections, out_name, *, meta_name=None):
    """post a PxWeb query and save the result as a long csv (one row per cell)"""
    target = OUT / out_name
    if target.exists():
        print(f"{out_name}: already exists; skipped")
        return
    meta_path = OUT / "meta" / (meta_name or target.stem + ".json")
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    if not meta_path.exists():
        with urllib.request.urlopen(BASE + table_path, timeout=60) as response:
            metadata = response.read()
        with meta_path.open("xb") as stream:
            stream.write(metadata)
        append_checksum(meta_path)
    # every variable we name gets the listed values; '*' means all values
    query = []
    for code, values in selections.items():
        if values == "*":
            query.append({"code": code, "selection": {"filter": "all", "values": ["*"]}})
        else:
            query.append({"code": code, "selection": {"filter": "item", "values": values}})
    body = json.dumps({"query": query, "response": {"format": "json"}}).encode("utf8")

    request = urllib.request.Request(BASE + table_path, data=body,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        result = json.load(response)

    # turn the PxWeb json into a tidy table
    columns = [c["code"] for c in result["columns"]]
    rows = [r["key"] + r["values"] for r in result["data"]]
    table = pd.DataFrame(rows, columns=columns)
    table.to_csv(target, index=False, mode="x")
    append_checksum(target)
    print(f"{out_name}: {len(table)} rows")
    return table


def append_checksum(path):
    # append new entries without changing the existing checksum record
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    with (OUT / "SHA256SUMS.txt").open("a", encoding="utf8") as stream:
        stream.write(f"{checksum} *{path.relative_to(OUT).as_posix()}\n")


def fetch_household_tables():
    # all categories are retained; do not add totals and their subcategories
    tables = [
        ("Water%20and%20Sanitation/mainwater_table.px", "gss_household_drinking_water.csv", "Mainwater"),
        ("Water%20and%20Sanitation/toiletfacility_table.px", "gss_household_toilet_facility.csv", "Toiletfacility"),
        ("Housing/cooking_fuel.px", "gss_household_cooking_fuel.csv", "Fuel"),
        ("Housing/main_light.px", "gss_household_lighting.csv", "Light"),
        ("Water%20and%20Sanitation/service_table.px", "gss_household_water_service.csv", "Waterservice"),
        ("Water%20and%20Sanitation/toiletservice_table.px", "gss_household_toilet_service.csv", "Toiletservice"),
    ]
    for path, name, category in tables:
        fetch_table(path, {category: "*", "Locality": ["All Locality Types"],
                           "Geographic_Area": "*"}, name)
    # urban share counts people, unlike the household indicators
    fetch_table("Population/population_table.px",
                {"Age": ["All ages"], "Locality": "*", "Education": ["Total"],
                 "Geographic_Area": "*", "Sex": ["Both sexes"]},
                "gss_population_by_locality.csv")


def fetch_original_tables():
    # literacy status of population 6+ (SDD: literacy_rate, _male, _female)
    fetch_table("Education%20and%20Literacy/literacystatus_table_v2.px",
                {"Literacy_status": "*", "Education": ["Total"], "Geographic_Area": "*",
                 "Locality": ["All Locality Types"], "Sex": "*", "Age": "*"},
                "gss_literacy_status.csv")

    # school attendance status of population 3+ (SDD: school_attendance_*, never_attended_school_3plus)
    fetch_table("Education%20and%20Literacy/sch_attend_stat_table.px",
                {"Schoolattendancestatus": "*", "Geographic_Area": "*",
                 "Locality": ["All locality types"], "Sex": "*", "Age": "*"},
                "gss_school_attendance_status.csv")

    # population by education (SDD: pct_15plus_never_attended, _secondary_or_higher, _tertiary)
    fetch_table("Population/population_table.px",
                {"Age": ["All ages", "0 years to 14 years"], "Locality": ["All Locality Types"],
                 "Education": "*", "Geographic_Area": "*", "Sex": ["Both sexes"]},
                "gss_population_by_education.csv")

    # highest level of education, population 3+ (not used by SDD; cross-check only)
    fetch_table("Education%20and%20Literacy/high_level_table.px",
                {"Highestleveledu": "*", "Geographic_Area": "*", "Locality": ["All locality types"],
                 # only the ages needed for 15+ (all ages minus 3-14); all ages breaks the 100k-cell api limit
                 "Sex": ["Both sexes"], "Age": ["All ages", "3-5", "6-10", "11-14"]},
                "gss_highest_level_education.csv")

    # currently attending by level (not used by SDD; candidate extra outcomes)
    fetch_table("Education%20and%20Literacy/currently_attend_table.px",
                {"Ecucation_type": "*", "Geographic_Area": "*", "Locality": ["All Locality Types"],
                 "Sex": ["Both sexes"], "Age": ["All ages", "6-14 years", "15-17 years", "18-19 years"]},
                "gss_currently_attending_by_level.csv")

    # mpi contributions and headline measures (SDD: mpic_*, mpi_*)
    fetch_table("Multidimensional%20Poverty/MPI_contributors.px",
                {"indicator": "*", "Geographic_Area": "*"},
                "gss_mpi_contributors.csv")
    fetch_table("Multidimensional%20Poverty/MPI_by_locality.px",
                {"poverty_measure": "*", "locality": ["All locality types"], "Geographic_Area": "*"},
                "gss_mpi_headline.csv")


def fetch_digital_tables():
    # retain totals and categories; select the population aged six and older
    tables = [
        ("ownict_table_1.px", "Own_smartphone", "gss_digital_smartphone.csv"),
        ("use_internet_on_device_7.px", "Used_none", "gss_digital_internet.csv"),
        ("usephone_financial_table.px", "Usedphone_financial", "gss_digital_mobile_money.csv"),
    ]
    for path, category, name in tables:
        fetch_table("ICT/" + path, {category: "*", "Education": ["Total"],
                    "Locality": ["All Locality Types"], "Geographic_Area": "*",
                    "Sex": ["Both sexes"], "Age": ["All ages"]}, name)


def fetch_literacy_by_locality():
    # split the 111,510 cells into two requests under the 100,000-cell limit
    for locality in ("Rural", "Urban"):
        fetch_table("Education%20and%20Literacy/literacystatus_table_v2.px",
                    {"Literacy_status": "*", "Education": ["Total"], "Geographic_Area": "*",
                     "Locality": [locality], "Sex": "*", "Age": "*"},
                    f"gss_literacy_status_{locality.lower()}.csv",
                    meta_name="literacystatus_table_v2.px.meta.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Append missing GSS extracts; never overwrite raw files")
    parser.add_argument("--household", action="store_true", help="fetch only living-condition additions")
    parser.add_argument("--digital", action="store_true", help="fetch only public aggregate ICT additions")
    parser.add_argument("--literacy-locality", action="store_true", help="fetch only rural and urban literacy")
    args = parser.parse_args()
    if args.literacy_locality:
        fetch_literacy_by_locality()
    elif args.digital:
        fetch_digital_tables()
    elif args.household:
        fetch_household_tables()
    else:
        fetch_original_tables()
