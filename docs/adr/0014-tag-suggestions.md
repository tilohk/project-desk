# 0014. Tag suggestions from similar projects, in code

- **Status:** accepted
- **Date:** 2026-12-03

**In short:** a project is suggested the tags of the projects most like it, by features read from the set: tempo, track roles, devices, words in track and project names, and sample folders. Code only, no model. On my 45 tagged projects, leave-one-out, it is right on 53% of its suggestions, against 39% for suggesting my three most common tags. Accepting or rejecting a suggestion is stored; those answers are the history the next eval is scored on.

## Context

PLAN §6.3 and phase 8: suggest tags, show them as suggestions only, and store accepting and rejecting them as test data. The "Done when" is precision and recall measured on my history.

When phase 8 started I had no tags at all (77 projects, 0 tags), so there was nothing to learn from or measure against. I tagged first: 45 projects, 177 tags, 26 different tags in three categories (genre, mood, custom). The tags are my own vocabulary: "dub", "ambient" and "techno", but also "swampy", "psychose" and "organic", which only mean what my history says they mean. Six of the 26 are on fewer than three projects.

What a suggester can know about a project is what code reads from the `.als` file. It cannot hear the music, and only one take was recorded, so audio measurements are no help yet.

## Decision

1. **Features in code** (`tagging/features.py`): the tempo range (10 BPM wide, neighbouring ranges count half), each track's role (from `recommend/facts.py`), kind and devices (racks opened up), words in track names, words in the project name, and words in the last three folders of each sample path. Group and return tracks are left out.
2. **Similar projects vote** (`tagging/suggest.py`): the features are weighted with TF-IDF, so features every set has count nothing and rare shared ones (a sample pack, a device) count a lot. The 10 most similar tagged projects vote on their tags by similarity. A tag is suggested when its share among them is at least 0.2 higher than its share among all tagged projects (its *lift*), at most 3 per project, highest lift first.
3. **Only my tags, only learnable ones:** a suggestion is always a tag I created, used on at least 3 other projects. Tags already on the project and tags I rejected for it are never suggested.
4. **Shown with the reason:** "On 6 of the 10 most similar projects (a, b, c); 19 of 44 tagged projects overall." The UI shows suggestions under the project's tags with **Add** and **Not this**.
5. **Answers are stored** in `tag_suggestion_decisions` (project, tag, accepted or rejected, the lift at the time). Accepting also adds the tag with source `ai_suggestion`. Only a current suggestion can be answered (409 otherwise), so the answers measure exactly what was shown. If an accepted tag is removed and suggested again, the new answer replaces the old one.
6. **Eval** (`evals/tags`): leave-one-out on my tags next to the most-common-tags baseline, hits and misses per tag, and precision of my answers (accepted / answered). It opens the app's database read-only and prints to the terminal only. Project names are never committed; this ADR quotes tag names and counts only. Tests use synthetic libraries.

## Results

Leave-one-out on my 45 tagged projects (each project's tags hidden in turn and suggested from the other 44):

| Suggester | Precision | Recall | Suggestions per project |
|---|---|---|---|
| Code (10 neighbours, lift ≥ 0.2) | **0.53** | 0.27 | 2.0 |
| My 3 most common tags | 0.39 | 0.29 | 3.0 |
| Tag name found in project or track names | 0.43 | 0.11 | 1.0 |

Per tag, it works where a tag goes with what is in the set: dub (15 right, 6 wrong), ambient (8/3), atmospheric (7/3), recording (3/1). It doesn't work for tags that describe how the music feels: melodic, fun, deep and experimental are rarely suggested, and organic is wrong more often than right. Name matching found "violin" and "acid" but also suggested "bass" for every project with a bass track.

Caveats:

- **The settings were picked on the same 45 projects.** I tried 5, 7 and 10 neighbours and lifts from 0 to 0.3. Precision went from 0.39 to 0.68 and recall from 0.13 to 0.31; 10 and 0.2 was the balance I chose. With this few projects, ±0.05 is noise. My answers in the UI are the honest test, because they are on suggestions the settings were not tuned on.
- **Recall is low by design.** Eight of my 26 tags can't be learned in the leave-one-out test (on three projects or fewer, so at most two remain when one is held out), and only confident suggestions are shown.

## Alternatives considered

| Option | Why not |
|---|---|
| A local model suggests tags from the set's facts | Not built. My tags only mean what my history says ("swampy", "psychose"), the model would see the same facts as code minus the names (masked, ADR 0007), and in phases 2, 6 and 7 the local model did not beat code. Revisit if my answers show code's suggestions are mostly wrong, with the leave-one-out eval as the bar to beat. |
| Match tag names against project and track names | Measured: precision 0.43, recall 0.11. Generic words ("bass", "drone", "dark") appear in names for other reasons. |
| One classifier per tag (logistic regression and the like) | Too few examples per tag (3 to 19) to train and test fairly, and it needs a new dependency. Nearest projects need no training and say why ("like these three projects"). |
| Suggest tags for every project automatically, or tag without asking | The human decides (PLAN §1): suggestions are only shown, and nothing is tagged until I accept. |

## Consequences

- No model is involved, so there is no prompt, no grounding check and no cost. Names from `.als` files are untrusted, but here they are only split into words and compared with other projects' words in code. The reason names similar projects, which React renders as text.
- Suggestions get better as I tag more: a tag becomes learnable at 3 projects. Rejections are per project; a tag rejected once is never suggested for that project again.
- Features are computed from the latest save and cached in memory by version, so a request reads each snapshot once.
- To watch: precision of my answers (`uv run python -m evals.tags.run`). If it stays well below the leave-one-out number, the settings are overfitted to the 45 projects. On new projects only: see the update below.

## Update (2026-12-07): no honest answer data yet

The plan was to score my answers to suggestions. In practice my library is fully tagged by hand: 47 of 79 projects have tags, and the rest are recordings and dumps I won't work on again. On a fully tagged project, a suggestion is a tag I chose not to add, so rejecting it says I tagged completely, not that the suggester is wrong.

The 12 answers so far show the split: 4 accepted, all on 2 projects that had no tags yet, and 8 rejected, all on 5 projects I had already tagged. The eval prints "precision 0.33 (n=12)", but that number mixes two questions and is not comparable with leave-one-out.

- **The honest test is new projects:** suggestions answered before I tag a project myself. That data comes at the pace I start projects.
- **Until then, leave-one-out is the measure.** On 47 projects it is 0.55 precision and 0.31 recall against 0.28 and 0.22 for my most common tags. The settings were still picked on these projects.
- **Answers on already-tagged projects** measure tags I missed, not precision. I don't answer them in bulk.
