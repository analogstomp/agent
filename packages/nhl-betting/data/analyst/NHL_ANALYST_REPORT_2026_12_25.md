# NHL Weekly Edge & Refinement Report (2026-12-25)

### Executive Edge Summary

Our weekly NHL betting edge audit for December 25, 2026, evaluates 52 total bets across our recency-clustering system (`bets.csv`). The core thesis—that standard stats fail to forecast next-game performance, but realized outcome clustering across 30 recent games (10 Home, 10 Away, 10 Head-to-Head) exposes structural value—continues to perform exceptionally well. 

* **Tie Bets (`tot_ties >= 8`):** Hit **44.83%** across decided games (13 wins, 16 losses) against a 25.0% breakeven rate at 4.0 decimal odds, yielding an estimated **+79.31% ROI** (+23.0 units).
* **Over Bets (`tot_overs >= 18`):** Hit **58.33%** across decided games (7 wins, 5 losses) against a 52.38% breakeven rate at 1.9091 decimal odds, yielding an estimated **+11.33% ROI** (+1.36 units).

---

### Recency vs. Multi-Season H2H & Threshold Slicing

Slicing our settled sample by total qualifying match counts and recency weighting reveals clear structural gradients:

1. **Tie Thresholds (`tot_ties`):** 
   * `tot_ties = 8`: 13 games, 38.46% hit rate (+53.85% ROI).
   * `tot_ties = 9`: 14 games (4 pending), 50.0% hit rate on decided games (+100.0% ROI).
   * `tot_ties = 10+`: 7 games (1 pending), 50.0% hit rate on decided games (+100.0% ROI).
   * *Observation:* Raising the baseline filter from `tot_ties >= 8` to `tot_ties >= 9` effectively strips out lower-margin games and concentrates our hit rate at exactly 50%.
2. **Recency vs. H2H Split:**
   * For **Ties**, games with heavy recent form (`recent_heavy_ha_gte_6`: home + away last 10 ties $\ge 6$) hit at **45.0%** (20 decided, +80.0% ROI), virtually identical to H2H-heavy matchups (`ha_lt_6`) at **44.44%** (9 decided, +77.78% ROI).
   * For **Overs**, however, H2H-heavy spots (`ha_lt_12`) hit **100%** (2-0 decided, +91.0% ROI) while recency-heavy spots hit **50.0%** (10 decided, -4.5% ROI). *Note: Sample sizes for overs remain small ($n=18$ total, 12 decided).*
3. **Division Breakdown:**
   * Inter-conference tie matchups dominate, hitting **61.54%** (13 decided, +146.15% ROI).
   * Intra-division tie matchups lagged heavily at **25.0%** hit rate (8 decided, 0.0% ROI), indicating that familiar divisional rivals suppress overtime volatility or scorelines.

---

### Round-Robin (2/3/4-Leg) & Bankroll Sizing Review

Because single regulation ties pay out at 4.00 decimal (+300 American), our asymmetric Round-Robin parlay structure provides massive convex returns. Simulating daily combinations across our 7 active slate dates:

* **Standing Allocation Review (`0.65u` 2-leg, `0.25u` 3-leg, `0.10u` N-leg):**
  * Staked **6.45 units** total across the week to return **32.24 units**, yielding a net profit of **+25.79 units** (**+399.84% ROI**).
  * 2-leg tier: 4.55u staked, +17.29u net (+380.0% ROI).
  * 3-leg tier: 1.50u staked, +8.90u net (+593.3% ROI).
  * N-leg tier (all ties on slate): 0.40u staked, -0.40u net (-100.0% ROI).
* **Challenging the Allocation:**
  * Shifting budget toward higher-conviction parlates (e.g., dropping N-legs entirely, moving to `0.50u` 2-leg, `0.30u` 3-leg, and introducing `0.15u` 4-leg parlays on heavy tie slates) increased total net profit to **+30.86 units** across 6.10 units staked (**+505.90% ROI**), driven by a massive 4-leg hit on December 18 (`+7.08u` net on that tier alone, +1,180% ROI).

