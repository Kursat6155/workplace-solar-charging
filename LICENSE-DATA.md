# Data licences and attribution

The derived files in `src/worksun/data/` combine two public sources. The
software licence in `LICENSE` applies to the code, not to the source data.

## Electric-vehicle charging sessions

- Lawson, M., Apablaza, C., and Asensio, O. I. (2020), "High-resolution
  electric vehicle charging data from a workplace setting", Harvard Dataverse,
  doi:10.7910/DVN/QF1PMO. Licence: CC0 1.0 Universal.
- Described in Asensio, O. I. et al. (2021), Scientific Data 8,
  doi:10.1038/s41597-021-00956-1.
- Raw collection: 3,395 sessions, 85 drivers, 105 stations, 25 sites of one
  US company, November 2014 to October 2015.

`src/worksun/data/car_days.npz` is a derived, anonymous subset: cleaned
sessions only, without user, station or site numbers. It contains a local
driver-day group index only for joining sessions of one anonymous account on
the same local day.

## Weather

- Open-Meteo archive, https://open-meteo.com/, licence CC BY 4.0.
- Hourly values are based on ERA5 (Copernicus Climate Change Service / ECMWF).
- Three example cities: Phoenix, Atlanta and Detroit, hourly 2015 GMT,
  shortwave radiation, diffuse radiation, direct normal irradiance and
  2 m air temperature.

`src/worksun/data/weather.npz` stores these four hourly series and the file
coordinates in a compact array. The three cities are examples, not published
car-park locations.
