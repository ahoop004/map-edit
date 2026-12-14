# Map alignment audit

Baseline `3b1778a52cf5e5f899223c0adfa37b705a43ad45`. All distances are in metres.
71 of 71 bundles passed.

Closed tracks begin at the forward finite gate crossing. Open tracks begin at their first vertex. Distances increase in travel order. Intervals include their start and exclude their end, except for the final open endpoint. A wrapping interval owns zero and is listed first. Width and curvature use the canonical float64 arc grid.

Blank YAML deviations mean the bundle uses only CSV. Runtime differences include float32 input conversion and accumulation. Runtime finish positions on loops are signed offsets modulo lap length. Open alignment error measures physical finish displacement.

Feature entries give count and percentage. Changes compare interval overlap at the same physical positions, after removing the old origin offset.

## Results

Segments changed from 1,757 to 1,755. 69 features wrap through zero. Changed classifications cover 50.241 m of 17,151.073 m.

| Maximum error | Metres |
|---|---:|
| Float64 gate alignment | 6.94777001e-15 |
| Geometry after accounting for reindexing | 2.90219091e-12 |
| CSV versus YAML where both exist | 0 |
| Segment coverage | 0 |
| Runtime gate alignment | 3.06013237e-06 |
| Runtime cumulative distance | 0.00774857165 |

The simulator loader converts CSV coordinates to float32. Its projection utility also accumulates segment lengths in float32. Use float64 for both and for projection fractions when exact segment membership matters. Keep observation conversion separate.

## Verification

The baseline CSV defines the original runtime polyline. The audit compares the old and new piecewise linear paths at the combined knots after shifting by the crossing distance. Each pair of intervening spans is linear, so the endpoint maximum bounds the entire span. It checks gate direction, unchanged physical annotations and image and wall bytes, maneuver IDs and endpoints, half-open coverage, report hashes and a second byte-identical alignment and characterization pass. Runtime columns use MapLoader, prepare_centerline_geometry and project_to_centerline. The old finish values here use float64, which explains small differences from the earlier simulator audit.

## Physical alignment

Nine original loops needed one interpolated vertex each. L_map already had
the crossing at vertex 51 (zero-based). Its CSV was the simulator input, so
the editor now uses those same coordinates in YAML and the distance profile.
All 60 generated loops already started at the crossing in float64. Their
centerlines are unchanged. All 1,882 design maneuvers retain their IDs,
order and physical boundaries. The open line2 path remains 99 m long, with
the finish at 96.340847639 m.

For a lap of length L, the first wrapping segment occupies
`[start, L) ∪ [0, end)` and has length `(L - start) + end`.
An ordinary segment has length `end - start`. Generated design IDs and
measured segment numbers serve different purposes. The latter start with
the segment containing zero.

## Why classifications changed

Nine reindexed originals account for the entire 0.293% of distance that changed
labels. L_map, line2 and all generated tracks retained their physical labels.
The classification thresholds are unchanged. Sampling begins at the new gate,
so the roughly 0.1 m grid can move by a fraction of one step relative to the
old vertices. Periodic, symmetric smoothing adds no delay.

- Spa accounts for 20.380 m. The grid moved by about 0.023 m. Near the old
  392.5 m mark, a curvature minimum now falls below 60% of both local peaks
  in the 1.5 m windows. This split a 76.85° left bend into 13.66° and 62.85°
  bends. The smaller bend falls below the 32° pairing threshold, moving
  13.175 m from S-curve to other. The segment count fell from 40 to 38.
- Montreal accounts for 8.342 m. Near the old 24.1 m mark, interruptions in
  a 24.9 m straight left two straight runs of 11.1 m and 9.9 m. The segment
  count rose from 29 to 31.
- Hockenheim and Silverstone account for 7.101 m and 6.499 m respectively.
  Most changes involve straight and other. Near the 0.025 m⁻¹ curvature
  cutoff, moving a sample can change whether a run survives the 0.5 m noise
  filter and whether the remaining straight reaches 3 m. The entries below
  quantify each transition by physical overlap.

## Simulator follow-up

The largest runtime arc error was 7.749 mm on
`research_8e4608b4182abbcec0e54240`. Preserve float64 through
`src/utils/map_loader.py::_load_centerline` and the segment vectors,
cumulative distances, closest-point fractions and projections in
`src/utils/centerline.py`. Convert observations after segment lookup.
No simulator source or training changes were made.

## Budapest_map · PASS

Closed · start [16.220099, 99.271579] → [-5.977404534272983, 4.845682115873462] · finish s 185.9524414 → 0 · length 402.901410371 → 402.901410371.

- Alignment error 0, maximum shape deviation 2.359e-12, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000195771, maximum arc error 0.000257562, finish s 0, gate error 6.4505e-08.
- Segments 26 → 26, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 1 (2.109%), hairpin 1 (3.474%), other 10 (46.352%), s_curve 0 (0.000%), straight 12 (44.640%), sweeper 2 (3.424%).
- Changed labels straight→other 0.1164 m, other→straight 0.0164 m, other→sweeper 0.0021 m, sweeper→other 0.0021 m, straight→sweeper 0.0021 m, sweeper→straight 0.0021 m, straight→chicane 0.0021 m, chicane→straight 0.0021 m, straight→hairpin 0.0021 m, hairpin→straight 0.0021 m.

## Hockenheim_map · PASS

Closed · start [18.759326, 52.97126] → [49.645362997019866, 3.73083532353594] · finish s 177.4723253 → 0 · length 359.871048563 → 359.871048563.

