# Method

This document moves from the car-park picture to the equations, the linear
programme and the sensitivity checks. Prerequisites are Python 3.10+ and basic
algebra. Start with Sections 1 to 3 for the idea, then Sections 4 to 6 for the
advanced model and validation.

## 1. The picture in plain words

Electric cars arrive at work in the morning and leave in the afternoon. A
canopy over the car park makes electricity from sunlight. If every car charges
as soon as it plugs in, much of that electricity is still needed from the grid
because the cars fill up before the sun is high. If cars wait for the sun, the car park uses more
of its own canopy, but on a cloudy day all cars may still be empty near the
leaving time and must charge at once near the deadline. A third idea is to
charge every car steadily through its stay and add spare sun on top. The
question is how much grid energy and peak grid power each idea needs.

The car park model uses 15-minute slots from local midnight. Each car needs
its recorded energy and cannot take more than its plug power times the part of
a slot it is present. Each rule knows the departure time and the energy needed,
not the weather. A perfect-foresight linear programme shows the best possible
result for comparison.

The study uses 49 local weekdays from 27 July to 2 October 2015 with at least
15 sessions each (mean 32.3 cars, at most 45). All 25 sites are joined into one
virtual car park. The recorded timestamps carry no time zone: we read them as
UTC and shift by minus 4 h to a US Eastern summer clock. Read as local time,
the same records would have arrivals from 10 to 12 and departures from 20 to
21; read as UTC minus 4 h they arrive from 6 to 8, a second group plugs in
after 12, and most leave at 16 to 17. This is our reading, not a statement by
the data authors; sensitivity to the clock is in Section 6.

## 2. The three rules with a two-car example

Use four 15-minute slots around 8:00 to 9:00. Car A arrives at 8:00, leaves at
9:00, needs 1.0 kWh and has a 4.0 kW plug. Car B arrives at 8:00, leaves at
8:30, needs 2.0 kWh and has the same 4.0 kW plug. Each full slot can give a car
at most 1.0 kWh. There is 1.0 kWh of sun available in the second slot
(8:15 to 8:30) and none in the other slots.

All three rules deliver 3.0 kWh to the cars. Since 1.0 kWh comes from the sun,
all three use 2.0 kWh from the grid, but at different times:

- `now`: both cars take full plug power at 8:00 (2.0 kWh from the grid, peak
  8.0 kW). In the second slot the sun charges B for 1.0 kWh; both cars have
  their energy. Grid energy is 2.0 kWh, peak 8.0 kW.
- `wait`: at 8:00 only B is at risk. B can still take 1.0 kWh after this slot
  at 4.0 kW, so it must receive 1.0 kWh from the grid now. A can wait. In the
  second slot B has zero slack and takes the 1.0 kWh of sun; A later takes its
  1.0 kWh from the grid at full power in its last slot. Grid energy is 2.0 kWh,
  peak 4.0 kW.
- `steady`: in the first slot B takes its whole 1.0 kWh possible share (it has
  only two slots and 2.0 kWh missing) and A takes one quarter of its 1.0 kWh
  need: 0.25 kWh. Grid power is 5.0 kW for 1.25 kWh. In the second slot the
  bases are 0.25 kWh for A and 1.0 kWh for B; the sun covers 1.0 kWh and the
  grid supplies 0.25 kWh. A finishes with 0.25 kWh in each of the last two
  slots. Grid energy is 2.0 kWh, peak 5.0 kW.

For a car `i` in slot `t`, let `p_i` be plug power, `a_i` arrival, `d_i`
departure and `e_i` needed energy. The maximum energy in a slot is `cap`
equal to `p_i` times the overlap of the slot with the stay. The slack in hours
is:

```math
s_{i,t} = \frac{E^{\mathrm{take}}_{i,t} - e^{\mathrm{miss}}_{i,t}}{p_i}
```

where `E_take` is plug power times the time remaining from the slot start
(or arrival if later) to departure, and `e_miss` is the energy still missing.
`wait` first gives each car what it could no longer receive later,
`max(0, e_miss - E_future)`, where `E_future` is the plug energy that later
slots can still supply. Sun that is left goes to the car with the smallest `s`
first, up to its slot cap and missing energy. The grid covers only what the sun
does not. `steady` gives every active car the base:

```math
b_{i,t} = e^{\mathrm{miss}}_{i,t} \frac{\mathrm{cap}_{i,t}}{E^{\mathrm{left}}_{i,t}}
```

where `E_left` is the plug energy possible from this slot through departure;
then spare sun above the sum of bases is added least-slack first. Grid energy
in a slot is the total charge minus the used sun. Grid power is that energy
divided by 0.25 h, the 15-minute mean.

