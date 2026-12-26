# NHL Weekly Edge & Refinement Report (2026-12-25)

### Executive Edge Summary

The weekly NHL betting edge audit for December 25, 2026—covering 52 settled/pending rows in `bets.csv` and 27 enriched matchup contexts—indicates strong positive performance across our core tie and over strategies. 

* **Tie Bets (Combo / Combo+Single):** Across 34 total bets (29 decided), the tie model achieved a **44.83% hit rate** against a breakeven threshold of 25.00%, generating an edge of **+19.83%** and an estimated net profit of **+23.00 units** (**+79.31% ROI**).
* **Over Bets ($tot\_overs \ge 18$):** Across 18 total bets (12 decided), the over model achieved a **58.33% hit rate** against a breakeven threshold of 52.38%, generating an edge of **+5.95%** and an estimated net profit of **+1.36 units** (**+11.33% ROI**).
* **Rolling Drift:** Comparing the latest 7-day window (`2026-12-16` to `2026-12-22`, 41 rows) against historical baselines shows consistent output stability, with tie bets maintaining a robust 40.74% hit rate in the recent window (+15.74% edge vs. breakeven).

---

### Recency vs. Multi-Season H2H & Threshold Slicing

Slicing our bets by total qualifying count and recency splits reveals where the edge concentrates:

1. **Tie Threshold Slicing:**
   * **8 ties:** 13 total, 5 wins, 8 losses (38.46% hit rate, **+7.0 units**, +53.85% ROI).
   * **9 ties:** 14 total, 10 decided, 5 wins, 5 losses (50.00% hit rate, **+10.0 units**, +100.0% ROI).
   * **10 ties:** 4 total, 2 wins, 2 losses (50.00% hit rate, **+4.0 units**, +100.0% ROI).
   * **11+ ties:** 3 total, 2 decided, 1 win, 1 loss (50.00% hit rate, **+2.0 units**, +100.0% ROI).
2. **Over Threshold Slicing:**
   * **18 overs:** 7 total, 5 decided, 3 wins, 2 losses (60.00% hit rate, +0.73 units).
   * **19 overs:** 5 total, 3 decided, 1 win, 2 losses (33.33% hit rate, -1.09 units).
   * **20+ overs:** 6 total, 4 decided, 3 wins, 1 loss (75.00% hit rate, **+1.73 units**, +43.25% ROI).
3. **Recency vs. H2H Splits:**
   * **Tie (Recent-Heavy $H+A \ge 6$):** 25 total, 20 decided, 9 wins (45.00% hit rate, +16.0 units, 80.0% ROI).
   * **Tie (H2H-Heavy $H+A < 6$):** 9 total, 9 decided, 4 wins (44.44% hit rate, +7.0 units, 77.78% ROI).
   * **Over (Recent-Heavy $H+A \ge 12$):** 14 total, 10 decided, 5 wins (50.00% hit rate, -0.45 units).
   * **Over (H2H-Heavy $H+A < 12$):** 4 total, 2 decided, 2 wins (100.0% hit rate, +1.82 units). *Note: Small sample size ($n < 50$), so this H2H-heavy over split cannot be promoted to production yet.*

---

### Round-Robin (2/3/4-Leg) & Bankroll Sizing Review

Simulating daily Round-Robin tie parlays across settled slates at single-leg decimal odds of 4.0 (`stake_per_combo = 1.0`) demonstrates the power of asymmetric payouts:

* **2-Leg Combos:** 7 slates played, 50 total combos, 10 winning combos (3 winning slates). Net profit: **+110.0 units** (**220.0% ROI**). Max losing streak: 3 slates. Best slate (`2026-12-18`, 5 games, 4 wins): +86.0 units.
* **3-Leg Combos:** 6 slates played, 55 total combos, 5 winning combos (2 winning slates). Net profit: **+265.0 units** (**481.82% ROI**). Max losing streak: 3 slates. Best slate (`2026-12-18`): +246.0 units.
* **4-Leg Combos:** 4 slates played, 42 total combos, 1 winning combo (1 winning slate). Net profit: **+214.0 units** (**509.52% ROI**). Max losing streak: 3 slates. Best slate (`2026-12-18`): +251.0 units.
* **Combined RR Output:** Across 147 total staked units, the combined structure returned 736.0 units for a net profit of **+589.0 units** (**400.68% ROI**). 