- Alignment error 6.28e-16, maximum shape deviation 7.69e-13, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000167257, maximum arc error 0.000243113, finish s 0, gate error 5.9482e-08.
- Segments 38 → 36, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 2 (4.612%), other 16 (34.815%), s_curve 1 (3.195%), straight 17 (57.377%), sweeper 0 (0.000%).
- Changed labels straight→other 5.4737 m, other→straight 1.4740 m, straight→hairpin 0.1134 m, hairpin→other 0.0134 m, other→s_curve 0.0134 m, s_curve→straight 0.0134 m.

## L_map · PASS

Closed · start [1.03576, 0.863133] → [3.43726, 0.158166] · finish s 2.550062076 → 0 · length 17.0000000553 → 17.0000000553.

- Alignment error 0, maximum shape deviation 1.244e-14, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -1.34068e-05, maximum arc error 1.38672e-05, finish s 0, gate error 8.7516e-08.
- Segments 1 → 1, origin in segment_0001 other, wraps 0, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 1 (100.000%), s_curve 0 (0.000%), straight 0 (0.000%), sweeper 0 (0.000%).
- Changed labels none.

## Melbourne_map · PASS

Closed · start [-11.441514, 119.655684] → [4.164031175085493, -4.107078826147175] · finish s 175.5585847 → 0 · length 474.140284042 → 474.140284042.

- Alignment error 2.22e-16, maximum shape deviation 2.902e-12, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00217201, maximum arc error 0.00217837, finish s 0, gate error 4.0053e-08.
- Segments 30 → 30, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 15 (59.047%), s_curve 0 (0.000%), straight 15 (40.953%), sweeper 0 (0.000%).
- Changed labels other→straight 2.2314 m, straight→other 1.5315 m.

## Montreal_map · PASS

Closed · start [-7.66115, 142.56375] → [12.283760862832978, 84.84040513937757] · finish s 307.9544423 → 0 · length 369.977691694 → 369.977691694.

- Alignment error 6.948e-15, maximum shape deviation 5.127e-13, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00054936, maximum arc error 0.000562937, finish s 0, gate error 3.0601e-06.
- Segments 29 → 31, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 2 (5.351%), hairpin 1 (2.000%), other 12 (31.541%), s_curve 1 (1.595%), straight 15 (59.514%), sweeper 0 (0.000%).
- Changed labels other→straight 0.4349 m, straight→other 7.4615 m, hairpin→other 0.0730 m, straight→hairpin 0.0730 m, straight→chicane 0.1000 m, chicane→straight 0.1000 m, s_curve→straight 0.1000 m.

## Shanghai_map · PASS

Closed · start [-22.74516, 79.575219] → [-7.080218882079204, -1.551216029763674] · finish s 308.5523651 → 0 · length 495.147761761 → 495.147761761.

- Alignment error 3.331e-16, maximum shape deviation 5.816e-13, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000462116, maximum arc error 0.000587239, finish s 0, gate error 9.3032e-08.
- Segments 30 → 30, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 3 (8.401%), other 14 (24.273%), s_curve 0 (0.000%), straight 10 (61.450%), sweeper 3 (5.876%).
- Changed labels other→straight 0.2905 m, straight→other 0.1206 m, hairpin→other 0.1000 m, hairpin→straight 0.0151 m, other→sweeper 0.0452 m, sweeper→other 0.0302 m, other→hairpin 0.1151 m, sweeper→straight 0.7150 m.

## Silverstone_map · PASS

Closed · start [54.348939, 92.913076] → [57.65121996779432, 0.6345500705770307] · finish s 350.632699 → 0 · length 458.059325538 → 458.059325538.

- Alignment error 8.951e-16, maximum shape deviation 9.264e-13, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.0016791, maximum arc error 0.00169401, finish s 5.3236988e-07, gate error 6.6842e-07.
- Segments 30 → 30, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 1 (2.729%), hairpin 1 (3.886%), other 14 (39.358%), s_curve 1 (2.903%), straight 13 (51.124%), sweeper 0 (0.000%).
- Changed labels other→straight 5.8356 m, s_curve→other 0.0638 m, other→s_curve 0.0638 m, straight→other 0.3361 m, straight→hairpin 0.0362 m, other→hairpin 0.0638 m, chicane→other 0.0638 m, chicane→straight 0.0362 m.

## Spa_map · PASS

Closed · start [-14.787332, 27.348973] → [54.73875021414144, -56.03412650443527] · finish s 441.4055312 → 0 · length 554.410249694 → 554.410249694.

- Alignment error 1.691e-15, maximum shape deviation 2.503e-12, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00308038, maximum arc error 0.00308038, finish s 0, gate error 1.3638e-07.
- Segments 40 → 38, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 1 (1.208%), other 17 (43.805%), s_curve 0 (0.000%), straight 18 (51.993%), sweeper 2 (2.994%).
- Changed labels straight→other 6.4061 m, other→straight 0.6380 m, straight→hairpin 0.0230 m, hairpin→straight 0.0230 m, other→sweeper 0.0460 m, sweeper→straight 0.0460 m, s_curve→other 13.1749 m, s_curve→straight 0.0230 m.

## Spielberg_map · PASS

Closed · start [-68.856639, 53.882763] → [-7.608094797292867, -2.0764134210315763] · finish s 110.4702313 → 0 · length 343.617077554 → 343.617077554.

- Alignment error 4.003e-16, maximum shape deviation 1.874e-12, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000988687, maximum arc error 0.000988687, finish s 0, gate error 1.0873e-07.
- Segments 26 → 26, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 13 (53.244%), s_curve 0 (0.000%), straight 13 (46.756%), sweeper 0 (0.000%).
- Changed labels straight→other 0.0404 m, other→straight 0.0404 m.

