# Literacy Across Ghana's Districts

This final project for Exploratory Data Analysis is a literacy study. It looks at self-reported literacy across Ghana's
261 districts using the 2021 Population and Housing Census, and examines how literacy relates to household living
conditions and digital access.

## How to run it

There are three ways to run the notebook:

- **Zip file:** unzip the file and open the notebook. The data is already in the `data/` folder beside it.
- **Google Drive:** just run the notebook. The download cell pulls the data folder from my Google Drive.
- **GitHub:** if the Drive download fails, the same cell downloads the files from the `data/` folder in this repository.

## What's in the data folder

- census tables from the Ghana Statistical Service (GSS) StatsBank
- SDD district values, used as a check on the GSS numbers
- the district boundary map (OCHA/GSS)
- the regional capitals (Local Government Service list, with GeoNames coordinates)
- education policy dates
- the secondary school lists: the 13 historic schools named in Manful (2025), and the 2020 Ghana Education Service
  school selection register with each public school's category (A–D)
- district religion shares from the GSS StatsBank
- the same literacy table split into rural and urban areas (two files)
- recorded conflict events by district, 1989–2021, from the Uppsala Conflict Data Program (UCDP GED, CC BY 4.0)

## How I got the data

I obtained the data online from the sources above. My scripts download and verify the census tables, and all cleaning
and analysis is done in Python; no spreadsheet was edited by hand.

The `scripts/` folder holds the Python scripts that downloaded the census tables and built the other input files:
matching SDD and GSS district names (`02_audit_sdd_vs_gss.py`), extracting the school register from its PDF
(`19_build_shs_categories.py`), and the religion, conflict, boundary and reference tables. I wrote them with help from
Claude and Codex and reviewed them. They ran on my full project folder, so they are here to show each step rather than
to rerun as they are.

## Credits and licences

- District boundary map: OCHA / Ghana Statistical Service, CC BY-IGO 3.0
- Coordinates: GeoNames, CC BY 4.0
- Census data: Ghana Statistical Service, 2021 Population and Housing Census

## Packages

pandas, matplotlib, seaborn, geopandas, gdown, scipy, scikit-learn, jupyter