## 3. From one day to one year

A year is the 261 weekdays of 2015. A date with zero-based day-of-year `j` and
weekday `w` uses car day number `(j // 7) mod n` from the `n` selected car days
of that weekday, in date order. Weekends have no cars. The 49 selected days
give 49,746 kWh of car energy a year. Two stay definitions are compared:
`recorded` uses each recorded session; `until5` joins sessions of the same
anonymous driver and local day (first arrival, last departure, energies added,
highest plug power) and sets departure to `max(recorded, min(17.0, arrival + 9))`
in hours. The joined car park has at most 19 plugs in use at once with recorded
stays and 34 with until-5 stays.

## 4. Solar yield

The weather file gives hourly 2015 GMT values; the value stamped `h` is the
mean of the hour before `h`. Timestamps are split into 15-minute slots, 35,040
slots per year, using slot midpoints `hours`. With `doy = hours / 24 + 1`:

```math
B = \frac{2 \pi (doy - 81)}{364}
```

```math
eot = 9.87 \sin(2B) - 7.53 \cos(B) - 1.5 \sin(B)
```

```math
\delta = 23.45 \sin\left(\frac{2 \pi (284 + doy)}{365}\right)
```

where `eot` is in minutes and declination `\delta` is in degrees. Local solar
time in hours is `hours + eot / 60 + longitude / 15`, with longitude negative
west, and hour angle is 15 degrees times the difference between solar time and
12 hours. For latitude `\phi` and surface tilt `\beta = 7` degrees facing south:

```math
\cos z = \sin\phi \sin\delta + \cos\phi \cos\delta \cos\omega
```

```math
\cos\theta = \sin\delta \sin(\phi - \beta) + \cos\delta \cos(\phi - \beta) \cos\omega
```

Hourly global `G_h` and diffuse `D_h` radiation are spread over the four slots
of that hour by `cos z` divided by its mean over the four slots, clipping
`cos z` at zero before the average. In each slot:

```math
G_{t} = G_{h} \frac{\cos z_{t}}{\mathrm{mean}_{4}(\cos z)}
```

```math
D_{t} = D_{h} \frac{\cos z_{t}}{\mathrm{mean}_{4}(\cos z)}
```

The beam term on the tilted plane is `max(G_t - D_t, 0)` times
`cos theta / cos z` when `cos z > 0.05`, else zero, with `cos theta` clipped
to 0 to 1. The plane irradiance `P_oa` in W/m2 is beam plus isotropic sky plus
ground reflection with albedo 0.2:

```math
P_{oa} = B_{poa} + D_t \frac{1 + \cos\beta}{2} + G_t \cdot 0.2 \cdot \frac{1 - \cos\beta}{2}
```

Cell temperature uses air temperature in degrees C and the simple rise term;
output per kWp applies 14 % losses and a temperature coefficient of
`-0.4 %/K` relative to 25 degrees C:

```math
T_{cell} = T_{air} + 25 \frac{P_{oa}}{800}
```

```math
P_{out} = \frac{P_{oa}}{1000} (1 - 0.14) \left(1 - 0.004 (T_{cell} - 25)\right)
```

The yearly sums at 15-minute resolution are 1692, 1294 and 1333 kWh per kWp
for Phoenix, Atlanta and Detroit. In the local simulation a local slot maps to
the UTC slot `day_of_year * 96 + local_hour * 4` shifted by the city clock:
Phoenix is UTC-7 all year; Atlanta and Detroit are UTC-5, and UTC-4 from 8
March to 31 October 2015. Solar output is zero outside the 2015 array.

## 5. Best possible with perfect foresight

For each day a linear programme chooses charging energy `x_{i,t}` for each car
and slot and grid energy `g_t` per slot. The constraints are energy equality
for every car, the plug and stay cap, and grid energy covering anything above
the available sun `S_t`:

```math
0 \le x_{i,t} \le \mathrm{cap}_{i,t}
```

```math
\sum_t x_{i,t} = e_i
```

```math
g_t \ge \sum_i x_{i,t} - S_t
```

```math
g_t \ge 0
```

SciPy HiGHS solves three variants per day: (a) smallest peak `P` with
`g_t \le 0.25 P`, (b) smallest grid energy, and (c) smallest grid energy with
the year's smallest peak (the maximum over days of the daily minimum peak)
as an upper bound on `g_t`. Option (c) gives the best possible share and peak
at the same time. At 100 kWp in Atlanta the best possible until-5 result is
16.0 kW peak and 0.889 share, against 101.1 kW for `wait` and 33.5 kW for
`steady`.

