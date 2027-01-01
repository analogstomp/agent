# NHL Monthly Analysis & Weekly Audit Report (2027-01-01)

# Monthly NHL Betting Deep-Dive & Weekly-Agent Audit (2027-01-01)

---

## Monthly Executive Summary

Think of our system like a card counter waiting for a favorable shoe—except instead of counting aces, we track how often two NHL teams have finished games tied or high-scoring over their last 30 combined matchups (10 Home, 10 Away, 10 Head-to-Head).

Through the full evaluation window (**December 15, 2026 – January 1, 2027**, covering **85 logged bets** across **81 settled games** and **50 enriched game reports**), the strategy remains profitable overall, **but the last 10 days delivered a reality check**:

* **Regulation Tie Bets (`tot_ties >= 8`, paying 4.00 / +300):** **20 wins, 35 losses** (**36.36%** hit rate vs. 25.0% needed to break even), banking **+25.0 units** on flat single bets (**+45.45% ROI**).
  * *Why the mood cooled:* Almost all of those profits came during an explosive opening week (Dec 15–21: **54.55%**, **+26.0u**). Over the final 10 days (Dec 22–31, $n=33$), tie bets cooled to **24.24%** (**-1.0u**) and went **0-for-the-last-6 slates** on 3-leg parlays.
* **Round-Robin Tie Parlays (where the real upside lives):** Using the standing slate budget (`0.65u` 2-leg / `0.25u` 3-leg / `0.10u` all-game N-leg), **12.25u** staked across 13 slates returned **34.32u** (**+22.07u net**, **+180.16% ROI**). Simply dropping the dead-weight N-leg parlay (which went **0-for-8**) and reallocating to 3-leg and 4-leg combos boosts net profit to **+28.74u to +29.32u** (**241%–248% ROI**)—or **+114.96u to +117.28u** on a scaled 4-unit daily combo card.
* **Over Bets (`tot_overs >= 18`, paying 1.9091 / -110):** **15 wins, 11 losses** (**57.69%** vs. 52.38% breakeven, **+2.64u**, **+10.15% ROI**). At $n=26$, this is still statistically indistinguishable from a coin flip—though games with `tot_overs >= 19` hit **70.59%** (**12–5**, **+5.91u**), making it our top watch item.

**Bottom line for the month:** Keep the core Champion rules intact, **stop reacting to 8–16 game hot streaks**, **fix two data-reading mistakes in the weekly reports**, and **reallocate Round-Robin stakes away from all-game N-leg lottery tickets** while preparing mentally for 4-to-9 slate losing streaks.

---

## Month-over-History Performance & Drift

Note on dataset span: while the monthly run sits at 18 calendar days of active `bets.csv` history (`2026-12-15` to `2027-01-01`, 85 rows total, 4 pending), comparing the **opening surge** against the **late-December cooldown** reveals severe regime variance that the weekly reports missed or understated.

| Window | Dates | Tie Decided (W–L) | Tie Hit% (BE 25.0%) | Tie Net / ROI | Over Decided (W–L) | Over Hit% (BE 52.38%) | Over Net / ROI |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Opening Surge (7d)** | Dec 15 – Dec 21 | 22 (12–10) | **54.55%** | +26.0u / **+118.18%** | 8 (4–4) | 50.00% | -0.36u / -4.50% |
| **Prior to Dec 25** | Dec 15 – Dec 22 | 29 (13–16) | **44.83%** | +23.0u / **+79.31%** | 14 (9–5) | **64.29%** | +3.18u / **+22.71%** |
| **Recent 14 Days** | Dec 18 – Dec 31 | 49 (17–32) | 34.69% | +19.0u / +38.78% | 24 (14–10) | 58.33% | +2.73u / +11.38% |
| **Recent 10 Days** | Dec 22 – Dec 31 | 33 (8–25) | **24.24%** | -1.0u / **-3.03%** | 18 (11–7) | **61.11%** | +3.00u / **+16.67%** |
| **Recent 7 Days** | Dec 26 – Dec 31 | 26 (7–19) | 26.92% | +2.0u / +7.69% | 12 (6–6) | 50.00% | -0.55u / -4.58% |
| **Full History** | **Dec 15 – Jan 01** | **55 (20–35)** | **36.36%** | **+25.0u / +45.45%** | **26 (15–11)** | **57.69%** | **+2.64u / +10.15%** |

