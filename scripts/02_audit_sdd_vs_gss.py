# audit: rebuild every SDD education (and mpi) indicator from the official GSS counts
# and compare district by district. read-only on data/raw; writes data/processed and docs/audit_tables
# run after 01_fetch_gss_tables.py

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
TABLES = ROOT / "docs" / "audit_tables"
PROC.mkdir(parents=True, exist_ok=True)
TABLES.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------
# 1. load the SDD data that is embedded in the dashboard page
# ---------------------------------------------------------------
with open(RAW / "sdd" / "sdd_embedded_2026-11-25.json", encoding="utf8") as f:
    embedded = json.load(f)

sdd = pd.DataFrame(embedded["DATA"]["districts"])
ind = pd.DataFrame(embedded["IND"])
regions = list(embedded["DATA"]["refs"].keys())  # 16 regions + 'Ghana'

# save a flat copy of the SDD table (same columns as the site's csv download)
sdd.to_csv(PROC / "sdd_districts_extracted.csv", index=False)
ind.to_csv(PROC / "sdd_indicator_metadata.csv", index=False)

# regional and national reference values shown by SDD
sdd_refs = pd.DataFrame(embedded["DATA"]["refs"]).T
sdd_refs.index.name = "area"

# ---------------------------------------------------------------
# 2. sdd -> gss district name crosswalk (20 names are spelled differently)
# ---------------------------------------------------------------
renames = {
    "Sekondi Takoradi Metropolitan": "Sekondi Takoradi Metropolitan Area (STMA)",
    "Cape Coast Metropolitan": "Cape Cape Metropolitan Area (CCMA)",  # gss typo 'Cape Cape'
    "Accra Metropolitan": "Accra Metropolitan Area (AMA)",
    "Tema Metropolitan": "Tema Metropolitan Area (TMA)",
    "Tamale Metropolitan": "Tamale Metropolitan Area (TMA)",  # note: both tema and tamale are 'TMA'
    "Kumasi Metropolitan": "Kumasi Metropolitan Area (KMA)",
    "Obuasi East Municipal": "Obuasi East",
    "Kwabre East Municipal": "Kwabre East",
    "Jaman South Municipal": "Jaman South",
    "West Gonja Municipal": "West Gonja",
    "Nandom Municipal": "Nandom",
    "Sawla-Tuna-Kalba": "Sawla Tuna Kalba",
    "Mamprugu-Moagduri": "Mamprugu Moagduri",
    "Bunkpurugu-Nakpanduri": "Bunkpurugu Nakpanduri",
    "Yunyoo-Nasuan": "Yunyoo Nasuan",
    "Kassena-Nankana Municipal": "Kasena Nankana Municipal",
    "Kassena-Nankana West": "Kasena Nankana West",
    "Nadowli-Kaleo": "Nadowli Kaleo",
    "Daffiama-Bussie-Issa": "Daffiama Bussie Issa",
    "Lambussie-Karni": "Lambussie Karni",
}
sdd["gss_name"] = sdd["district"].replace(renames)
crosswalk = sdd[["pcode", "district", "region", "gss_name"]]
crosswalk.assign(renamed=crosswalk["district"] != crosswalk["gss_name"]).to_csv(
    PROC / "district_crosswalk_sdd_gss.csv", index=False)

# areas to rebuild = 261 districts + 16 regions + Ghana
areas = list(sdd["gss_name"]) + regions


# ---------------------------------------------------------------
# 3. rebuild indicators from gss counts
# ---------------------------------------------------------------
def pct(num, den):
    return (100 * num / den).round(1)


rebuilt = pd.DataFrame(index=areas)

# --- literacy (population 6+) ---
lit = pd.read_csv(RAW / "gss" / "gss_literacy_status.csv")
lit = lit[(lit["Education"] == "Total") & (lit["Age"] == "All ages")]
lit = lit.pivot_table(index=["Geographic_Area", "Sex"], columns="Literacy_status",
                      values=lit.columns[-1], aggfunc="sum")
for sex, suffix in [("Both sexes", ""), ("Male", "_male"), ("Female", "_female")]:
    part = lit.xs(sex, level="Sex")
    rebuilt["literacy_rate" + suffix] = pct(part["Literate"], part["Total"])

# --- school attendance status (population 3+) ---
att = pd.read_csv(RAW / "gss" / "gss_school_attendance_status.csv")
att_val = att.columns[-1]


def attendance_share(status, ages, sex="Both sexes"):
    """share of people in the given ages whose attendance status is `status`"""
    rows = att[(att["Sex"] == sex) & (att["Age"].isin(ages))]
    table = rows.pivot_table(index="Geographic_Area", columns="Schoolattendancestatus",
                             values=att_val, aggfunc="sum")
    return pct(table[status], table["Total"])