## circle_map · PASS

Closed · start [60.6, 118.7] → [38.61426567821509, 113.52022461375354] · finish s 22.74999535 → 0 · length 349.451301567 → 349.451301567.

- Alignment error 2.589e-15, maximum shape deviation 7.576e-13, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00244903, maximum arc error 0.00245189, finish s 0, gate error 1.6715e-07.
- Segments 8 → 8, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 4 (2.518%), s_curve 0 (0.000%), straight 4 (97.482%), sweeper 0 (0.000%).
- Changed labels straight→other 0.1468 m, other→straight 2.3465 m.

## line2 · PASS

Open · start [-50.6, -0.724998] → [-50.6, -0.724998] · finish s 96.34084764 → 96.34084764 · length 99 → 99.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000427246, maximum arc error 0.000427246, finish s 96.340469, gate error 1.5258e-06.
- Segments 1 → 1, origin in segment_0001 straight, wraps 0, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 0 (0.000%), s_curve 0 (0.000%), straight 1 (100.000%), sweeper 0 (0.000%).
- Changed labels none.

## research_0e0ed71f4da82c2d7b4d8c9c · PASS

Closed · start [1.589218, 0.45563] → [1.589218, 0.45563] · finish s 0 → 0 · length 117.330168669 → 117.330168669.

- Alignment error 5.551e-17, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000298555, maximum arc error 0.000315252, finish s 0, gate error 1.863e-08.
- Segments 18 → 18, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 9 (31.601%), s_curve 0 (0.000%), straight 9 (68.399%), sweeper 0 (0.000%).
- Changed labels none.

## research_4261b89568d341311be73ff4 · PASS

Closed · start [1.649022, 0.336631] → [1.649022, 0.336631] · finish s 0 → 0 · length 129.812213218 → 129.812213218.

- Alignment error 1.11e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000186241, maximum arc error 0.000321559, finish s 0, gate error 1.4833e-08.
- Segments 22 → 22, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 10 (31.486%), s_curve 1 (8.314%), straight 11 (60.200%), sweeper 0 (0.000%).
- Changed labels none.

## research_49d879c30e73ad43e97cf6ec · PASS

Closed · start [1.656559, 0.382022] → [1.656559, 0.382022] · finish s 0 → 0 · length 224.99723503 → 224.99723503.

- Alignment error 1.57e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00175789, maximum arc error 0.00175789, finish s 0, gate error 1.1573e-08.
- Segments 22 → 22, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 1 (6.000%), other 4 (9.200%), s_curve 6 (29.511%), straight 11 (55.289%), sweeper 0 (0.000%).
- Changed labels none.

## research_efbaeff924e4b74179b3a646 · PASS

Closed · start [1.672173, 0.305443] → [1.672173, 0.305443] · finish s 0 → 0 · length 189.997187996 → 189.997187996.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000758553, maximum arc error 0.001127, finish s 0, gate error 1.6252e-08.
- Segments 19 → 19, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 3 (11.737%), hairpin 0 (0.000%), other 6 (17.632%), s_curve 3 (17.421%), straight 6 (45.895%), sweeper 1 (7.316%).
- Changed labels none.

## research_6b048ae77c8e2d6c41b09f26 · PASS

Closed · start [1.668264, 0.321081] → [1.668264, 0.321081] · finish s 0 → 0 · length 188.256267154 → 188.256267154.

- Alignment error 1.11e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -1.10505e-05, maximum arc error 0.000702403, finish s 0, gate error 3.3683e-08.
- Segments 16 → 16, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 8 (18.694%), s_curve 0 (0.000%), straight 8 (81.306%), sweeper 0 (0.000%).
- Changed labels none.

## research_273afa533f9856219040125d · PASS

Closed · start [1.546832, 0.519721] → [1.546832, 0.519721] · finish s 0 → 0 · length 318.128856892 → 318.128856892.

- Alignment error 1.11e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -1.16769e-05, maximum arc error 0.00120639, finish s 4.5126846e-08, gate error 4.4366e-08.
- Segments 34 → 34, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 1 (2.608%), hairpin 0 (0.000%), other 16 (18.605%), s_curve 0 (0.000%), straight 17 (78.787%), sweeper 0 (0.000%).
- Changed labels none.

## research_096fc6e58462afc415bee412 · PASS

Closed · start [1.703054, 0.202623] → [1.703054, 0.202623] · finish s 0 → 0 · length 349.996573305 → 349.996573305.

- Alignment error 2.238e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000571107, maximum arc error 0.00227608, finish s 4.4204818e-09, gate error 4.8208e-08.
- Segments 30 → 30, origin in segment_0001 hairpin, wraps 1, coverage error 0.
- chicane 4 (9.086%), hairpin 1 (4.343%), other 6 (2.200%), s_curve 6 (24.000%), straight 9 (44.257%), sweeper 4 (16.114%).
- Changed labels none.

## research_908a4bf7413dff6f283a7221 · PASS

Closed · start [1.625952, 0.302448] → [1.625952, 0.302448] · finish s 0 → 0 · length 104.99633904 → 104.99633904.

- Alignment error 5.551e-17, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000212473, maximum arc error 0.00027768, finish s 0, gate error 6.8046e-09.
- Segments 19 → 19, origin in segment_0001 chicane, wraps 1, coverage error 0.
- chicane 9 (57.810%), hairpin 0 (0.000%), other 9 (39.238%), s_curve 0 (0.000%), straight 1 (2.952%), sweeper 0 (0.000%).
- Changed labels none.

## research_757314e0afd1ca87002d90d7 · PASS

