# Demonstration data: sources and licences

The five demonstrations use public data only. Each folder holds one site's inputs; none is a project of
Bohemian Renewables or of any client.

| Files | Source | Licence |
|---|---|---|
| `data/*_qc.csv.xz`, `data/*_header.*` | World Bank via ENERGYDATA.info, under a project funded by the Energy Sector Management Assistance Program (ESMAP): the wind measurement campaigns of Pakistan, Zambia, Ethiopia, Nepal and Papua New Guinea | CC BY 4.0. Changed: the quality-controlled file is cut to its most complete twelve calendar months (rows kept as published) and its turbulence-intensity columns are left out; `demo.json` gives the window and the SHA-256 of the published and the cut file |
| `longterm/power_*.json` | NASA Langley Research Center (LaRC) POWER Project, funded through the NASA Earth Science/Applied Science Program (MERRA-2 wind at 50 m) | Public domain, as NASA POWER states |
| `terrain/grid.npz` | SRTM 1 arc-second, courtesy of the U.S. Geological Survey, through Terrain Tiles on AWS; resampled to 50 m cells by the program | Public domain |
| `constraints/buildings.csv`, `constraints/buildings_osm.json`, `constraints/buildings_map.png` | © OpenStreetMap contributors, and Microsoft Global ML Building Footprints | Open Database License (ODbL) 1.0: these files are offered under the ODbL |
| `cfd/*` | Computed by Bohemian Wind with OpenFOAM v1912 (Ubuntu's package), run as a separate program on GitHub's build servers (`tools/demo_cfd.py`, workflow `demo-cfd.yml`): quick 200 m cells, twelve directions. No OpenFOAM code is included. The speeds are kept at 100 to 140 m above ground, round the demonstrations' 120 m hub; another hub height needs a new CFD run | As the program |

[COMPLIANCE] The figures the program gives on these sites are developer screening estimates for learning the
program. They are not assessments of these sites, not accredited or bankable, and not for financing decisions.