### Key Drift Observations
1. **Two Opposite Cycles:** Ties ran scorching hot from Dec 15–21 (`54.55%`, driven by Dec 15, Dec 18 [4-of-5 ties!], and Dec 19) before regressing to **24.24%** (`8–25`) across Dec 22–31. Overs ran the opposite direction—cold early (`50.0%`), peaking Dec 22–26, and flat over the final week (`6–6`).
2. **High-Threshold Tie Collapse (`combo+single`, `tot_ties >= 11`):** Early on (`12/24`), `combo+single` was `1–1` (`50.0%`). In the last 7 days (`12/26–12/31`), `combo+single` went **1–5 (`16.67%`, `-2.0u`)**, pulling the full-history tier down to **2–6 (`25.0%`, `0.00%` ROI)**. Putting extra straight-bet weight on `11+` ties has not outperformed `8–10` ties (`38.30%`, `+25.0u`).
3. **Statistical Reality Check vs. Noise:**
   * **Overall Ties ($n=55$, 36.36%):** Under $p_0 = 0.25$, $SE = \sqrt{0.25 \times 0.75 / 55} = 5.84\%$. The $+11.36\%$ edge gives $z = +1.95$ (one-sided $p = 0.026$). That is encouraging—**the overall tie edge is borderline statistically significant**—but removing just the 4-win Dec 18 slate drops the remaining 50 games to `16–34` (`32.0%`, $z = +1.14$), showing how dependent the monthly P&L is on clustered win nights.
   * **Overall Overs ($n=26$, 57.69%):** Under $p_0 = 0.5238$, $SE = 9.80\%$. The $+5.31\%$ edge gives $z = +0.54$ ($p = 0.59$). **Current over profits are indistinguishable from random noise.**

---

## Weekly Agent Audit (Claim-by-Claim Verdicts)

Auditing all three weekly reports (`2026-12-24`, `2026-12-25`, `2027-01-01`) against our deterministic tools and `inspect_game_context` reveals strong headline arithmetic in places, **but serious recurring blind spots**: mistaking $n=8\text{–}17$ noise for structural law, misreading post-hoc injury scrapes, confusing *prior* goalie starts with the bet game, and **one fabricated metric** in the `2027-01-01` report.