Closed · start [1.712474, 0.169067] → [1.712474, 0.169067] · finish s 0 → 0 · length 389.990752863 → 389.990752863.

- Alignment error 2.776e-17, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00738494, maximum arc error 0.00738494, finish s 0, gate error 1.2236e-08.
- Segments 37 → 37, origin in segment_0001 hairpin, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 17 (54.590%), other 9 (4.359%), s_curve 0 (0.000%), straight 10 (37.385%), sweeper 1 (3.667%).
- Changed labels none.

## research_1b21ea56967cf03a26b71275 · PASS

Closed · start [1.701087, 0.167491] → [1.701087, 0.167491] · finish s 0 → 0 · length 424.995463791 → 424.995463791.

- Alignment error 1.144e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00304085, maximum arc error 0.00311564, finish s 0, gate error 1.0379e-09.
- Segments 48 → 48, origin in segment_0001 s_curve, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 16 (8.353%), s_curve 16 (58.753%), straight 16 (32.894%), sweeper 0 (0.000%).
- Changed labels none.

## research_dbd46a8f7ef1effd0431f9f0 · PASS

Closed · start [1.673186, 0.0] → [1.673186, 0.0] · finish s 0 → 0 · length 119.998697111 → 119.998697111.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000253507, maximum arc error 0.000270022, finish s 0, gate error 5.5443e-08.
- Segments 12 → 12, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 6 (18.583%), s_curve 0 (0.000%), straight 6 (81.417%), sweeper 0 (0.000%).
- Changed labels none.

## research_7a92b73a3a90aa9cb823d6d0 · PASS

Closed · start [1.718534, 0.13531] → [1.718534, 0.13531] · finish s 0 → 0 · length 169.999194705 → 169.999194705.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000217044, maximum arc error 0.000364429, finish s 0, gate error 8.2009e-09.
- Segments 19 → 19, origin in segment_0001 sweeper, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 7 (7.412%), s_curve 0 (0.000%), straight 3 (23.588%), sweeper 9 (69.000%).
- Changed labels none.

## research_90034023a2e9f40f138dec3e · PASS

Closed · start [1.649022, 0.336631] → [1.649022, 0.336631] · finish s 0 → 0 · length 119.251472026 → 119.251472026.

- Alignment error 1.11e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000220805, maximum arc error 0.000324656, finish s 0, gate error 1.4833e-08.
- Segments 20 → 20, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 10 (34.283%), s_curve 0 (0.000%), straight 10 (65.717%), sweeper 0 (0.000%).
- Changed labels none.

## research_fca106cdff8c042b7501c731 · PASS

Closed · start [1.497164, 0.525945] → [1.497164, 0.525945] · finish s 0 → 0 · length 112.716636555 → 112.716636555.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000358479, maximum arc error 0.000358479, finish s 0, gate error 1.3138e-08.
- Segments 20 → 20, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 10 (27.837%), s_curve 0 (0.000%), straight 10 (72.163%), sweeper 0 (0.000%).
- Changed labels none.

## research_1f4d91b2e6f8d6659eeda246 · PASS

Closed · start [1.601101, 0.345895] → [1.601101, 0.345895] · finish s 0 → 0 · length 117.998087314 → 117.998087314.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000905605, maximum arc error 0.000905605, finish s 0, gate error 3.156e-08.
- Segments 12 → 12, origin in segment_0001 chicane, wraps 1, coverage error 0.
- chicane 2 (10.847%), hairpin 2 (26.441%), other 4 (0.508%), s_curve 2 (12.881%), straight 2 (49.322%), sweeper 0 (0.000%).
- Changed labels none.

## research_152108e5a46bb778a9946ba4 · PASS

Closed · start [1.5263, 0.550013] → [1.5263, 0.550013] · finish s 0 → 0 · length 110.821304543 → 110.821304543.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000243919, maximum arc error 0.000315137, finish s 0, gate error 2.6444e-08.
- Segments 20 → 20, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 1 (7.574%), hairpin 0 (0.000%), other 9 (32.101%), s_curve 0 (0.000%), straight 10 (60.325%), sweeper 0 (0.000%).
- Changed labels none.

## research_3a5d090dbc2ab1b0b312313b · PASS

Closed · start [1.57502, 0.549516] → [1.57502, 0.549516] · finish s 0 → 0 · length 94.2531112372 → 94.2531112372.

- Alignment error 1.11e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000123626, maximum arc error 0.000133003, finish s 0, gate error 1.4042e-08.
- Segments 16 → 16, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 8 (28.208%), s_curve 0 (0.000%), straight 8 (71.792%), sweeper 0 (0.000%).
- Changed labels none.

## research_8b57f0a5f50f0d5011eee927 · PASS

Closed · start [1.68269, 0.233435] → [1.68269, 0.233435] · finish s 0 → 0 · length 123.99793155 → 123.99793155.

- Alignment error 1.57e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000311921, maximum arc error 0.000321666, finish s 0, gate error 2.4644e-08.
- Segments 16 → 16, origin in segment_0001 s_curve, wraps 1, coverage error 0.
- chicane 2 (11.290%), hairpin 2 (27.258%), other 6 (1.452%), s_curve 4 (36.935%), straight 2 (23.065%), sweeper 0 (0.000%).
- Changed labels none.

## research_703ec95ac7603b24a900c506 · PASS

Closed · start [1.677974, 0.325965] → [1.677974, 0.325965] · finish s 0 → 0 · length 224.536036502 → 224.536036502.

- Alignment error 1.11e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000294674, maximum arc error 0.000926355, finish s 0, gate error 1.8529e-08.
- Segments 16 → 16, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 1 (3.740%), hairpin 0 (0.000%), other 7 (15.672%), s_curve 0 (0.000%), straight 8 (80.588%), sweeper 0 (0.000%).
- Changed labels none.

