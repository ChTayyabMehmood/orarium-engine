# Original vs Optimized Quality Comparison

Generated: `2026-12-14T18:07:38Z`  
Source dataset: `univeristy_real_datasets.json` (not modified)  
Optimized timetable: 72 gaps, 7 five-day sections, 248 classes, 489 contact hours, 0 hard violations, 0 teacher preference violations.

## Verification

| Check | Result |
|---|---:|
| Independent verifier hard violations | **0** |
| Full verifier violations | **0** |
| Classes scheduled | **248 / 248** |
| Contact hours | **489 / 489** |
| Teacher preference violations | **0** |
| Visiting-teacher wish misses | **0** |
| Regular-teacher preference violations | **0** |
| Physical PL1/SL2 alias conflicts | **0** |

## Overall comparison

| Metric | Original | Optimized | Change |
|---|---:|---:|---:|
| Classes scheduled | 248 | 248 | +0 |
| Contact hours | 489 | 489 | +0 |
| Hard violations | 0 | 0 | +0 |
| Teacher preference violations | 0 | 0 | +0 |
| Total weekly student gaps | 77 | 72 | -5 |
| Weekly gaps above 2-gap target | 37 | 32 | -5 |
| Sections above 2-gap target | 16 | 14 | -2 |
| Worst section-week gaps | 6 | 5 | -1 |
| Five-day sections (>4 days) | 7 | 7 | +0 |
| Total section teaching days | 94 | 94 | +0 |
| Average gaps per section | 3.35 | 3.13 | -0.22 |
| Daily long-gap days | 18 | 18 | +0 |
| Fragmentation cost units | 54 | 49 | -5 |
| Short days starting late | 13 | 14 | +1 |
| Engine soft score | 246048011 | 246042575 | -5436 |

## Teaching-day distribution

| Days per week | Original sections | Optimized sections |
|---|---:|---:|
| 5 days | 7 | 7 |
| 4 days | 12 | 12 |
| 3 days | 3 | 3 |
| 2 days | 1 | 1 |
| **Total section-days** | **94** | **94** |

## Five-day sections

The same seven sections use five teaching days in both timetables:

- BSAI 1A (`S-BSAI1A`)
- BSAI 3A (`S-BSAI3A`)
- BSCS 2A (`S-BSCS2A`)
- BSIT 1A (`S-BSIT1A`)
- BSIT 2A (`S-BSIT2A`)
- BSIT 4A (`S-BSIT4A`)
- BSIT 5A (`S-BSIT5A`)

## Per-section comparison

| Section | Program | Sem | Orig gaps | Opt gaps | Δ gaps | Orig days | Opt days | Hours |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| BSAI 1A | BSAI | 1 | 3 | 3 | +0 | 5 | 5 | 23 |
| BSAI 3A | BSAI | 3 | 4 | 4 | +0 | 5 | 5 | 26 |
| BSCS 0S | BSCS | 1 | 0 | 0 | +0 | 2 | 2 | 5 |
| BSCS 1A | BSCS | 1 | 0 | 0 | +0 | 4 | 4 | 24 |
| BSCS 1B | BSCS | 1 | 4 | 4 | +0 | 4 | 4 | 24 |
| BSCS 2A | BSCS | 2 | 4 | 2 | -2 | 5 | 5 | 22 |
| BSCS 3A | BSCS | 3 | 3 | 2 | -1 | 4 | 4 | 21 |
| BSCS 3B | BSCS | 3 | 6 | 5 | -1 | 4 | 4 | 21 |
| BSCS 4A | BSCS | 4 | 5 | 5 | +0 | 4 | 4 | 22 |
| BSCS 5A | BSCS | 5 | 2 | 2 | +0 | 4 | 4 | 23 |
| BSCS 5B | BSCS | 5 | 2 | 2 | +0 | 4 | 4 | 23 |
| BSCS 6A | BSCS | 6 | 3 | 3 | +0 | 4 | 4 | 23 |
| BSCS 7A | BSCS | 7 | 3 | 3 | +0 | 3 | 3 | 18 |
| BSCS 7B | BSCS | 7 | 5 | 5 | +0 | 4 | 4 | 23 |
| BSCS 8A | BSCS | 8 | 4 | 4 | +0 | 3 | 3 | 17 |
| BSIT 1A | BSIT | 1 | 6 | 5 | -1 | 5 | 5 | 23 |
| BSIT 2A | BSIT | 2 | 2 | 2 | +0 | 5 | 5 | 22 |
| BSIT 3A | BSIT | 3 | 5 | 5 | +0 | 4 | 4 | 25 |
| BSIT 4A | BSIT | 4 | 5 | 5 | +0 | 5 | 5 | 19 |
| BSIT 5A | BSIT | 5 | 2 | 2 | +0 | 5 | 5 | 24 |
| BSIT 6A | BSIT | 6 | 5 | 5 | +0 | 4 | 4 | 28 |
| BSIT 7A | BSIT | 7 | 4 | 4 | +0 | 4 | 4 | 19 |
| BSIT 8A | BSIT | 8 | 0 | 0 | +0 | 3 | 3 | 14 |

Notes: the engine soft score includes a constant room-fit offset because source room capacities are 1,000,000; the comparison focuses on gaps, days, violations and contact hours.
