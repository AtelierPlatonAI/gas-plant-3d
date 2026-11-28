# INVISTA model, design point (DWSIM 9.0.5, Peng-Robinson)

All sizing values are assumed (see `meta.assumptions_fr` in `data/invista/scenario.json`).

## Key figures

| Item | Value |
|---|---|
| Natural gas feed | 47.5 t/h (2818 kmol/h) |
| Process steam (S/C 3) | 155.4 t/h |
| H2 from the PSA (99.9 %) | 7804 kmol/h = 174,913 Nm3/h = 15.93 t/h |
| H2 export to the site | 4099 kmol/h = 8.37 t/h |
| H2 to the synthesis | 3705 kmol/h = 7.57 t/h |
| N2 from the ASU | 34.60 t/h (1235 kmol/h) |
| O2 export | 11.13 t/h |
| NH3 production | 996 t/d (41.62 t/h) |
| CH4 conversion in the reformer | 77.4 % |
| Reformer firing (LHV) | 380.9 MW = 1300 MMBtu/h (permit maximum 1560) |
| of which PSA off-gas | 208.1 MW |
| of which NH3 loop purge | 2.7 MW |
| of which natural gas fuel | 170.1 MW (12.8 t/h) |
| Process heat (tubes and feed preheat) | 209.5 MW |

## Streams

| Stream | T (C) | P (bar) | kmol/h | t/h | main mole fractions |
|---|---|---|---|---|---|
| NG_FEED | 25 | 30.0 | 2818 | 47.53 | Methane 0.950, Ethane 0.030, Nitrogen 0.010, Carbon dioxide 0.010 |
| PROCESS_STEAM | 450 | 30.0 | 8624 | 155.37 | Water 1.000 |
| REFORMED_GAS | 850 | 28.0 | 15927 | 202.90 | Hydrogen 0.472, Water 0.346, Carbon monoxide 0.086, Carbon dioxide 0.057 |
| SHIFTED_GAS | 210 | 27.0 | 15927 | 202.90 | Hydrogen 0.556, Water 0.262, Carbon dioxide 0.141, Methane 0.038 |
| PSA_FEED | 40 | 26.5 | 11787 | 128.06 | Hydrogen 0.752, Carbon dioxide 0.190, Methane 0.051 |
| PROCESS_CONDENSATE | 40 | 26.5 | 4141 | 74.83 | Water 0.998 |
| H2_PRODUCT | 40 | 26.5 | 7804 | 15.93 | Hydrogen 0.999 |
| PSA_OFFGAS | 40 | 26.5 | 3983 | 112.13 | Carbon dioxide 0.561, Hydrogen 0.267, Methane 0.152, Water 0.009 |
| H2_TO_SYNTHESIS | 40 | 26.5 | 3705 | 7.57 | Hydrogen 0.999 |
| H2_EXPORT | 40 | 26.5 | 4099 | 8.37 | Hydrogen 0.999 |
| AIR | 30 | 6.5 | 1646 | 47.48 | Nitrogen 0.790, Oxygen 0.210 |
| N2_HEADER | 40 | 24.0 | 1235 | 34.60 | Nitrogen 1.000 |
| O2_PRODUCT | 30 | 6.5 | 349 | 11.13 | Oxygen 0.981, Nitrogen 0.019 |
| ASU_VENT | 30 | 6.5 | 62 | 1.75 | Nitrogen 0.944, Oxygen 0.056 |
| FRESH_GAS | 39 | 24.0 | 4940 | 42.16 | Hydrogen 0.749, Nitrogen 0.251 |
| CONVERTER_FEED | 380 | 152.0 | 17391 | 156.59 | Hydrogen 0.724, Nitrogen 0.260, Ammonia 0.016 |
| CONVERTER_OUT | 450 | 150.0 | 14952 | 156.59 | Hydrogen 0.598, Nitrogen 0.220, Ammonia 0.182 |
| CHILLED | -25 | 149.0 | 14952 | 156.59 | Hydrogen 0.598, Nitrogen 0.220, Ammonia 0.182 |
| NH3_PRODUCT | -25 | 149.0 | 2454 | 41.62 | Ammonia 0.993, Hydrogen 0.006 |
| PURGE_GAS | -25 | 149.0 | 62 | 0.57 | Hydrogen 0.714, Nitrogen 0.263, Ammonia 0.022 |
| RECYCLE_RETURN | -23 | 152.0 | 12436 | 114.39 | Hydrogen 0.714, Nitrogen 0.263, Ammonia 0.022 |
| LOOP_GAS | -25 | 149.0 | 12498 | 114.97 | Hydrogen 0.714, Nitrogen 0.263, Ammonia 0.022 |
| FRESH_COLD | 40 | 152.0 | 4940 | 42.16 | Hydrogen 0.749, Nitrogen 0.251 |
| HOT_FEED | 500 | 30.0 | 11443 | 202.90 | Water 0.754, Methane 0.234, Ethane 0.007 |
| PREREF_OUT | 438 | 30.0 | 11781 | 202.90 | Water 0.718, Methane 0.227, Hydrogen 0.036, Carbon monoxide 0.014 |
| COOLED_1 | 350 | 27.5 | 15927 | 202.90 | Hydrogen 0.472, Water 0.346, Carbon monoxide 0.086, Carbon dioxide 0.057 |
| COOLED_2 | 210 | 27.0 | 15927 | 202.90 | Hydrogen 0.545, Water 0.272, Carbon dioxide 0.130, Methane 0.038 |
| COLD_GAS | 40 | 26.5 | 15927 | 202.90 | Hydrogen 0.556, Water 0.262, Carbon dioxide 0.141, Methane 0.038 |

## Duties (MW)

| Unit | MW |
|---|---|
| FEED_PREHEAT | 23.8 |
| PREREFORMER | 0.0 |
| REFORMER | 185.7 |
| WHB_1 | 80.5 |
| HT_SHIFT | 12.4 |
| WHB_2 | 21.5 |
| LT_SHIFT | 1.9 |
| GAS_COOLER | 75.5 |
| N2_COMPRESSOR | 1.8 |
| N2_COOLER | 1.8 |
| SYNGAS_COMPRESSOR | 11.8 |
| SYNGAS_COOLER | 11.9 |
| LOOP_PREHEAT | 56.6 |
| CONVERTER | 26.2 |
| LOOP_WHB | 45.8 |
| CHILLER | 33.2 |
| RECYCLE_COMPRESSOR | 0.2 |

## Balances (trains: natural gas + steam + air in; condensate, off-gas, H2 export, O2, vent, NH3, purge out)

| Balance | in | out | error % |
|---|---|---|---|
| mass (t/h) | 250.37 | 250.41 | +0.015 |
| C atoms (kmol/h) | 2875 | 2875 | -0.001 |
| H atoms (kmol/h) | 28466 | 28496 | +0.107 |
| N atoms (kmol/h) | 2656 | 2657 | +0.014 |
| O atoms (kmol/h) | 9372 | 9372 | +0.001 |

Largest error: 0.107 % (requirement: below 2 %).
