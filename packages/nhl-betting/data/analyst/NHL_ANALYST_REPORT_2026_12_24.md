# NHL Weekly Edge & Refinement Report (2026-12-24)

# Weekly NHL Betting Edge Audit
**Audit Date:** December 24, 2026  
**Dataset Reference:** `bets.csv` (61 rows total across 30 days) & 27 Enriched Matchup Contexts  

---

### Executive Edge Summary
The core recency thesis—leveraging clustered outcomes across 30-game profiles (10 Home, 10 Away, 10 H2H)—continues to demonstrate **exceptional positive expectancy**, particularly in regulation tie markets and multi-leg Round-Robin structures.

* **Regulation Tie Bets:** 
  * *Total Decided:* 29 (39 total including pending/recent slate).
  * *Hit Rate:* **44.83%** against a breakeven threshold of **25.0%** (Decimal Odds = 4.0).
  * *Edge vs. Breakeven:* **+19.83%**.
  * *Estimated Net ROI:* **+79.31%** (+23.0 units across decided wagers).
  * *Combo Tiers:* 35 combo wagers at **44.44%** win rate (+21.0 units); 4 combo+single wagers at **50.0%** win rate (+2.0 units).
* **Over Bets:**
  * *Total Decided:* 12 (22 total including pending).
  * *Hit Rate:* **58.33%** against a breakeven threshold of **52.38%** (Assumed Decimal Odds = 1.9091).
  * *Edge vs. Breakeven:* **+5.95%**.
  * *Estimated Net ROI:* **+11.33%** (+1.36 units).

---

### Recency vs. Multi-Season H2H & Threshold Slicing
Slicing the settled wagers by qualifying tie and over counts reveals clear optimization boundaries:

* **Tie Bets by Qualifying Total Count (`tot_ties`):**
  * **8 Ties:** 13 total wagers, 5–8 record (**38.46%** hit rate, +7.0 units, +53.85% ROI). Solid profitability, but lower margin.
  * **9 Ties:** 18 total wagers (10 decided: 5 wins, 5 losses; 8 pending). Decided hit rate: **50.0%** (+10.0 units, +100.0% ROI).
  * **10 Ties:** 4 total wagers, 2–2 record (**50.0%** hit rate, +4.0 units, +100.0% ROI).
  * **11+ Ties:** 4 total wagers (2 decided: 1 win, 1 loss; 2 pending). Decided hit rate: **50.0%** (+2.0 units, +100.0% ROI).
  * *Takeaway:* Lowering the production threshold to `tot_ties >= 8` scales volume effectively, while `tot_ties >= 9` or `10+` provides peak hit rates.

* **Recency vs. H2H Splitting (Home + Away Recency Share):**
  * **Tie (Recent-Heavy H+A $\ge 6$ out of 10):** 30 total rows (20 decided, 9–11 record, **45.0%** hit rate, **+80.0% ROI**).
  * **Tie (H2H-Heavy H+A $< 6$):** 9 total rows (9 decided, 4–5 record, **44.44%** hit rate, **+77.78% ROI**).
  * **Over (Recent-Heavy H+A $\ge 12$ out of 20):** 16 total rows (10 decided, 5–5 record, **50.0%** hit rate, **-4.5% ROI**).
  * **Over (H2H-Heavy H+A $< 12$):** 6 total rows (2 decided, 2–0 record, **100.0%** hit rate, **+91.0% ROI**).
  * *Observation:* For tie bets, weighting recent H+A form heavily (`>= 6`) maintains high ROI across a robust sample (30 games). For overs, small sample sizes in H2H-heavy filters warrant caution before shifting production weights.

* **Division vs. Conference Breakdown:**
  * **Inter-Conference Ties:** Exceptional performance (13 decided, 8–5 record, **61.54% hit rate**, **+146.15% ROI**, +19.0 units).
  * **Conference (Non-Division) Ties:** 8 decided, 3–5 record (**37.5% hit rate**, **+50.0% ROI**).
  * **Division Ties:** 8 decided, 2–6 record (**25.0% hit rate**, **0.0% ROI**). Teams overly familiar with divisional structures suppress regulation ties; inter-conference chaos creates significantly more parity and overtime exposure.

---

### Round-Robin (2/3/4-Leg) & Bankroll Sizing Review
Simulating daily Round-Robin tie parlays across settled slates (assuming 1.0 unit stake per combination at 4.0 decimal odds) underscores the explosive asymmetric upside of this strategy:

* **2-Leg Combinations:** 
  * 7 slates played, 3 winning slates (10 winning combos out of 50 total). 
  * Staked: 50.0 units | Return: 160.0 units | **Net Profit: +110.0 units** (**220.0% ROI**). Max losing streak: 3 slates.
* **3-Leg Combinations:** 
  * 6 slates played, 2 winning slates (5 winning combos out of 55 total). 
  * Staked: 55.0 units | Return: 320.0 units | **Net Profit: +265.0 units** (**481.82% ROI**). Max losing streak: 3 slates.
* **4-Leg Combinations:** 
  * 4 slates played, 1 winning slate (1 winning combo out of 42 total). 
  * Staked: 42.0 units | Return: 256.0 units | **Net Profit: +214.0 units** (**509.52% ROI**). Max losing streak: 3 slates.
* **Combined Performance:** 
  * Total Staked: 147.0 units | Total Return: 736.0 units | **Net Profit: +589.0 units** (**400.68% overall ROI**).
  * *Best Single Slate (`2026-12-18`):* 5 games on slate, 4 wins, netting **+86 units** on 2-leg, **+246 units** on 3-leg, and **+251 units** on 4-leg combos.
  * *Risk Management Note:* Because maximum losing streaks reach 3 slates across all leg structures, bankroll sizing must account for drawdowns of ~50 to 60 units during cold variance stretches. Flat unit sizing per combination ($\le 1\%$ of bankroll per combo leg) is mandatory.