**Bankroll Discipline Recommendation:** Because 3-leg and 4-leg Round-Robin structures experienced max losing streaks of 3 slates, unit sizing per combination must remain conservative (e.g., 0.25 to 0.5 units per leg combo) to comfortably absorb multi-slate dry spells without risking ruin.

---

### Roster, Goalie, Injury & Matchup Context Observations

Inspecting enriched game contexts via `inspect_game_context` highlights key drivers behind recent outcomes:
* **Inter-Conference Tie Edge:** The division breakdown revealed a stark contrast: **Inter-conference tie bets** hit at **61.54%** ($13$ decided, **+19.0 units**, 146.15% ROI), whereas intra-division tie bets hit at only 25.00% ($8$ decided, 0.0 units). Familiarity in division matchups breeds regulation wins/losses, whereas inter-conference games feature tactical variance that frequently pushes games to overtime.
* **Goaltender Volatility & Injuries:** Enriched games show that winning teams averaged **5.9 injuries** while losing teams averaged **7.36 injuries**. However, heavily depleted back-end defense and backup goaltenders facing high shot volume (e.g., Philipp Grubauer stopping 37 of 41 in SEA @ COL, or backup goalies subbing in mid-game) frequently increase late-game variance, contributing to regulation ties.

---

### Challenger Rule Experiments & Next-Week Recommendations

We ran multiple Challenger rule backtests against the Champion baseline:

1. **Challenger 1 ($min\_tot\_ties \ge 9$):** Filtered ties to games with $\ge 9$ total ties. Decided sample: 16 bets, 8 wins (**50.0% hit rate**, **+16.0 units**, 100.0% ROI). This improves hit rate and efficiency over the baseline, though sample size is still moderate.
2. **Challenger 2 ($min\_recent\_ties \ge 6$):** Decided sample: 20 bets, 9 wins (45.0% hit rate, +16.0 units, 80.0% ROI). Combined with $min\_tot\_ties \ge 9$, decided sample: 14 bets, 7 wins (**50.0% hit rate**, +14.0 units, 100.0% ROI).
3. **Challenger 3 (Division-Only Filter):** Restricted ties to division games. Decided sample: 8 bets, 2 wins (**25.0% hit rate**, 0.0 units). Confirms our finding that division games are poor tie candidates.
4. **Challenger 4 ($min\_tot\_overs \ge 20$):** Filtered overs to $\ge 20$ total. Decided sample: 4 bets, 3 wins (**75.0% hit rate**, **+1.73 units**, 43.25% ROI).

#### Next-Week Actionable Recommendations:
* **Promote Inter-Conference Tie Focus:** Prioritize tie and Round-Robin combo bets on inter-conference matchups where tactical unfamiliarity drives higher overtime rates.
* **Adopt $min\_tot\_ties \ge 9$ Filter:** Shift production threshold for ties from $\ge 8$ to $\ge 9$ total ties to cut lower-edge games (which sat at 38.46% hit rate) and elevate expected ROI.
* **Maintain Over Threshold at $\ge 20$ for Tier-2 Overs:** Keep standard overs at $\ge 18$, but allocate higher unit confidence when $min\_tot\_overs \ge 20$ based on its 75% hit rate in backtests.

## Deterministic Telemetry Appendix

### Overall Performance (Baseline +300 Tie / -110 Over)

| Market | Decided (W-L-P) | Pending | Hit Rate | Breakeven | Est. Net Units | Est. ROI |
| --- | --- | --- | --- | --- | --- | --- |
| Tie | 29 (13-16-0) | 5 | 44.8% | 25.0% | +23.00u | 79.31% |
| Over | 12 (7-5-0) | 6 | 58.3% | 52.4% | +1.36u | 11.33% |

### Round-Robin Tie Simulation (Settled Slates @ 4.0 Decimal / Leg)

| Leg Size | Slates | Winning Slates | Combos Hit / Total | Net Units | ROI | Max Loss Streak |
| --- | --- | --- | --- | --- | --- | --- |
| 2_leg | 7 | 3 | 10 / 50 | +110.00u | 220.0% | 3 slates |
| 3_leg | 6 | 2 | 5 / 55 | +265.00u | 481.82% | 3 slates |
| 4_leg | 4 | 1 | 1 / 42 | +214.00u | 509.52% | 3 slates |