rebuilt["school_attendance_6_14"] = attendance_share("Attending now", ["6-10", "11-14"])
rebuilt["school_attendance_6_14_boys"] = attendance_share("Attending now", ["6-10", "11-14"], "Male")
rebuilt["school_attendance_6_14_girls"] = attendance_share("Attending now", ["6-10", "11-14"], "Female")
rebuilt["school_attendance_15_19"] = attendance_share("Attending now", ["15-19"])
rebuilt["never_attended_school_3plus"] = attendance_share("Never attended", ["All ages"])

# --- adult education (population 15+) from population_table ---
pop = pd.read_csv(RAW / "gss" / "gss_population_by_education.csv")
pop = pop.pivot_table(index=["Geographic_Area", "Education"], columns="Age",
                      values="Population", aggfunc="sum")
pop_15plus = (pop["All ages"] - pop["0 years to 14 years"]).unstack("Education")

secondary_plus = ["SSS/SHS", "Secondary", "Voc/technical/commercial",
                  "Post middle/secondary Certificate", "Post middle/secondary Diploma",
                  "Tertiary/HND", "Tertiary - Bachelor's Degree",
                  "Tertiary - Post graduate Certificate/Diploma",
                  "Tertiary - Master's Degree", "Tertiary - PhD"]
tertiary = ["Tertiary/HND", "Tertiary - Bachelor's Degree",
            "Tertiary - Post graduate Certificate/Diploma",
            "Tertiary - Master's Degree", "Tertiary - PhD"]

rebuilt["pct_15plus_never_attended"] = pct(pop_15plus["Never attended"], pop_15plus["Total"])
rebuilt["pct_15plus_secondary_or_higher"] = pct(pop_15plus[secondary_plus].sum(axis=1), pop_15plus["Total"])
rebuilt["pct_15plus_tertiary"] = pct(pop_15plus[tertiary].sum(axis=1), pop_15plus["Total"])

# --- mpi (published directly by gss, no arithmetic needed) ---
mpic = pd.read_csv(RAW / "gss" / "gss_mpi_contributors.csv")
mpic = mpic.pivot_table(index="Geographic_Area", columns="indicator", values=mpic.columns[-1])
mpic.columns = ["mpic_" + c.lower().replace(" ", "_") for c in mpic.columns]
rebuilt = rebuilt.join(mpic)

mpi = pd.read_csv(RAW / "gss" / "gss_mpi_headline.csv")
mpi = mpi.pivot_table(index="Geographic_Area", columns="poverty_measure", values=mpi.columns[-1])
rebuilt["mpi_headcount_H"] = mpi["Incidence of Poverty (H)"]
rebuilt["mpi_intensity_A"] = mpi["Intensity of Poverty (A)"]
rebuilt["mpi_M0"] = mpi["Multidimensional Poverty Index (M0)"]

rebuilt.index.name = "gss_name"
rebuilt.to_csv(PROC / "gss_rebuilt_indicators.csv")

# ---------------------------------------------------------------
# 4. compare sdd vs gss-rebuilt, district by district
# ---------------------------------------------------------------
check_cols = list(rebuilt.columns)
sdd_d = sdd.set_index("gss_name")[check_cols]
gss_d = rebuilt.loc[sdd_d.index, check_cols]

summary = []
long_rows = []
for col in check_cols:
    tol = 0.0015 if col == "mpi_M0" else 0.15  # allow for one-decimal rounding
    diff = sdd_d[col] - gss_d[col]
    both = diff.notna()
    summary.append({
        "indicator": col,
        "n_sdd_nonmissing": int(sdd_d[col].notna().sum()),
        "n_compared": int(both.sum()),
        "n_match_within_rounding": int((diff[both].abs() <= tol).sum()),
        "max_abs_diff": round(float(diff[both].abs().max()), 3) if both.any() else np.nan,
        "mean_diff": round(float(diff[both].mean()), 3) if both.any() else np.nan,
    })
    for name in diff[both & (diff.abs() > tol)].index:
        long_rows.append({"indicator": col, "gss_name": name,
                          "sdd_value": sdd_d.loc[name, col], "gss_rebuilt": gss_d.loc[name, col],
                          "diff": round(diff[name], 3)})

summary = pd.DataFrame(summary)
summary.to_csv(TABLES / "district_match_summary.csv", index=False)
pd.DataFrame(long_rows).to_csv(TABLES / "district_mismatches.csv", index=False)
print(summary.to_string(index=False))

# regional + national reference values
ref_rows = []
for col in check_cols:
    for area in regions:
        s, g = sdd_refs.loc[area, col], rebuilt.loc[area, col]
        ref_rows.append({"indicator": col, "area": area, "sdd_ref": s, "gss": g,
                         "diff": round(s - g, 3) if pd.notna(s) and pd.notna(g) else np.nan})
refs_cmp = pd.DataFrame(ref_rows)
refs_cmp.to_csv(TABLES / "regional_national_comparison.csv", index=False)
bad = refs_cmp[refs_cmp["diff"].abs() > 0.15]
print("\nregional/national reference mismatches (>0.15):", len(bad))
print(bad.to_string(index=False))