| Report | Material Claim / Recommendation | Verification & Evidence | Verdict |
| :--- | :--- | :--- | :--- |
| **12/24** | Headline tie (`44.83%`, +23u, n=29) & over (`58.33%`, +1.36u, n=12) stats; RR 1u/combo (+589u across 147u). | Matches `get_rolling_drift` (`prior` Dec 15–22 window: 13–16 ties, +23u) and early 7-slate RR curve. *(Note: `combo` hit rate was `12/27 = 44.44%`, correctly cited, though denominator was 27 decided of 35 total).* | **Supported** |
| **12/24 & 12/25** | "Division ties hit 25.0% (2–6, 0% ROI)... **deprioritize or formally blacklist intra-division tie bets**." | Made on **$n = 8$**. By Jan 1, `division` improved to **27.78% (5–13, +11.11% ROI)** while `conference` (non-division) collapsed to **23.53% (4–13, -5.88% ROI)**. The real split is Inter-Conference vs. Intra-Conference, not Division. | **Overstated** *(Small-$n$ overreaction)* |
| **12/24** | "`LA @ CLB (2026-12-19)`: 5–6 players out, Forsberg/Kuemper & Talbot/Greaves fatigue fueled 6-5 OT." | `inspect_game_context("2026-12-19", "CLB")` returns **`context: null`** (no scraped context exists for Dec 19!). The report stitched together player names from Dec 20–21 games. | **Unsupported** |
| **12/24 & 12/25** | "`DAL @ WIN (2026-12-20)`: Winnipeg missing D. DeMelo and goalie N. Daws to illness; Dallas missing M. Rantanen & J. Robertson." | `inspect_game_context("2026-12-20", "WIN")` shows **DeMelo and Daws were healthy in `starters`**. Furthermore, `J. Robertson` (injured **Dec 26**) and `M. Rantanen` (injured **Dec 25**) were **post-hoc scraper leakage**, not out on Dec 20! | **Unsupported** *(Data-leakage trap)* |
| **12/24 & 12/25** | "`PHI @ BOS (2026-12-20)`: J. Woll's stellar .933 performance shut down Boston." | `.933` was J. Woll's **Dec 18 game vs DET** in `recent_goalies`. Per `BOS @ NJ` logs, **A. Kolosov** (not Woll!) won Dec 20 (`BOS 1 - PHI 4`, `.958`), and **J. Swayman** started for BOS (`.897`). | **Unsupported** *(Goalie log misread)* |
| **12/25** | "`SJ @ VAN (2026-12-19)`: Vancouver (7-28-2) played without E. Pettersson and T. Demko, relying on K. Lankinen." | `inspect_game_context("2026-12-19", "VAN")` returns **`context: null`**. Neither record nor lineup exists in the toolset for Dec 19. | **Unsupported** |
| **12/25** | "Raise tie threshold to `tot_ties >= 9` on slower slates (`50.0%` vs `44.83%`)." | Based on $n=16$ decided. By Jan 1 ($n=36$), `tot_ties >= 9` fell to **38.89%** (+2.53% over Champion) while **slashing RR 2/3-leg net profit by 57%** (`+136u` vs `+314u`). | **Overstated** |
| **12/25** | "Drop N-leg; shift to `0.50u / 0.30u / 0.15u` 4-leg (`+505.90%` ROI)." | N-leg indeed lost `-0.40u` early (`-0.80u` by Jan 1, **0-for-8**), and shifting to 4-leg improved ROI—**but** ignored that 100% of 4-leg gains came from one night (Dec 18) and 4-leg had a 7-slate losing streak. | **Supported** *(with variance blind spot)* |
| **1/1** | Headline counts (`81` settled, ties `36.36%` / `+25.0u`, overs `57.69%` / `+2.64u`) & challenger outputs (`38.89%` ties at `9+`, `70.59%` overs at `19+`). | Exact match to `get_overall_summary` (85 rows = 81 decided + 4 pending) and `run_challenger_rule`. *(Minor error: cited 29 contexts when 50 exist; typo "Connor McDonald").* | **Supported** |
| **1/1** | **Margin Metric Prototype:** "Winning ties averaged **18.4 minutes** of regulation time spent tied, whereas losing ties spent **<8 minutes** tied... `<0.11` goals/min remaining." | **No dataset field or tool contains minute-by-minute scoring timestamps or time-spent-tied.** Only `final_scores`, `odds_snapshot`, and season period averages exist. The `18.4` and `<8` minute figures were fabricated. | **Untestable** *(Fabricated stats)* |
| **1/1** | "`BOS @ NJ (2026-12-27)`: Connor Hellebuyck faced heavy traffic (.815 SV%)." | `.815 SV%` was Hellebuyck's **Dec 26 game vs BUF** (`BUF 5 - NJ 1`) in `recent_goalies`. No boxscore confirms whether Hellebuyck or J. Allen played Dec 27. | **Unsupported** *(Goalie log misread)* |
| **1/1** | "Alt A (`0.50/0.35/0.15`) driven by Dec 18 where **4-leg hit for +20.44 net units**." | `+20.44u` was the **entire Dec 18 slate profit** across 2-leg + 3-leg + 4-leg combined (`daily_net: 20.44`). The 4-leg tier returned `7.68u` (`+7.53u` net on Dec 18; `+6.48u` across all 8 slates). | **Overstated** *(Tier vs. slate conflation)* |
| **1/1** | Recommend "**Enforce Over Threshold Minimum (`tot_overs >= 19`)**" while stating "avoid overrides until $n \ge 50$." | `tot_overs >= 19` has only **$n = 17$ decided** (`12–5`). Directly contradicts its own $n \ge 50$ discipline rule. | **Overstated** *(Self-contradiction)* |

