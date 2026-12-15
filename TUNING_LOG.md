# Tuning Log

Every deliberate change to **matching behaviour** — thresholds, filters, scoring,
vocabulary, sources — with why it was tried, what it was meant to improve, and
whether it actually worked.

The point is not ceremony. It is to stop us re-trying something that already
failed, and to stop us assuming something worked because it sounded reasonable.

**Scope.** Anything that changes which grants reach which faculty. Infrastructure,
UI, deploy and email-formatting changes belong in the commit history, not here.

---

## How to add an entry

Add to the top of [The log](#the-log). Copy this block:

```markdown
### YYYY-MM-DD — Short name of the change
**Status:** proposed | live | reverted | superseded
**Commit:** `abcdef1`
**Change:** what actually changed, concretely (param X 45 -> 50, filter Y added).
**Why:** the observation that prompted it. Link the evidence — a diagnostic date,
a reviewer comment, a specific grant that was missed or wrongly matched.
**Expected effect:** the metric that should move, and in which direction.
**Outcome:** *(fill in once there is evidence — see Measuring an outcome)*
**Verdict:** worked | no effect | made it worse | not measured | too early
```

Two rules that make the log worth keeping:

1. **Write the entry when you make the change**, with `Outcome` blank. An entry
   written afterwards records what you remember, not what happened.
2. **Change one thing at a time** where you can. Most of the backfilled entries
   below are marked *not measured* precisely because several things moved at
   once and the effect can no longer be separated out.

## Measuring an outcome

Every run writes `grant_matcher_diagnostic_YYYY-MM-DD.json`, which records the
tuning parameters in force **and** the resulting counts. That archive is the
evidence base. The files are emailed to a UMSOM mailbox and Scott saves them (with the
Daily/Weekly `UMSOM_Grant_Matches_*.xlsx` workbooks) to:

    C:\Users\ScottStefan\OneDrive - Blue Cap IT\Personal\UMSOM\AI\AI Grant Matcher\Diag Files

Point the commands below at that folder:

```bash
python tools/diag_trend.py "<Diag Files folder>"                  # full table
python tools/diag_trend.py "<Diag Files folder>" --params         # when knobs moved
python tools/diag_trend.py "<Diag Files folder>" --since 2026-08-01
python tools/diag_trend.py "<Diag Files folder>" --csv > trend.csv
```

`>>` marks a date where a parameter changed — compare the rows either side.

Watch `keep%` (delivered ÷ candidate matches) for threshold changes, `skipped`
for relevance-filter changes, and `sem` for anything touching the semantic
channel. Daily grant volume is small and lumpy (0–40), so give a change **at
least a week** before calling it, and prefer comparing weekly totals.

**A caution the archive itself teaches:** faculty pool size changed several times
(3,090 → 1,821 → 1,280) for unrelated reasons. Raw match counts are not
comparable across those boundaries; ratios like `keep%` are.

---

## The log

### 2026-12-14 — Eleventh context wave, ECA agency block, block grants ineligible, NNLM topicless, cap attribution
**Status:** live
**Commit:** `99c0d43`
**Change:** (1) 20 entries added to `matching.context_dependent_terms`: artificial
intelligence (ai), application of artificial, reproducibility, robustness, food and drug
administration, united states food and drug administration, regulation, utility, awareness,
engagement, evaluate, ability, achieve, monitor, consultation, communication, data collection,
environmental factors, high throughput screening, outreach (204 -> 224 entries).
(2) `_AGENCY_BLOCK` gains "educational and cultural affairs". (3) `ineligible_grant_patterns`
gains `\bblock grants?\b`. (4) `semantic_generic_guard.topicless_grant_patterns` gains
"network of the national library of medicine". (5) `matcher._attribute_rematch_rows` builds
and looks up its (title, faculty) key through one helper, so the per-faculty cap is named.
**Why:** Review of the 12-08..12-12 dailies (414 rows, 31 matched grants) and the 12-08
weekly. Spelling variants of a listed term slipped the context rule: "Artificial Intelligence
(AI)" and "application of artificial" carried Vesselinov (64%), Doo and Mendoza (91%) onto the
two Healthy Aging Interventions postings although "artificial intelligence" alone is
filtered; Li Zhang reached 99% there on "aging, high throughput screening". An agency name
worked as a keyword: Doo 99%, Avneesh Singh 99% and Travassos 85% on Tobacco Regulatory
Science via "food and drug administration". The three Network of the National Library of
Medicine postings reached 7 faculty on words like "awareness, opportunities" and "evaluate,
serve". Replayed over the 854 keyword/both rows delivered since October the 20 entries remove
about 27 rows, none a fit; "biomarkers" was left out again (still removes Owonikoko and Min
Yu on CPTAC), as were neuroscience, animal/mouse models, immune responses, drugs,
medications and regulatory science. The State Department's "FY 2027 Sports Visitor Program"
(agency string "Bureau Of Educational and Cultural Affairs", not covered by "department of
state") reached two faculty at 88% and 79%. The CDC Preventive Health and Health Services
Block Grant reached 9 faculty; Grants.gov lists its applicants as the 61 named in statute
(states, DC, territories, two tribes); the pattern hits 7 of 1,700 archived titles, all
block grants. In the 12-08 weekly the re-match trimmed 38 rows with the per-faculty cap and
none of the 51 dropped rows carried that reason, because the cap's key was lowercased and
the lookup was not.
**Expected effect:** keyword rows made only of these words stop reaching faculty; a row with
one real topic word beside them still passes ("regulatory science" keeps Doo on the tobacco
call at a lower score, "mixed methods, reproducibility" keeps Kaplan on the R34). ECA
postings are skipped as irrelevant, block grants as ineligible. NNLM postings keep keyword
rows only. Weekly `rows_dropped` shows `faculty_capped` where the cap was the reason; sibling
announcements share their first 60 title characters, so a capped sibling can lend the label
to a same-person row on its twin.
**Outcome:** *(fill in after the 12-15 weekly and a week of dailies: rows_dropped should show
faculty_capped and context_filtered for the Healthy Aging, Tobacco and NNLM rows above; no
ECA or block-grant rows in the dailies)*
**Verdict:** too early

### 2026-12-07 — Tenth context wave, U42 / resource-center demotion, first-word surname query
**Status:** live
**Commit:** `cbc0397`
**Change:** (1) 14 terms added to `matching.context_dependent_terms`: decision making,
decision-making, clinical decision-making, clinical decision, diagnosis, consensus, clinical
relevance, therapeutic agents, potential therapeutic, biologics, in vitro, long-term, phase 1,
drug development (190 -> 204 entries). (2) `semantic_generic_guard.topicless_grant_patterns` gains
`\bU42\b` and `resource and research cent`. (3) `faculty_scraper._pubmed_surname_candidates`
adds the first word of a particle surname ("Medina") as its own query candidate, tried after
the multi-word forms and before the bare last word.
**Why:** First full week with Grants.gov forecasts matched on their description (12-04: 20
new grants, 12 matched, 187 rows in one daily). Description matching surfaced procedure words
as keyword rows: Strickland and Venniro on the CPTAC Translational Centers via "decision
making, translation", Toapanta three times via "therapeutic agents", Schmitz via "phase 1,
safety", Dooley via "biologics", Yun Li and Hangnoh Lee via "aging, long-term", Harrison and
Shorofsky on ClinGen via "consensus". Replayed over the 895 keyword/both rows delivered since
October the 14 terms remove ~20 rows, all junk; "biomarkers" was left out because it would
also remove Owonikoko (79%, CPTAC), Min Yu and Meeks. The National Swine Resource and
Research Center (U42) reached 12 faculty of whom only Avneesh Singh ("swine" in his own
keywords) belongs; the other 10 are semantic-only rows at 51-65%. Medina de Jesus stayed
no_author_match through the 12-01 scrape because PubMed indexes him as "Medina AE" and the
candidates were "Medina de Jesus", "de Jesus", "Jesus".
**Expected effect:** keyword rows made only of procedure words stop reaching faculty (the
rule drops a row only when ALL its matched keywords are context terms, so "drug development,
medication" and "biomarkers, translation" still pass); semantic-only rows on U42 and
resource-center renewals are demoted x0.4 and fall under the floor, keyword rows untouched;
Medina de Jesus gets his papers at the next scrape (~12-09).
**Outcome:** 12-08 weekly (first re-match under the rule): stored 394 rows / 27 grants ->
final 346 / 27. `rows_dropped` names 14 context_filtered rows, exactly the ones the wave was
written for: Strickland and Venniro on the CPTAC Translational Centers, Yun Li and Hangnoh
Lee ("aging, long-term"), Rose, Dooley x2, Tatsuoka, Bhat, Toapanta x2, Harrison and
Shorofsky on ClinGen; Schmitz, Rus and Toapanta's third row also went (labelled "did not
re-match", past the 40-name gate sample). No plausible row was lost. The Swine U42 went from
12 rows to 1 (Avneesh Singh, the keyword row). The 12-09 scrape ran (11:00 -> 16:15 UTC, pool
1318 -> 1321) but Medina de Jesus's pubmed_status has not been read from the dashboard yet.
**Verdict:** worked (context terms, U42); surname query not yet verified

### 2026-11-30 — Grants.gov forecasts get their text; programs for emerging research institutions skipped; 15 verdicts imported
**Status:** live
**Commit:** `9f21f65`
**Change:** (1) `grants_poller.enrich_grants_with_details` reads `data.forecast` when
`data.synopsis` is absent: forecastDesc becomes the synopsis / searchable_text,
estApplicationResponseDate the close date, applicantEligibilityDesc the eligibility
text, estSynopsisPostingDate `forecast_nofo_date`, estimatedFunding `estimated_funding`;
`grant["forecast"]` is set from search2's docType at ingest and confirmed by the lookup,
persisted in the stored rows, and the digest (HTML badge + "NOFO expected … · est.
close …", text "Status: FORECAST …") and the workbook ("Status:" row) say so.
(2) New `matching.ineligible_synopsis_patterns`, run by `_is_institutionally_eligible`
against the description at both call sites (daily match and weekly re-filter):
`(?:supports?|funds?|funding for|awards? to|for) emerging research institutions?`.
(3) Feedback store 58 -> 73 (export Form-30November2026.csv rows 60-74; 68 applied:
23 good / 43 not relevant / 2 opt-outs). Sandra Quezada's comment added three Eval App
keywords (nutrition education, medical Spanish education, intestinal ultrasound).
**Why:** The 30-Nov export carried 15 self verdicts, 10 of them on two NHGRI calls:
RFA-HG-28-007 "Broadening Opportunities for Computational Genomics and Data Science
Education (UE5)" (4 not relevant, 0 good; Pollin: the program is for institutions below
a funding threshold) and RFA-HG-28-008 "Educational Hub … (U24)" (3 good — Schriml x2,
C. Adebamowo — vs 4 not relevant). Both are Grants.gov FORECASTS. The detail lookup only
ever read `data.synopsis`, which a forecast does not have, so every forecast since the
first commit was matched on its TITLE ALONE with no deadline ("Close Date: N/A") and no
eligibility text: 40 and 33 faculty matched the two titles on the word "genomics". In
November 8 of the 22 grants that produced matches were forecasts, but they produced 119
of the 237 match rows (HG-28-007 37, HG-28-008 33, RFA-DA-28-009 17, the NAMs call 10,
Core Grants 7, FDA rapid-response 9 — the last three already carry self-rejections).
The forecast text itself says the UE5 "supports emerging research institutions (ERIs) —
institutions with less than $50M in Federal research expenditures per 42 USC 18901";
UMB is far above the line. The Hub text only says it serves students and faculty AT
ERIs, and UMB bioinformatics faculty rated it good twice, so the pattern is verb-anchored
to applicants and leaves the Hub alone (verified on both texts in the tests).
**Expected effect:** forecasts match on their real description (fewer title-only
fan-outs; the 30-40-row education forecasts should not recur), show a deadline and a
FORECAST label with the expected NOFO date, and the eligibility rules can act on them;
`skipped` gains an "emerging research institutions" reason on ERI-only programs. The 15
new verdicts suppress those (person, grant) pairs and halve the matched keywords for
those faculty. Threshold tallies after import: keyword 10 good / 23 not relevant,
semantic 6 / 14, both 7 / 6; below 55% it is 3 good / 15 not relevant (keyword rows
below 55%: 0 / 7). No floor change — hold until the forecast fix has reshaped the
distribution (Scott's per-match-type rule, 09-23).
**Outcome:** First week (12-01..12-07). Three of the 12 grants matched on 12-04 were
forecasts — CPTAC Translational Centers RFA-CA-28-009, CPTAC Characterization and Data
Analysis Centers RFA-CA-28-010, Seamless Early-Stage Alzheimer's PAR-28-078 — and all three
reached faculty with a description-based match, a close date (06/01/2027, 06/01/2027,
07/10/2027) and the FORECAST row naming the expected NOFO (03/01/2027, 03/01/2027,
05/10/2027); no more "Close Date: N/A". No posting carried the emerging-research-institution
wording this week, so that rule has not fired yet. The 12-01 weekly re-match had nothing
to re-match (no daily rows in the window; the Hub rows from 11-17 had aged out) and no
weekly was sent. Volume: the two CPTAC forecasts still fanned out to 40 (capped from 62)
and 35 rows because the description is broad cancer/genomics/proteomics text — and
description matching surfaced a new class of generic keyword rows ("clinical
decision-making", "decision making", "biomarkers", "therapeutic agents", "in vitro",
"long-term", "phase 1"), see the wave-10 candidates in the 2026-12-07 review.
**Verdict:** worked (mechanics); too early on volume

### 2026-11-30 — PubMed recall: full-given-name query, accent-folded guard, multi-word surnames, nickname rule
**Status:** live
**Commit:** `5f9c1ea`
**Change:** scraper only; it changes which publications feed a faculty profile,
hence their keywords, evidence titles and embedding. (1)
`_pubmed_name_queries` tries `Last First[Author] AND "University of
Maryland"[Affiliation]` first ("Wu Junfang"; for an initial-first roster name
"Henn R Frank") and the historical `Last F[Author]` form only when the full
name yields no article the identity guard attributes to the person; multi-word
surnames with a particle add their longer spellings in front ("Medina de Jesus
Alexandre", "de Jesus Alexandre"). `faculty["pubmed_query"]` records the form
that answered. (2) `_author_is_faculty` accent-folds both sides (NFKD):
"Hervé" = "Herve", "José" = "Jose". (3) `_surname_matches`: an author LastName
may be any run of up to three consecutive roster-name tokens after the first
given name, so "Alexandre E. Medina de Jesus" is recognised under "Medina de
Jesus", "de Jesus", "Medina" and "Jesus". (4) `_author_initials_match`: a
record whose given names disagree but whose initials (2+) spell the faculty
member's ("Wilkerson R Gentry" for Richard G. Wilkerson) counts only when that
author's own affiliation mentions Maryland. Guard logic factored into
`_article_is_by_faculty`.
**Why:** 11-24..11-30 review of the 11-27 scrape (the first with the retry, so
no request failed): 133 matchable faculty ended with `no_author_match`, 49 of
them with 20+ keywords (Hegang Chen 124, William T. Jackson 115, Yuji Zhang
109, Jiayuh Lin 104, Tettelin 98, Wilkerson 98...), and 68 more kept 1-3 of the
10 papers they had on 11-16 (Junfang Wu 10 -> 2, Shuo Chen 10 -> 4, Carolina
Mendoza, Sarah Sammons, Aaron Joseph Johnson). The query asked for the ten
most recent "Wu J" + University of Maryland papers — 354 records, against 69
for "Wu Junfang"; "Li Y" 1,225 vs 67; "Chen S" 656 vs 175; "Johnson A" 367 vs
31 — so the ten were strangers and the guard rightly dropped them. Replaying
`enrich_from_pubmed` locally with the full-name form gave Wu 10/10, Shuo Chen
10, Hegang Chen 10, Yuji Zhang 9, Lin 10, Jackson 9, Jessica P. Brown 9, Bansal
10, Henderson 10, Gerald Wilson 6, Mei-Yi Wu 2, Wilkerson 2; Ashley, Harry
Johnson, Shriver, Cohen and George genuinely have nothing in five years.
Tettelin's own records failed the guard on the accent; Medina de Jesus failed
on the surname; Wilkerson publishes under his middle name.
**Expected effect:** at the next scrape `no_author_match` falls well below 100
and the productive names above carry 6-10 evidence titles; matchable faculty
with no evidence (270 on 11-27) falls further; Rachel B. Johnson STAYS on
anesthesia papers ("Johnson Rachel" + UMD = 3 records); Junfang Wu reaches ~10
papers with no physics. Downstream: more semantic rows for these faculty,
which is the point — their embeddings were keyword-only.
**Outcome:** Forced scrape 12-01 (11:00 -> 15:39 UTC, 4.6 h against 3.5 h with one
query form). pubmed_status on the 1,358 active profiles: ok 1,024 / no_author_match 103 /
no_results 187 / error 2 / none 42 (the roster gained 76 newcomers, mostly without
keywords, which is where the extra no_results come from). Of the 133 no_author_match
profiles on 11-27, 52 are now ok and 81 unchanged, none fell to no_results; 1 of the 148
no_results recovered; the only regression is Katherine Prybys (ok with 1 paper -> no_results,
probably aged out of the 5-year window) plus 2 errors (Lasio, Parker) whose bucket the
carry-forward kept. Named cases: Hegang Chen 0 -> 10 papers, Yuji Zhang 9, Jiayuh Lin 10,
William T. Jackson 9, Tettelin 9, Nevil Singh 8, Wilkerson 2 (nickname rule), Junfang Wu
10 papers / 60 PubMed keywords (was 2). Rachel B. Johnson has 3 papers of which 2 belong to
a College Park Rachel Johnson (soil biodiversity, sperm motility): the same-full-name
collision noted at build time, accepted because "University of Maryland" covers College
Park. Medina de Jesus is still no_author_match: the surname candidates are "Medina de
Jesus", "de Jesus" and "Jesus" but his papers are indexed as "Medina AE" — the first word
of a particle surname should be a candidate too.
**Verdict:** worked

### 2026-11-23 — Eligibility-text rule, NIC gated, ninth wave, P30 parent topicless, cross-source dedupe, PubMed robustness
**Status:** live
**Commit:** `7e07f59`
**Change:** (1) new `matching.ineligible_eligibility_text_patterns`, matched by
`_is_institutionally_eligible` against `grant["eligibility_desc"]` (Grants.gov
applicantEligibilityDesc, already stored by the poller) in both the daily and
the weekly re-match paths: "not a request for competitive applications",
"other than the prior/current award recipient will not be reviewed",
"non-competitive continuation/renewal", "restricted to the existing awardee".
(2) `corroboration_required_agencies` += "national institute of corrections".
(3) `context_dependent_terms` += challenges, knowledge, differences, questions,
administration, security, behavior, modeling (181 distinct). (4)
`topicless_grant_patterns` += `\bcenter core grants?\b`. (5)
`grants_poller.dedupe_across_sources`: one record per normalised title across
Grants.gov / RePORTER / external scrapers, first source wins. (6) scraper:
`_pubmed_get` retries 429/5xx/connection errors (3 attempts, backoff,
Retry-After honoured), optional `NCBI_API_KEY` env var (sleep 0.4 -> 0.15 s),
`faculty["pubmed_status"]` (ok / no_results / no_author_match / error),
initials-only author records must carry a Maryland affiliation, and Pass 8c
carries the previous PubMed bucket + titles forward when this run's call
FAILED (never when PubMed answered with nothing).
**Why:** 11-17..11-23 review. Grants.gov's own eligibility text for the NIC
"Women's Prisons" (11 rows, 11-18) and "Facilitator Training for Victim
Offender Dialogue" (2 rows, 11-20) calls says only the prior awardee will be
reviewed — the title rules cannot see it. The third NIC call (Behavior Change
Trainers) delivered Lobo "behavior, modeling" and Cloeren "curriculum, risk
management"; the two NIC rows with semantic support (Lutz, Efron) were the
plausible ones. Ninth wave replayed over all 434 keyword/both rows delivered
in Oct–Nov: 6 drops, 0 legitimate (Holloway "challenges, firearm" keeps).
"NIH Research Center Core Grants" (PA-28-086) drew 7 semantic-only rows
(Yaddanapudi 99% on "NIH funded CLARITY trial initiation"); archive scan hits
only that title. NSF FRR went out twice (Grants.gov 27-501 + nsf_funding).
Roster 11-16 -> 11-19: 156 faculty lost every publication title while their
keyword counts grew (Fertig, Junfang Wu, Allan Doctor, Simard), 135 gained;
locally all ten of Fertig's papers pass the identity guard and a second rapid
request got a 429 that `enrich_from_pubmed` swallowed — PubMed is lossy per
run, and the whole-profile carry only fires on an EMPTY profile. Rachel B.
Johnson kept her 10-paper foreign bucket for exactly that reason (no listing
keywords, PubMed failed, old bucket carried); when PubMed answers, the guard
keeps 3 of her 10. "Wu J" initials-only records gave Junfang Wu CERN papers.
**Expected effect:** non-competitive continuations never reach faculty
(13 of this week's 67 rows); NIC keyword-only rows gone; ~6 generic-pair rows
per month fewer; PA-28-086-type parents stop drawing semantic rows; no
double digests from two sources; next scrape: evidence-title churn (lost vs
gained vs 11-19) near zero, `Pass 3 complete ... PubMed status` mostly ok,
Rachel B. Johnson down to anesthesia papers, Junfang Wu without physics.
**Outcome:** 11-24 weekly (first under these rules): stored 67 rows / 13 grants
-> 38 / 9. The two NIC continuation NOFOs were skipped on their eligibility
text (`ineligible_breakdown` shows the new reason twice, 13 rows gone); the open
NIC Trainers call went to nobody (Cloeren corroboration-gated, Lobo "behavior,
modeling" ninth wave); "NIH Research Center Core Grants" went to nobody (the
topicless guard took all 9 candidates incl. Yaddanapudi 99%); Biswas "administration,
security" context-filtered on FRR. FRR still went out twice because both
records were stored before the dedupe (expected). 30 faculty digests + 4
SOM-admin. 11-27 scrape (first with the PubMed retry): `pubmed_status` ok 913 /
no_author_match 133 / no_results 148 / error **0** over the 1,221 matchable
faculty; nothing needed the Pass 8c PubMed carry; matchable faculty with NO
evidence titles 554 (11-16) -> 270; Rachel B. Johnson down to 2 anesthesia
papers / 6 keywords; Fertig's 10 papers back; Junfang Wu physics-free. The
remaining loss is the query form itself (see the 2026-11-30 entry).
**Verdict:** worked

### 2026-11-16 — R50 and "Limited Competition" ineligible; FDA food programme non-biomedical
**Status:** live
**Commit:** `fc9df1f`
**Change:** `ineligible_grant_patterns` += `\bR50\b|research specialist award`
and `^\s*limited competition\b` with a negative look-ahead that exempts CTSA /
"clinical and translational science" titles. `_NONBIO_TITLE_TERMS` += "human
and animal food", "food rapid response".
**Why:** the 16 Nov feedback export. Gaykalova rejected the NCI R50 Research
Specialist (Clinician Scientist) Award with the reasoning that R50 is for
research specialists providing sustained expertise, not independent
investigators, and that her only keyword overlap was "cancer" — the call
drew 12 rows on 11-04 and 38 (32 semantic-only) in the 11-10 weekly;
Adebamowo rated it good, the one dissent. She rejected the NCTN Biobanks
"Limited Competition" the same way ("aimed at groups operating large-scale
biospecimen repositories ... you're not running a national biobank"); the
archive holds 25 "Limited Competition" titles, all restricted to existing
awardees or networks, except the CTSA family (KL2, TL1, research education,
collaborative innovation), where UMB's ICTR hub is eligible — hence the
carve-out. Alshanqeeti rejected the FDA "Human and Animal Food Rapid
Response Teams" call (9 rows 11-05, 8 again in the 11-10 weekly); the title
term hits only that posting in 1,522 archived titles.
**Expected effect:** R50-type and limited-competition postings stop reaching
faculty (the former alone was 38 weekly rows); `skipped` rises by a few per
month; CTSA calls unaffected.
**Outcome:** *(fill in after a few weeks)*
**Verdict:** too early

### 2026-11-16 — Embedding sentence v8: department-only prefix (calibrated)
**Status:** live (embeddings regenerate on the first run after restart)
**Commit:** `bdae974`
**Change:** `embedder.faculty_to_text` opens with "<Department>." and nothing
else before the keyword sentence and publication titles; EMBEDDING_VERSION
7 -> 8. The weekly `rematch_diagnostic` excerpt now also carries
`semantic_score_distributions`.
**Why:** the 11-09 v7 change (name removed, "A researcher in <Dept>." kept)
inflated the semantic channel: same 7 grants, 11-04 daily (v6) vs 11-10
weekly re-match (v7): NCI R50 Research Specialist 12 -> 38 rows (32
semantic-only), Assay Validation 24 -> 28, O'Brien U54 1 -> 3; 57 of 134
weekly rows semantic-only. A local calibration (all 1313 pool members
embedded with the production model under v6, v7 and four variants; the 10
weekly grants' Grants.gov text; scripts in Temp\claude-gm) reproduced
production (R50 11 vs 12 under v6, 47 vs 38 under v7) and showed the shift
is a RESHUFFLE, not an offset (median pair change 0.000, p10/p90 -0.04/
+0.05), so no floor change restores the old set (0.47 keeps 25/41 old
pairs). The "researcher" scaffolding was the culprit: calls written about
researchers (R50, the NHGRI education UE5) sat closest to it. With
"<Dept>." alone: 69 pairs >= 0.45 across the 10 grants (v6 41, v7 95),
keeps 31/41 v6 pairs, R50 14 (p95 0.407 vs v6 0.382 / v7 0.438); the new
R50 pairs are oncologists. Scott chose this over v8d + floor 0.46 (59
pairs) and over reverting to v6.
**Expected effect:** semantic-only share back near the v6 level; R50-type
calls stop drawing 30+ semantic rows; Miller-type name collisions stay
fixed. Slightly more semantic rows than v6 on broad calls.
**Outcome:** *(compare the 11-17 weekly's semantic_score_distributions and
semantic-only share with 11-04 / 11-10)*
**Verdict:** too early

### 2026-11-16 — Publication identity guard; "conference support" is topicless
**Status:** live (identity guard needs a scrape — next regular re-scrape ~11-18)
**Commit:** `21f423c`
**Change:** `faculty_scraper._author_is_faculty`: PubMed keeps an article only
when one author matches the faculty member by surname AND full given name
(initial when the record has none); Europe PMC's name-based fallback applies
the same test (both the per-author and the paper-level affiliation paths).
`semantic_generic_guard.topicless_grant_patterns` += 'conference support'.
**Why:** Rachel B. Johnson (Anesthesiology) carried a PubMed bucket of
glioma, systemic racism, phylogeny, visual cortex, gold and consciousness —
several "Johnson R" authors at UM campuses merged by the "Last F[Author] AND
Maryland[Affiliation]" query — and landed on the NIBIB devices R18 (10-24),
the Kids First genomics U24 (11-03), the NHGRI genomics UE5 (11-11) and the
Simons neurodevelopmental conference call (11-13). Same risk for every
common surname. The Simons "Conference Support for Rare Neurodevelopmental
Disorder Communities" call put 7 semantic-only rows in the 11-13 digest
(Saenz Ayala 99%); the topicless patterns had 'conference grant' and R13 but
not this wording — tested against the archive titles, it hits only that call.
**Expected effect:** common-surname profiles lose foreign MeSH terms after
the next scrape (Johnson's brain/genome rows stop); conference-support
calls deliver no semantic-only rows. Keyword counts drop slightly for
faculty whose PubMed records carry initials only — those still pass on the
initial.
**Outcome:** *(fill in after the 11-18 scrape and a week of diagnostics)*
**Verdict:** too early

### 2026-11-09 — Eighth wave of context terms (11-03..11-09 review)
**Status:** live
**Commit:** `9d63c80`
**Change:** `context_dependent_terms` += participate, therapeutic targets,
target engagement, core, utilization, safety, pharmacokinetics, pharmacology
(175 distinct). No thresholds moved.
**Why:** the 11-04 NIH day (7 grants / 86 rows). On the ADRD "Genomic and
Biologic Therapies" U01 (RFA-NS-28-012) seven rows were anchored only on the
call's drug-development boilerplate — "pharmacokinetics, safety" (Strickland
80%, Schmitz, N.G. Shah, Bergeria, Nirali Shah 55%) and "pharmacokinetics,
translation/pharmacology" (Venniro, Cassady) — plus Bloch on "target
engagement" alone. On the NIDDK Disorders of Gastrointestinal Interoception
pair (RFA-DK-28-213/-214) Francis matched on "disorders, participate" and Hu
on "therapeutic targets" alone, both postings. On the Kids First Training and
Outreach Core U24 (11-03 weekly) Wallin matched on "core, utilization".
Replayed over all 88 keyword/both rows delivered 11-03..11-06: 14 rows go,
all listed above; Parikh ("dementia, safety, vcid"), Njar ("pharmacokinetics,
toxicology") and Linda Chang ("alzheimer s disease, pharmacology") keep theirs
because a disease or discipline word remains. Not added, by Scott's call:
"brain" (11-02) and "prognosis" (the four "prognosis"-only rows on the cancer
assay call are oncologists). The FDA "Human and Animal Food Rapid Response
Teams" title term stays a candidate.
**Expected effect:** fewer keyword-only rows on drug-development and
consortium calls; `context_filtered` rises on those; NIH disease matching
unchanged.
**Outcome:** *(fill in after a week)*
**Verdict:** too early

### 2026-11-09 — Name dropped from the embedding sentence; Research Interests extractor stops leaking filler
**Status:** live (embeddings regenerate on the first run after restart; the
extractor change needs a scrape — next regular re-scrape ~11-10)
**Commit:** `d844f0b`
**Change:** `embedder.faculty_to_text` opens with the department only
(EMBEDDING_VERSION 6 -> 7). `faculty_scraper._BIO_STOP` += "the", prose verbs
(identify / combine / contribute / see / please) and heading words
(description / objectives / overview / summary / background / details);
`_extract_phrases_from_text` strips "'s" and one-character tokens; Pass 2
drops any Research Interests phrase containing the person's own name.
**Why:** (1) "Gabriella M. Miller is a researcher in Emergency Medicine"
matched the "Gabriella Miller Kids First Training and Outreach Core" U24 at
70% (10-30 daily, 11-03 weekly) — the name was the only overlap. (2) Daniel
Roche (Psychiatry) matched the NIDDK Disorders of Gastrointestinal
Interoception Consortium at 99% on "biomarkers, gastrointestinal, identify
the, objectives" (11-04, both postings); his UMSOM (Interests) bucket held
"identify the", "the etiology", "the behavioral", "please see the", "roche s",
"description", "objectives" — the same fragments behind the fifth-wave terms
"the etiology" / "biological mechanisms" / "contribute" on 10-16.
**Expected effect:** semantic rows no longer driven by a name; fewer
keyword-only rows anchored on prose filler after the next scrape. Keyword
counts on prose-heavy profiles drop slightly.
**Outcome:** *(fill in after the 11-10 scrape and a week of diagnostics)*
**Verdict:** too early

### 2026-11-02 — Agency blocks, ACL services patterns, seventh wave of context terms
**Status:** live
**Commit:** `20ac4f5` (+ `5bc95b9` attribution fix)
**Change:** `_AGENCY_BLOCK` += "bureau of human resources", "department of
state", "food and nutrition service". `ineligible_grant_patterns` += Centers
for Independent Living, direct care workforce (ACL services family).
`context_dependent_terms` += professional development, essential, schools,
rural (168 distinct). No thresholds moved. Same push corrects the weekly
attribution so a report-only probe entry is never given as a drop reason.

**Why:** the 10-24..10-31 review. 10-28: three State Department fellowship
programme ADMINISTRATION grants (Rangel, Pickering, Payne; agency "Bureau of
Human Resources") passed the relevance filter on vocabulary and reached 6
faculty on "Mentorship, essential", "mentors, professional development",
"professional development, students" (x2), "outreach, professional
development", "description, objectives". 10-29: USDA Food and Nutrition
Service "National School Lunch Program Equipment Assistance" reached 5
school-mental-health faculty on "schools, students" / "rural, serve" /
"resilience, schools, students" (79%). 10-27: ACL "Centers for Independent
Living" (two postings, one for Guam) and "Strengthening the Direct Care
Workforce" TA initiative reached Desikan (Surgery) and Millstein.

Verified by running `_is_biomedically_relevant` on the real agency strings
(both now rejected as blocked agency terms) and the compiled ineligible
patterns on the real ACL titles; context replay over the 39 delivered
keyword rows of the week: 7 rows go, none of the others move. "brain" (8
rows on the NIBIB NextTech devices R18) was considered and rejected by
Scott — it would blind every neuro call.

**Expected effect:** `skipped` rises on State/USDA-FNS/ACL postings; no
change to NIH matching.
**Outcome:** *(fill in after a week)*
**Verdict:** too early

### 2026-10-23 — Sixth wave of context terms (10-17..10-23 review)
**Status:** live
**Commit:** `68dbb28`
**Change:** `context_dependent_terms` += 7 entries (6 terms, one spelling
variant): biomedical research, intelligence, detection, well-being / well being,
feasibility studies, recovery. No thresholds moved. 164 distinct terms after
normalisation. Same push also writes row-level drop attribution into the weekly
`weekly_roundup` audit (`rows_dropped` / `rows_added` / `rematch_diagnostic`) —
diagnostic infrastructure, logged in the commit, not here.

**Why:** the week's delivered rows, judged by keyword pair:
- NLM T15 (RFA-LM-28-001, 10-17 and the 10-20 weekly): 9 rows anchored on
  "artificial intelligence, biomedical research" (Moore 68%, C. and S.
  Adebamowo 54%, Ambulos 54%, Giglio 52% alone on "biomedical research").
  "artificial intelligence" has been a context term since 08-22; "biomedical
  research" is in `generic_terms` (the semantic guard list) but was never a
  context term, so it rescued every one of them. Yiran Li 50% on
  "intelligence, machine learning" is the same pair with the bare word.
- Early-Onset Cancers (PAR-28-014, 10-20 weekly): Esa Davis 54% on
  "detection, incidence" — "incidence" was added 10-16, "detection" rescued it.
- Multi-site Mind-and-Body R33 (PAR-28-091): Marks 54% on "well-being" alone.
- SU/HIV Pilot R34 (PAR-28-093, 10-20): Braun 58% on "feasibility studies,
  recovery" (Neurology stroke recovery). "pain" is NOT added: Dunn 99%,
  Bergeria 99%, Kleykamp 71% are real substance-use matches that carry it.

Replayed the filter rule (every matched keyword in the list -> drop) over all
91 keyword/both rows delivered 10-17..10-21 with the new terms: 14 rows go,
all listed above, none of the 77 others move. "feasibility studies" and
"recovery" alone each drop 0 rows; together they drop Braun.

**Expected effect:** `context_filtered` rises on informatics / AI calls and
on method-word calls; NLM T15-type training announcements stop reaching
faculty whose only evidence is AI vocabulary. Nothing else should move.
**Outcome:** *(fill in after a week of diagnostics)*
**Verdict:** too early

### 2026-10-16 — Center-type probe on the clinical/basic filter (REPORT-ONLY)
**Status:** live, report-only (never drops a match)
**Commit:** `f86c888`
**Change:** `clinical_basic_filter.clinical_required_report_only_patterns`, a
second pattern group next to `clinical_required_patterns`: coordinating
center, engagement ... center, outreach ... center, capacity-building,
"building engagement". When one of these matches a grant and a faculty
member classifies basic-only (basic signals, zero clinical signals), the
match is KEPT and logged in the diagnostic's `clinical_basic_suppressed`
with `report_only: true` and `probe: <pattern>`; `summary.clinical_basic_probe`
counts them. The live group is untouched and still drops. New test file
`tests/test_clinical_probe.py` (4 tests); 23 pass.

**Why:** two faculty rejected center-type calls that the live filter cannot
see because they are "Clinical Trial Not Allowed":
- Ferrer (09-29) on a U24 coordinating center.
- Keller (10-13) on HEAL IMPOWR BEACON U2C RFA-DA-28-012 ("human studies
  not relevant to me"). The SAME filter had correctly suppressed him and 25
  other basic scientists from the sibling RM1 -011 on 10-07, which says
  "Clinical Trial Required". The gap is the call type, not the classifier.
Two data points is thin for a rule, so the patterns audit first.

Checked against real titles: BEACON, IGVF DCC, SenNet DCIC and the Pepper
OAIC Coordinating Center hit the probe; NExUS, the malaria R61/R33 and the
RM1 do not. The IGS informatics people (Giglio, Schriml, White, Mahurkar)
carry no basic signal, so they would survive even if promoted.

**Promote when:** a few weeks of diagnostics show the probe naming only
people who should not have been delivered. Then move the pattern(s) into
`clinical_required_patterns`.

### 2026-10-16 — Fifth wave of context terms (10-15..10-16 review)
**Status:** live
**Commit:** `87c867e`
**Change:** `context_dependent_terms` += 8 entries (7 words with one spelling
variant): incidence, etiology / the etiology, biological mechanisms,
contribute, mentorship, large scale / large-scale. No thresholds moved.
158 distinct terms after normalisation.

**Why:** 10-15 was the busiest day in weeks (32 grants checked, 18 from
Grants.gov and 14 from a Simons scraper that had been quiet since 09-02);
10-16 checked 10. The two days delivered 43 rows, 20 of them keyword-only.
Six rested only on method, career or scale words:
- "incidence, risk, young adults" put a stroke-in-young-adults neurologist
  on Early-Onset Cancers (RP1) at 90% and a colleague at 65%. "risk" and
  "young adults" were already listed; "incidence" was the survivor.
- "biological mechanisms, the etiology" put a third faculty member on the
  same call at 60%.
- "contribute" alone (SPORE, 52%) and "Mentorship, contribute" (Alcohol
  P50, 63%) carried the same person onto two calls.
- "large scale" alone put an anesthesiology data scientist on the mind-body
  multi-site trials call at 52%.
The 10-14 wave was not yet live on these runs (no restart after the 17:18
UTC build), which is why "multi‐site" still delivered twice on 10-16.

Replayed the filter rule on the real keyword lists before committing: the
six target rows drop; "biobank, cancer, human biospecimens", "Alcohol,
alcoholism", "palliative care", "neuroscience, software", "cancer,
experimental therapeutics", "alcohol use disorder, alcoholism", "diagnosis"
all keep an anchor. 19 tests pass.

Noted, not built: "Limited Competition:" titles (NCI NCTN Biospecimen
Banks, 10 rows) are not caught by the sole-source ineligible pattern; the
Simons scraper re-found the Scientific Software Research Faculty Award
under a reworded title and re-delivered it to the same three faculty the
next day (title-keyed dedupe).

### 2026-10-14 — Fourth wave of context terms (10-11..10-14 review)
**Status:** live
**Commit:** `9ef97d9`
**Change:** `context_dependent_terms` += 8 entries (5 terms with spelling
variants): next-generation / next generation, health security, spectrum
disorders, multi-site / multi site / multisite, documentation. No thresholds
moved. 151 terms total.

**Why:** 10-11..10-13 brought zero new Grants.gov postings (holiday lull);
the 10-13 weekly re-matched 22 grants into 161 rows and the 10-14 daily
delivered 17 on two NIH calls. Reconciled against the audit log: 107 unique
faculty = 91 digests sent + 11 not enrolled + 1 opt-out + 4 roster rows with
no email. Of the 62 keyword-only rows across both reports, four rested only
on method/setting words:
- "next-generation" alone put a movement-disorders neurologist on the
  malaria vaccine R61/R33 at 62%.
- "health security, public health" put an HIV researcher on the same call
  at 54% ("public health" was already listed; the partner was not).
- "spectrum disorders" matched a sub-phrase of "fetal alcohol spectrum
  disorders" and put a psychiatrist on CIFASD at 62%.
- "multi‐site" alone put a radiation physicist on the HIV implementation-
  science R61/R33 at 56%. The source spells it with a U+2010 hyphen, which
  `normalize()` turns into a space, hence the three spellings.
- "documentation, metadata" (SenNet DCIC, 60%) keeps delivering: "metadata"
  is the real topic for the IGS bioinformaticians (Giglio, Schriml, White,
  Mahurkar) and stays unlisted. Only the generic partner was added.

Replayed the filter rule on the real keyword lists before committing: the
four target rows drop; "protection, vaccines", "malaria, public health",
"fetal alcohol spectrum disorders", "generation vaccines", "data
coordination, metadata, outreach" all keep an anchor. 19 tests pass.

Pairs like "impact, pain", "activities, genomic", "genome, structure" were
left alone on purpose: one listed word plus one topic word is the design,
and those rows sit at 51-59%.

The weekly re-match also dropped two stored grants from 10-10 — "Systematic
Characterization of Genomic Variation" (5 rows on "cellular, molecular" /
"cell, function" / "phenotype, the effects") and NSF Materials Innovation
Platforms — exactly what the 10-11 wave was meant to do.

### 2026-10-11 — Third wave of context terms (10-03..10-11 week review)
**Status:** live
**Commit:** `228e6c5`
**Change:** `context_dependent_terms` += 35 entries (incl. plural/phrase
variants): qualitative, stakeholder(s), sustainability, attitudes,
improvements, the intersection, phase i, public health, national institutes
(+ "the national institutes", "institutes of health", "national institutes
of health"), cell(s), cellular, molecular, association, phenotype(s),
effects / the effects, outcome(s), outcome measures, interdisciplinary,
computational modeling/modelling, variety, pilot project(s), utilization,
serve, disorders, substance. No thresholds moved.

**Why:** 214 rows delivered 10-03..10-10; about 25 rested only on these.
- HEAL IMPOWR, two announcements with one title (RFA-DA-28-011/-012), 59
  rows on 10-07. Top of each list right (Bergeria, Dunn, Weintraub,
  Kleykamp). Tail: one row at 60% on "institutes of health, national
  institutes, the national institutes" (the funder's own name as keywords),
  six at 51-57% on "qualitative" / "stakeholders" / "sustainability" /
  "attitudes" paired with "public health" or "pain management".
- Four genomics/senescence calls on 10-10: "computational modeling" alone
  carried five rows at 51% ("computational" and "modeling" were listed
  separately since 08-22; the phrase survived as its own keyword); "cell,
  function", "cellular, molecular", "phenotype, the effects", "association,
  impact" carried six more.
- "pilot projects, utilization" (Human Virome R03), "Interdisciplinary,
  simulation" (NSF Materials Innovation Platforms), "outcome measures" /
  "outcome -" (NIAMS P30), "disorders, substance" (NExUS).
Checked against the week's good rows: "opioid use disorder, public health",
"chronic pain, qualitative", "metadata, senescence", "craving, neurons",
"genome wide association, gwas", "carcinogens", "school safety, violence"
all keep a specific anchor and still deliver.

**Context for the week (no change needed):** the 10-06 weekly was the first
re-matched roundup — replay would have sent 67 rows / 15 grants, it sent
56 / 9, removing exactly the 10-01/10-02 junk (three NIJ forensic calls,
SMART scholarship, USDA SBIR) plus the marine-mammal fallback row;
`rematch_error` empty. The corroboration gate with NIJ gated 64 keyword-only
rows across ten DOJ calls 10-08..10-10 and let no keyword-only DOJ row
through. CHAMP carcinogen monographs drew 19 semantic rows to cancer
biologists (literature-based hazard assessment; only the two "carcinogens"
rows fit) — left alone, rare call type.

**Expected effect:** `context_filtered` up by ~25 on a comparable week;
`kw` (keyword-only deliveries) down by the same; no change to `both` or
`sem`.
**Outcome:** *(fill in — next HEAL/genomics-style batch)*
**Verdict:** too early

### 2026-10-02 — USDA-NIFA blocked (allow-list override); tech-transfer words in the context filter
**Status:** live
**Commit:** `73a81a6`
**Change:** (a) `src/matcher.py`: new `_AGENCY_ALLOW_OVERRIDES` — "national
institute of food and agriculture" and "national institute of standards and
technology" — checked BEFORE the agency allow-list in both the relevance
filter and the weekly re-filter; "food and agriculture" / "nifa" also added
to `_AGENCY_BLOCK`. (b) `context_dependent_terms` += universities,
university, transfer, technology transfer, private sector, commercialization.
**Why:** the 10-02 run delivered USDA-NIFA "SBIR/STTR Phase II" to 3 faculty
on "Technology, universities", "transfer, universities", "private sector".
Adding NIFA to the block-list alone did nothing: the allow-list contains the
generic term "national institute" (meant for NIH institutes) and is consulted
first, so NIFA was being accepted as a trusted agency. Found while verifying
the block-list change rather than assuming it worked. NIJ is deliberately not
overridden — it funds research; the corroboration gate handles it.
**Expected effect:** every NIFA call lands in `skipped_grants.irrelevant`
with reason "blocked agency term: 'national institute of food and
agriculture'". SBIR/STTR calls from NIH stay eligible (STTR needs a research-
institution partner; the 09-25 topic-less guard demotes semantic rows there).
**Outcome:** *(fill in — next NIFA posting)*
**Verdict:** too early

### 2026-10-01 — NIJ back in the corroboration gate; second wave of context terms; student scholarships ineligible
**Status:** live
**Commit:** `3279b66`
**Change:** three config edits from the 10-01 diagnostic review.
(a) `corroboration_required_agencies` += "national institute of justice"
(reverses the 09-23 removal). (b) `context_dependent_terms` += 22 words:
experience(s), efficiency, impact, cost effective / cost-effective / cost
effectiveness, algorithm(s), software, standards, standards development,
civilian, construction, infrastructure, employment, undergraduate, function,
species, experimental validation, molecular mechanism(s). (c)
`ineligible_grant_patterns` += whole-word `scholarship(s)` (student
scholarship programs).

**Why:** 21 of the 40 rows delivered on 10-01 were wrong, in three groups.
- NIJ: four calls. Three were forensic/standards work — firearm 3D
  identification algorithms (4 rows: "algorithms, cost effective",
  "efficiency, impact"), gunshot-residue spectroscopy (1 row: "cost
  effective"), the ISO/IEC biometrics secretariat (1 row: "software,
  standards") — six keyword-only rows, zero semantic support. The one
  research call (Novel Psychoactive Substances) delivered 13 rows to the
  opioid group with semantic support on every row, so the gate would have
  removed the six junk rows and none of the good ones. The 09-23 removal
  rested on a single keyword-only Good match (Connors, ABCD, 99%); that case
  is the accepted price.
- BRAIN Initiative invasive neural recording: 5 of 7 rows on "experiences,
  opportunities" (×3) and "function, species" (×2, two microbiome
  researchers). Only the two "neurons" rows with semantic agreement belong.
- DoD SMART Scholarship for Service: 4 rows on "civilian, construction",
  "infrastructure, technology", "students, undergraduate", "employment,
  engineering". A student scholarship; no faculty PI. Nothing in the
  ineligibility list covered scholarships (dissertation/F-series/K32 only).
- NIMH Treatable Traits: top two rows at 92% and 90% on "experimental
  validation, in vitro" and "molecular mechanisms, therapeutic targets" —
  method words. "therapeutic targets" and "firearm" deliberately left as
  valid anchors.

**Expected effect:** on NIJ calls, keyword-only rows vanish and
`corroboration_gated` counts them; `context_filtered` rises by roughly the
11 rows above on a comparable day; any scholarship call lands in
`skipped_grants.ineligible`. The psychoactive-substance style of NIJ call is
unaffected (all `both`/`semantic`).

**Outcome:** *(fill in — next NIJ batch; next BRAIN Initiative call)*
**Verdict:** too early

### 2026-09-30 — Block Fish and Wildlife Service; reject marine-mammal titles
**Status:** live
**Commit:** `8b0bc03`
**Change:** `_AGENCY_BLOCK` gains "fish and wildlife"; `_NONBIO_TITLE_TERMS`
gains "marine mammal" (unconditional, so an NIH-funded marine-mammal call is
rejected too — out of scope for a medical school either way).
**Why:** the 09-30 daily delivered FWS "Prescott Marine Mammal Rescue and
Response Grant Program" to one Medicine faculty at 53% on the keyword "marine
mammals". Its NOAA twin was skipped on 09-24 by the "noaa" block term; FWS had
no block term, and the text (treatment of stranded animals, disease) clears
the vocabulary scan.
**Expected effect:** every FWS call lands in `skipped_grants.irrelevant`.
**Outcome:** *(fill in — next FWS or marine-mammal posting)*
**Verdict:** too early

### 2026-09-30 — Weekly roundup re-matched under today's rules (was a replay)
**Status:** live
**Commit:** `7de4a1c`
**Change:** the Tuesday roundup is no longer a replay of `match_results.json`.
(a) `src/grant_store.py`: every grant the daily fetch returns is kept with its
FULL text in `data/recent_grants.json` for 14 days. (b) `matcher.build_weekly_roundup`:
grants in the 7-day window with stored text are re-matched with
`find_matches(persist=False)` — same code path as the daily run, current
config, current roster, current feedback verdicts — and their stored rows are
discarded, including when the re-match now matches nobody. (c) Stored rows for
grants without stored text (the first week after deploy, or a store gap) go
through `matcher.refilter_stored_results`: non-bio title terms and the agency
block-list, UMB-ineligibility patterns, feedback suppression, the DOJ
corroboration gate, the context filter on keyword-only rows, and the
generic-evidence guard on semantic-only rows. Scores are not recomputed there,
and the vocabulary test is deliberately NOT re-applied (stored rows carry a
500-char synopsis). (d) `main._weekly_roundup` wraps it for the scheduler, the
manual `--send-digest` / `--send-personalized` paths, the dry run and the
dashboard send, falling back to the old replay only if the rebuild itself
raises — and saying so. (e) The diagnostic JSON on weekly days carries a
`weekly_roundup` block: stored vs re-matched vs fallback counts, rows dropped
by which gate, and the grants the re-match dropped entirely.

**Why:** most faculty only read the weekly, and it could not see any fix made
after a row was recorded. The 2026-09-29 weekly led with "BJA FY 2026 National
Center for Veterans Justice", 40 rows at 79%, recorded on 09-22 hours before
the DOJ corroboration gate went live; the gate would have dropped every row.
The same digest re-sent the 09-26 astronomy and boilerplate rows that the
09-28 fixes had already addressed. A mid-week 👎 had the same problem:
suppression lives in the matcher, and the replay never ran it.

**Expected effect:** on weekly days, `weekly_roundup.stored_rows` (what the
replay would have sent) exceeds `final_rows` whenever a fix shipped during the
week; `fallback_grants_before` shrinks to 0 once the store covers a full
window (first fully re-matched weekly: 2026-10-13; 2026-10-06 is re-matched
from deploy day onward, re-filtered before). Daily digests are unchanged.
Tuesday runs take about a minute longer (≈100 grants × 1307 people, faculty
embeddings cached). `match_results.json` and `run_stats.json` are untouched by
the re-match, so dashboard counts do not double.

**Outcome:** *(fill in — compare `weekly_roundup` in the 10-06 and 10-13
diagnostics against the Weekly workbooks and the stored week)*
Supporting evidence from the 30Sept2026 feedback export, same day: four
faculty rejected BJA rows from the 09-29 weekly (Veterans Justice ×2,
Veterans Treatment Court, Adult Treatment Court) — every one a 09-22 pre-gate
row the replay re-sent; one of them had already rejected the same row from
the 09-22 daily. That is the failure this change removes.
**Verdict:** too early

### 2026-09-28 — Astronomy title terms; boilerplate words added to the context filter
**Status:** live
**Commit:** `b94dacc`
**Change:** two vocabulary additions, no threshold moved.
(a) `_NONBIO_TITLE_TERMS` in `src/matcher.py` gains astronomical, astronomy,
astrophysics, astrophysical, telescope — an unconditional title reject.
(b) `matching.context_dependent_terms` gains 18 funding-announcement words:
investigator(s), principal investigator(s), important considerations,
considerations, major, application(s), preliminary, findings, translation,
activities, factors, validation, design, therapeutic(s). A keyword match
whose every term is on that list is dropped (existing Theme 3 rule).

**Why:** the 09-26 digest.
- NSF "Astronomical Sciences Technology and Instrumentation (ATI)" reached
  4 faculty at 50-57%. Re-running the relevance filter on the page text
  locally shows it passed the biomedical vocabulary scan on "imaging
  detectors" and "Major Research Instrumentation (MRI)" — one hit is enough
  for a non-allow-listed agency. Its sibling "Astro-Core" was skipped only
  because its text lacked those two words. The title term is the cheap,
  exact fix; qualifying bare "imaging"/"MRI" (as "screening" was on 08-07)
  is the durable one and is deferred until a second non-astronomy case shows
  which qualifier is right.
- The same 4 rows, plus 4 on NEI "Translational Research Program for
  Therapeutics" (R61/R33) and 3 on the Pancreatic Cancer Detection
  Consortium calls, were anchored on boilerplate: "investigators, technology",
  "principal investigators", "important considerations", "major, risk",
  "therapeutic, therapeutics", "applications, preliminary", "findings,
  translation", "drug, translation", "activities, factors", "cancer,
  validation", "cancer, design". None of the four NEI recipients works in
  vision. "technology" and "risk" were already context terms; the context
  filter only fires when every matched term is listed, so each pair survived
  on its unlisted partner. Checked `seed_data/eval_app_keywords.json`: none of
  these words came from the 09-23 self-reported import — they are scraped or
  publication-derived.
- Not touched: "drug" and "cancer". Both are real topics for some faculty;
  once their boilerplate partner is filtered they become single-keyword
  matches (×0.85) and should fall under the 50% floor on off-topic calls.

**Expected effect:** `skipped` gains any astronomy call; `context_filtered`
rises by roughly the 11 rows above on a comparable day; `kw` (keyword-only
deliveries) falls by the same. No change to `sem` or to genuine multi-term
matches (a match keeps flowing as soon as one non-listed term fires).

**Outcome:** *(fill in — watch the first NIH "Translational ... Therapeutics"
or NSF instrumentation call after deploy)*
2026-09-30: the Surgery faculty member matched to the NEI call on
"applications, preliminary" rated it Not relevant in the 30Sept2026 feedback
export — the row this entry was written about. The 09-30 daily already shows
the context filter dropping "applications" and "activities" on a later call.
**Verdict:** too early

### 2026-09-25 — Generic-evidence guard on semantic-only matches
**Status:** live
**Commit:** `2421151`
**Change:** new `matching.semantic_generic_guard`, two rules. (a) After the
"≈ term" evidence is generated for a delivered semantic-only match, if every
evidence term is in `generic_terms` (or is an erratum/correction title), the
match is guarded. (b) If the grant itself matches `topicless_grant_patterns`
(G13 scholarly works, R13/U13 conference grants, supplements, loan repayment,
SBIR/STTR), every semantic-only match on it is guarded. Guarded = confidence
× `demote_multiplier` (0.4), dropped when that falls under
`min_semantic_confidence`. Keyword and `both` matches are untouched.
Recorded as `semantic_generic_guarded` (per grant, with the evidence) and in
the summary.

**Why:** the 09-22 semantic-scale fix reopened the channel — 18 semantic-only
deliveries on 09-25 after weeks of 0-1 — and the first day showed both edges
of it. The good edge: HIV implementation science to Claassen, Riedel, Tepper,
Lavoie, Kattakuzhy; diagnostics to Morgan on "diagnostic stewardship". The bad
edge: the NLM G13 "Scholarly Works in Biomedicine and Health" award — a grant
for writing books, with no topic — drew 7 faculty at 50-62% on evidence such
as "biomedical research", "clinical trials as topic", "medical education",
"national institutes of health (u.s.)", plus one on the title of an erratum.
Nothing in the score separates those from the HIV rows (50-70%), but the
evidence does: the HIV rows are explained by "HIV implementation science",
"hiv care", "HIV prevention"; the G13 rows by words that describe every
faculty member at a medical school.

Same shape as the concept guard: judge the semantic match by whether the
faculty text shows something specific, not by its cosine. Applied only where
the evidence exists (delivered rows), so it costs no extra embedding calls.

**Measured before choosing the rules:** the evidence rule alone caught 1 of
the 7 G13 rows (Keller: "clinical trials as topic, fellowships and
scholarships, clinical trial endpoints"). The other six carried genuinely
specific terms — "pharmacogenomics", "metagenomics", "therapeutic alliance" —
that describe the person perfectly and the award not at all, because the
award has no topic. So the second rule keys on the mechanism, not the
evidence; without it the guard would have been cosmetic.

**Replayed on 09-25:** 7 of 7 G13 rows guarded (1 by evidence, 6 by
mechanism); 0 of the 18 other semantic-only rows. Delivered would have been
25 instead of 32.

**Expected effect:** semantic-only deliveries on topic-less mechanisms
(G13, training/fellowship program announcements, institutional awards) fall to
zero; topical semantic deliveries unchanged. Watch `semantic_generic_guarded`
for any grant where it fires on more than a handful — that is the signal a
term in the list is too broad.

**Outcome:** *pending.*
**Verdict:** too early

### 2026-09-23 — Faculty feedback enters matching; self-reported keywords count more
**Status:** live
**Commit:** `ac61e8e` (with `7aa4b3f`)
**Change:** three things, all sourced from what faculty tell us directly.

1. **Feedback suppression.** New store `seed_data/feedback_verdicts.json`
   (imported from the Form export by `src/feedback_store.py`). A `self`
   "Not relevant" on a (person, grant) pair drops that pair — and the same
   call re-posted under the same title — from every future run, before any
   scoring. Recorded as `feedback_suppressed`. A footer opt-out click makes
   the personalised fan-out skip that person even while still enrolled, with a
   loud log line so the enrolment gets cleaned up.
2. **Per-person keyword weights from feedback.** The keywords that anchored a
   rejected keyword/`both` match are multiplied by
   `feedback.rejected_keyword_multiplier` (0.5) for that person only; a "Good
   match" multiplies by 1.2. Implemented as a `kw_weights` map passed into
   `_compute_confidence` per faculty member — nobody without a verdict changes.
   Only the faculty member's own verdicts apply; admin ratings from the shared
   digest (`rater=digest`) are stored but not used
   (`feedback.use_third_party_verdicts: false`).
3. **Self-reported keywords.** `matching.self_reported_keyword_multiplier: 1.25`
   on the IDF weight of any keyword in the person's `Faculty Self-Reported`
   bucket, through the same map. And a new research tier `self` (Eval App
   keywords, no external footprint) with `research_evidence.self_reported_multiplier: 1.0`
   instead of the `none` tier's 0.80 — that penalty was about thin evidence, and
   a faculty member's own description of their work is not thin. The
   major-mechanism and PI-track-record gates still treat `self` like `none`:
   those are about PI credibility, not topic.

**Why:** before this, neither source was prioritised. Feedback reached only a
spreadsheet a human reads; the September 22 verdicts changed matching only
because a person turned them into a rule. Lucksted's "juvenile justice is not
for me" is a fact about her, not about the vocabulary, and item 2 is how that
fact now lands without a config edit. Self-reported keywords were merged (at
the front, so they survive the embedding cap) but scored like any scraped
term, and a person with only self-reported keywords was classed "no research
footprint" and multiplied by 0.80 — the source we trust most was, in that one
path, penalised.

**Evidence at the time:** 12 Form responses (6 `self`, 6 `digest`; see the
entry above). Store after import: 6 applied verdicts (5 not relevant, 1 good),
keyword weights for 5 faculty.

**Expected effect:** the five rejected pairs never recur; those five people
score lower on the same vocabulary elsewhere and Connors scores higher on
adolescent-brain terms. Faculty with self-reported keywords move up modestly
on calls that hit those terms. `keyword_only` at 90+ should not rise.

**#4 — deliberately NOT done: tuning global thresholds from feedback.** Six
real verdicts is enough to act on per-person facts, nowhere near enough to
move a floor or a multiplier for 1,300 people. Check back once there are a few
dozen verdicts per match type; the store's `counts` in the diagnostic
(`feedback_verdicts_applied`) says when that is.

**Outcome:** *pending.*
**Verdict:** too early

### 2026-09-23 — First faculty feedback: NIJ out of the gate, two vocabulary items
**Status:** live
**Commit:** `7485c80`
**Change:** `corroboration_required_agencies` drops `national institute of
justice` (BJA, OJJDP, OVC, OVW, COPS and "department of justice" stay).
`context_dependent_terms` += `real-world effectiveness`, `real world
effectiveness`, `farmers`, `farmer`, `ranchers`.

**Why:** the first feedback-form export (12 rows to 2026-09-23). Six are real
`self` verdicts from the 09-22 personalised digests; the other six were placed
from the shared admin digest (one says "test") and are third-party reads.

```
Polster      BJA Veterans Justice        59  keyword   Not relevant
Faw          BJA Veterans Justice        99  keyword   Not relevant
Mayer        BJA Veterans Justice        99  keyword   Not relevant  "I'm doing MRI research"
Lucksted     OJJDP Juvenile Drug Court   50  keyword   Not relevant  "no track record re juvenile justice"
Fitzpatrick  NIH rapid-acting psychotrop 62  keyword   Not relevant  "I don't work on psychotropic drugs"
Connors      NIJ Adolescent Brain (ABCD) 99  keyword   Good match
```

Four of the five complaints are the BJA/OJJDP flood the 09-22 gate was built
for, and the two 99% rows are the nested "brain / brain injury / traumatic
brain / traumatic brain injury" set the same day's collapse fix counts once.
The gate as shipped would also have removed the single confirmed good match,
because NIJ was on the list. NIJ funds research (it is DOJ's research arm);
the 09-18 NIJ call had `both` on half its deliveries. Removed.

Fitzpatrick matched on the lone phrase "Real-world effectiveness" — a study
design, not a topic; "effectiveness" alone was already a stop word but the
hyphenated phrase survived as its own keyword. Barry (admin-digest verdict,
09-05) matched a veteran-farmers outreach call on "agriculture, farmers";
"agriculture" was demoted on 08-22, "farmers" was not.

**Also noted, not changed:** Connors' keyword list carries "the adolescent" and
"the adolescent brain" — profile keywords are stored with a leading article.
Harmless since nested variants collapse, but the keyword cleaner is not
stripping leading stop words. Response rate 6 of 131 delivered rows (~5%).
Three 99% rows were rated and two were wrong: the top of the scale was not
separating good from bad, which is what the collapse fix targets.

**Expected effect:** NIJ calls deliver as before the gate; the two phrases stop
anchoring on their own. Nothing else moves.
**Outcome:** *pending — next feedback export.*
**Verdict:** too early

### 2026-09-22 — Scoring audit: dead stem markers, semantic scale, nested keywords
**Status:** live
**Commit:** `e8a41fe`
**Change:** three scoring defects found by the 2026-09-22 code audit, each
fixed at the mechanism rather than with a new threshold.

1. **Stem markers never matched.** `semantic_concept_guard` markers and the
   `clinical_basic_filter` term lists were compiled as `\b<term>\b`. Every
   marker written as a stem — `oncolog`, `leukem`, `metasta`, `neoplas`,
   `malignan`, `chemotherap`, `immunotherap`, and `epidemiolog` — could not
   match any real word, so the kidney-disease-vs-kidney-cancer guard shipped
   on 2026-06-26 fired only on whole-word markers (`cancer`, `carcinoma`,
   `tumour`), and an epidemiologist with no other clinical term was classed
   basic-only. Verified before the fix: "pediatric oncology program",
   "metastatic disease", "leukemia" — no hit. Concept-guard markers are now
   prefix-matched at a word start; term lists take a trailing `*` to mark a
   stem (`epidemiolog*`), plain terms stay whole-word so `rat` cannot hit
   `rate`. This is the exact failure recorded under *Don't retry these*
   ("word-boundary a stem"), reintroduced in a different file.

2. **Semantic confidence was raw cosine × 100.** Keyword confidence is an IDF
   sum normalised to 0-100; semantic confidence was `sim × 100`. Sharing one
   floor of 50 therefore demanded sim ≥ 0.50 from a model whose measured
   ceiling is 0.573. The archive shows the cost:

   ```
   date     semantic candidates   kept   lost to floor
   09-01           96               5        91
   09-04          239              17       222
   09-18           78               0        78
   ```

   Cosine is now mapped linearly onto the scale: `semantic_sim_low` (0.30)
   → 0, `semantic_sim_high` (0.60) → 100, so 0.45 → 50, 0.50 → 67, 0.55 → 83.
   The same mapping feeds the `both` branch (`max(kw, sem) × 1.15`), so a
   keyword match with strong semantic agreement now scores higher than one
   with marginal agreement, which it did not before. Tune the floor, not
   these two numbers.

3. **Nested keyword variants counted as independent evidence.** A profile
   that lists "traumatic brain injury", "traumatic brain", "brain injury" and
   "brain" matched all four on a grant that mentions the phrase once, and
   each added its full IDF weight. That is how one concept reached 99%: all
   80 BJA veterans-court rows on 09-22 carried exactly this set. Scoring now
   collapses any matched keyword that appears, as whole words, inside a
   longer matched keyword. The Match keeps its full list for display; only
   the score and the single-keyword demotion see the collapsed set. On the
   09-22 TBI set the score falls from 99 to the score of "traumatic brain
   injury" alone.

**Why now:** the audit reviewer's claim was that a single rare bigram
saturates to 99%. Checked against the roster: IDF tops out at ln(1307) ≈
7.2, so a lone bigram scores ≈ 57 and a trigram ≈ 79 before bonuses. The
saturation in the archive comes from overlap, not from one phrase — hence
fix 3 instead of a per-keyword cap.

**Expected effect:**
- `semantic_only` in the daily summary stops sitting at 0-1; the
  `semantic_lost_to_floor` share drops from ~95% toward half.
- Keyword-only rows at ≥ 90% (438 of 6,576 delivered rows since May) fall
  sharply, led by the TBI/brain family; genuine multi-concept matches
  ("opioid, overdose, substance use") are unchanged.
- `semantic_concept_guarded` in the summary, at 0 on every run since June,
  starts registering on oncology-flavoured grants.

**Not measured:** the `both` branch uplift. A `both` match with sim 0.50 moves
from 57 to 77 when its keyword score is lower than that. Watch the ≥ 90 band
for `both` rows over the first week.

**Outcome:** *pending — first week of diagnostics after deploy.*
**Verdict:** too early

### 2026-09-22 — Agency corroboration gate, admin vocabulary, per-faculty cap
**Status:** live
**Commit:** `5ab07f6`
**Change:** three things, all from the 09-22 diagnostic review.

1. **Agency corroboration gate.** New key
   `matching.corroboration_required_agencies` (DOJ family: BJA, OJJDP, NIJ,
   OVC, OVW, COPS, "department of justice"). On a grant whose agency matches,
   a keyword-only match is dropped; `both` and `semantic` pass. Recorded in the
   diagnostic as `corroboration_gated` (per grant) and `summary.corroboration_gated`.
2. **Grants-administration vocabulary.** `stop_words` += `training and
   technical assistance`, `technical assistance`, `multidisciplinary team(s)`.
   `context_dependent_terms` += `social worker(s)`, `challenges`,
   `opportunities`, `history`.
3. **Per-faculty per-run cap.** New key `matching.max_grants_per_faculty_per_run: 3`.
   After every grant is scored, each person keeps their top three grants for the
   run (confidence, then `both` > keyword > semantic). Recorded as
   `faculty_capped` and `summary.faculty_capped`.

**Why:** the 09-22 run delivered **131 matches**, and roughly 100 were wrong the
same way. Two Bureau of Justice Assistance veterans-court calls took 80 of them
(40 each, both hitting the per-grant cap from 53 and 71 candidates), every one
keyword-only, at 59-99%:

```
BJA National Center for Veterans Justice   246 kw hits   0 semantic   40 delivered   avg 79%
BJA Veterans Treatment Court Program       231 kw hits   1 semantic   40 delivered   avg 84%
   top anchors: traumatic brain injury (32), brain (18), veterans (8)
   departments: Anesthesiology 11, Radiology 6, Neurosurgery 3 ...
```

These are court-programme administration calls. A bench TBI neuroscientist is
not who BJA funds, but "traumatic brain injury" appears in the synopsis because
the courts screen for it. The semantic channel had already said no to every one
of these — max cosine **0.3704** and **0.4183** against the 0.40 threshold,
`above_threshold` 0 and 3 — so the keyword channel was delivering exactly the
matches the embedding channel had rejected. The same shape recurs across the
OJJDP calls the same morning (Juvenile Drug Treatment Court: 13 keyword-only
Psychiatry faculty on "substance use disorders").

The vocabulary items are the smaller leaks in the same run: one Psychiatry
faculty reached 99% on three OJJDP calls purely on `multidisciplinary teams,
training and technical assistance`; a Radiology faculty hit a child-abuse TA
call at 54% on `social workers`; two faculty hit "Advancing Global Health" at
60% on `challenges, opportunities` alone.

**Replayed against the 09-22 delivery** (from the Daily workbook, not the
matcher, so semantic scores are as they were):

```
delivered                    131
after vocabulary changes     126   (5 dropped: Lever x3, Singh, M. Lavoie)
after corroboration gate      18   (108 keyword-only DOJ rows dropped)
after per-faculty cap         18   (no one was still on >3 grants)
```

Survivors are the seven `both`/`semantic` matches on the BJA opioid call (Weintraub,
Bergeria, Dunn ...), three school-mental-health `both` matches on the STOP School
Violence call (Beason, Schaeffer, Knox), Schaeffer on the child-abuse call, and
the six Global Health / one DoW MURI rows the gate does not touch.

**Accepted cost:** one match that looks genuine is lost — Kleykamp on the BJA
COSSUP call at 99%, keyword-only on `opioid, opioids, overdose, substance use`.
The semantic channel did not corroborate her (the call's semantic candidates
were 8, and 7 other Psychiatry faculty on the same call did get `both`). The
gate is deliberately blunt: a DOJ call has to earn its matches through the
embedding channel. If feedback shows this costing real matches, the fix is to
lower the bar on DOJ calls to "keyword-only AND cosine >= 0.35", not to remove
the gate.

**Alternative rejected:** raising `min_confidence_score` or tightening the
per-grant cap. Neither separates these — the bad matches sit at 99%, above
every genuine one, because IDF scoring rewards a rare phrase regardless of who
published the call. The per-faculty cap on its own would also not have helped
on 09-22 (it trims nothing after the gate) — it is a safety net for the next
run where one broad hit repeats across a batch of related calls, which the
BJA/OJJDP release pattern makes likely.

**Deliberately left alone:**
- `traumatic brain injury`, `veterans`, `substance use` — genuine anchors on
  NIH/DoD/VA calls; the problem was the publisher, not the phrase.
- `faculty, impact, students` still delivered one Pediatrics faculty at 83% on
  the DoW MURI call even though `faculty` and `students` are context-dependent —
  `impact` is the surviving anchor. Left for now; one row.
- NIJ is in the gate list although it does fund real research (the 09-18 ABCD
  call delivered 6, 3 of them `both`). Those three survive; the keyword-only
  three would not. Watch this. *(Removed the next day — see 2026-09-23.)*

**Expected effect:** on DOJ-heavy mornings, delivered count falls by an order of
magnitude and `keyword_only` on DOJ agencies goes to zero; `both` on those
agencies unchanged. On other mornings, no change beyond the vocabulary items.
**Outcome:** *pending — first DOJ release after deploy.*
**Verdict:** too early

### 2026-09-05 — A homograph, and a scoring fix that measurement rejected
**Status:** live
**Commit:** `3150712`
**Change:** `stem` added to `context_dependent_terms` (56 entries). Bare token
only. Nothing else changed — see the second half of this entry.

**Why:** a Psychiatry researcher matched "Science, Technology, Engineering, and
Mathematics Fields" at **88%** on `engineering, stem, technology`. The first two
are already context-dependent and cannot anchor, so the match rested entirely on
`stem` — and on this roster that word overwhelmingly means something else:

```
16 faculty carry the bare token "stem" — 13 of them wrote "stem cell(s)"
   Xiaofeng Jia      Neurosurgery             Stem cell therapy
   Eli Bar           Neurosurgery             Cancer Stem Cells
   Min Jung Kim      Center for Stem Cell Bio Hematopoietic stem-progenitor cells
```

A STEM-education grant and a stem-cell biologist are two unrelated senses of the
same four letters. `stem cell`, `stem cells`, `stem cell therapy`, `cancer stem
cells`, `neural stem` and `induced pluripotent stem cells` are all separate
multi-word keywords and keep anchoring normally — verified — so no genuine
stem-cell match is lost. Exactly **one delivered match in the whole archive** is
affected: the one reported.

---

#### The change this entry does NOT make, and why

The same case exposed something structural that looked more important:
`context_dependent_terms` is a **drop rule** applied in
`_keyword_matches_for_grant`. It has no effect on `_compute_confidence`, which
sums IDF across every matched keyword regardless. So a term we have explicitly
declared too generic to justify a match **still inflates that match's score**:

```
confidence scored on all three terms : 85%   ← what shipped
confidence on the anchoring term alone: 30%
```

The gate and the scorer disagree, by 55 points. The obvious fix was to
down-weight context terms in scoring, the same shape as
`single_keyword_multiplier`.

**Measured first, and the fix would have been worse than the fault.**
Only **13% of delivered matches (496 of 3,765)** carry a context-dependent term
at all. Of those, the most generic-heavy are precisely the ones the design
intends to ALLOW — a real anchor with population modifiers attached:

```
99%  Katherine Tkaczuk    anchor: cancer      generic: early, stage
96%  Ze Wang              anchor: sleep       generic: adolescents, young
99%  Nadine Finigan-Carr  anchor: violence    generic: adults, among, youth
```

"Early stage cancer", "sleep in adolescents", "violence among youth". A
ctx-share penalty at 0.3 drops 146 matches (3.9%) and hits exactly those,
because they have the highest generic ratio. It would trade good matches to
catch one bad one whose real fault was a homograph.

So the inconsistency is real but mostly benign: in the common case the scorer is
right to count those terms, because they are modifying something genuine. Left
alone deliberately. If it is revisited, the lever should key on the *anchor's*
strength rather than the generic terms' share.

**Outcome:** *pending.*
**Verdict:** too early

### 2026-09-04 — Backfill missing faculty emails from the Eval App store
**Status:** live
**Commit:** `c1965db`
**Change:** `eval_app_keywords.resolve_emails_by_name()` builds a
{normalised name → email} index from the Eval App store, including only names
that resolve to exactly ONE address. Pass 8b uses it to fill `email` on any
active faculty member whose profile supplied none, tagging the record
`email_source: "eval_app_backfill"`. Nothing else changes; an existing email is
never overwritten.

**Why:** the 👍/👎 links for two faculty carried no email through to the form, so
their verdicts would have arrived attached to nobody. The immediate fix was a
`name:` fallback in the match record (same day), but the root cause was worth
chasing: **356 faculty and 1,637 of 6,365 delivered matches (25.7%) had a blank
email.**

**This is not a scraper defect — verified rather than assumed.** Fetching the
affected profile pages directly showed no address in any form:

```
Melissa J. Lavoie / Cassidy W. Claassen / Deborah G. Badawi /
Heather J. Ezelle / Amanda J. Driscoll
   current regex: NONE   any email: NONE   mailto: none   obfuscated: False
```

Control on faculty who DO have one confirms the Pass 2 regex works
(`Chixiang Chen → chixiang.chen@som.umaryland.edu`). Some UMSOM profiles simply
do not publish an address. No regex change would help.

**The cost was larger than the feedback problem that surfaced it.** A blank email
also excludes someone from personalised digests entirely — that fan-out indexes
by email and skips empties silently — so these 356 people could never receive
their own digest regardless of how well they matched.

**Measured recovery:** 95 of the 356 resolve uniquely from the Eval App store,
covering **537 of the 1,637 affected matches (33%)**, including the worst
offenders — Aaron David Greenblatt (44 matches), Cassidy W. Claassen (43, on the
`@ihv.umaryland.edu` institute domain), Daniel G. Maluf (29).

**Two names are deliberately NOT resolved.** "Sarah E. Woodson Smith" and
"Brian W. Jackson" each map to two addresses in the store. Attaching a verdict —
or a digest — to the wrong person is worse than leaving it blank, so ambiguous
names are excluded from the index by construction rather than resolved by a
tie-break. Verified they stay blank.

**Update, same day — a directory export closed most of the remainder.**
`src/faculty_emails.py` + `seed_data/faculty_emails.json` import a UMSOM
name/email export (1,488 rows, 1,475 unique names, 6 skipped ambiguous), and
Pass 8b now consults it alongside the eval-app index, directory winning on
conflict. Of the 258 that were still blank, **64 now resolve, covering 388
affected matches** — including Melissa J. Lavoie (72 matches), the worst single
case. The 15 department-mismatch rows were reviewed and accepted: they are the
normal UMSOM dual-affiliation pattern (Medicine vs Program in Oncology,
Emergency Medicine vs Program in Trauma), not different people.

**194 remain unresolved.** Probing by surname alone returns zero hits in that
export, so it is a subset rather than a formatting mismatch — closing the rest
needs a broader directory. Those keep the `name:` fallback.

The two ambiguous names are ambiguous in this export too and stay unresolved by
design.

**Expected effect:** ~95 faculty gain an email at the next scrape, becoming
eligible for personalised digests and producing attributable feedback.
`feedback_links.links_without_email` in the diagnostic should fall.
**Takes effect on the next scrape**, not the next restart.

**Outcome:** *pending.*
**Verdict:** too early

### 2026-09-04 — Self-reported keywords were being truncated out of the embedding
**Status:** live
**Commit:** `2064323`
**Change:** `_merge_keywords()` gains `prepend`, and Pass 8b (faculty
self-reported, from the Eval App campaign) now uses it. Their keywords go to the
FRONT of `faculty["keywords"]` instead of the end. No thresholds moved, no new
config knob.

**Why — this started as a different question.** The ask was whether
self-reported keywords and 👍/👎 feedback should get a confidence boost, on the
grounds that both come straight from the faculty member and are recent. Measuring
it first said no, and then said something better.

*The boost would not be worth it.* Across 6,365 delivered matches in the archive
(4,728 with an email recorded), 2,479 — **52%** — involve a faculty member who now
has self-reported keywords. But of those, only **5% rest wholly** on a
self-reported term and 12% partly; **84% do not touch one at all**. Scaling the
412 matches sitting in the 45–49 band by that 5% share, a ~1.10 multiplier would
move roughly **19 matches** across the entire archive. Not worth a permanent piece
of scoring complexity.

*Why reliance is so low, and what that exposed.* Self-reported keywords are high
quality but low volume — median 5 per person — against the much larger pools that
PubMed / Semantic Scholar / ClinicalTrials.gov / Europe PMC attach. Chasing that
dilution surfaced the actual fault:

- Pass 8b runs **last**, after every enrichment pass
- `_merge_keywords` **appended**: `faculty["keywords"] = existing + added`
- `embedder.faculty_to_text()` embeds only **`keywords[:40]`**

So for any faculty member already carrying 40+ enrichment keywords, their own
explicit, dated statement of what they research **never reached the semantic
vector at all** — truncated out, while machine-derived MeSH terms kept their
place. The most authoritative input was last in line and first to be dropped.

**Measured effect.** On a simulated profile with 2 UMSOM profile keywords, 55
enrichment keywords and 3 self-reported ones, against a grant squarely in the
self-reported area:

```
                self-reported inside embedded top-40    cosine vs matched grant
BEFORE (append)              0 of 3                            0.1852
AFTER  (prepend)             3 of 3                            0.3991   (+0.2138)
```

A grant that was nowhere near the 0.40 semantic threshold lands essentially on
it. Compare that with the ~19 matches the multiplier would have produced.

**Expected effect:** stronger, more current semantic vectors for the 846 faculty
with self-reported keywords (up from 349 before today's import). Keyword-channel
behaviour is unchanged — this only alters list order, and existing keywords keep
their positions, so no established list is reshuffled. Attribution in
`keywords_by_source` and dedup are unaffected, both verified.

**Takes effect on the next scrape** — the next weekly auto-rescrape, or
immediately with `FORCE_SCRAPE=true`. Embeddings regenerate when the profile text
changes, so this needs a rescrape to show up, not just a restart.

**Outcome:** *pending.*
**Verdict:** too early

**Feedback deliberately left out of scoring.** Auto-boosting a faculty member's
future confidence because they clicked 👍 is a trap while the verdict set is
n≈0 and unvalidated: it would mean tuning on a signal nobody has inspected. The
`rater=digest` verdicts in particular are third parties rating someone else's
fit and must never be fed back automatically. The comments field is the valuable
part, and its value is diagnostic rather than arithmetic — "this needs a patient
registry, I am a bench scientist" tells you to build a filter, not to nudge a
multiplier. Revisit once the floor decision has been made on real data.

### 2026-09-04 — Rarity is not specificity: geographic filler, and a single-keyword penalty
**Status:** live
**Commit:** `8027664`
**Change:** two things, one vocabulary and one structural.

*1. Vocabulary.* `stop_words` 163 → 168: `united states`, `among`, `free`,
`network`, `biology`. `context_dependent_terms` 50 → 55: `older`,
`older adults`, `young`, `young adults`, `youth` — plain gaps in the population
family that has held `adult`/`adults`/`adolescent` since June.

*2. Structural.* New `matching.single_keyword_multiplier: 0.85`, applied in
`_compute_confidence` when a match has exactly one matched keyword AND
`match_type == "keyword"`. Deliberately excludes `both`-type matches: those have
independent semantic corroboration, so the penalty targets lone *keywords*, not
lone *evidence*. Recorded in the diagnostic `params` block. 1.0 disables it.

**Why:** a reviewer flagged James E. Wiseman (Surgery) matching "Emergency
Citrus Disease Research and Extension Pre-Applications" at **67%** on the single
keyword `united states`. Two separate faults sat behind that one row.

The first is an ordinary vocabulary gap — `national` and `federal` were already
stop-worded; the country name never was. `united states` was the sole basis of
**9 delivered matches** across the archive, including the same faculty member on
"OJP FY 2026 Special Attorneys Program Round 8" at 61%.

The second is the interesting one, and it is the same failure this log has now
recorded three times (`monte carlo` 08-22, the academic terms 08-28, this).
**IDF measures how well a keyword narrows down *which* faculty to notify — it
assumes rarity is caused by specialisation.** Usually true: `glioblastoma` is
rare because few people study it. But rarity can have another cause entirely —
being an odd thing to put on a profile, which one person happened to do. The
scorer cannot distinguish the two, so `df=1` reads as "maximally distinctive":

```
"united states"     df=1 of 1293  IDF 7.16  ->  67%
"pancreatic cancer" df=3          IDF 6.07  ->  64%
```

A meaningless phrase outscoring a precise clinical one is the clearest statement
of the problem available.

**The systematic version.** Across the archive, matches resting on ONE keyword
had a **higher** median confidence (62%, n=590) than matches backed by two or
more (59%, n=3270) — exactly backwards, because a lone rare keyword earns
maximum IDF with nothing to average it down. The most frequent lone anchors mix
the legitimate (`cancer` 109, `kidney`, `spinal cord injury`) with the
meaningless (`among`, `free`, `older`, `young adults`, `network`).

**Expected effect:** the vocabulary change removes ~140 delivered matches; the
penalty removes a further 186 (4.4% of the archive's 4,267 delivered keyword
matches). 19 grants lose their entire faculty list, all of them previously
identified false positives plus "Food and Agricultural Sciences National Needs
Graduate" and "MPS Physics". Multi-keyword and `both`-type matches are
untouched — verified.

**Why 0.85 and not 0.8.** Measured: ×0.9 drops 108 of 492 singles, ×0.85 drops
185, ×0.8 drops 278. ×0.8 was tempting but takes a lone `cancer` match at 62%
below the floor while leaving `united states` at 53% — still delivered. That
asymmetry is the tell that **the penalty cannot fix this on its own**; the
vocabulary change does the real work and the penalty corrects the
over-confidence behind it. Going harder would cost good matches to catch bad
words that should not be in the vocabulary at all.

**Outcome — measured on the very next run (09-04), and it worked.**
Single-keyword matches fell from ~15% of delivered to **2 of 42**, and both
survivors are real terms (`children's mental health` 57%, `joint task force` 80%)
rather than filler. `params` confirms the multiplier was in force. Multi-keyword
and `both`-type matches were unaffected, as designed. The land-grant patterns
also caught "1890 Institution Teaching, Research, and Extension Capacity
Building" unprompted, and `insurance` (added 08-22) fired in `context_filtered`.

**And the fourth instance appeared in that same run.** `joint task force` — 80%,
the highest-confidence single-keyword match of the day, a Neurology faculty
member on a BJA immigration grant, almost certainly scraped from committee
service on their profile. Worse than `united states` in one respect: at three
tokens it earns a phrase factor of 2.2 against a cap of 13.0, so **rare AND
multi-word is the maximum-score combination the model can assign** — and neither
property says anything about topical fit. The 0.85 penalty took it from ~94% to
80%: it helped, it did not save it, which is exactly the predicted split of
labour. Added `joint task force` and `task force` to `stop_words` (170).

The single tokens `joint` and `force` were deliberately NOT stop-worded —
`joint replacement`, `joint pain`, `temporomandibular joint`, `joint
arthroplasty`, `muscle force`, `force plate` and `ground reaction force` are all
real clinical vocabulary and were verified to survive. Exactly one match in the
whole archive is affected: the one reported.

**Verdict:** worked — penalty and vocabulary both, with the vocabulary doing the
decisive work exactly as predicted.

**The general lesson, since this is now the fourth instance.** Every one of these has
the same shape: a word rare enough to earn a high score while saying nothing
about topical fit. The scorer is not broken — the vocabulary has holes, and each
hole surfaces as a confidently wrong match. The durable fix is not a smarter
score but a cleaner word list, and the diagnostic's `context_filtered` samples
are where the next hole will show up first.

### 2026-09-03 — UMSOM staff join the match pool
**Status:** live
**Commit:** `cf52657`
**Change:** a new population, not a threshold move. Manually-entered staff
profiles (`src/staff.py`, `data/staff_profiles.json`, managed from the dashboard
Subscriptions tab) are reshaped by `as_match_profiles()` into the same dict shape
`get_faculty_profiles()` returns and appended to the match pool. Their keywords
drive the keyword channel; their free-text profile becomes `evidence_titles`,
which `embedder.faculty_to_text()` folds into the embedded sentence.

**The matching decision — staff are NOT exempt from the track-record gates.**
Staff have no publication or RePORTER footprint, so `_research_tier()` puts them
in `none`: confidence ×0.8 and hard-gated off the 12 major mechanisms (R01, U01,
P01, UM1…) plus the PI-track-record mechanisms (K12, T32…). Chosen deliberately
over exempting them: a staff member is not going to PI an R01, and the gates
already encode exactly that judgement for footprint-less faculty. Verified live —
a staff member matched a "Cancer Clinical Trials Network (U01…)" call and was
correctly gated out, while a faculty member with a PubMed + RePORTER footprint
came through at 67%.

**A trap worth recording.** `_research_tier()` returns `'unknown'` for a *falsy*
`keywords_by_source`, and `'unknown'` is explicitly "never penalize" — multiplier
1.0, and the major-mechanism gate fires only on `tier == 'none'`. The obvious
`"keywords_by_source": {}` for a person with no publications would therefore have
exempted staff from both the penalty and the gate — silently doing the exact
opposite of the decision above. Staff records carry
`{"Staff profile": [...]}` instead: non-empty, but with no evidence-bearing label
from `_EVIDENCE_SOURCE_LABELS`, which is what actually lands on `'none'`.

**Expected effect:** few matches per staff member — on the order of 0–1 a week.
That is the intended consequence of keeping the gates, not a fault. `keep%` and
the faculty-facing numbers are unaffected; staff are additive.

**The real constraint on staff matching is stop-wording, not the gates.**
`_phrase_is_all_stops()` drops any phrase whose every token is a stop word, which
is correct for faculty but takes out exactly the vocabulary staff describe their
work in: `clinical trials`, `data management` and `grant writing` are all
discarded (`clinical`, `trials`, `data`, `management`, `grant`, `writing` are all
individually stop-worded). `regulatory affairs`, `IRB submissions`,
`biostatistics`, `protocol development` and `career development` survive.

This is why the profile-text field matters more for staff than the keyword list:
the semantic channel does not consult the stop-word list at all. Measured on a
topically-matched grant, a staff profile WITH text scored cosine 0.427 (above the
0.4 threshold) while one with keywords only scored 0.160. **Guidance for whoever
writes these profiles: always fill in the profile text, and prefer specific
keywords over administrative ones.** The dashboard field placeholder says so.

**Follow-up 2026-09-04:** staff shipped weekly-only; they can now choose daily or
weekly per person, so the fan-out runs from both scheduler branches filtered by
cadence. Cadence governs EMAILS ONLY — every active staff member is matched on
every run either way, and a weekly subscriber's matches accumulate until their
digest goes out. The buckets are disjoint, so nobody is emailed twice.

**Outcome:** *pending — two staff enrolled 2026-09-03, no digest sent yet.*
**Verdict:** too early

### 2026-09-01 — Disable the AHA scraper: the site now blocks us at the edge
**Status:** live
**Commit:** `6254f3d`
**Change:** config only. `external_sources.disabled_sources` 24 → 25 entries;
`aha` added, with the diagnosis and the do-not-do list inline.

**Why:** the American Heart Association put Cloudflare bot management in front
of the entire `heart.org` domain around 2026-08-19. Every host and path returns
the same 403 — `robots.txt` included, which is what rules out a page-level or
path-level cause:

```
professional.heart.org/en/research-programs   403  server=cloudflare
www.heart.org/                                403  server=cloudflare
professional.heart.org/robots.txt             403  server=cloudflare
<title>Attention Required! | Cloudflare</title>  "Sorry, you have been blocked"
```

This is a deliberate access control by the site owner, not a broken selector,
and the scraper needs no code change: the 403 is the only failure.

**The health tracker worked correctly throughout** and is worth crediting,
because it is the reason this was caught at all. `_fetch_page` raises on 403 →
`seen_links` stays empty → the source is never marked reached → `consecutive_zeros`
climbs. It crossed `likely_broken_runs: 7` on 08-28 and stood at 12 by 08-31.
The instrumentation did its job; there was simply nothing on the far end to fix.

**Explicitly rejected: every workaround.** Spoofing a browser User-Agent,
driving a headless browser through the JS challenge, and proxying are all
evasion of a control the site owner deliberately deployed, not scraper fixes.
The UA swap is called out by name in the config comment because it is a two-line
change that *looks* like a fix — the point of writing it down is that it does
not get done later by accident.

**No legitimate substitute exists.** AHA runs its applications through
ProposalCentral, but `proposalcentral.com/GrantOpportunities.asp` is a
JS-rendered marketing shell — 0 tables, 0 opportunity rows, 0 AHA links — and
`proposal_central` is already in `disabled_sources` for that same reason since
08-04. The AHA newsroom RSS fetches fine but carries no funding content.

**Expected effect:** the standing `likely_broken` alert clears, and one dead
fetch per cycle goes away. Verified in code rather than assumed: `fetch_all_sources`
skips disabled keys before `sources_tried` increments, and both the alert loop
and `per_source_health` iterate `per_source_results`, so a disabled source
leaves no stale entry behind. No effect on matching.

**Coverage cost: effectively nil.** AHA produced 8 grants across the life of the
archive and its last new one was 2026-06-18 — two months *before* the block
began. It was already a quiet source.

**Outcome:** *pending — confirm `aha` is absent from `scraper_health.health_alerts`
in the first diagnostic after the next Web App restart.*
**Verdict:** too early

**The one route that restores coverage** is asking AHA to allowlist the matcher,
by UA string or by the Azure app's egress IP. That needs a human to ask, and it
is a reasonable request for a university research-support tool making one
low-rate daily fetch. If it is ever granted, re-enable the key — no code change
required.

### 2026-08-28 — Institution-restricted grants, and academic vocabulary as an anchor
**Status:** live
**Commit:** `a61c7d7`
**Change:** config only. Two independent fixes for the same 08-25/08-27 review.

*1. `matching.ineligible_grant_patterns` 23 → 27.* Four patterns covering the
land-grant / tribal-college family — `land-grant` (which also catches
"non-land-grant college of agriculture"), `tribal college` / `tribally
controlled`, `1890` / `1994 institution`, and the `NLGCA` acronym.

*2. `matching.context_dependent_terms` 36 → 50.* Fourteen academic /
institutional words: `faculty`, `faculty development`, `students`, `student`,
`teaching`, `curricula`, `curriculum`, `educational`, `technology`,
`engineering`, `instrumentation`, `strategic partnerships`, `food`, `online`.
Plus `other` to `stop_words` (163) — a profile-form artefact, not a topic.

**Why:** three USDA-NIFA capacity/equity programs reached digests that UMB
faculty **cannot apply to at all** — they are restricted by institution *type*:

- "Scholarships for Students at 1890 Institutions" (08-11, 1 match)
- "Tribal Colleges Education Equity Grants Program" (08-25, **9 faculty at
  52–98%**, top match on `engineering, faculty, students, teaching`)
- "Capacity Building Grants for Non-Land-Grant Colleges of Agriculture"
  (08-27, 1 match on `educational, other`)

`ineligible_grant_patterns` already screened the same category — it carries
`\bMSI\b|minority-serving institution|\bHBCU\b` — which is exactly why the gap
was easy to miss. Land-grant and tribal colleges are the USDA half of that
category and were simply never added.

The second fix addresses what put faculty on those grants in the first place.
It is the same structural bug as the 08-22 method-term change, in a different
vocabulary family: every person at a medical school is "faculty", has
"students", and works with "technology", so those words describe the setting,
not the science. Two of them, `technology` and `educational`, are the singular
forms of `technologies` and `education` — both stop-worded since June, so the
plural/singular split was already an inconsistency. The 08-27 run showed the
family surviving after the method terms were neutralised: on "Annual Program
Statement", `artificial intelligence` was correctly dropped and `technology`
became the anchor instead.

**Expected effect:** four grants stop entering the pipeline entirely (they will
appear under `skipped_grants.ineligible` with the reason, not in the digest).
A small further fall in keyword-only volume. No effect on the semantic channel;
`min_semantic_confidence` still 50.

**Validated before shipping.**
*Eligibility* — the four patterns were run against all **1,276 distinct grant
titles** in the diagnostic archive. Four hits, all correct, none already caught
by an existing pattern, zero false positives. (It also picks up "Tribal Colleges
Extension Program – Capacity Applications", which had not yet reached a digest.)
*Keyword terms* — replayed against every delivered match still live under the
current config: **17 additional rows drop**. Three grants lose their whole list
(Tribal Colleges 9/9, Non-Land-Grant Colleges 1/1, and the 08-20 CMMT remnant
1/1); the rest is 2/7 off the USDA CYFAR call, 2/4 off "Annual Program
Statement", and 1 row off each of two DoW Epilepsy runs of 22.

**A measurement trap worth recording.** Replaying the *current* config against
*old* workbooks overstates the damage badly — the May/June workbooks are full of
matches that later config changes already removed, so they show up as "would
drop" when they are long gone. It read as 407 rows (9.9%) until the replay was
re-based to count only rows still live under the config as it stands. Always
measure the increment, not the total.

**Outcome:** *pending — first run after the next Web App restart.*
**Verdict:** too early

**Observed but not changed.** Generic research-*process* terms are the same bug
again: on 08-27 the spina bifida call delivered its top match at 88% on
`data collection, long term`. Adding `data collection` / `long term` would drop
only 2 rows across the whole archive — too thin to justify on its own. Revisit
if it recurs.

### 2026-08-22 — Generic method terms can no longer anchor a keyword match
**Status:** live
**Commit:** `a48a6b4`
**Change:** config only, no code and no thresholds moved.
`matching.context_dependent_terms` 12 → 36 entries; the 24 additions are all
method / measurement / domain-agnostic words, in four groups:

| group | terms |
|---|---|
| computational & statistical method | `machine`, `machine learning`, `deep learning`, `artificial intelligence`, `simulation`, `simulations`, `modeling`, `monte carlo`, `molecular dynamics`, `statistical`, `statistics`, `prediction`, `computational` |
| physical-science measurement / generic constructs | `temperature`, `chemistry`, `structure`, `evolution` |
| environmental & agricultural | `ecology`, `spatial ecology`, `agriculture`, `agricultural` |
| economic & administrative | `insurance`, `marketing`, `risk reduction` |

Separately `special emphasis` was added to `matching.stop_words` (162 entries) —
it is funding-announcement boilerplate, never a research topic, so it should not
merely fail to anchor a match, it should never match at all.

**Why:** the 08-11..08-22 diagnostic review. 322 of 402 delivered matches (80%)
in that window were keyword-only, and the keyword channel was spending that
volume on grants outside biomedicine entirely — at *higher* confidence than it
gave the genuinely relevant ones. Three from the 08-22 workbook:

- **Condensed Matter and Materials Theory** (NSF physics) — 156 keyword hits,
  11 faculty delivered at 50–69%. Top match 69% on `machine, machine learning,
  statistical`; others on `monte carlo`, `molecular dynamics`, `chemistry,
  machine learning, temperature`.
- **Spatial Ecology and Chronic Wasting Disease Dynamics of Wild Deer** — two
  Psychiatry faculty, one at **90%** on `ecology, spatial ecology`.
- **Agriculture Risk Management Education** (USDA) — two Surgery faculty at
  **87%** on `insurance, risk reduction`, one at 66% on `special emphasis`, one
  at 65% on `agriculture, marketing`.

Meanwhile the same run gave 1 delivered match to SCORCH (opioid/HIV, 27
candidates) and 1 to Translational Maternal & Pediatric Pharmacology (39
candidates). The digest was rewarding topical distance.

Two existing mechanisms could not catch these. `max_kw_prevalence_pct: 0.08`
only suppresses terms held by >8% of the roster, and `monte carlo` is *rare*
among faculty while being generic across domains — rarity and specificity have
come apart. And the June phrase-scoring change actively **rewards** them:
`machine learning` and `monte carlo` are multi-word phrases, so they collect the
phrase bonus. That is why a physics grant outscored a muscular-dystrophy one.

Every term added was observed anchoring a delivered match on an off-topic grant
in that window. None were added speculatively.

**Expected effect:** `context_filtered` in the diagnostic rises sharply (it was
59 on 08-22). Delivered keyword-only volume falls a few percent. Grants whose
entire faculty list rested on method words disappear from the digest — a grant
with zero surviving matches is not emailed. `keep%` falls slightly. **No effect
on the semantic channel** — the context filter runs on keyword matches only,
and `min_semantic_confidence` was deliberately left at 50 pending 👍/👎 data.

**Validated by replay before shipping.** The workbooks record every delivered
match with its full matched-keyword list, so the filter was replayed against
them using the shipped config. Across all Jun–Aug workbooks, **141 of 3,842
delivered rows (3.7%) drop**, and 8 grants lose their entire faculty list:

```
2026-06-06..10  -6 each  Risk Assessment: Conducting Prison Security Audits
2026-08-22      -2       Spatial Ecology / Chronic Wasting Disease (deer)
2026-08-22      -4       Agriculture Risk Management Education
2026-08-22     -11       Condensed Matter and Materials Theory (CMMT)
```

All eight are false positives, including one the review had not spotted — a
prison-security-audit call delivered five days running in June on `risk` +
`risk assessment`.

**Accepted cost, and the thing to watch.** Two NSF calls that *are* about
computational biology lose faculty whose only overlap was AI vocabulary:
"Emerging Mathematics in Biology" (08-18) drops 16 of 27, "Bioinnovation and
Infrastructure" (08-15) drops 12 of 24. Both grants survive with 11–12 faculty.
This is the known failure mode of the rule: when the method *is* the topic, a
method-only match can be legitimate. It is accepted for now because those
dropped rows were a single cluster of faculty sharing one identical keyword pair
at one identical confidence — low discriminative value — and because the
diagnostic audits every drop under `context_filtered` with samples, so the cost
is visible next run rather than silent. If AI-in-medicine grants start arriving
empty, the fix is a per-grant exemption (method terms anchor when the grant
title itself carries the method), not deleting the terms.

**Outcome:** live and firing, confirmed 08-27. The Web App was restarted after
the 08-25 run. 08-25 and 08-26 were silent on it — `nsf_funding` returned no new
grants, so nothing with method-word matches entered the pipeline, and the only
`context_filtered` drops were on `children` from the original June set. 08-27
gave the first real test and both new families fired:

```
Annual Program Statement                       48 dropped  ['artificial intelligence']
Capacity Building Grants for Non-Land-Grant     5 dropped  ['agriculture']
```

`context_filtered` was 85 of 176 raw matches on that run. No CMMT-class grant
has appeared since 08-22 to test directly, so the "grant disappears entirely"
half is still unconfirmed.
**Verdict:** worked (partial evidence — one run, no CMMT-class grant yet)
**Follow-on:** the accepted cost flagged below showed up as predicted but
smaller than feared. On 08-27 `artificial intelligence` was correctly dropped
from "Annual Program Statement" and `technology` simply became the anchor
instead — which is what prompted the academic-vocabulary entry above.

---

#### Considered and rejected in the same review: raising `min_vocab_hits`

The 08-22 analysis also proposed tightening the grant-level relevance gate —
`_is_biomedically_relevant()` in `src/matcher.py` admits a grant on a **single**
biomedical vocabulary hit (`min_vocab_hits: int = 1`), which is how a
condensed-matter-theory call gets into the pipeline at all. Raising it to 2–3
was tested against the real grant text (Grants.gov `fetchOpportunity`) for 23
grants from the 08-15..08-22 digests, split into ones that should survive and
ones that should not. **It does not separate them:**

```
should DROP                                    distinct biomedical terms
  MPS Chemistry (NSF)                          1   ('imaging')
  MPS Physics (NSF)                            1   ('molecular')
  BJS State Justice Statistics                 1   ('drug')
  Logistical Support / counternarcotics        1   ('drug')
  Emerging Mathematics in Biology              3
  Chronic Wasting Disease (deer)               4   ('disease','pathogen','mortality','diagnostic')
  BJA Public Safety and Mental Health          4

should KEEP
  DoW Breast Cancer Breakthrough               1   ('cancer')
  Rural Communities Opioid Response - Eval     1   ('opioid')
  Tribal Communities Emerging Drug Threats     1   ('drug')
  SCORCH (opioid/HIV)                          2
  Multimodal AI for Type 1 Diabetes            3
```

The distributions overlap completely. A threshold of 2 would drop the DoW Breast
Cancer call and the Rural Opioid evaluation while **keeping** the deer grant and
both BJA calls. A threshold of 3 is worse. The count of biomedical words is not
the signal — *which* words is. The DROP set passes on domain-ambiguous
vocabulary (`imaging`, `molecular`, `drug`, `disease`, `pathogen`, `cellular`);
the KEEP set passes on disease and clinical anchors (`cancer`, `opioid`, `hiv`,
`diabet`, `maternal`, `trauma`). Note also that `drug` admits narcotics-
enforcement grants and `disease` admits veterinary ecology.

If the grant gate is revisited, the shape to try is a **weak-vocabulary tier** —
terms that cannot admit a grant on their own, structurally the same idea as
`context_dependent_terms` but one layer up — not a higher count. Two further
facts for whoever picks this up: `_biomedical_vocab_hits()` returns *occurrences*
rather than distinct terms, so `len(hits)` already overstates; and the gate at
`matcher.py:1199` runs **before** the 3,000-character truncation at
`matcher.py:1265`, so it judges on more text than keyword matching ever sees.

**Not done because it was not needed.** The context-term change above removes
every observed false positive on its own — those grants keep entering the
pipeline but deliver zero faculty, and a grant with zero matches is not emailed.

### 2026-08-19 — Instrument the semantic floor instead of moving it
**Status:** live
**Change:** no tuning change. Added diagnostic fields only —
`semantic_candidates`, `semantic_above_confidence`, `semantic_lost_to_floor`,
`semantic_lost_45_49` and `min_semantic_confidence` in the run summary, plus
per-grant `candidates` / `above_confidence` / `lost_to_floor` /
`lost_confidence_bands` in `semantic_score_distributions`. Also
`feedback_links.{enabled,configured,links_rendered_this_run}` at the top level.
View with `python tools/diag_trend.py <dir> --semantic`.
**Why:** the 08-17 review found the semantic channel has largely closed —
semantic share of delivered matches fell from 88–96% (late July) to 6–30%
(post-08-11), while keyword matches rose sharply. The obvious move was to lower
`min_semantic_confidence` back below the keyword floor. But that floor was
raised 42 → 50 deliberately on 08-04 for the faculty pilot, with a documented
rationale and an explicit revisit condition: *"once 👍/👎 data lands."* The
evidence to justify reversing it did not exist — the diagnostic recorded that
semantic candidates cleared the similarity threshold (45+ across 6 grants on
08-15) but never how many the floor then discarded.
**Expected effect:** none on matching. The next review can answer "how many good
semantic matches is the floor costing, and where do they sit?" from data
instead of inference.
**Outcome:** *pending — fields populate on the first run after deploy.*
**Verdict:** too early
**Note:** the semantic-share collapse is only partly attributable to the floor.
The 08-07 synopsis enrichment gave keyword matching far more text to hit, so
keyword volume rose independently — share would have shifted even with the floor
unchanged. Separating the two needs the new counters.

### 2026-08-17 — Review of the first 10 days under the 08-07 fixes
**Status:** measured, no change made
**Outcome — relevance filter (08-07):** working. Grants of the class previously
discarded now come through: "Improving The Capacity of Tribal Communities…",
Bureau of Global Health Security awards. The skip *rate* is not a clean
indicator — 43–71% post-fix vs 36–75% before, driven mostly by what gets posted.
**Outcome — detail enrichment (08-07):** working. Award ceiling was `N/A` on
every grant in every pre-fix workbook and is now populated (5 of 10 grants on
08-15); close dates likewise. The unpopulated remainder are NSF-scraper and
foundation grants with no Grants.gov opportunity id, so `fetchOpportunity`
cannot apply — a known limitation of non-Grants.gov sources, not a regression.
**Outcome — keyword volume:** rose sharply, as intended. `keyword_only` went
from 3–29/day pre-fix to 19–86/day. Semantic matching was expected to gain too;
it did not, which is what prompted the entry above.
**Verdict:** worked (both 08-07 fixes)

### 2026-08-07 — Relevance filter false negatives + Grants.gov detail fetch
**Status:** live
**Commit:** `43b051b`
**Change:** three relevance fixes — split the biomedical vocabulary into exact
and prefix-stem tiers; restrict common-English block terms (`education`, `labor`,
`commerce`, `interior`, `arts`, `humanities`) to the agency field instead of also
matching titles; add IHS to the agency allow-list. Added health-services
vocabulary. Separately, `enrich_grants_with_details()` now calls Grants.gov
`fetchOpportunity` for each new grant.
**Why:** the 08-06/08-07 diagnostic review. 18 of 24 grants on 08-07 were skipped
as irrelevant, including two IHS health-research programs dropped purely for
carrying "Education" in the title — on a day when other IHS grants matched
normally. Investigating that surfaced two deeper faults: the vocabulary regex
was `\b(...)\b`, so every truncated stem (`oncol`, `epidemiolog`, `hepat`,
`patholog`) had been **dead since it was written**; and `search2` returns no
synopsis at all, so every Grants.gov grant had been matched on its **title
alone**.
**Expected effect:** `skipped` falls. `raw` rises, possibly a lot, since semantic
matching finally has real text. Deadlines populate in emails and Excel.
**Outcome:** measured over 08-08..08-15 — see the 2026-08-17 entry. Both halves
work. Award ceiling went from never populated to routinely populated; previously
skipped tribal-health and global-health grants now come through; keyword volume
rose from 3–29/day to 19–86/day. The one surprise is that semantic matching did
not gain from the new synopsis text, which is being instrumented rather than
guessed at (2026-08-19).
**Verdict:** worked
**Validation done before merge:** replayed all 406 historically skipped-irrelevant
grants with their recorded agencies; 19 now pass (Army rare-cancer research, HRSA
nursing, IHS health programs) with no wrongly-admitted grants after qualifying
`screening` and adding plant/veterinary guards.

### 2026-08-06 — Confidence floor 45 → 50
**Status:** live
**Commit:** `686522a` (config), effective in diagnostics from 08-06
**Change:** `min_confidence_score` and `min_semantic_confidence` 45/42 → 50.
**Why:** 65% of delivered rows sat at 45–49 — the floor was admitting a large
band of marginal matches right at the threshold, ahead of the faculty pilot.
**Expected effect:** fewer delivered matches, higher average quality.
**Outcome:** with two more weeks of data the keep rate under floor 50 settled at
3–15% (08-08..08-15) against 16–44% under floor 45 (late July). The floor is
doing what it was set to do. Its cost falls disproportionately on the semantic
channel, because `min_semantic_confidence` was raised alongside it — semantic
confidence is similarity × 100 and MiniLM's observed ceiling is ~0.57, so a
floor of 50 admits only the top sliver. Whether that trade is right for the
pilot is the open question the 2026-08-19 instrumentation exists to answer.
**Verdict:** worked as designed — the open question is whether the design is
right, not whether it took effect.

### 2026-08-04 — Pilot readiness bundle
**Status:** live
**Commit:** `686522a`
**Change:** NOFO series clustering (one card per near-identical series);
`semantic_evidence()` fills the previously blank Matched Keywords cell on
semantic matches with `≈ term`; clinical-vs-basic filter switched from
report-only to live after 6 weeks' validation; three dead scrapers disabled
(alexs_lemonade, alzheimers_assoc, proposal_central — 77 consecutive empty runs);
stop-word `white` added (the "Ryan White" proper-noun leak seen 08-01).
**Why:** Jul-26..Aug-04 diagnostic review plus June reviewer feedback. The CDC
global-health-security announcements posted one-per-country were flooding inboxes
with near-duplicates.
**Expected effect:** fewer near-duplicate cards; semantic matches become
explainable rather than showing an empty evidence cell.
**Outcome:** series clustering validated pre-merge on the 9 CDC country twins vs
4 distinct controls. Inbox effect not separately measured.
**Verdict:** not measured (several changes shipped together)

### 2026-07-21 — IDF floor actually enforced
**Status:** live
**Commit:** `3b93f79`
**Change:** `min_idf_for_match >= 1.5` enforced in `_keyword_matches_for_grant`.
**Why:** the floor had been advertised in config and printed in diagnostics since
the June tuning but was **never applied** — `idf_filtered_keywords` was always
empty, and low-IDF roster-wide terms could still anchor a match.
**Expected effect:** fewer matches anchored on generic terms.
**Outcome:** not isolated — shipped with five other fixes.
**Verdict:** not measured
**Note:** a good argument for this log. A documented parameter sat inert for
roughly a month while diagnostics implied it was working.

### 2026-06-26 — Phrase-aware scoring + publication embeddings
**Status:** live
**Commit:** `2b11422`
**Change:** weight a matched keyword by meaningful-token count with a raised IDF
cap for multi-word phrases, so "kidney cancer" outscores "kidney" + "cancer"
(previously inverted); demote single-component matches; add
`min_semantic_confidence` so semantic matches clearing the threshold aren't killed
by the keyword-calibrated floor; fold PubMed/RePORTER titles into faculty
embeddings (`EMBEDDING_VERSION` 5 → 6).
**Why:** June 18 reviewer spreadsheet — matching keyed on individual keywords
rather than whole-phrase meaning, and two single-word hits outscored one precise
phrase.
**Expected effect:** precise phrase matches outrank incidental word overlap;
sparse-profile faculty become reachable semantically.
**Outcome:** one measured case recorded at the time — K. Mark rose 0.32 → 0.49
against the MMHSUD grant. No aggregate measurement.
**Verdict:** not measured

### 2026-06-23 — Track-record gate + context-keyword filter
**Status:** live
**Commits:** `7a8bd2c`, `bf504ed`
**Change:** drop a keyword match when *every* matched term is a generic
population/method word (`pediatric`, `childhood`, `risk`, …); weight matches by
external footprint (RePORTER ×1.05, publications ×1.00, self-reported-only ×0.80);
hard-gate no-footprint faculty off major mechanisms (R01/R35/U01/U54/UM1/P01/
P30/P50, DoD IIRA etc.), later extended to require nih-tier for K12/KL2/T32/T35.
**Why:** 2026-06-23 match-comment review, Themes 2 and 3 — e.g. faculty matching
a pediatric-cancer genome grant on "pediatric" + "childhood" alone.
**Expected effect:** `context_filtered` and `track_record_gated` become non-zero;
fewer implausible matches on flagship mechanisms.
**Outcome:** verified 2026-08-07 across all 69 archived runs. `context_filtered`
fired on 9 runs (peak 203 on 06-27, most recently 15 on 08-01);
`track_record_gated` fired on 11 runs (peak 22 on 06-27, most recently 3 on
08-05). Independently confirmed that the mechanism patterns match real grants:
40 of 790 archived titles trip the major-mechanism gate, 3 trip the PI gate.
**Verdict:** worked
**Note:** a 3-day sample (08-05..08-07) showed 0 for both and briefly looked like
the gates were inert. They fire only when a qualifying mechanism grant appears,
which is uncommon at 7–24 grants/day. **Don't judge a sparse gate on a few days
of low volume** — check the whole archive.

### 2026-06-17 — Relevance filter reordered; DoD sub-commands allow-listed
**Status:** live
**Commit:** `db1c996`
**Change:** agency allow-list now runs *before* the block-list; added Office of
Naval Research, Army/Walter Reed, AFRL, Defense Health Agency and similar.
**Why:** SAMHSA's "Preventing Youth Overdose: Treatment, Recovery, Education,
Awareness" was rejected by the `education` block term despite SAMHSA being
allow-listed. The ONR "Special Program Announcement" miss surfaced in the same
audit — the DoD umbrella terms don't substring into "Office of Naval Research".
**Expected effect:** allow-listed agencies stop being blocked by incidental title
words.
**Outcome:** confirmed — both named grants pass under the current filter.
**Verdict:** worked (partially — the same class of bug survived for
*non*-allow-listed agencies until 2026-08-07; see the top entry)

### 2026-06-16 — Word-boundary the filter lists
**Status:** live
**Commit:** `ee04180`
**Change:** block/allow/non-bio lists compiled to `\b`-anchored regexes instead
of plain substring checks.
**Why:** `epa` matched "DEPArtment of Housing", so every HUD/DHS grant was
rejected with `blocked agency/title term: 'epa'`. Caught by the then-new
skipped-grants audit.
**Expected effect:** short acronym terms stop misfiring.
**Outcome:** confirmed by inspection; the reason string no longer appears.
**Verdict:** worked

### 2026-06-15 — Log skipped grants in the diagnostic
**Status:** live
**Commit:** `b5e06d4`
**Change:** record every filtered/skipped grant with its reason.
**Why:** filter decisions were invisible; we could see what matched, never what
was thrown away.
**Outcome:** this single change is responsible for finding the `epa` substring
bug (06-16), the SAMHSA/ONR misses (06-17), and the whole 2026-08-07 batch.
**Verdict:** worked — highest-leverage change in the log

### 2026-05-31 / 05-28 — Confidence floor and per-grant cap raised
**Status:** live
**Commits:** `74c4329` and config
**Change:** `min_confidence` 35 → 45 (05-28); `max_matches_per_grant` 20 → 30
(05-28) → 40 (05-31). Separately, removed the ×0.85 semantic-only confidence
penalty.
**Why:** the ×0.85 penalty interacted badly with the floor — semantic-only
matches needed similarity ≥ 0.53 when observed maxima were 0.45–0.51, so
semantic-only matches **collapsed from ~100/run to 1/run on 05-28**, effectively
switching off semantic discovery.
**Expected effect:** restore the semantic channel while the raised floor holds
quality.
**Outcome:** semantic-only recovered — `sem` has run in the 1–36/day range since.
**Verdict:** worked
**Don't repeat:** stacking a multiplier *and* an absolute floor on the same score.
The floor is calibrated for keyword confidence; applying it to penalised semantic
scores silently closed the channel. This is what `min_semantic_confidence`
(2026-06-26) now exists to prevent.

### 2026-05-24 — Hybrid "both" matching fixed; per-grant cap tightened
**Status:** live
**Commit:** `3c4f387`
**Change:** compute cosine similarity for *all* faculty once per grant, so
keyword matches clearing the semantic threshold upgrade to `both` with the ×1.15
agreement boost. `max_matches_per_grant` 50 → 20. Non-biomedical title phrases
added.
**Why:** the semantic pass excluded keyword-matched faculty, so `both` was
**structurally always 0** — the agreement boost had never once fired. Broad
infrastructure grants were filling the digest with low-confidence matches (the
AI-WMD grant matched 16 faculty).
**Expected effect:** `both` becomes non-zero; fewer low-value matches per grant.
**Outcome:** confirmed — `both` has been non-zero on essentially every run since
(5 of 13 delivered matches on 08-07).
**Verdict:** worked

---

## Open questions

Things we believe are true but have not verified. Each is a candidate for a
measured experiment rather than another guess.

- ~~**Are the track-record gate and context filter firing at all?**~~
  **Resolved 2026-08-07: yes.** Both fire regularly across the 69-run archive —
  see the 2026-06-23 entry. The recent zeros were low volume, not breakage.
- ~~**Has the clinical-vs-basic filter ever fired live?**~~
  **Resolved 2026-08-17: yes** — 8 suppressions on 08-12, its first live firing.
  All gates are now confirmed working.
- **Is anyone actually collecting 👍/👎 feedback?** `feedback.form_url_template`
  is empty in `config/config.yaml`; the real value is supplied at runtime by the
  `FEEDBACK_FORM_URL` app setting in Azure, which cannot be inspected from the
  repo. If it is unset, no feedback links have ever been emailed — and the
  08-04 decision to revisit the confidence floors *"once 👍/👎 data lands"* is
  waiting on something that will never arrive. The 2026-08-19 diagnostic now
  reports `feedback_links.configured` and `links_rendered_this_run`, so the next
  run settles it. **Check this before spending more time on floor tuning.**
- **Where do the verdicts go?** The 👍/👎 links point at an external form, so the
  app never sees the responses. Any analysis of feedback-vs-match-type has to
  join the form's export against the match id
  (`email|grant#|run_date|confidence|match_type|rater`). Worth building once the
  answer to the previous question is yes.
- **Is `min_confidence = 50` right?** Chosen because 65% of rows sat at 45–49.
  Never measured against faculty feedback. The 👍/👎 data is the natural
  evidence base and is not yet being used for this.
- **Do the 5 quiet foundation sources still work?** `acs` and `aacr` have
  returned nothing new in 73 days while remaining reachable. Genuinely quiet, or
  silently parsing the wrong thing? `gold_foundation` returned 0 items on
  2026-08-07 with a rising zero counter.
- **Does synopsis enrichment (2026-08-07) change the right things?** It should
  raise `raw` and improve semantic quality. If `raw` jumps but `keep%` collapses,
  the floor needs revisiting for the new score distribution.

## Don't retry these

- **A confidence multiplier on top of the shared floor** — closed the semantic
  channel entirely on 2026-05-28. Use a channel-specific floor instead.
- **Substring matching for agency/topic filters** — `epa` inside "DEPArtment".
  Word boundaries are required (2026-06-16).
- **`\b`-terminated regex alternations containing word stems** — silently killed
  a dozen vocabulary terms for months (2026-08-07). Stems need a leading boundary
  only.
- **Blocking on common English words in titles** — `education` cost us IHS health
  research grants twice, four months apart, before the cause was properly fixed.
- **Trusting a parameter because the diagnostic prints it** — `min_idf_for_match`
  was reported for weeks while unenforced.
