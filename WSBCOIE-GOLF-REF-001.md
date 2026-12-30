# WSBCOIE-GOLF-REF-001 — Address versus impact
Recorded 2026-12-29. Coach-requested reference; implementation pending.
Source: Brittany Olizarowicz, MyGolfSpy, 2026-12-28, https://mygolfspy.com/news-opinion/return-to-your-address-position-at-impact-myth-or-fact-heres-what-tour-players-do/ . Underlying Sportsbox AI 3D Tour Database, Nov 2026 per supplied graphic. Four groups of 100 players as reported; raw data and methodology not independently verified.

| Group | P1 mean deg | P7 mean deg | P7 reference interval deg |
|---|---:|---:|---:|
| Men driver | 4 | 38 | 32–43 |
| Men mid-iron | 2 | 34 | 28–40 |
| Women driver | 3 | 42 | 35–48 |
| Women mid-iron | 2 | 37 | 32–42 |

Positive=open toward target; negative=closed. Intervals are reported mean ±1 SD, not prescriptive thresholds. Men's driver P1 interval 2–6; P6 17–28. Approximate graphic readings for men's driver P1/P2/P3/P3.5/P4/P5/P5.5/P6/P7/P8: 4/-23/-35/-37/-40/-11/-1/23/38/55 degrees. Intermediate readings are digitization estimates, not raw measurements. Pelvis passes square between P5 and P6. Chest rotation P1 7–10, P7 25–32 degrees; side bend P1 11–15, P7 22–32 degrees away from target; hand height increases 2.5–3.7 inches. These are across-group reported averages/ranges of averages, not individual reference intervals.

## Integration requirements
Store source, cohort, club, position, units, sign convention, measurement method, uncertainty and extraction version. Compare only compatible measurements; do not infer exact 3D angles from uncalibrated 2D screenshots. Treat tour data as descriptive, not universal targets or causal evidence. Consider mobility, ball flight and coach review. Flag missing data rather than inventing values. Angular position is not angular velocity; never substitute this curve for authentic KS. Add regression tests for signs, cohort selection, missing data and P1/P7 distinction. Integrate into existing three-page report only after coach approval. Preserve source graphic in authorized evidence storage when available; not embedded here. Verify reuse rights before redistribution.

## Synchronization handoff
GCDevLog and MasterDevLog: reference documented in Golf-Coach repository for future shared WSBCOIE ingestion; no runtime ingestion, local Chromebook sync, deployment or standalone log update verified.