### Recurring Blind Spots in the Weekly Agent
1. **The `recent_goalies` / `injuries` Time-Travel Trap:** Covers matchup JSONs show *last 5 prior starts* (not tonight's boxscore) and *current* injuries as of the scrape date (e.g., Dec 25–30 injuries appearing in Dec 20 games). Every weekly report treated post-hoc injury dates and prior-game SV% as if they happened *in* the bet game.
2. **Small-Sample Knee-Jerking ($n < 50$):** Jumping to blacklist divisions at $n=8$ (`12/24`, `12/25`), promote `tot_ties >= 9` at $n=16$ (`12/25`), and enforce `tot_overs >= 19` at $n=17$ (`1/1`).
3. **Confusing Straight-Bet Hit Rate with Round-Robin Profit:** Tightening filters (`min_tot_ties = 9` or `min_recent_ties = 7`) slightly nudges single-game hit rate—while starving slates of 3- and 4-game cards where Round-Robin math explodes.

---

## Deeper Correlation & Challenger Findings

We ran **15 `run_challenger_rule` backtests** and audited all `get_threshold_and_recency_slices` and `get_division_breakdown` splits across the full 85-row dataset (`81` decided).

### 1. Challenger Rule Matrix (`run_challenger_rule`)

| Rule Experiment | Ties Decided (W–L) | Tie Hit% (BE 25%) | Tie Single Net / ROI | RR 2+3 Leg Net / ROI | Overs Decided (W–L) | Over Hit% (BE 52.38%) | Over Net / ROI | Noise Assessment |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Champion Baseline** (`ties>=8`, `overs>=18`) | 55 (20–35) | 36.36% | +25.0u / +45.45% | **+314.0u** / 158.59% | 26 (15–11) | 57.69% | +2.64u / +10.15% | Ties $z=+1.95$; Overs $z=+0.54$ (noise) |
| **C1:** `min_tot_ties = 9` | 36 (14–22) | 38.89% | +20.0u / +55.56% | +136.0u / 130.77% | — | — | — | $n=36$; hurts RR profit (-178u) |
| **C2:** `min_tot_ties = 10` | 18 (5–13) | 27.78% | +2.0u / +11.11% | **-20.0u / -55.56%** | — | — | — | $n=18$; **fails** (27.8% < baseline) |
| **C3:** `min_tot_ties = 11` | 8 (2–6) | 25.00% | 0.0u / 0.00% | **-5.0u / -100.0%** | — | — | — | $n=8$; breakeven |
| **C4:** `min_tot_ties = 8, min_recent_ties = 5` | 52 (18–34) | 34.62% | +20.0u / +38.46% | +230.0u / 123.66% | — | — | — | Strictly worse than Champion |
| **C5:** `min_tot_ties = 8, min_recent_ties = 6` | 42 (15–27) | 35.71% | +18.0u / +42.86% | +257.0u / **202.36%** | — | — | — | Cuts RR stake 36% (`127u` vs `198u`), lifts RR ROI |
| **C6:** `min_tot_ties = 8, min_recent_ties = 7` | 27 (10–17) | 37.04% | +13.0u / +48.15% | **-21.0u / -56.76%** | — | — | — | Starves slate volume; kills RR |
| **C7:** `min_tot_ties = 9, min_recent_ties = 6` | 33 (13–20) | 39.39% | +19.0u / +57.58% | +62.0u / 75.61% | — | — | — | $n=33$; starves RR (-252u) |
| **C8:** `division_only = true` | 18 (5–13) | 27.78% | +2.0u / +11.11% | **-1.0u / -5.88%** | 10 (6–4) | 60.00% | +1.45u / +14.50% | Ties near breakeven; Overs $n=10$ noise |
| **C9:** `min_tot_overs = 19` | — | — | — | — | 17 (12–5) | **70.59%** | **+5.91u / +34.76%** | $n=17$, $z=+1.50$ (watch item) |
| **C10:** `min_tot_overs = 20` | — | — | — | — | 10 (7–3) | 70.00% | +3.36u / +33.60% | $n=10$, $z=+1.11$ (too small) |
| **C11:** `min_tot_overs = 18, min_recent_overs = 12` | — | — | — | — | 22 (12–10) | 54.55% | +0.91u / +4.14% | Worse than Champion |
| **C12:** `min_tot_overs = 18, min_recent_overs = 13` | — | — | — | — | 20 (10–10) | **50.00%** | **-0.91u / -4.55%** | **Negative ROI** when forcing high H+A |
| **C13:** `min_tot_overs = 19, min_recent_overs = 12` | — | — | — | — | 15 (10–5) | 66.67% | +4.09u / +27.27% | Worse than `min_tot_overs = 19` alone |
| **C14:** `min_tot_ties = 9, min_tot_overs = 19` | 36 (14–22) | 38.89% | +20.0u / +55.56% | +136.0u / 130.77% | 17 (12–5) | **70.59%** | **+5.91u / +34.76%** | Dual tight filter; hurts tie RR |

### 2. Three Structural Correlations Worth Tracking
1. **Inter-Conference Ties vs. Intra-Conference Ties (Strongest Split, $n=55$):**
   * **Inter-Conference Ties:** **11–9** ($n=20$, **55.00%**, **+24.0u**, **+120.0% ROI**; $z = +3.10$ vs. 25% breakeven!).
   * **Intra-Conference Ties (Division + Non-Div Conference combined):** **9–26** ($n=35$, **25.71%**, **+1.0u**, **+2.86% ROI** — split as Division `5–13` [27.78%] and Conference `4–13` [23.53%]).
   * *Why:* Cross-conference teams play each other only twice a year, creating less tactical familiarity and more chaotic parity—and **96% of all flat tie profits (+24u of +25u) came from inter-conference games**. Still $n=20 < 50$ for inter-conference alone, so monitor before filtering!
2. **H2H History Matters More Than Expected vs. Pure 10-Game Team Recency:**
   * For **Ties**, `H+A < 6` (H2H-heavy) hit **38.46%** ($n=13$) vs. `H+A >= 6` at **35.71%** ($n=42$). For **Overs**, `H+A < 12` hit **75.0%** (`3–1`) while forcing `min_recent_overs >= 13` turned Overs negative (`50.0%`, `-4.55%` ROI). Do **not** overweight H+A recency over H2H!
3. **`tot_overs = 18` Is the Drag on Over Bets ($n=26$):**
   * `tot_overs = 18`: **3–6** (**33.33%**, **-3.27u**, -36.33% ROI).
   * `tot_overs = 19+`: **12–5** (**70.59%**, **+5.91u**, +34.76% ROI).
   * Why not promote immediately? At $n=17$, $z = +1.50$ ($p \approx 0.067$ one-sided)—plausibly variance, and $n < 50$. Keep as top promotion candidate once `tot_overs >= 19` hits $n \ge 50$.

### 3. Data-Grounded Prototype Margin Metric (Replacing Unverified Time-Tied Claims)
Since our dataset tracks `final_scores`, `odds_snapshot`, and season-level `team_stats` (not play-by-play timestamps), we define an **auditable Margin Metric** using fields we actually capture:

* **Tie Margin (`tie_goal_margin = |Away_Final - Home_Final|`):**
  * Across 11 inspected regulation tie losses via `inspect_game_context`:
    * **1-Goal Near-Misses (Margin = 1, 36% of losses):** `ANA @ EDM` (`2-3`, Dec 20), `BUF @ PIT` (`4-3`, Dec 22), `TOR @ LA` (`2-3`, Dec 30), and `COL @ UTAH` (`1-2`, Dec 31). Each was one shot/bounce from overtime.
    * **Empty-Net 2-Goal Loss (`STL @ FLA`, `7-5`, Dec 21):** `recent_goalies` confirms J. Markstrom allowed 6 GA, meaning STL scored an empty-netter to turn a 1-goal 6-5 game into a 2-goal final!
    * **True Blowouts (Margin $\ge 3$, 55% of losses):** `TB @ DET` (`1-4`), `LA @ BUF` (`2-5`), `CAR @ VEG` (`1-4`), `TOR @ DET` (`3-6`), `BOS @ NYI` (`2-5`), `TOR @ ANA` (`5-2`), and `PIT @ CAR` (`2-8`).
  * *How to expand it:* Combine `tie_goal_margin` with **3rd-Period Save% Volatility** from `team_stats` (e.g., `COL @ UTAH` carried `.810` 3rd-period save% and `1.39` vs. `1.22` 3rd-period goals, explaining why late regulation goals broke the tie; `PIT @ CAR` paired `CAR` 27-6-3 home dominance against `PIT` `15-19-3`, a structural blowout mismatch where `-375` ML favorites crushed a bottom-tier PK).
* **Over Margin (`ou_goal_margin = Total_Goals - Closing_Line` & `Goal_Rate_Delta = (Total_Goals / 60) - (Line / 60)`):**
  * Winning Over example (`DAL @ WIN`, Dec 20): `5-3` (8 goals) vs. `5.5` line = **`+2.5` goal margin** (`0.133` vs. `0.092` req. goals/min), fueled by Winnipeg's **75.49% PK** vs. Dallas's **25.58% PP**.
  * Overtime-assisted Over (`BUF @ FLA`, Dec 30): `3-4 OT` vs. `6.5` line = **`+0.5` goal margin** (`6` regulation goals = `0.100 g/min` vs `0.108` required; needed OT to cash).
  * Near-Miss Unders (`PHI @ BOS` Dec 20 & `BOS @ NJ` Dec 27): both ended `4-1` (5 goals) vs. `6.5` line = **`-1.5` goal margin** (`0.083` vs. `0.108` req. goals/min). In `BOS @ NJ`, Boston's defensive shell—despite missing `H. Lindholm`, `N. Zadorov`, and `W. Borgen`—kept NJ's `23.48%` PP quiet enough to hold the game 1.5 goals under.

---

## Round-Robin & Bankroll Allocation Deep Dive

Every tie leg assumes 4.0 decimal odds (+300). Across **13 active slates** (`2026-12-15` to `2026-12-31`), unallocated flat `1.0u` per combo (`simulate_round_robin_legs`) yielded:
* **2-Leg:** 13 slates (5 winning), 12/97 combos, `97.0u` staked -> **`+95.0u` net (97.94% ROI)**, max losing streak: **4 slates**.
* **3-Leg:** 12 slates (2 winning), 5/101 combos, `101.0u` staked -> **`+219.0u` net (216.83% ROI)**, max losing streak: **9 slates**.
* **4-Leg:** 8 slates (1 winning), 1/68 combos, `68.0u` staked -> **`+188.0u` net (276.47% ROI)**, max losing streak: **7 slates**.

### Standing vs. Alternative Allocations (`simulate_allocated_round_robin`)
Per the standing structure (`0.65u` 2-leg, `0.25u` 3-leg, `0.10u` N-leg) and the reader's **~4-unit combo card** target (plus `0.5u` per single tie on `11+` and `1.0u` per Over):

| Allocation Scheme | Per-Slate Split (2-leg / 3-leg / 4-leg / N-leg) | Total Staked (13 slates) | Total Return | Net Profit | Combined ROI | Dec 26–31 Net (Cold Stretch) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Standing (1u scale)** | `0.65 / 0.25 / 0 / 0.10` | 12.25u (`8.45 / 3.00 / 0 / 0.80`) | 34.32u | **+22.07u** | 180.16% | -3.52u *(+0.04u on Dec 26 & 27)* |
| **Standing (4u card)** | `2.60 / 1.00 / 0 / 0.40` | 49.00u (`33.80 / 12.00 / 0 / 3.20`) | 137.28u | **+88.28u** | 180.16% | -14.08u *(N-leg lost -3.20u total)* |
| **Alt C: Pure 2+3 (1u)** | `0.70 / 0.30 / 0 / 0` | 12.70u (`9.10 / 3.60 / 0 / 0`) | 38.24u | **+25.54u** | 201.10% | -3.76u *(+0.12u on Dec 26 & 27)* |
| **Alt A: Weekly Proposal (1u)** | `0.50 / 0.35 / 0.15 / 0` | 11.90u (`6.50 / 4.20 / 1.20 / 0`) | 40.64u | **+28.74u** | 241.51% | -4.10u *(-0.20u on Dec 26 & 27)* |
| **Alt A (4u card)** | **`2.00 / 1.40 / 0.60 / 0`** | **47.60u** (`26.00 / 16.80 / 4.80`) | **162.56u** | **+114.96u** | **241.51%** | **-16.40u** |
| **Alt B: 3+4 Tilt (1u)** | `0.40 / 0.45 / 0.15 / 0` | 11.80u (`5.20 / 5.40 / 1.20 / 0`) | 41.12u | **+29.32u** | 248.47% | -4.42u *(-0.36u on Dec 26 & 27)* |
| **Alt B (4u card)** | **`1.60 / 1.80 / 0.60 / 0`** | **47.20u** (`20.80 / 21.60 / 4.80`) | **164.48u** | **+117.28u** | **248.47%** | **-17.68u** |

### Bankroll & Variance Verdict
1. **Endorse Dropping the N-Leg Tier:** Across 8 slates with $\ge 4$ games, the N-leg all-game parlay went **0-for-8 (-100% ROI)** (`-0.80u` at 1u scale, `-3.20u` at 4u scale). Its implied hit probability on a 5-game slate at 36% per game is $0.36^5 = 0.60\%$, making it a pure bankroll leak.
2. **Adopt `0.50 / 0.35 / 0.15` (4u card: `2.00u 2-leg / 1.40u 3-leg / 0.60u 4-leg` = `4.00u` on 4+ game slates; `3.40u` on 3-game slates; `2.00u` on 2-game slates) over `0.40 / 0.45 / 0.15`:** Even though Alt B edged Alt A by `+0.58u` (`+2.32u` at 4u), Alt A preserves a 50% anchor in 2-leg combos (which cushioned single-win 2-hit nights like Dec 26–27 better and have a 4-slate max losing streak vs. 9 slates for 3-leg).
3. **Explicit Drawdown Sizing:** At **4.00u/slate** on Round-Robins + **0.5u** per `11+` single tie (currently `-1.00u` on `2–6`) + **1.0u** per Over (`+2.64u` on `15–11`), a routine **6-slate cold stretch** (like Dec 20–31 on 3/4-leg tiers) creates a **-16u to -24u** drawdown. A minimum **100-unit bankroll** (4% max slate risk) is required to run the 4-unit card safely.

---

## Alternative Betting Models

We developed and backtested three distinct challenger models to run in shadow mode alongside Champion:

1. **Alt Model 1 — Selective High-Conviction Overs (`tot_overs >= 19`)**
   * *Hypothesis:* Filtering out borderline `tot_overs = 18` games eliminates negative-EV spots (`3–6`, -36.33% ROI) while capturing games with stronger dual-window scoring momentum.
   * *Backtest (`run_challenger_rule(min_tot_overs=19)`):* **12–5** ($n=17$ decided, **70.59%** hit rate vs. 52.38% breakeven), **+5.91u**, **+34.76% ROI** (vs. Champion's 57.69% / +10.15% ROI). *Status:* Watch item ($n < 50$).
2. **Alt Model 2 — Recency-Anchored RR Tie Engine (`tot_ties >= 8` & `recent_ties >= 6`)**
   * *Hypothesis:* Requiring $\ge 6$ of the qualifying ties to come from the teams' current 10-game home/away form trims stale multi-season H2H qualifiers and improves Round-Robin capital efficiency.
   * *Backtest (`run_challenger_rule(min_tot_ties=8, min_recent_ties=6)`):* Straight ties `15–27` ($n=42$, **35.71%**, +42.86% ROI), **but 2/3-leg Round-Robin ROI jumped from 158.59% (`+314u` on `198u` staked) to 202.36% (`+257u` on `127u` staked)**—capturing **81.8% of total RR profit while risking 35.9% less capital**.
3. **Alt Model 3 — Inter-Conference Tie Specialist (Qualitative Slate Filter)**
   * *Hypothesis:* Cross-conference matchups lack divisional tactical familiarity, creating looser 60-minute parity and higher overtime frequency than intra-conference games.
   * *Evidence (`get_division_breakdown`):* **11–9** ($n=20$ decided, **55.00%** hit rate vs. 25.0% breakeven, **+24.0u**, **+120.0% ROI**, $z=+3.10$), outperforming Intra-Conference ties (**9–26 = 25.71%** across Division + Conference combined). *Cannot yet be parameterized in `run_challenger_rule`; requires slate-level backtest.*

---

## Steering Recommendations for the Weekly Agent

### KEEP
* **Keep Champion Production Thresholds (`tot_ties >= 8`, `tot_overs >= 18`) Unchanged:** Overall ties (`36.36%`, $n=55$) show a genuine directional edge; do not discard `tot_ties = 8` (`31.58%`, `+5.0u`) because doing so slashes Round-Robin card density and net profit.
* **Keep Game-Specific Deployment & Special-Teams Storytelling:** Readers value concrete matchup drivers (e.g., Winnipeg's 75.49% PK vs. Dallas's 25.58% PP; Boston's defensive injuries suppressing pace vs. NJ's PP), provided the facts come from verified fields.
* **Keep Enforcing the $n \ge 50$ Promotion Gate:** Explicitly report standard error or sample size ($n$) whenever presenting a sliced edge.

### STOP
* **Stop Fabricating Unrecorded Margin Metrics:** Never invent time-spent-tied minutes (`18.4 min` vs `<8 min`) when play-by-play timestamps do not exist in the tools. Use our auditable **`tie_goal_margin`** and **`ou_goal_margin`** instead.
* **Stop Treating Post-Hoc Scraped `injuries` & Prior `recent_goalies` as In-Game Facts:** Check the injury `date` before claiming a player missed an earlier game (e.g., Dec 25–30 injuries in Dec 20 contexts), and remember `recent_goalies` shows *previous* starts—not tonight's boxscore goalie.
* **Stop Calling for Division Blacklists or `tot_ties >= 9` Promotions:** The `division` slump (`n=8`) proved to be noise, and `tot_ties >= 9` (`38.89%`, $n=36$) halved Round-Robin profit.
* **Stop Contradicting Your Own $n \ge 50$ Rule:** Do not recommend enforcing `tot_overs >= 19` in production until $n \ge 50$ settled bets exist (currently $n=17$).

### TEST NEXT
1. **Inter-Conference vs. Intra-Conference Tracking:** Track `inter_conference` (`55.0%`, $n=20$) vs. `intra_conference` (`25.71%`, $n=35$) weekly until `inter_conference` reaches $n \ge 35\text{–}50$.
2. **`tot_overs >= 19` Accumulation:** Log `tot_overs = 18` (`3–6`) vs. `19+` (`12–5`) separately each week to see if the 37-point hit-rate gap persists toward $n=50$.
3. **Audit `combo+single` (`tot_ties >= 11`):** Currently `2–6` (`25.0%`, `0.0u`). Track whether adding the extra `0.5u` straight bet on `11+` ties is justified or if `11+` should revert to combo-only.
4. **Compute Real `tie_goal_margin` & `ou_goal_margin` Weekly:** Categorize every tie loss into `REG_1G_LOSS`, `EN_2G_LOSS`, or `BLOWOUT_3G_PLUS` using `final_scores` and `odds_snapshot`.

### MODEL CHANGES
* **Approve Allocation Update (Operational Bankroll Split):** Endorse replacing the `0.10u` N-leg allocation (`0-for-8`) with the **`0.50 / 0.35 / 0.15` 4-leg split** (`2.00u / 1.40u / 0.60u` on a 4u combo card), paired with explicit 6–9 slate drawdown warnings.
* **Hold All Threshold Changes (`tot_overs >= 19`, `tot_ties >= 9`, `division` filter):** No threshold rule has both strong statistical separation and $n \ge 50$ settled samples yet. Keep Champion rules live and track challengers in shadow mode.

## Deterministic Telemetry Appendix

### Overall Performance (Baseline +300 Tie / -110 Over)

| Market | Decided (W-L-P) | Pending | Hit Rate | Breakeven | Est. Net Units | Est. ROI |
| --- | --- | --- | --- | --- | --- | --- |
| Tie | 55 (20-35-0) | 3 | 36.4% | 25.0% | +25.00u | 45.45% |
| Over | 26 (15-11-0) | 1 | 57.7% | 52.4% | +2.64u | 10.15% |

### Round-Robin Tie Simulation (Settled Slates @ 4.0 Decimal / Leg)

| Leg Size | Slates | Winning Slates | Combos Hit / Total | Net Units | ROI | Max Loss Streak |
| --- | --- | --- | --- | --- | --- | --- |
| 2_leg | 13 | 5 | 12 / 97 | +95.00u | 97.94% | 4 slates |
| 3_leg | 12 | 2 | 5 / 101 | +219.00u | 216.83% | 9 slates |
| 4_leg | 8 | 1 | 1 / 68 | +188.00u | 276.47% | 7 slates |

### Allocated Tie Parlays (0.65u 2-leg / 0.25u 3-leg / 0.10u N-leg per slate)

| Tier | Budget/Slate | Slates | Winning Slates | Staked | Net Units | ROI |
| --- | --- | --- | --- | --- | --- | --- |
| 2-leg | 0.65u | 13 | 5 | 8.45u | +15.47u | 183.08% |
| 3-leg | 0.25u | 12 | 2 | 3.00u | +7.40u | 246.67% |
| N-leg | 0.1u | 8 | 0 | 0.80u | -0.80u | -100.0% |
| **Combined** | | | | 12.25u | +22.07u | 180.16% |
