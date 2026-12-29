# Derived data

The package ships two compact, derived files in `src/worksun/data/` (together
about 172 KiB, below 1 MB). The raw downloads are not committed. Rebuild them
from a directory containing the original CSVs:

```bash
python tools/make_data.py PATH_TO_RAW_DATA
```

The script expects `ev_workplace.csv` and
`openmeteo_{phoenix,atlanta,detroit}_2015.csv`. The output is deterministic.

## Sources and licences

- `ev_workplace.csv`: Lawson, Apablaza and Asensio (2020), "High-resolution
  electric vehicle charging data from a workplace setting", Harvard Dataverse,
  doi:10.7910/DVN/QF1PMO, licence CC0 1.0; described in Asensio et al. (2021),
  Scientific Data 8, doi:10.1038/s41597-021-00956-1. Raw collection: 3,395
  sessions, 85 drivers, 105 stations, 25 sites of one US company, November
  2014 to October 2015.
- `openmeteo_*_2015.csv`: Open-Meteo archive (https://open-meteo.com/,
  licence CC BY 4.0), based on ERA5 (Copernicus / ECMWF). Hourly 2015 GMT
  values: shortwave radiation, diffuse radiation, direct normal irradiance
  and 2 m temperature. The value stamped `h` is the mean of the hour before
  `h`. Phoenix, Atlanta and Detroit are example cities, not the unpublished
  car-park locations.

## Changes made

- Sessions with energy at most 0.05 kWh, stay at most 0.05 h or longer than
  14 h, or average power above 7.2 kW were dropped: 3,322 sessions remain.
- Plug power was assigned per driver: the 95th percentile of the driver's
  average power over sessions of at least 0.5 h (otherwise the session's own
  average); 3.3 kW if that is at most 3.6 kW, else 6.6 kW; raised to the
  session's own average when that is higher.
- Recorded timestamps carry no time zone. They are read as UTC and shifted by
  minus four hours to a US Eastern summer local clock. This is our reading,
  not a statement by the data authors.
- User, station and site numbers were removed. `car_days.npz` contains the
  anonymous session rows with a per-day anonymous `driver_group` index only for
  joining sessions of the same account on the same local day; no identifier
  links different days.
- `weather.npz` stores the four hourly series and coordinates for the three
  example cities as compressed NumPy arrays.

## File fields

`car_days.npz`:

- `date_ordinal`: local date as days relative to 2015-01-01 (int16).
- `arrival`, `departure`: local hours from local midnight (float64).
- `energy_kwh`, `power_kw`: session energy and assigned plug power.
- `driver_group`: anonymous within-day group index (int16).

`weather.npz`:

- `cities`, `latitude`, `longitude`.
- `shortwave_wm2`, `diffuse_wm2`, `dni_wm2`, `temperature_c`: shape
  `(3, 8760)` hourly GMT values.

See `LICENSE-DATA.md` for data attribution.
