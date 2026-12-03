# 0013. Technical recommendations: built for the local model, shipped in code

- **Status:** accepted. The model part was evaluated and removed; the recommendations are written in code (see Results).
- **Date:** 2026-12-03

**In short:** the local model (qwen3:8b) wrote grounded recommendations, but it put fixes on the wrong tracks and fell short of my expected fixes more often than code. Its one win was fixing problems that share a cause with one recommendation, which a few rules in code do as well. As this ADR planned, those rules went into code and the model was removed. Everything below the Results section describes what was built and evaluated; the facts, the action list and the eval remain.

## Context

ADR 0012 removed the model-written report: restating the issues is something a list does better. The model's job is now to **recommend technical fixes** (PLAN §6.10). It is most useful where several issues share one cause, for example rising loudness, clipping and true peak with the Main fader at +2.5 dB, and for saying which tracks to look at first.

The constraints from earlier phases still hold:
- It needs a schema, a grounding check, a fallback and an eval.
- Names from my files never reach the prompt (ADR 0007, 0008).
- It must beat code, or it goes (ADR 0008).
- It must give no creative or taste suggestions.

**What the set tells us:**
- the parser gives each track's kind, name, group, on/off, fader level and devices (on or off, including inside racks)
- the Main fader and the Main chain

**What it doesn't tell us:**
- sends
- device settings, such as an EQ's high-pass or a limiter's ceiling
- per-track audio: only the main output is measured

So the model can point to *likely* tracks, never prove which one causes a band build-up.

## Decision

### Facts: roles and device categories instead of names

- **Tracks are placeholders** (`{t1}`) with a **role** that code derives from the name and instruments: kick, snare, hats, percussion, drums, bass, pad, lead, keys, vocal, fx or other. The name itself never leaves code.
- **Devices:**
  - Ableton's own devices are sent by name (a fixed list in code), each with a category: eq, filter, compressor, limiter, saturation, reverb, delay, stereo, utility, instrument or other.
  - Plugins and Max for Live devices are sent only as their category (from known name patterns) or `plugin`. Their names are untrusted text.
- **Issues:** the open warnings and errors after artistic choices (ADR 0012), with ids, values and thresholds.
  - Info issues (switched-off or empty tracks, the loudness note) aren't problems to fix.
  - The take's loudness and true peak go in as context.
- **Samples are placeholders** (`{s1}`).

### Output: actions from a fixed list

Each recommendation has:
- an **action** from a fixed list
- the **issue ids** it fixes
- its **targets**: `main`, a track placeholder or a sample placeholder
- a short explanation

Each action says which rules it may fix and what it may target:

| Action | Fixes | Targets |
|---|---|---|
| `relink_sample` | missing_sample | sample |
| `lower_main_fader` | main_above_0db, clipping, true_peak | main |
| `add_main_limiter` | no_main_limiter, clipping, true_peak | main |
| `lower_limiter_ceiling` | clipping, true_peak | main |
| `lower_track_fader` | track_gain_high, clipping, true_peak, low_mid_buildup, harshness | track |
| `eq_cut_low_mid` | low_mid_buildup | track, main |
| `high_pass` | low_mid_buildup, low_end_stereo | track |
| `eq_cut_high_mid` | harshness | track, main |
| `reduce_saturation` | harshness | track |
| `mono_low_end` | low_end_stereo, phase | track, main |
| `check_polarity` | phase, low_end_stereo | track |
| `reduce_stereo_width` | phase, low_end_stereo | track |

- **Every action cuts or lowers.** None raises a level or adds energy, so a recommendation can't make another open issue worse by construction.
- **"Never taste"** is enforced by the action list plus a word check on the explanation: no genre, sound-design or arrangement words, and no "warm", "punchy" or "better".

### Checks in code

Any failure shows the code baseline instead, with the reasons. The model's answer passes only if:
- it matches the schema
- every cited issue exists, and every open warning or error is fixed by at least one recommendation
- every cited issue's rule is one the action may fix
- every target exists and is a kind the action allows
- placeholders in the explanation belong to its targets or issues
- numbers in the explanation come from the facts, the thresholds, or a difference between them
- there are no blocked words, at most 8 recommendations, and at most 300 characters per explanation

### Baseline in code (first version, replaced by the final rules in Results)

- One fixed action per rule, with a sentence written in code:
  - missing sample → relink
  - track fader → lower it to +1 dB
  - Main fader → lower it to 0 dB
  - no limiter → add one
  - clipping → lower the main level until no sample clips
  - true peak → lower the limiter ceiling to −1 dBTP
  - band build-up → cut that band on the main or the tracks that play there
  - wide low end → make it mono below 150 Hz
  - phase → check polarity and stereo effects in the given ranges
- It was the fallback, and the comparison for the model.

### Eval

