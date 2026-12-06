# rebuild living-condition shares from gss counts and compare with sdd
# read-only on raw files; no imputation, exclusions or models

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data/raw/gss"
PROC = ROOT / "data/processed"
TABLES = ROOT / "docs/audit_tables"
TABLES.mkdir(parents=True, exist_ok=True)


def counts(name, category):
    table = pd.read_csv(RAW / name, keep_default_na=False)
    table[table.columns[-1]] = pd.to_numeric(table[table.columns[-1]], errors="raise")
    assert not table.duplicated(["Geographic_Area", category]).any(), name
    return table.pivot(index="Geographic_Area", columns=category, values=table.columns[-1])


water = counts("gss_household_water_service.csv", "Waterservice")
toilet = counts("gss_household_toilet_facility.csv", "Toiletfacility")
sanitation = counts("gss_household_toilet_service.csv", "Toiletservice")
fuel = counts("gss_household_cooking_fuel.csv", "Fuel")
light = counts("gss_household_lighting.csv", "Light")
population = pd.read_csv(RAW / "gss_population_by_locality.csv")
population = population.pivot(index="Geographic_Area", columns="Locality", values="Population")

# replicate the published sdd calculation, then expose its restricted denominator
# sanitation service total excludes no-toilet and public-toilet households
specs = [
    ("basic_drinking_water", water["Basic service (within 30 mins round-trip)"], water["Total"], "service_table"),
    ("basic_sanitation", sanitation["Basic service (Improved and exclusive use)"], sanitation["Total"], "toiletservice_table (restricted total)"),
    ("no_toilet_open_defecation", toilet["No toilet facility"], toilet["Total"], "toiletfacility_table"),
    ("wood_charcoal_cooking", fuel["Wood"] + fuel["Charcoal"], fuel["Total"], "cooking_fuel"),
    ("lpg_cooking", fuel["LPG"], fuel["Total"], "cooking_fuel"),
    ("electricity_lighting", light["electric"], light["Total"], "main_light: electric aggregate (includes wind)"),
    ("pct_urban", population["Urban"], population["All Locality Types"], "population_table"),
]

crosswalk = pd.read_csv(PROC / "district_crosswalk_sdd_gss.csv")
sdd = pd.read_csv(PROC / "sdd_districts_extracted.csv")
assert len(sdd) == len(crosswalk) == 261
assert sdd["pcode"].is_unique and crosswalk["pcode"].is_unique
districts = sdd[["pcode", "district", "region"]].merge(
    crosswalk[["pcode", "gss_name"]], on="pcode", validate="one_to_one")
source = sdd.set_index("pcode")
rebuilt = districts.copy()
summary = []
detail = []
for indicator, numerator, denominator, table in specs:
    assert denominator.gt(0).all(), indicator
    assert numerator.le(denominator).all(), indicator
    values = (100 * numerator / denominator).round(1)
    rebuilt[indicator] = districts["gss_name"].map(values)
    for row in rebuilt[["pcode", "gss_name", indicator]].itertuples(index=False, name=None):
        pcode, name, gss_value = row
        sdd_value = source.loc[pcode, indicator]
        detail.append({"indicator": indicator, "pcode": pcode, "gss_name": name,
                       "sdd_value": sdd_value, "gss_rebuilt": gss_value,
                       "diff": sdd_value - gss_value})
    differences = pd.DataFrame(detail).query("indicator == @indicator")["diff"]
    both = differences.notna()
    matches = differences[both].abs().le(0.15)
    summary.append({"indicator": indicator, "source_table": table,
                    "denominator": ("people (all ages)" if indicator == "pct_urban" else
                                    "households with household toilet facilities" if indicator == "basic_sanitation" else "all households"),
                    "n_sdd_nonmissing": int(source[indicator].notna().sum()),
                    "n_gss_nonmissing": int(rebuilt[indicator].notna().sum()),
                    "n_compared": int(both.sum()), "n_match_within_rounding": int(matches.sum()),
                    "match_rate_pct": round(100 * matches.mean(), 3) if both.any() else None,
                    "max_abs_diff": round(differences[both].abs().max(), 3) if both.any() else None,
                    "tolerance_percentage_points": 0.15})

rebuilt.to_csv(PROC / "gss_living_conditions_rebuilt.csv", index=False)
summary = pd.DataFrame(summary)
detail = pd.DataFrame(detail)
summary.to_csv(TABLES / "living_conditions_match_summary.csv", index=False)
detail.to_csv(TABLES / "living_conditions_district_comparison.csv", index=False)
detail[detail["diff"].abs().gt(0.15)].to_csv(TABLES / "living_conditions_mismatches.csv", index=False)

# retain diagnostics that distinguish categories and denominators
diagnostics = pd.DataFrame(index=districts["gss_name"])
diagnostics["sanitation_total_households_with_toilet"] = sanitation["Total"]
diagnostics["all_households"] = toilet["Total"]
diagnostics["basic_sanitation_pct_restricted_total"] = (100 * sanitation["Basic service (Improved and exclusive use)"] / sanitation["Total"]).round(1)
diagnostics["basic_sanitation_pct_all_households"] = (100 * sanitation["Basic service (Improved and exclusive use)"] / toilet["Total"]).round(1)
diagnostics["sdd_basic_sanitation"] = districts.set_index("gss_name")["pcode"].map(source["basic_sanitation"])
diagnostics["sanitation_diff_all_households"] = diagnostics["sdd_basic_sanitation"] - diagnostics["basic_sanitation_pct_all_households"]
assert (sanitation["Total"] == toilet["Total"] - toilet["No toilet facility"] - toilet["Public toilet"]).all()
diagnostics["wind_lighting_households"] = light["Electricity (wind energy)"]
diagnostics["electricity_pct_excluding_wind"] = (100 * (light["electric"] - light["Electricity (wind energy)"]) / light["Total"]).round(1)
diagnostics.to_csv(TABLES / "living_conditions_definition_checks.csv")
definition_summary = {
    "basic_sanitation_all_households_matches": int(diagnostics["sanitation_diff_all_households"].abs().le(0.15).sum()),
    "basic_sanitation_all_households_compared": int(diagnostics["sanitation_diff_all_households"].notna().sum()),
    "basic_sanitation_all_households_max_abs_diff": float(diagnostics["sanitation_diff_all_households"].abs().max()),
    "sanitation_restricted_total_identity": "service total = all households - no toilet - public toilet (all areas checked)",
    "analytical_denominator_choice": "unresolved; do not silently substitute either definition",
}
(TABLES / "living_conditions_definition_summary.json").write_text(json.dumps(definition_summary, indent=2) + "\n", encoding="utf8")
print(summary.to_string(index=False))
print(json.dumps({"districts": len(rebuilt), "mismatches": int(detail["diff"].abs().gt(0.15).sum()),
                  "uncompared_values": int(detail["diff"].isna().sum())}))