## research_cfdd98700406f4e117737c59 · PASS

Closed · start [1.628245, 0.439787] → [1.628245, 0.439787] · finish s 0 → 0 · length 166.620047588 → 166.620047588.

- Alignment error 2.483e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00081728, maximum arc error 0.00081728, finish s 0, gate error 2.864e-09.
- Segments 22 → 22, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 11 (27.115%), s_curve 0 (0.000%), straight 11 (72.885%), sweeper 0 (0.000%).
- Changed labels none.

## research_0a5a7febfcbc19a971268b0c · PASS

Closed · start [1.656559, 0.382022] → [1.656559, 0.382022] · finish s 0 → 0 · length 209.997483982 → 209.997483982.

- Alignment error 1.57e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.0017073, maximum arc error 0.00198972, finish s 0, gate error 1.1573e-08.
- Segments 20 → 20, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 1 (6.429%), other 4 (9.857%), s_curve 5 (26.190%), straight 10 (57.524%), sweeper 0 (0.000%).
- Changed labels none.

## research_fca1674a24d20b9e16230155 · PASS

Closed · start [1.628245, 0.439787] → [1.628245, 0.439787] · finish s 0 → 0 · length 179.102092241 → 179.102092241.

- Alignment error 2.483e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000355268, maximum arc error 0.000355268, finish s 0, gate error 2.864e-09.
- Segments 26 → 26, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 12 (27.344%), s_curve 1 (6.027%), straight 13 (66.629%), sweeper 0 (0.000%).
- Changed labels none.

## research_1db877911ffc2a06bef9ca97 · PASS

Closed · start [1.703054, 0.202623] → [1.703054, 0.202623] · finish s 0 → 0 · length 249.997839525 → 249.997839525.

- Alignment error 2.238e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000832961, maximum arc error 0.000853883, finish s 4.4204818e-09, gate error 4.8208e-08.
- Segments 20 → 20, origin in segment_0001 hairpin, wraps 1, coverage error 0.
- chicane 3 (9.640%), hairpin 1 (6.080%), other 3 (1.320%), s_curve 2 (11.080%), straight 7 (49.280%), sweeper 4 (22.600%).
- Changed labels none.

## research_8f75f998e1e216e72d1e0ef4 · PASS

Closed · start [1.628245, 0.439787] → [1.628245, 0.439787] · finish s 0 → 0 · length 168.541350833 → 168.541350833.

- Alignment error 2.483e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000626096, maximum arc error 0.000626096, finish s 0, gate error 2.864e-09.
- Segments 24 → 24, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 12 (29.063%), s_curve 0 (0.000%), straight 12 (70.937%), sweeper 0 (0.000%).
- Changed labels none.

## research_64a1e747218f36bdf95763dd · PASS

Closed · start [1.628245, 0.439787] → [1.628245, 0.439787] · finish s 0 → 0 · length 160.111182915 → 160.111182915.

- Alignment error 2.483e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000465645, maximum arc error 0.000465645, finish s 0, gate error 2.864e-09.
- Segments 24 → 24, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 1 (5.243%), hairpin 0 (0.000%), other 11 (27.341%), s_curve 0 (0.000%), straight 12 (67.416%), sweeper 0 (0.000%).
- Changed labels none.

## research_6da2393b2cd4a82a16d5e3d3 · PASS

Closed · start [1.656559, 0.382022] → [1.656559, 0.382022] · finish s 0 → 0 · length 209.997499531 → 209.997499531.

- Alignment error 1.57e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00118821, maximum arc error 0.00119947, finish s 0, gate error 1.1573e-08.
- Segments 18 → 18, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 1 (6.762%), other 4 (10.476%), s_curve 5 (26.238%), straight 8 (56.524%), sweeper 0 (0.000%).
- Changed labels none.

## research_c61f4dd66a87372c15f9f692 · PASS

Closed · start [1.668293, 0.251753] → [1.668293, 0.251753] · finish s 0 → 0 · length 318.251955358 → 318.251955358.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00091776, maximum arc error 0.00104649, finish s 0, gate error 2.0822e-10.
- Segments 30 → 30, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 1 (2.608%), hairpin 0 (0.000%), other 13 (24.160%), s_curve 0 (0.000%), straight 15 (71.631%), sweeper 1 (1.602%).
- Changed labels none.

## research_64a25d3cc400494c77307e60 · PASS

Closed · start [1.593413, 0.428862] → [1.593413, 0.428862] · finish s 0 → 0 · length 344.274214583 → 344.274214583.

- Alignment error 5.551e-17, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00227244, maximum arc error 0.00231272, finish s 0, gate error 3.6969e-10.
- Segments 32 → 32, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 16 (21.202%), s_curve 0 (0.000%), straight 16 (78.798%), sweeper 0 (0.000%).
- Changed labels none.

## research_60d868b447710852f51e23ab · PASS

Closed · start [1.703054, 0.202623] → [1.703054, 0.202623] · finish s 0 → 0 · length 329.996821982 → 329.996821982.

- Alignment error 2.238e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00146903, maximum arc error 0.00151395, finish s 4.4204818e-09, gate error 4.8208e-08.
- Segments 28 → 28, origin in segment_0001 hairpin, wraps 1, coverage error 0.
- chicane 4 (9.606%), hairpin 1 (4.606%), other 5 (2.152%), s_curve 5 (22.030%), straight 9 (44.515%), sweeper 4 (17.091%).
- Changed labels none.

## research_246d9a31484acfc6c6f0fdcf · PASS