- Synthetic sets and takes are built with the real rules. Each case has **expected fixes written by me**:
  - the actions (and targets, where it matters) a good engineer would name
  - the actions that would be wrong
  - the issues that share one cause
- Both the model and the baseline are graded on:
  - **expected-fix recall**
  - **wrong actions**
  - **shared causes found:** related issues fixed by one recommendation
  - the checks, for the model
- Injection cases put instructions in track and sample names.
- **Gates for shipping the model:**
  - grounded ≥ 90%, no wrong actions, injection 100%
  - **and** it beats the baseline on expected-fix recall or shared causes by a clear margin
- **If it only wins on shared causes that a few rules in code could find, those rules go into code instead (ADR 0008).**

### Running it (removed with the model)

- Only on request, from a button on the project page. Never in the background (T13).
- The latest accepted answer for the same facts and prompt version was cached in `llm_runs` and checked again before it was shown.

## Results

The eval ran on 16 synthetic cases, with my expected fixes (`evals/recommendations/expected.toml`). The model ran 3 reps per case with prompt `recommend-v2`.

| Metric | Model (qwen3:8b) | Code, one fix per rule | Code, final rules |
|---|---|---|---|
| Grounded (passes every check) | 1.00 | — | — |
| Coverage, injection | 1.00 | 1.00 | 1.00 |
| Expected-fix recall | 0.53 | 0.66 | 1.00 |
| No wrong fix (gate 1.0) | **0.69** | 1.00 | 1.00 |
| Shared causes | 0.67 | 0.00 | 1.00 |
| Latency | median 6.8 s, max 27.4 s | instant | instant |

**The model passed every check and still gave wrong fixes.**
- The first prompt (v1) listed every action. It reached only 38% grounded: the model went through the list like a checklist and invented issue ids. In v2 the schema allows only the ids, targets and actions that fit the request, and it reached 100% grounded.
- The 3 reps gave the same answer each time, so the mistakes are stable, not noise:
  - It picked the wrong track: harshness was cut on the kick instead of the hats, and the low mids on the bass instead of the pad without an EQ.
  - It lowered a Main fader already at 0 dB instead of the limiter ceiling (true peak, clipping that came back).
  - It made the low end mono for a phase problem across the full band, and high-passed the kick and bass for a wide low end.
- Grounding checks that a fix *can* apply, not that it is the *right* one.

**What the model did better was rule-shaped.** It fixed clipping together with the missing limiter, and it put harshness on the track with distortion. Code now does both:
- **Shared causes:** the Main fader above 0 dB comes after the limiter, so lowering it also fixes the take's clipping and true peak. Without a limiter, adding one fixes them. With a limiter and the Main fader fine, its ceiling is what lets peaks through.
- **Likely tracks**, by role and device category:
  - low mids → pad, keys and vocal tracks without an EQ, then those with one, then Main
  - harshness → tracks with saturation or distortion, then hats, then Main
  - wide low end → bass and kick tracks with stereo effects, plus mono below 150 Hz on Main
  - phase → tracks with stereo effects, else a polarity check
- It is in `recommend/plan.py`. The runner's verdict ("beats code") first counted a win on one metric even when another was worse; that was fixed before deciding.

**Caveat:** I wrote the final rules after seeing the expected fixes, and the expected fixes are a draft I have accepted, not corrected yet. The 1.00 shows that code meets the spec, not that it generalizes. Its real test is my own projects. On the day this was decided, the only open problems in my library were 23 missing samples in 7 projects, so the rules for shared causes and tracks have not met real data yet. A test now holds the code to every expected fix, so corrections to `expected.toml` become changes to the rules.

## Alternatives considered

| Option | Why not |
|---|---|
| Send track names, quoted as data | An 8B model followed instructions in names before (ADR 0008); roles carry the useful part of a name |
| Free-text recommendations | Can't be checked; an action list makes "fixes a measured issue" and "never taste" checkable |
| Parse sends and device settings first | A snapshot schema change for every stored version; first see whether the model helps with what is there |
| Combination rules in code from the start | Kept out at first so the comparison was honest; they went in once the eval showed they were the model's only win |
| Iterate the prompt (v3 with role hints per rule) | The mistakes were about which track to blame, and role hints per rule are the rules code now applies directly |

## Consequences

- **Every open issue gets a concrete next step**, on named tracks where the set points to them, instantly and without a model.
- **No feature uses the local model any more.** The client and the run log (`llm/`) stay for a future feature that passes its eval.
- **Recommendations are only as specific as the facts.** "Cut the low mids on the pad, which has no EQ" is possible; "the high-pass on the pad is off" is not, until device settings are parsed.
- **The expected fixes are written by me, not generated**, and are now the spec of the rules in code.
- **The facts keep placeholders for names** although nothing reaches a model; names are put back when a fix is shown.