---

### Roster, Goalie, Injury & Matchup Context Observations

Inspecting enriched game contexts via `inspect_game_context` highlights why specific clustering bets succeeded or failed:

* **Dec 20 | SEA @ COL (Tie WIN, Over PENDING):** Final score 5-4 OT. Colorado played without regular backup/starter M. Blackwood and used S. Wedgewood / I. Nabokov while Seattle deployed P. Grubauer (.892 SV%). Heavy special teams load (Colorado's PK at 83.65% vs Seattle's PP at 20.0%) and high injury counts (8 combined) compressed the talent gap, forcing OT.
* **Dec 21 | STL @ FLA (Tie LOSS):** Final score 7-5. A wild offensive explosion that sailed past our tie parameters. Florida played J. Markstrom (.889–.968 recent form) while St. Louis started J. Hofer. Despite high expectations for a tight checking game, defensive breakdowns and empty-net action blew the total wide open.
* **Dec 19 | SJ @ VAN (Over LOSS):** Final score 2-1. Vancouver (7-28-2) played without E. Pettersson and starting goalie T. Demko, relying on K. Lankinen. San Jose's offense dried up completely against a depressed Vancouver pace, missing our over threshold.
* **Dec 20 | PHI @ BOS (Over LOSS):** Final score 4-1. Boston was heavily depleted on defense (H. Lindholm, N. Zadorov, W. Borgen out) and started M. DiPietro / J. Swayman. Philadelphia's J. Woll turned in a stellar .933 performance, suppressing Boston's scoring and killing the over.

---

### Challenger Rule Experiments & Next-Week Recommendations

We tested four concrete Challenger rules against our Champion baseline using `run_challenger_rule`:

1. **Challenger 1 (`min_tot_ties >= 9`):** Raised tie threshold. Decided hit rate improved from 44.83% to **50.0%**, and ROI rose from 79.31% to **100.0%**. However, decided sample size drops from 29 to 16 games.
2. **Challenger 2 (`min_recent_ties >= 6`):** Filtered for recent form. Maintained a 45.0% hit rate across 20 decided games with **+80.0% ROI**, performing nearly identically to baseline.
3. **Challenger 3 (`division_only = true`):** Restricted to division matchups. Hit rate plummeted to **25.0%** (8 decided, 0.0% ROI), confirming that divisional games are structurally poor candidates for our tie model.
4. **Challenger 4 (`min_tot_overs >= 20`):** Raised over threshold. Hit rate jumped from 58.33% to **75.0%** (4 decided, +43.25% ROI), though sample size remains very small ($n=6$).

#### Actionable Refinements for Next Week:
1. **Adopt Division Exclusion:** Formally blacklist intra-division matchups for tie betting. Division rivals play tighter or more decisive regulation hockey, destroying our 4.0 odds edge (observed 25% hit rate).
2. **Raise Tie Threshold to `tot_ties >= 9` on Slower Slates:** While sample sizes are currently small ($n=34$ total), filtering out `tot_ties = 8` games protects bankroll during high-variance stretches.
3. **Maintain Allocated Bankroll Structure:** Retain the optimized allocation (`0.50u` 2-leg, `0.30u` 3-leg, `0.15u` 4-leg on qualifying slates) as it maximizes the convex payoff of multi-leg tie parlays without overexposing N-leg low-probability slates.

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

### Allocated Tie Parlays (0.65u 2-leg / 0.25u 3-leg / 0.10u N-leg per slate)

| Tier | Budget/Slate | Slates | Winning Slates | Staked | Net Units | ROI |
| --- | --- | --- | --- | --- | --- | --- |
| 2-leg | 0.65u | 7 | 3 | 4.55u | +17.29u | 380.0% |
| 3-leg | 0.25u | 6 | 2 | 1.50u | +8.90u | 593.33% |
| N-leg | 0.1u | 4 | 0 | 0.40u | -0.40u | -100.0% |
| **Combined** | | | | 6.45u | +25.79u | 399.84% |