Closed · start [1.695617, 0.135358] → [1.695617, 0.135358] · finish s 0 → 0 · length 397.509562687 → 397.509562687.

- Alignment error 1.57e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000965878, maximum arc error 0.00150505, finish s 3.1110958e-09, gate error 3.7527e-08.
- Segments 35 → 35, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 15 (18.863%), s_curve 1 (2.691%), straight 17 (72.963%), sweeper 2 (5.483%).
- Changed labels none.

## research_8e4608b4182abbcec0e54240 · PASS

Closed · start [1.634698, 0.323918] → [1.634698, 0.323918] · finish s 0 → 0 · length 426.38503739 → 426.38503739.

- Alignment error 5.551e-17, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00774857, maximum arc error 0.00774857, finish s 0, gate error 3.6353e-08.
- Segments 40 → 40, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 20 (16.252%), s_curve 0 (0.000%), straight 20 (83.748%), sweeper 0 (0.000%).
- Changed labels none.

## research_92e734607b520cdad7c0feca · PASS

Closed · start [1.647846, 0.279065] → [1.647846, 0.279065] · finish s 0 → 0 · length 397.12965724 → 397.12965724.

- Alignment error 1.57e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00349757, maximum arc error 0.00349757, finish s 0, gate error 9.6279e-09.
- Segments 40 → 40, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 19 (18.228%), s_curve 1 (2.719%), straight 20 (79.053%), sweeper 0 (0.000%).
- Changed labels none.

## research_8da11d3a4c5a97fc9e3bcd94 · PASS

Closed · start [1.656836, 0.235692] → [1.656836, 0.235692] · finish s 0 → 0 · length 135.996786611 → 135.996786611.

- Alignment error 1.11e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000280874, maximum arc error 0.0003319, finish s 0, gate error 2.9027e-08.
- Segments 22 → 22, origin in segment_0001 chicane, wraps 1, coverage error 0.
- chicane 11 (62.721%), hairpin 0 (0.000%), other 11 (37.279%), s_curve 0 (0.000%), straight 0 (0.000%), sweeper 0 (0.000%).
- Changed labels none.

## research_084202726c8201309f411987 · PASS

Closed · start [1.600783, 0.354423] → [1.600783, 0.354423] · finish s 0 → 0 · length 89.9956416069 → 89.9956416069.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -6.66557e-05, maximum arc error 6.66557e-05, finish s 0, gate error 1.5099e-08.
- Segments 18 → 18, origin in segment_0001 chicane, wraps 1, coverage error 0.
- chicane 9 (60.778%), hairpin 0 (0.000%), other 9 (39.222%), s_curve 0 (0.000%), straight 0 (0.000%), sweeper 0 (0.000%).
- Changed labels none.

## research_f68b51331397a9fed1b1d110 · PASS

Closed · start [1.698309, 0.248484] → [1.698309, 0.248484] · finish s 0 → 0 · length 424.992618468 → 424.992618468.

- Alignment error 5.551e-17, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00436029, maximum arc error 0.00436029, finish s 5.3794813e-09, gate error 5.1675e-08.
- Segments 83 → 83, origin in segment_0001 chicane, wraps 1, coverage error 0.
- chicane 33 (63.671%), hairpin 0 (0.000%), other 27 (13.671%), s_curve 0 (0.000%), straight 23 (22.659%), sweeper 0 (0.000%).
- Changed labels none.

## research_a932e93f3826af391dac052e · PASS

Closed · start [1.679879, 0.269818] → [1.679879, 0.269818] · finish s 0 → 0 · length 219.994960006 → 219.994960006.

- Alignment error 1.11e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00111849, maximum arc error 0.00111849, finish s 1.1756064e-08, gate error 4.3148e-08.
- Segments 46 → 46, origin in segment_0001 chicane, wraps 1, coverage error 0.
- chicane 17 (56.318%), hairpin 0 (0.000%), other 17 (21.364%), s_curve 0 (0.000%), straight 12 (22.318%), sweeper 0 (0.000%).
- Changed labels none.

## research_3322b6cdcf1cf78c0fdd6e48 · PASS

Closed · start [1.716687, 0.168336] → [1.716687, 0.168336] · finish s 0 → 0 · length 209.995162463 → 209.995162463.

- Alignment error 2.776e-17, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00131176, maximum arc error 0.00136237, finish s 3.6631889e-09, gate error 3.4003e-08.
- Segments 20 → 20, origin in segment_0001 hairpin, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 9 (58.333%), other 6 (5.333%), s_curve 0 (0.000%), straight 4 (30.095%), sweeper 1 (6.238%).
- Changed labels none.

## research_c1897ecc908ee72a08bccd25 · PASS

Closed · start [1.709303, 0.168788] → [1.709303, 0.168788] · finish s 0 → 0 · length 179.996345803 → 179.996345803.

- Alignment error 1.388e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000358864, maximum arc error 0.000376179, finish s 0, gate error 2.1041e-08.
- Segments 17 → 17, origin in segment_0001 hairpin, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 7 (56.444%), other 5 (5.056%), s_curve 0 (0.000%), straight 4 (31.222%), sweeper 1 (7.278%).
- Changed labels none.

## research_ee0efe728ea0c888544d5211 · PASS

Closed · start [1.7129, 0.165848] → [1.7129, 0.165848] · finish s 0 → 0 · length 137.997503517 → 137.997503517.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000143288, maximum arc error 0.000215094, finish s 0, gate error 4.1792e-08.
- Segments 12 → 12, origin in segment_0001 hairpin, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 5 (58.188%), other 4 (6.087%), s_curve 0 (0.000%), straight 2 (26.232%), sweeper 1 (9.493%).
- Changed labels none.