Why is `wait` close to the best in energy yet bad in peak? It uses almost all
available sun and postpones grid charging to the deadline, so its yearly grid
energy is near the linear-programme minimum. But it does not see tomorrow or
the afternoon cloud, and all cars become urgent together when the deadline
approaches, so their full plug powers add into a short peak. Perfect foresight
can move charging into sunny slots, and the steady rule limits each car's
share of the remaining need so that no such pile-up occurs.

## 6. Sensitivity checks

The sensitivity cases keep Atlanta, both stays and 100 kWp, except where a
case changes the named input. The peak check compares the until-5 peak of
`wait` with `now` and `steady`; it passes in every case. The until-5 numbers
are below; full both-stay values are in `results/study.json`.

| Variant | now share | wait share | steady share | now peak (kW) | wait peak (kW) | steady peak (kW) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| base | 0.600 | 0.889 | 0.850 | 51.5 | 101.1 | 33.5 |
| clock UTC-5 | 0.491 | 0.890 | 0.805 | 54.2 | 86.8 | 26.4 |
| clock UTC-6 | 0.401 | 0.887 | 0.742 | 55.2 | 62.8 | 23.9 |
| times read as local | 0.764 | 0.784 | 0.783 | 49.5 | 81.8 | 48.6 |
| tilt 25 degrees | 0.600 | 0.893 | 0.849 | 51.7 | 101.3 | 33.6 |
| plug power x1.25 | 0.570 | 0.891 | 0.851 | 56.1 | 117.4 | 33.5 |
| plug power x2 | 0.519 | 0.892 | 0.851 | 72.6 | 179.0 | 33.5 |
| cars 1 June to 31 July | 0.663 | 0.930 | 0.886 | 50.8 | 75.1 | 27.7 |
| leave at 16 | 0.600 | 0.888 | 0.846 | 51.5 | 107.9 | 39.6 |
| leave at 18 | 0.600 | 0.890 | 0.852 | 51.5 | 87.8 | 28.5 |
| car-day order rotated 2 | 0.600 | 0.891 | 0.851 | 50.0 | 101.6 | 39.6 |
| car-day order rotated 4 | 0.598 | 0.887 | 0.848 | 49.5 | 104.3 | 42.5 |
| car-day order rotated 6 | 0.599 | 0.886 | 0.848 | 50.5 | 102.0 | 40.3 |
| 15-min clouds, seed 1 | 0.573 | 0.889 | 0.841 | 53.4 | 100.9 | 35.0 |

The clock cases move the recorded times before the stays are built; the rule
"plugged in until 5 pm" keeps its meaning. Times read as local use the recorded
hours as they are. In that case the cars arrive around noon, the solar shares of
the three rules are almost equal and `steady` lowers the peak only a little, so
the advantage of `steady` in this study rests on the UTC reading. That `wait`
raises the peak does not. Clouds
multiply each 15-minute solar slot by a random factor 0.5 or 1.5 with seed 1.
Plug power is multiplied but never falls below a stay's own average energy
divided by its duration. Leaving at 16 or 18 changes the until-5 deadline.
The rotated cases shift the car-day order within each weekday pool.

## 7. Exercises with answers

1. **Solar temperature and loss.** A slot has plane irradiance 800 W/m2 and
   air temperature 20 degrees C. What is the output per kWp? Answer:
   `T_cell = 20 + 25 * 800 / 800 = 45` degrees C; output is
   `0.8 * 0.86 * (1 - 0.004 * (45 - 25)) = 0.8 * 0.86 * 0.92 = 0.633` kW per
   kWp.
2. **Solar share from grid energy.** A day delivers 12.0 kWh to cars and uses
   9.0 kWh from the grid. What is the solar share? Answer:
   `1 - 9.0 / 12.0 = 0.25`, or 25 %.
3. **Slack in the two-car example.** In Section 2, what is B's slack at 8:00
   before charging, and why does it get grid energy? Answer: B can take
   `4.0 * 0.5 = 2.0` kWh over its stay and misses 2.0 kWh, so slack is 0 h.
   Its future slots after 8:15 can take only `4.0 * 0.25 = 1.0` kWh, so it
   must take 1.0 kWh from the grid in the first slot.
4. **Yearly energy identity.** At 100 kWp Atlanta has 261 weekdays and a mean
   solar share of 0.889 with 49,746 kWh of car energy over the year. About how
   much grid energy does the wait rule use? Answer:
   `49746 * (1 - 0.889) = 5522` kWh, close to the rounded 5502 kWh in the
   linear programme result.
