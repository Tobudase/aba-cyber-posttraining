# Five frozen checkpoints on 32 offline KaliBench test items

The original Qwen3-8B had the most exact matches. Both Options checkpoints earned slightly more partial credit than the base. These 32 preselected items cover 10 offline tools and 0.64% of the official test set. The other 4,968 items have no paired scores in this archive.

![Paired subset scores. Exact matches fell from 19 to 17 for all four adapters. The Options models reached 81.88 on the native total score versus 81.60 for the base.](paired-scores.png)

| Frozen setting | Exact matches | Tool accuracy | Optional argument F1 | Positional argument F1 | Native total | Format errors |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3-8B base | 19/32 | 87.50 | 70.38 | 86.93 | 81.60 | 0 |
| Ordinary, seed 3407, step 128 | 17/32 | 87.50 | 64.81 | 87.46 | 79.92 | 0 |
| Options, seed 3407, step 48 | 17/32 | 90.625 | 66.37 | 88.65 | 81.88 | 0 |
| Ordinary, seed 3409, step 128 | 17/32 | 90.625 | 65.85 | 87.77 | 81.41 | 0 |
| Options, seed 3409, step 48 | 17/32 | 90.625 | 66.37 | 88.65 | 81.88 | 0 |

All five settings used the same prompts and decoding configuration. Tool accuracy, F1 and total are on a 0–100 scale in the table. The original numeric scores use a 0–1 scale in the [160 model–item records](item-scores.csv).

Pairing by item ID shows that all four trained checkpoints lost the same two base successes (`sample_2725` and `sample_2726`) and gained none. Within each seed, Options and Ordinary had identical exact-match outcomes. Options improved the mean native total over Ordinary by 1.96 points for seed 3407 and 0.47 for seed 3409. The native scorer measures agreement with the reference command and its components. This selected subset cannot establish a full-benchmark score or rank.