## research_05eadfe2f34912eed5a46a61 · PASS

Closed · start [1.712725, 0.165833] → [1.712725, 0.165833] · finish s 0 → 0 · length 299.992973725 → 299.992973725.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00315054, maximum arc error 0.00320551, finish s 0, gate error 4.1259e-08.
- Segments 29 → 29, origin in segment_0001 hairpin, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 13 (56.400%), other 7 (3.067%), s_curve 0 (0.000%), straight 8 (36.167%), sweeper 1 (4.367%).
- Changed labels none.

## research_838e0417b1e79c93c0c5e719 · PASS

Closed · start [1.697928, 0.208111] → [1.697928, 0.208111] · finish s 0 → 0 · length 219.996318088 → 219.996318088.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 4.5441e-06, maximum arc error 0.00053776, finish s 4.5504556e-09, gate error 4.518e-08.
- Segments 32 → 32, origin in segment_0001 s_curve, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 11 (14.455%), s_curve 11 (59.727%), straight 10 (25.818%), sweeper 0 (0.000%).
- Changed labels none.

## research_e9f7cd3350b19cf7637e05a3 · PASS

Closed · start [1.696508, 0.16882] → [1.696508, 0.16882] · finish s 0 → 0 · length 251.99680778 → 251.99680778.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000491415, maximum arc error 0.000491415, finish s 0, gate error 4.7005e-08.
- Segments 30 → 30, origin in segment_0001 s_curve, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 10 (12.024%), s_curve 10 (62.063%), straight 10 (25.913%), sweeper 0 (0.000%).
- Changed labels none.

## research_50e899d4e537dedae4927389 · PASS

Closed · start [1.677589, 0.28405] → [1.677589, 0.28405] · finish s 0 → 0 · length 89.9967992307 → 89.9967992307.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 1.16824e-05, maximum arc error 8.50282e-05, finish s 0, gate error 4.9153e-08.
- Segments 16 → 16, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 8 (39.778%), s_curve 8 (60.222%), straight 0 (0.000%), sweeper 0 (0.000%).
- Changed labels none.

## research_3d9b74389afa42f92095c9d8 · PASS

Closed · start [1.6764, 0.235104] → [1.6764, 0.235104] · finish s 0 → 0 · length 319.994166625 → 319.994166625.

- Alignment error 1.11e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.0022323, maximum arc error 0.0022323, finish s 5.1822817e-09, gate error 5.2502e-08.
- Segments 60 → 60, origin in segment_0001 s_curve, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 20 (11.156%), s_curve 20 (57.406%), straight 20 (31.438%), sweeper 0 (0.000%).
- Changed labels none.

## research_e7462d68942ebaadb6e1893a · PASS

Closed · start [1.679451, 0.0] → [1.679451, 0.0] · finish s 0 → 0 · length 104.998610352 → 104.998610352.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00027356, maximum arc error 0.000348111, finish s 0, gate error 1.123e-08.
- Segments 10 → 10, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 5 (19.429%), s_curve 0 (0.000%), straight 5 (80.571%), sweeper 0 (0.000%).
- Changed labels none.

## research_b22affaf48642f49b60dbf1e · PASS

Closed · start [1.677744, 0.0] → [1.677744, 0.0] · finish s 0 → 0 · length 274.998484664 → 274.998484664.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00278764, maximum arc error 0.00283905, finish s 0, gate error 3.0952e-08.
- Segments 8 → 8, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 4 (6.691%), s_curve 0 (0.000%), straight 4 (93.309%), sweeper 0 (0.000%).
- Changed labels none.

## research_7a7b659973c3db7b3b878633 · PASS

Closed · start [1.676572, 0.0] → [1.676572, 0.0] · finish s 0 → 0 · length 369.998676207 → 369.998676207.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00575628, maximum arc error 0.00691976, finish s 0, gate error 3.4782e-08.
- Segments 12 → 12, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 6 (5.973%), s_curve 0 (0.000%), straight 6 (94.027%), sweeper 0 (0.000%).
- Changed labels none.

## research_ff8352ebdd2aaded559cfce0 · PASS

Closed · start [1.67495, 0.0] → [1.67495, 0.0] · finish s 0 → 0 · length 219.998698165 → 219.998698165.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000508378, maximum arc error 0.000648042, finish s 0, gate error 3.624e-09.
- Segments 12 → 12, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 6 (10.136%), s_curve 0 (0.000%), straight 6 (89.864%), sweeper 0 (0.000%).
- Changed labels none.

## research_6c3bd68fccdee0ef8cadb1ee · PASS

Closed · start [1.710051, 0.134643] → [1.710051, 0.134643] · finish s 0 → 0 · length 284.999100877 → 284.999100877.

- Alignment error 1.57e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00120659, maximum arc error 0.00135605, finish s 2.9588882e-09, gate error 5.7761e-08.
- Segments 22 → 22, origin in segment_0001 sweeper, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 4 (1.965%), s_curve 0 (0.000%), straight 7 (39.193%), sweeper 11 (58.842%).
- Changed labels none.

## research_9295682fb24231e375f73b1f · PASS

Closed · start [1.71641, 0.122596] → [1.71641, 0.122596] · finish s 0 → 0 · length 284.998985864 → 284.998985864.

- Alignment error 8.327e-17, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00083103, maximum arc error 0.00157893, finish s 0, gate error 4.0779e-08.
- Segments 27 → 27, origin in segment_0001 sweeper, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 11 (6.386%), s_curve 0 (0.000%), straight 3 (32.877%), sweeper 13 (60.737%).
- Changed labels none.

