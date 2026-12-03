# 0013. Technical recommendations from the local model

- **Status:** proposed (the eval decides whether the model part ships)
- **Date:** 2026-12-03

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

### Baseline in code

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
- It is shown with every open issue whatever the eval decides, and it is the fallback.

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

### Running it

- Only on request, from a button on the project page. Never in the background (T13).
- The latest accepted answer for the same facts and prompt version is cached in `llm_runs` and checked again before it is shown.

## Alternatives considered

| Option | Why not |
|---|---|
| Send track names, quoted as data | An 8B model followed instructions in names before (ADR 0008); roles carry the useful part of a name |
| Free-text recommendations | Can't be checked; an action list makes "fixes a measured issue" and "never taste" checkable |
| Parse sends and device settings first | A snapshot schema change for every stored version; first see whether the model helps with what is there |
| Combination rules in code from the start | Possible, and the eval will show whether they're needed; the per-rule baseline keeps the comparison honest |

## Consequences

- **The baseline helps whatever the eval says:** every open issue gets a concrete next step.
- **The model can only be as specific as the facts.** "Check the EQ on the pad" is possible, but "the high-pass on the pad is off" is not, until device settings are parsed.
- **The eval depends on my expected fixes.** They are the definition of a good recommendation, so they are written by me, not generated.