---

### Roster, Goalie, Injury & Matchup Context Observations
Inspection of enriched matchup contexts highlights key mechanical drivers behind recent outcomes:

1. **LA @ CLB (`2026-12-19` - Tie Bet / WIN):** Final 6-5 OT/SO thriller. Both teams entered with heavy injury counts (5–6 players out) and backup/tandem goaltending volatility (A. Forsberg / D. Kuemper for LA; C. Talbot / J. Greaves for CLB). Backup goaltender fatigue and defensive corps injuries (`D. Doughty`, `Z. Werenski` trading high-danger chances) directly fueled the high-event overtime environment.
2. **STL @ FLA (`2026-12-21` - Tie Bet / Loss):** Final 7-5 regulation win for St. Louis. Despite light injury sheets (3 players out each), J. Hofer (.933 SV% in recent wins) faced an elite Florida offensive engine (Sam Reinhart, Barkov, Tkachuk). High shooting percentages in the 3rd period broke the tie threshold, showing that when elite scoring depth meets struggling backups, games can explode past regulation parity.
3. **DAL @ WIN (`2026-12-20` - Over Bet / WIN):** Final 5-3 (8 total goals). Both clubs navigated significant injuries (Dallas missing M. Rantanen, J. Robertson day-to-day; Winnipeg missing D. DeMelo and starting goalie N. Daws to illness). Emergency structural gaps in Winnipeg's penalty kill (75.49% PK) combined with high shot generation to comfortably clear the 5.5 total line.
4. **PHI @ BOS (`2026-12-20` - Over Bet / Loss):** Final 4-1 (5 total goals under 6.5). Despite Boston missing key defensive anchors (`H. Lindholm`, `N. Zadorov`, `W. Borgen`), J. Woll's stellar `.933` recent form (.000 GAA / 1.000 SV% in prior stretches) suppressed Philadelphia's offense, demonstrating how elite goaltender hot streaks can buck multi-season over trends.

---

### Challenger Rule Experiments & Next-Week Recommendations
We backtested four candidate Challenger rules against the Champion baseline using `run_challenger_rule`:

1. **Challenger 1 (`min_tot_ties = 9`):** 
   * Restricts tie bets to higher clustering thresholds. 
   * *Result:* Decided hit rate rose to **50.0%** (16 decided wagers, 8–8 record, **100.0% ROI**), but total sample size dropped from 39 to 26. Because total settled counts are under 50, promoting this immediately risks sample-size overfitting.
2. **Challenger 2 (`min_tot_ties = 8, min_recent_ties = 6`):** 
   * Combines total ties with recent team form. 
   * *Result:* Decided hit rate **45.0%** (20 decided, 9–11 record, **80.0% ROI**), matching the Champion baseline almost identically while preserving volume.
3. **Challenger 3 (`division_only = true`):** 
   * Restricts wagers strictly to intra-division matchups. 
   * *Result:* **Failed severely**. Decided hit rate collapsed to **25.0%** (8 decided, 2–6 record, **0% ROI**). Division games feature suppressed regulation ties due to conservative playoff positioning.
4. **Challenger 4 (`min_tot_overs = 20`):** 
   * Tightens over threshold from 18 to 20+. 
   * *Result:* Decided hit rate jumped to **75.0%** (4 decided, 3–1 record, **43.25% ROI**), but sample size is currently tiny ($n = 7$ total rows).

#### Actionable Refinements for Next Week:
* **Maintain Champion Baseline with Division Exclusion:** Keep the core Champion thresholds (`tot_ties >= 8`, `tot_overs >= 18`), but explicitly **deprioritize or filter out strict intra-division tie bets** given their 25% hit rate and 0% ROI. Focus tie capital on inter-conference and non-division conference matchups where parity shines (+146% ROI).
* **Sample Size Discipline:** Acknowledge that while overall sample sizes are growing (61 total rows), individual sliced sub-samples ($n < 50$) are too small for wholesale production rule replacement. 
* **Round-Robin Execution:** Continue utilizing 2-leg and 3-leg Round-Robin combinations on slate nights with $\ge 4$ qualifying tie games, capping unit exposure at $1.0\times$ per combination to comfortably absorb the historical 3-slate max losing streak.

## Deterministic Telemetry Appendix

### Overall Performance (Baseline +300 Tie / -110 Over)

| Market | Decided (W-L-P) | Pending | Hit Rate | Breakeven | Est. Net Units | Est. ROI |
| --- | --- | --- | --- | --- | --- | --- |
| Tie | 29 (13-16-0) | 10 | 44.8% | 25.0% | +23.00u | 79.31% |
| Over | 12 (7-5-0) | 10 | 58.3% | 52.4% | +1.36u | 11.33% |

### Round-Robin Tie Simulation (Settled Slates @ 4.0 Decimal / Leg)

| Leg Size | Slates | Winning Slates | Combos Hit / Total | Net Units | ROI | Max Loss Streak |
| --- | --- | --- | --- | --- | --- | --- |
| 2_leg | 7 | 3 | 10 / 50 | +110.00u | 220.0% | 3 slates |
| 3_leg | 6 | 2 | 5 / 55 | +265.00u | 481.82% | 3 slates |
| 4_leg | 4 | 1 | 1 / 42 | +214.00u | 509.52% | 3 slates |