## research_c70337cc54b291a78d4e9b8f · PASS

Closed · start [1.714093, 0.127379] → [1.714093, 0.127379] · finish s 0 → 0 · length 169.999283321 → 169.999283321.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000655643, maximum arc error 0.000655643, finish s 0, gate error 2.9581e-08.
- Segments 16 → 16, origin in segment_0001 sweeper, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 2 (2.471%), s_curve 0 (0.000%), straight 7 (39.529%), sweeper 7 (58.000%).
- Changed labels none.

## research_7fd754abf4c994b1c837a053 · PASS

Closed · start [1.716703, 0.098835] → [1.716703, 0.098835] · finish s 0 → 0 · length 137.999532571 → 137.999532571.

- Alignment error 2.259e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.000707498, maximum arc error 0.00076046, finish s 0, gate error 5.6574e-08.
- Segments 10 → 10, origin in segment_0001 sweeper, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 1 (0.362%), s_curve 0 (0.000%), straight 4 (41.957%), sweeper 5 (57.681%).
- Changed labels none.

## research_7a81ee392cc62c8c7c2eaaa4 · PASS

Closed · start [1.456138, 0.585668] → [1.456138, 0.585668] · finish s 0 → 0 · length 86.415702003 → 86.415702003.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000267846, maximum arc error 0.000267846, finish s 0, gate error 3.0964e-08.
- Segments 16 → 16, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 8 (30.983%), s_curve 0 (0.000%), straight 8 (69.017%), sweeper 0 (0.000%).
- Changed labels none.

## research_c63653505220f00a6438e9f6 · PASS

Closed · start [1.628245, 0.439787] → [1.628245, 0.439787] · finish s 0 → 0 · length 177.180788731 → 177.180788731.

- Alignment error 2.483e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.0005162, maximum arc error 0.000596944, finish s 0, gate error 2.864e-09.
- Segments 24 → 24, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 11 (25.339%), s_curve 1 (6.095%), straight 12 (68.567%), sweeper 0 (0.000%).
- Changed labels none.

## research_6f70cfa9e8e37b0d1941c129 · PASS

Closed · start [1.672173, 0.305443] → [1.672173, 0.305443] · finish s 0 → 0 · length 289.995902623 → 289.995902623.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00121268, maximum arc error 0.00131312, finish s 0, gate error 1.6252e-08.
- Segments 32 → 32, origin in segment_0001 other, wraps 1, coverage error 0.
- chicane 5 (12.724%), hairpin 0 (0.000%), other 7 (10.931%), s_curve 6 (22.931%), straight 13 (48.621%), sweeper 1 (4.793%).
- Changed labels none.

## research_bd1cf4b51835233501660f4f · PASS

Closed · start [1.594681, 0.359713] → [1.594681, 0.359713] · finish s 0 → 0 · length 154.993292824 → 154.993292824.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 2.38262e-05, maximum arc error 0.000130734, finish s 0, gate error 1.483e-08.
- Segments 32 → 32, origin in segment_0001 chicane, wraps 1, coverage error 0.
- chicane 16 (63.161%), hairpin 0 (0.000%), other 16 (36.839%), s_curve 0 (0.000%), straight 0 (0.000%), sweeper 0 (0.000%).
- Changed labels none.

## research_212c18f124aea89d32188039 · PASS

Closed · start [1.715609, 0.170459] → [1.715609, 0.170459] · finish s 0 → 0 · length 249.994262288 → 249.994262288.

- Alignment error 2.483e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00132792, maximum arc error 0.00135034, finish s 3.7106467e-09, gate error 4.3712e-08.
- Segments 24 → 24, origin in segment_0001 hairpin, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 11 (59.400%), other 8 (5.120%), s_curve 0 (0.000%), straight 4 (29.760%), sweeper 1 (5.720%).
- Changed labels none.

## research_1558b2e2ebdf3718f3583313 · PASS

Closed · start [1.674531, 0.276377] → [1.674531, 0.276377] · finish s 0 → 0 · length 274.993717222 → 274.993717222.

- Alignment error 1.241e-16, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.00127789, maximum arc error 0.00140697, finish s 0, gate error 1.8622e-08.
- Segments 58 → 58, origin in segment_0001 s_curve, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 23 (22.982%), s_curve 23 (59.345%), straight 12 (17.673%), sweeper 0 (0.000%).
- Changed labels none.

## research_e2ccd7b7b4b697e56bd54d33 · PASS

Closed · start [1.677048, 0.0] → [1.677048, 0.0] · finish s 0 → 0 · length 89.9984562375 → 89.9984562375.

- Alignment error 0, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change 0.000208618, maximum arc error 0.00020926, finish s 0, gate error 3.2089e-08.
- Segments 8 → 8, origin in segment_0001 straight, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 4 (20.556%), s_curve 0 (0.000%), straight 4 (79.444%), sweeper 0 (0.000%).
- Changed labels none.

## research_7127722e7215f8eb0988778e · PASS

Closed · start [1.712673, 0.134891] → [1.712673, 0.134891] · finish s 0 → 0 · length 284.998895383 → 284.998895383.

- Alignment error 5.551e-17, maximum shape deviation 0, YAML/CSV deviation N/A, geometry checksum PASS.
- Runtime length change -0.00155041, maximum arc error 0.00155041, finish s 2.9589906e-09, gate error 4.9585e-08.
- Segments 27 → 27, origin in segment_0001 sweeper, wraps 1, coverage error 0.
- chicane 0 (0.000%), hairpin 0 (0.000%), other 11 (6.246%), s_curve 0 (0.000%), straight 3 (32.772%), sweeper 13 (60.982%).
- Changed labels none.
