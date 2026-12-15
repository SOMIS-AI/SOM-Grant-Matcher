"""
Keyword + Semantic Matching Engine
===================================
Hybrid matcher: runs fast regex keyword matching first, then a semantic
embedding pass to catch faculty whose research is relevant but whose
exact keywords don't appear in the grant text.

Match types:
  "keyword"  -- found by exact keyword regex
  "semantic" -- found by cosine similarity of embeddings
  "both"     -- found by both methods (highest confidence)

Confidence Score (0-100)
------------------------
Replaces the old raw match_score count with a calibrated 0-100 confidence
score that accounts for:

  1. IDF-weighted keyword score: keywords rare across the faculty pool carry
     far more weight than generic terms like "education" or "chronic".
     IDF(kw) = log(total_faculty / faculty_who_have_this_keyword)
     A keyword only 4 faculty have (IDF≈6.5) outweighs one 600 have (IDF≈1.5).

  2. Dynamic stop-word expansion: any keyword appearing in more than
     `max_kw_prevalence_pct` of all faculty (default 15%) is treated as a
     stop word at match time, regardless of config.yaml stop_words list.

  3. Keyword density bonus: fraction of the grant's meaningful content
     covered by matched keywords (up to +10 pts).

  4. Title match bonus: matched keywords in the grant title (+3 pts each,
     up to +15 pts total) — title terms are the strongest signal.

  5. Semantic similarity: cosine similarity (0-1) from the embedding model,
     incorporated directly for semantic/both matches.

  6. Match type multiplier:
       "both"     → max(keyword_conf, semantic_conf) × 1.15  (capped at 99)
       "keyword"  → keyword_conf
       "semantic" → semantic_conf × 0.85  (slight penalty: no keyword confirmation)

Results are merged, de-duplicated, sorted by confidence desc, and persisted.
"""

import html as _html
import json
import logging
import math
import os
import re
import sqlite3
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple, Optional

logger = logging.getLogger(__name__)

MATCHES_FILE = "data/match_results.json"
STATS_FILE   = "data/run_stats.json"

# ── Diagnostic logging paths (read from Railway env vars, fall back to defaults) ──
_LOG_DIR    = os.getenv("MATCHER_LOG_DIR",    "logs")
_DB_PATH    = os.getenv("MATCHER_DB_PATH",    "data/matcher.db")

# Run-level tracking — set at the start of find_matches(), read at save time
_run_start_time:   float = 0.0
_raw_match_count:  int   = 0      # total faculty matches BEFORE confidence filter
_faculty_count:    int   = 0      # active faculty processed this run
_last_diagnostic: dict = {}
_last_rematch_diagnostic: dict = {}   # last find_matches(persist=False) run (weekly re-match)     # diagnostic data from most recent run (read by main.py)

DEFAULT_SEMANTIC_THRESHOLD  = 0.55   # Lowered from 0.65: MiniLM-L6-v2 cosine similarities for
                                     # related biomedical content typically range 0.3–0.65.
                                     # 0.65 was at the ceiling and produced 0 semantic matches.
                                     # 0.55 should activate the semantic channel while staying
                                     # above general-domain noise (0.3–0.45).
DEFAULT_MAX_KW_PREVALENCE   = 0.08   # keywords in >8% of faculty → dynamic stop word
                                     # Lowered from 0.15: at 15% only "disease" was suppressed.
                                     # At 8%, common terms like "cancer", "clinical", "therapy"
                                     # will also be suppressed, reducing broad-grant false matches.
DEFAULT_MAX_MATCHES_PER_GRANT = 50   # Cap matches per grant — keeps email digest manageable
                                     # and prevents broad grants from matching 500+ faculty.
DEFAULT_MIN_IDF_FOR_MATCH     = 1.5  # Minimum IDF for a grant keyword to count in matching.
                                     # Terms below this are too common across faculty to be
                                     # meaningful match signals.

# ── Phrase-aware scoring defaults (2026-06-26) ────────────────────────────────
# The old scoring summed min(IDF, 5.0) over each matched keyword, which let TWO
# loose single-word hits ("kidney" + "cancer") outscore ONE precise multi-word
# concept ("kidney cancer"), because the phrase was capped at 5.0 while two words
# summed past it. These defaults reward a matched keyword by how many *meaningful*
# tokens it carries and raise the cap for phrases, so a full concept phrase wins.
# Also demotes (but keeps visible) matches that hit ONLY isolated component words
# of the grant's core title concept (e.g. a PKD researcher matching just "kidney"
# on a kidney-cancer grant). All tunable in config.yaml under matching.phrase_scoring.
DEFAULT_PHRASE_TOKEN_BONUS         = 0.6   # each extra meaningful token multiplies the keyword's
                                           # IDF weight by (1 + bonus*(n_tokens-1))
DEFAULT_PHRASE_IDF_CAP             = 5.0   # per-keyword IDF cap for a single-word match
DEFAULT_PHRASE_MULTIWORD_CAP       = 13.0  # raised cap for a multi-word phrase match (lets a
                                           # genuinely specific phrase dominate the score)
DEFAULT_COMPONENT_ONLY_MULTIPLIER  = 0.5   # demote a match whose ONLY hits are isolated single
                                           # component words of the grant's title concept

# Semantic-only matches score confidence = similarity × 100. With semantic_threshold
# at 0.40 but min_confidence_score at 45, a genuine paraphrase match scoring 0.40–0.44
# was found and then immediately filtered out (the "dead zone"). When unset in config,
# min_semantic_confidence falls back to min_confidence_score (no behaviour change).
DEFAULT_MIN_SEMANTIC_CONFIDENCE    = None
DEFAULT_SEM_SIM_LOW                = 0.30  # cosine that maps to confidence 0   (2026-09-22)
DEFAULT_SEM_SIM_HIGH               = 0.60  # cosine that maps to confidence 100 (0.45 -> 50)

# ── Administrative / procedural keyword blocklist ─────────────────────────────
# These words appear in NIH notices and grant titles but carry zero scientific
# signal. Matching on "extension", "change", "correction", "continuation" etc.
# produces massive false positives — hundreds of faculty have these as incidental
# words in their profiles. We strip these BEFORE keyword matching so they never
# contribute to a match.
_ADMIN_KEYWORD_BLOCKLIST = {
    # NIH notice / administrative terms
    "extension", "correction", "change", "continuation", "supplement",
    "revision", "existing", "competitive", "cooperative", "temporary",
    "urgent", "notice", "eligibility", "compliance", "reissuance",
    "reissue", "update", "amendment", "modification", "announcement",
    # Grant mechanism terms (not science)
    "award", "program", "agreement", "guide", "guidance", "guideline",
    "information", "instruction", "requirement", "application",
    "submission", "deadline", "receipt", "review", "accounts",
    # Generic terms that match too broadly across faculty profiles
    "independence", "pathway", "americans", "opportunity",
    "initiative", "resource", "approach", "support", "mechanism",
}

# ── NIH administrative notice title patterns ──────────────────────────────────
# Grants whose titles match these patterns are administrative updates, not actual
# funding opportunities faculty can apply to. Skip them entirely.
_ADMIN_TITLE_PREFIXES = [
    "notice of correction",
    "notice of change",
    "notice of update",
    "notice of reissuance",
    "notice of modification",
    "urgent competitive revision to existing",
    "notice of intent to publish",
    "notice regarding",
    "request for information",
]


class Match(NamedTuple):
    faculty_name:       str
    faculty_url:        str
    faculty_department: str
    faculty_email:      str
    matched_keywords:   list
    match_score:        int        # legacy raw count (kept for backwards compat)
    match_type:         str        # "keyword" | "semantic" | "both"
    similarity_score:   float      # cosine similarity (0.0 if keyword-only)
    confidence_score:   int        # NEW: 0-100 calibrated confidence
    # UMSOM staff (src/staff.py) rather than scraped faculty (2026-09-03).
    # Defaulted and placed last so every existing construction site and any
    # pickled/JSON round-trip of a Match keeps working untouched.
    is_staff:           bool = False


# -- Text normalisation -------------------------------------------------------

def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", text.lower())


# -- IDF table ----------------------------------------------------------------

def build_idf_table(faculty: list) -> dict:
    """
    Build a keyword → IDF score mapping from the full faculty pool.
    IDF(kw) = log(N / df) where df = number of faculty who have this keyword.
    Keywords appearing in > max_kw_prevalence_pct of faculty are flagged
    as dynamic stop words (IDF too low to be meaningful).
    """
    N = len(faculty)
    if N == 0:
        return {}

    df = Counter()
    for person in faculty:
        seen = set()
        for kw in (person.get("keywords") or []):
            kw_norm = normalize(kw).strip()
            if kw_norm and kw_norm not in seen:
                df[kw_norm] += 1
                seen.add(kw_norm)

    idf = {}
    for kw_norm, count in df.items():
        idf[kw_norm] = math.log(N / count)

    logger.debug(f"IDF table built: {len(idf)} unique keywords across {N} faculty")
    return idf


def get_dynamic_stop_words(idf_table: dict, faculty_count: int,
                           max_prevalence: float) -> set:
    """
    Return set of normalised keywords that appear in more than
    max_prevalence fraction of all faculty — these are too generic
    to be meaningful match signals regardless of config stop_words.
    """
    threshold_idf = math.log(1.0 / max_prevalence)   # e.g. log(1/0.15) ≈ 1.90
    dynamic_stops = {kw for kw, score in idf_table.items() if score <= threshold_idf}
    if dynamic_stops:
        logger.info(
            f"Dynamic stop words: {len(dynamic_stops)} keywords suppressed "
            f"(appear in >{max_prevalence*100:.0f}% of faculty). "
            f"Examples: {sorted(dynamic_stops)[:10]}"
        )
    return dynamic_stops


# -- Token-level stop word filter --------------------------------------------

def _phrase_is_all_stops(phrase: str, all_stops: set, min_kw_len: int) -> bool:
    """
    Return True if every meaningful token in a keyword phrase is a stop word.

    This catches multi-word phrases that contain only generic terms, e.g.:
      "community health centers"  → all tokens are stops → suppress
      "developmental disabilities"→ 'disabilities' is not a stop → keep
      "cancer immunotherapy"      → 'cancer','immunotherapy' not stops → keep

    A token is considered "meaningful" if it meets min_kw_len AND is not a stop word.
    If the phrase has zero meaningful tokens it is suppressed.
    """
    tokens = re.sub(r"[^a-z0-9 ]", " ", phrase.lower()).split()
    meaningful = [t for t in tokens if len(t) >= min_kw_len and t not in all_stops]
    return len(meaningful) == 0


# -- Confidence scoring -------------------------------------------------------

def _meaningful_tokens(kw_norm: str, stops: set, min_kw_len: int) -> list:
    """Tokens of a normalised keyword that carry signal: long enough and not a
    stop word. Used to tell a real multi-word concept ("kidney cancer") apart from
    a single content word padded with short/stop tokens ("substance use in ...")."""
    return [t for t in kw_norm.split() if len(t) >= min_kw_len and t not in stops]


def _independent_keywords(matched_keywords: list) -> list:
    """Collapse nested keyword variants into independent evidence.

    A profile often lists one concept several ways — "traumatic brain injury",
    "traumatic brain", "brain injury", "brain" — and a grant that mentions the
    phrase once matches all four. Scoring each as a separate hit let ONE
    concept sum to a saturated 99%: on 2026-09-22 all 80 BJA veterans-court
    rows carried exactly this set. Keep only keywords that are not contained,
    as whole words, inside a longer matched keyword. Order of survivors follows
    the original list so display and diagnostics are unchanged.
    """
    norm = [(kw, normalize(kw).strip()) for kw in (matched_keywords or [])]
    norm = [(kw, n) for kw, n in norm if n]
    by_len = sorted(norm, key=lambda t: -len(t[1]))
    kept_norm = []
    for _, n in by_len:
        if n in kept_norm:
            continue
        if any(re.search(r"\b" + re.escape(n) + r"\b", k) for k in kept_norm):
            continue
        kept_norm.append(n)
    seen = set()
    out = []
    for kw, n in norm:
        if n in kept_norm and n not in seen:
            out.append(kw)
            seen.add(n)
    return out


def _compute_confidence(
    matched_keywords: list,
    idf_table: dict,
    grant_text: str,
    grant_title: str,
    similarity_score: float,
    match_type: str,
    scoring_ctx: dict | None = None,
    kw_weights: Optional[dict] = None,
) -> int:
    """
    Compute a 0-100 confidence score for a single faculty-grant match.

    scoring_ctx (built once per grant in find_matches) enables phrase-aware
    scoring. When None, scoring falls back to the legacy flat min(IDF, 5.0) sum —
    used by call sites that have no keywords to weight (e.g. the semantic pass).
    Keys: stops (set), min_kw_len (int), title_tokens (set of the grant title's
    meaningful tokens), cfg (the matching.phrase_scoring config dict).
    """
    ctx        = scoring_ctx or {}
    cfg        = ctx.get("cfg") or {}
    phrase_on  = bool(cfg.get("enabled", True)) and bool(scoring_ctx)
    stops      = ctx.get("stops", set())
    min_kw_len = ctx.get("min_kw_len", 4)

    # Read off the same matching config as the rest of scoring; 1.0 = disabled.
    single_kw_mult = float(ctx.get("single_kw_mult", 1.0))

    # Nested variants of one concept are one piece of evidence (2026-09-22).
    # Applied to scoring only; the Match keeps its full keyword list for display.
    matched_keywords = _independent_keywords(matched_keywords)

    token_bonus  = cfg.get("token_bonus", DEFAULT_PHRASE_TOKEN_BONUS)
    base_cap     = cfg.get("idf_cap", DEFAULT_PHRASE_IDF_CAP)
    phrase_cap   = cfg.get("multiword_cap", DEFAULT_PHRASE_MULTIWORD_CAP)
    demote_mult  = cfg.get("component_only_multiplier", DEFAULT_COMPONENT_ONLY_MULTIPLIER)

    # ── Factor 1: IDF-weighted keyword score (phrase-aware) ───────────────────
    # Each matched keyword contributes min(IDF, cap) × phrase_factor, where the
    # phrase_factor grows with the number of meaningful tokens and a multi-word
    # phrase gets a higher IDF cap. This makes a precise concept ("kidney cancer")
    # outscore two loose single-word hits ("kidney" + "cancer"). Normalised over
    # 20.0 (a single strong word still tops out modestly; a specific phrase can
    # carry a match on its own). Legacy (no ctx): flat min(IDF, 5.0) sum.
    # Per-person keyword weights (2026-09-23): a keyword the faculty member
    # typed themselves (Eval App) counts more; one that anchored a match they
    # rejected counts less for them; one they confirmed counts more. 1.0 when
    # absent, so every other faculty scores exactly as before.
    kw_weights = kw_weights or {}
    idf_sum = 0.0
    for kw in matched_keywords:
        kw_norm = normalize(kw).strip()
        idf     = idf_table.get(kw_norm, 1.0)
        weight  = float(kw_weights.get(kw_norm, 1.0))
        if phrase_on:
            n_tok  = max(len(_meaningful_tokens(kw_norm, stops, min_kw_len)), 1)
            cap    = phrase_cap if n_tok >= 2 else base_cap
            factor = 1.0 + token_bonus * (n_tok - 1)
            idf_sum += min(idf, cap) * factor * weight
        else:
            idf_sum += min(idf, base_cap) * weight
    kw_confidence = min(idf_sum / 20.0, 1.0)

    # ── Factor 2: Title match bonus ───────────────────────────────────────────
    title_matches = sum(
        1 for kw in matched_keywords
        if re.search(r"\b" + re.escape(normalize(kw).strip()) + r"\b", grant_title)
    )
    title_bonus = min(title_matches * 0.05, 0.15)   # up to +15 pts

    # ── Factor 3: Keyword density bonus ──────────────────────────────────────
    # What fraction of the grant text's "meaningful" chars do matched keywords cover?
    matched_chars = sum(len(kw) for kw in matched_keywords)
    grant_len = max(len(grant_text), 1)
    density_bonus = min((matched_chars / grant_len) * 5.0, 0.10)   # up to +10 pts

    # ── Combine keyword-based confidence ─────────────────────────────────────
    kw_conf = min(kw_confidence + title_bonus + density_bonus, 1.0)

    # ── Factor 3b: single-component demotion ──────────────────────────────────
    # If the faculty matched ONLY isolated single component words of the grant's
    # core title concept (e.g. a polycystic-kidney-disease researcher matching just
    # "kidney" on a kidney-CANCER grant) — no multi-word phrase of their own and
    # every hit is a lone token drawn from the grant title — they matched the words
    # but not the meaning. Demote (but keep visible), per the reviewer's preference.
    if phrase_on and matched_keywords:
        title_tokens = ctx.get("title_tokens", set())
        matched_norm = [normalize(kw).strip() for kw in matched_keywords]
        has_phrase   = any(
            len(_meaningful_tokens(m, stops, min_kw_len)) >= 2 for m in matched_norm
        )
        component_only = (
            not has_phrase
            and bool(title_tokens)
            and all(
                len(_meaningful_tokens(m, stops, min_kw_len)) <= 1 and m in title_tokens
                for m in matched_norm
            )
        )
        if component_only:
            kw_conf *= demote_mult

    # ── Factor 3c: single-keyword demotion (2026-09-04) ───────────────────────
    # A match resting on ONE keyword is weak evidence, however rare that keyword
    # is. Without this, IDF actively rewards the thinnest matches: a term held by
    # 1 of 1,293 faculty earns the maximum rarity weight, so "united states"
    # (df=1) scored 67% while "pancreatic cancer" (df=3) would score 64% on the
    # same grant. Measured across the archive, single-keyword matches had a
    # HIGHER median confidence (62%) than matches backed by two or more (59%) —
    # exactly backwards. Applied before the match-type multiplier so a
    # "both"-type match, which has independent semantic corroboration, is
    # unaffected: this penalises lone keywords, not lone evidence.
    if single_kw_mult != 1.0 and match_type == "keyword" and len(matched_keywords) == 1:
        kw_conf *= single_kw_mult

    # ── Factor 4: Apply match type multiplier ─────────────────────────────────
    # Map cosine onto the 0-1 confidence scale (2026-09-22). Raw cosine was
    # used before, so a semantic match needed sim >= 0.50 to clear a floor of
    # 50 — against a model whose measured ceiling is ~0.57. The archive shows
    # the floor discarding ~95% of semantic candidates as a result. Linear:
    # sim_low -> 0, sim_high -> 1; defaults 0.30/0.60 put sim 0.45 at 50.
    sem_low, sem_high = ctx.get("sem_conf_range", (DEFAULT_SEM_SIM_LOW, DEFAULT_SEM_SIM_HIGH))
    sim = float(similarity_score or 0.0)
    if sem_high > sem_low:
        sem_conf = min(max((sim - sem_low) / (sem_high - sem_low), 0.0), 1.0)
    else:
        sem_conf = sim

    if match_type == "both":
        # Both methods agree → strongest signal
        combined = max(kw_conf, sem_conf) * 1.15
    elif match_type == "keyword":
        combined = kw_conf
    else:
        # Semantic only: no keyword corroboration, but no penalty either —
        # the semantic_threshold (sim >= 0.40) already gates quality, and
        # min_confidence_score in config provides the final floor.
        # The previous 0.85 multiplier interacted badly with min_confidence=45:
        # at that floor it required sim >= 0.53, which almost no genuine match
        # achieves (typical max similarity 0.45-0.51), collapsing the semantic
        # discovery channel (~100/run -> 1/run on 2026-05-28). 1.0 restores it.
        combined = sem_conf

    # Scale to 0-99 (never show 100% — that would imply certainty)
    return min(round(combined * 100), 99)


# -- Pass 1: Keyword matching -------------------------------------------------

# ── Biomedical relevance pre-filter ──────────────────────────────────────────
#
# Before running keyword matching against all 2,700 faculty, check whether the
# grant is even plausibly relevant to a medical school.  Non-biomedical grants
# (e.g. EPA wetland programs, USDA agricultural grants, DoT infrastructure)
# can match hundreds of faculty on generic terms like "program", "development",
# "network", "community" — wasting time and flooding the email digest.
#
# Strategy:
#   1. Agency allow-list  — known biomedical funders always pass through
#   2. Agency block-list  — known non-biomedical agencies always blocked
#   3. Biomedical keyword scan — grant text must contain at least one term
#      from a curated biomedical vocabulary to proceed
#   4. CFDA prefix check  — Grants.gov CFDA numbers starting with 93 (HHS),
#      93.xxx are health/biomedical; other prefixes get vocab check
#
# All thresholds are configurable in config.yaml under matching.relevance_filter

# Agencies whose grants are always relevant to UMSOM — skip vocab check
_AGENCY_ALLOW = {
    "nih", "national institutes of health", "national institute",
    "nci", "nhlbi", "nimh", "niaid", "niddk", "nigms", "ninds", "nidcr",
    "nichd", "nccih", "niehs", "nimhd", "niaaa", "nida", "ncats", "nhgri",
    "obssr", "orwh", "fogarty", "ncmhd",
    "ahrq", "agency for healthcare research",
    "cdc", "centers for disease control",
    "hrsa", "health resources and services",
    # IHS was the one HHS operating division missing from this list (added
    # 2026-08-07). Its grants fell through to the vocabulary check, where
    # titles like "Urban Indian Health 4-in-1 Program" carry no recognised
    # term and were dropped as non-biomedical. Procedural IHS postings are
    # still caught by the separate admin-notice filter.
    "ihs", "indian health service", "indian health",
    "fda", "food and drug administration",
    "samhsa", "substance abuse and mental health",
    "acl", "administration for community living",
    "cms", "centers for medicare",
    "va", "veterans affairs", "department of veterans",
    "dod", "department of defense",        # DoD has many medical research programs
    "cdmrp", "congressionally directed medical",
    "barda", "biomedical advanced research",
    "arpa-h", "arpa h", "advanced research projects agency for health",
    "darpa",                                # often funds biomedical innovation
    "nsf",                                  # many biomedical/bioscience grants
    "hhmi", "howard hughes",
    "wellcome", "gates foundation", "gates",
    "american cancer society", "american heart association",
    "american diabetes association", "american medical association",
    "alzheimer", "parkinson", "multiple sclerosis",
    "march of dimes", "simons foundation",
    "burroughs wellcome", "doris duke",
    # Med-ed / humanism foundations (added 2026-06-05): without these, the
    # biomedical-vocab pre-filter rejects real research grants from these
    # foundations because the *title* doesn't carry biomedical vocabulary
    # (e.g. "Giambalvo Research Grant", "Picker Gold Challenge Grants").
    "arnold p. gold", "josiah macy",
    "pcori", "patient-centered outcomes research",
    # DoD biomedical-relevant sub-commands and research labs (added 2026-06-17
    # after the ONR "Special Program Announcement" miss surfaced in the
    # skipped-grants audit). The DoD/DARPA umbrella terms above don't substring
    # into agency strings like "Office of Naval Research", so they need
    # explicit allow-list entries. Word-boundary matching means these only
    # fire when the agency actually says "naval research" / "army research" /
    # etc., not as random substrings.
    "office of naval research", "naval research",
    "naval medical research", "namru",
    "army research", "walter reed", "wrair",
    "air force research", "afrl", "afosr",
    "defense health agency", "defense health",
    "usaarl",
}

# Agencies whose grants are never relevant to UMSOM
_AGENCY_BLOCK = {
    "epa", "environmental protection",
    "usda", "department of agriculture", "agricultural",
    # 2026-10-02: USDA-NIFA SBIR/STTR Phase II reached 3 faculty on
    # "universities" / "private sector"; the agency field reads "National
    # Institute of Food and Agriculture", which none of the terms above hit.
    "national institute of food and agriculture", "food and agriculture", "nifa",
    "natural resources conservation", "nrcs", "conservation service",
    "farm service agency", "forest service", "rural business",
    "dot", "department of transportation", "federal highway", "federal transit",
    "hud", "housing and urban development",
    "doe", "department of energy",          # exception: some bioenergy/biotech
    "usgs", "geological survey",
    "noaa", "national oceanic", "oceanic and atmospheric",
    # 2026-09-30: FWS "Prescott Marine Mammal Rescue and Response" reached a
    # Medicine faculty on "marine mammals"; the NOAA twin of the same program
    # was blocked on 09-24 by "noaa" but FWS had no block term.
    "fish and wildlife",
    "nasa",                                 # exception: rare life sciences
    "fema", "emergency management",
    "sba", "small business administration",
    "treasury", "department of treasury",
    "commerce",                             # most (not all) commerce grants
    "labor", "department of labor",
    "education", "department of education", # not medical education grants
    "interior", "department of interior",
    "wetland", "watershed", "estuary", "forestry", "fisheries",
    "rural development", "rural utilities",
    "arts", "national endowment for the arts",
    "humanities", "national endowment for the humanities",
    # 2026-11-02: State Department fellowship-programme ADMINISTRATION grants
    # (Rangel, Pickering, Payne — agency "Bureau of Human Resources") reached 6
    # faculty on "mentorship, essential" / "professional development, students";
    # USDA Food and Nutrition Service "National School Lunch Program Equipment
    # Assistance" reached 5 school-mental-health faculty on "schools, students".
    # Neither agency funds biomedical research.
    "bureau of human resources", "department of state",
    "food and nutrition service",
    # 2026-12-14: another State Department bureau whose agency string does not
    # say "Department of State". Its "FY 2027 Sports Visitor Program" (sports
    # diplomacy exchanges) reached two faculty on 12-09 at 88% and 79% on
    # "collegiate athletics, performance" and "consultation, impact, youth".
    "educational and cultural affairs",
}

# Specific non-biomedical topic phrases that occasionally slip past the agency
# and vocabulary checks (e.g. an AI/security or agriculture grant that mentions
# "pathogen" or "molecular"). These are phrase-specific to avoid false positives
# with legitimate biomedical titles (e.g. "cell proliferation" ≠ "proliferation risk").
_NONBIO_TITLE_TERMS = {
    "nonproliferation",
    "proliferation risk",          # e.g. "Mitigating Proliferation Risks Posed by AI…"
    "weapons of mass destruction",
    "crop protection",
    "pest management",
    "agronomy",
    "rangeland",
    "conservation innovation",     # USDA NRCS Conservation Innovation Grants (CIG)
    "on-farm",
    # 2026-11-16: FDA "Development and Maintenance of Human and Animal Food Rapid
    # Response Teams" (PAR-27-014) is a state food-safety agency programme; it
    # passed on vocabulary and reached 9 faculty on 11-05 (Gingold 99% on
    # "emergency response, environmental health, epidemiology"), 8 of them again
    # in the 11-10 weekly; Alshanqeeti rated it not relevant.
    "human and animal food",
    "food rapid response",
    "soil health",
    "grazing",
    "livestock",
    "agroforestry",
    "tribal students",
    # Plant/animal disease is not human disease. Needed once "disease" became
    # matchable vocabulary — otherwise APHIS "Plant Pest and Disease
    # Management" reads as biomedical (2026-08-07).
    "plant pest",
    "plant disease",
    "plant health",
    "crop disease",
    "animal disease",
    "veterinary",
    # Astronomy is not biomedicine. NSF "Astronomical Sciences Technology and
    # Instrumentation" passed the vocabulary scan on "imaging detectors" and
    # "Major Research Instrumentation (MRI)" and reached 4 faculty on 2026-09-26.
    "astronomical",
    "astronomy",
    "astrophysics",
    "astrophysical",
    "telescope",
    "marine mammal",
}

# Minimum vocabulary — at least one of these must appear in the grant text
# for a non-allow-listed agency to pass the relevance filter.
#
# Split into two tiers because the previous single `\b(...)\b` regex silently
# broke every truncated stem in the list: the trailing \b meant `oncol` could
# never match "oncology", `epidemiolog` never matched "epidemiology", `hepat`
# never matched "hepatitis", and so on. Roughly a dozen terms — including most
# of the specialty names — had been dead since they were written. Caught
# 2026-08-07 when "Tribal Epidemiology Centers" was skipped as
# "no biomedical agency or vocabulary found".
#
# _EXACT terms are whole words (with optional plural); _STEM terms match as
# prefixes. Keep genuinely ambiguous short words in _EXACT — `gene` as a stem
# would match "general", `lung` would match "lunge".
_BIOMEDICAL_EXACT = re.compile(
    r"\b("
    # Diseases and conditions
    r"cancer|tumor|carcinoma|leukemia|lymphoma|melanoma|"
    r"alzheimer|dementia|parkinson|"
    r"insulin|glucose|metabolic|obesity|"
    r"cardiovascular|cardiac|heart|coronary|hypertension|stroke|vascular|"
    r"pathogen|bacterial|viral|fungal|antimicrobial|antibiotic|"
    r"HIV|AIDS|tuberculosis|malaria|sepsis|pneumonia|influenza|COVID|"
    r"autoimmune|immune|asthma|"
    r"mental health|behavioral health|psychiatric|depression|anxiety|"
    r"schizophrenia|bipolar|suicide|suicidal|self-harm|"
    r"opioid|substance use|substance abuse|addiction|overdose|"
    r"kidney|renal|liver|pulmonary|lung|respiratory|"
    r"brain|spinal|cognitive|epilepsy|seizure|"
    r"musculoskeletal|orthopedic|arthritis|bone|"
    r"reproductive|maternal|neonatal|pediatric|geriatric|labor and delivery|"
    r"skin|wound|"
    # Biomedical science
    r"genome|gene|genetic|DNA|RNA|protein|molecular|cellular|"
    r"stem cell|"
    r"biomarker|imaging|MRI|CT scan|PET|ultrasound|"
    r"treatment|clinical trial|randomized|"
    r"surgery|surgical|transplant|"
    r"cohort|longitudinal|"
    # Health services / public health (added 2026-08-07 — their absence caused
    # "Suicide Prevention, Intervention, and Postvention" and "Domestic Violence
    # Prevention: Forensic Healthcare Services" to be skipped as non-biomedical)
    r"health care|healthcare|public health|community health|health services|"
    r"health promotion|health outcomes|health program|health center|"
    r"primary care|patient care|palliative|hospice|rehabilitation|telehealth|"
    r"nurse|nursing|physician|clinician|medicine|medical|"
    # "screening" alone is too generic — it admitted "Export Controls and
    # Investment Screening for Critical Minerals". Qualify it.
    r"vaccine|vaccination|immunization|"
    r"cancer screening|health screening|disease screening|newborn screening|"
    r"morbidity|mortality|disease|illness|injury|trauma|"
    # Medical specialties spelled out in full
    r"cardiology|neurology|radiology|psychiatry|pediatrics|geriatrics|"
    r"pharmacy|dentistry|dental|"
    # Institutions
    r"hospital|clinic|medical center|health system"
    r")s?\b",
    re.IGNORECASE,
)

# Prefix stems — deliberately NOT terminated by \b so they match inflected
# forms: `oncol` → oncology/oncologic, `epidemiolog` → epidemiology/epidemiologic.
_BIOMEDICAL_STEM = re.compile(
    r"\b("
    r"oncol|neurodegenerat|diabet|infect|immunolog|allerg|"
    r"hepat|neurolog|dermatolog|epidemiolog|patholog|pharmacol|"
    r"gastroenterol|regenerat|therapeut|diagnostic|drug|"
    r"microbiom|microbiot|genomic|cell therap|"
    r"health disparit|health equit|"
    r"prenatal|postpartum|obstetric|gynecolog|urolog|ophthalmolog|"
    r"anesthesiolog|rheumatolog|endocrinolog|nephrolog|hematolog"
    r")",
    re.IGNORECASE,
)


def _biomedical_vocab_hits(text: str) -> list[str]:
    """All biomedical vocabulary hits in `text`, across both tiers."""
    return _BIOMEDICAL_EXACT.findall(text) + _BIOMEDICAL_STEM.findall(text)


# Pre-compile the block/allow/non-bio lists into word-boundary regexes at module
# load. Plain substring checks (the previous implementation) misfire on short
# acronyms — e.g. 'epa' matched "DEPArtment of Housing", causing every HUD/DHS
# grant to be filtered with reason "blocked agency/title term: 'epa'" (caught
# 2026-06-16 via the new skipped-grants audit). Word boundaries (\b) make the
# acronym terms only match when they stand alone, while multi-word phrases like
# "department of housing and urban development" still work fine.
_AGENCY_BLOCK_RX = [
    (term, re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE))
    for term in _AGENCY_BLOCK
]
_AGENCY_ALLOW_RX = [
    (term, re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE))
    for term in _AGENCY_ALLOW
]
_NONBIO_TITLE_RX = [
    (term, re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE))
    for term in _NONBIO_TITLE_TERMS
]

# Agencies the allow-list admits by accident (2026-10-02). "national institute"
# is allow-listed for the NIH institutes (NIMH, NIAID, ...), but it also matches
# USDA's National Institute of Food and Agriculture, whose SBIR/STTR Phase II
# reached 3 faculty on "universities" / "private sector" — and because the
# allow-list is consulted before the block-list, no block term could stop it.
# Checked BEFORE the allow-list. NIJ (National Institute of Justice) is NOT
# here on purpose: it funds real research and is handled by the corroboration
# gate instead.
_AGENCY_ALLOW_OVERRIDES = {
    "national institute of food and agriculture",
    "national institute of standards and technology",
}
_AGENCY_ALLOW_OVERRIDE_RX = [
    (term, re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE))
    for term in _AGENCY_ALLOW_OVERRIDES
]

# Block terms that are ordinary English words. They identify an agency reliably
# but are meaningless — and actively harmful — when matched against a TITLE:
#   'education' rejected "Urban Indian Health Program - Education & Research"
#   'labor'     would reject anything about labor and delivery
#   'commerce', 'interior', 'arts', 'humanities' are the same class of word.
# These are checked against the agency field only. Genuinely off-topic titles
# are handled by _NONBIO_TITLE_TERMS above, which is what that list is for.
# Caught 2026-08-07 via the skipped-grants audit: two IHS health research
# programs were discarded purely for carrying "Education" in their titles,
# on the same day other IHS grants matched normally.
_AGENCY_ONLY_BLOCK = {
    "education", "labor", "commerce", "interior", "arts", "humanities",
}


def _is_biomedically_relevant(grant: dict, min_vocab_hits: int = 1) -> tuple[bool, str]:
    """
    Return (is_relevant, reason) for a grant.
    Grants that fail this check are skipped entirely — no keyword matching,
    no semantic matching, no email entry.
    """
    agency = (grant.get("agency") or "").lower().strip()
    title  = (grant.get("title")  or "").lower()
    text   = (grant.get("searchable_text") or grant.get("synopsis") or "").lower()
    full   = title + " " + text

    # 1. Non-biomedical topic phrases — applied UNCONDITIONALLY because phrases
    #    like "weapons of mass destruction" / "agroforestry" / "tribal students"
    #    are out of scope regardless of agency. These short-circuit any allow-list
    #    bypass below.
    for term, pattern in _NONBIO_TITLE_RX:
        if pattern.search(title):
            return False, f"non-biomedical topic term: '{term}'"

    # 2. Agency allow-list — fast accept (trusted agencies bypass the block-list).
    #    Except the few non-biomedical "National Institute of ..." agencies the
    #    generic allow term would otherwise admit (2026-10-02).
    for term, pattern in _AGENCY_ALLOW_OVERRIDE_RX:
        if pattern.search(agency):
            return False, f"blocked agency term: '{term}'"
    #    Reordered 2026-06-17: previously the block-list ran first, so SAMHSA
    #    "Preventing Youth Overdose: Treatment, Recovery, Education, Awareness"
    #    got rejected by the 'education' block term even though SAMHSA is
    #    allow-listed. Now allow-listed agencies pass without consulting the
    #    block-list; only non-bio topic terms above can stop them.
    for allowed, pattern in _AGENCY_ALLOW_RX:
        if pattern.search(agency):
            return True, f"allowed agency: '{allowed}'"

    # 3. Agency block-list — applies to NON-allow-listed agencies only.
    #    Word-boundary regex (see _AGENCY_BLOCK_RX comment).
    #    Common-English block terms are matched against the agency only; see
    #    _AGENCY_ONLY_BLOCK for why matching them in titles caused false drops.
    for blocked, pattern in _AGENCY_BLOCK_RX:
        if pattern.search(agency):
            return False, f"blocked agency term: '{blocked}'"
        if blocked not in _AGENCY_ONLY_BLOCK and pattern.search(title):
            return False, f"blocked title term: '{blocked}'"

    # 4. CFDA prefix — HHS is 93.xxx, always biomedical
    cfda = grant.get("cfda_number") or grant.get("number") or ""
    if str(cfda).startswith("93."):
        return True, f"HHS CFDA prefix: {cfda}"

    # 5. Biomedical vocabulary scan on full grant text
    hits = _biomedical_vocab_hits(full)
    if len(hits) >= min_vocab_hits:
        return True, f"biomedical vocab match ({len(hits)} terms: {list(set(h.lower() for h in hits))[:3]})"

    return False, "no biomedical agency or vocabulary found"


# ── UMB-specific eligibility filter ──────────────────────────────────────────
# Drops grants UMB faculty are NOT eligible to apply for. Patterns live in
# matching.ineligible_grant_patterns (config.yaml) so the institution/PI
# screen-out is curatable without code changes. Each pattern is a regex run
# case-insensitive against the grant title (with optional inline `(?-i:...)`
# scopes for acronyms like IDeA that must stay case-sensitive). The diagnostic
# logs which pattern fired so it's easy to audit and refine.

def _compile_ineligible_patterns(raw_list):
    """Compile a list of {pattern, reason} dicts into [(compiled_regex, reason)]."""
    compiled = []
    for entry in (raw_list or []):
        if isinstance(entry, dict):
            pat, reason = entry.get("pattern"), entry.get("reason", "")
        else:
            pat, reason = entry, ""
        if not pat: continue
        try:
            compiled.append((re.compile(pat, re.IGNORECASE), reason))
        except re.error as e:
            logger.warning(f"Bad ineligible_grant_patterns regex {pat!r}: {e}")
    return compiled


def _is_institutionally_eligible(title: str, compiled_patterns,
                                 eligibility_text: str = "", text_patterns=None,
                                 synopsis_text: str = "", synopsis_patterns=None) -> tuple[bool, str]:
    """Return (eligible, reason). reason is empty when eligible.

    `synopsis_patterns` (2026-11-30) run against the posting's description -
    grant["synopsis"]. Two NHGRI forecasts said in their description that the
    program "supports emerging research institutions (ERIs) - institutions with
    less than $50M in Federal research expenditures per 42 USC 18901"; neither
    the title nor Grants.gov's generic eligibility list gave it away and the UE5
    reached 37 faculty (4 self-rejections, 0 goods). Patterns live in
    matching.ineligible_synopsis_patterns.

    `compiled_patterns` run against the TITLE. `text_patterns` (2026-11-23) run
    against the posting's own eligibility statement — grant["eligibility_desc"],
    which grants_poller stores from Grants.gov's applicantEligibilityDesc. Two
    National Institute of Corrections continuation NOFOs reached 13 faculty on
    11-18 and 11-20 although that text said "This is not a request for
    competitive applications ... Applications received from organizations other
    than the prior award recipient will not be reviewed"; nothing in the title
    gave it away. Patterns live in matching.ineligible_eligibility_text_patterns."""
    if compiled_patterns and title:
        for rx, reason in compiled_patterns:
            if rx.search(title):
                return False, reason
    if text_patterns and eligibility_text:
        for rx, reason in text_patterns:
            if rx.search(eligibility_text):
                return False, reason
    if synopsis_patterns and synopsis_text:
        for rx, reason in synopsis_patterns:
            if rx.search(synopsis_text):
                return False, reason
    return True, ""


# ── Research track-record signal (Theme 2) ───────────────────────────────────
# A faculty member's external publication/grant footprint, read from the
# keywords_by_source attribution built during enrichment. Used to weight match
# confidence (clinical-care/educator faculty with no footprint are unlikely to
# PI major research) and to hard-gate the no-footprint tier off major grants.

# Source labels that represent a genuine external research footprint (vs.
# self-described profile keywords). Must match faculty_scraper._SOURCE_BASE_LABEL.
_EVIDENCE_SOURCE_LABELS = (
    "PubMed", "Europe PMC", "ORCID", "Semantic Scholar", "ClinicalTrials.gov",
)


def _research_tier(faculty: dict) -> str:
    """
    Classify a faculty member's external research footprint:
      'nih'     — has NIH RePORTER grant(s); strongest track record
      'pub'     — has publication footprint (PubMed/Europe PMC/ORCID/S2/CT.gov)
      'self'    — no external footprint, but the faculty member described
                  their research themselves (Eval App); neutral weight, still
                  gated off major mechanisms like 'none' (2026-09-23)
      'none'    — only scraped profile keywords; no external footprint
      'unknown' — attribution not captured (pre-rescrape cache); treat neutrally
    """
    kbs = faculty.get("keywords_by_source")
    if not kbs:
        return "unknown"
    if kbs.get("NIH RePORTER"):
        return "nih"
    if any(kbs.get(lbl) for lbl in _EVIDENCE_SOURCE_LABELS):
        return "pub"
    if kbs.get("Faculty Self-Reported"):
        return "self"
    return "none"


def _compile_major_mechanism_patterns(raw_list):
    """Compile the major-mechanism title/number markers once per run."""
    compiled = []
    for pat in (raw_list or []):
        try:
            compiled.append(re.compile(pat, re.IGNORECASE))
        except re.error as e:
            logger.warning(f"Bad major_mechanism_patterns regex {pat!r}: {e}")
    return compiled


def _is_major_mechanism(grant: dict, compiled_patterns) -> bool:
    """True if the grant title/number denotes a major independent-research award."""
    if not compiled_patterns:
        return False
    hay = f"{grant.get('title', '')} {grant.get('number', '')}"
    return any(rx.search(hay) for rx in compiled_patterns)


# ── Clinical-vs-basic-science matching (Theme 1) ──────────────────────────────
# A purely basic-science PI (rodent/cell/molecular work, no clinical involvement)
# is not a credible applicant for a grant that requires human-subjects, registry,
# or direct-services work — even when the disease keywords overlap strongly. We
# suppress a match only when the grant is clinical-required AND the faculty looks
# purely basic (basic signals present, ZERO clinical signals).

def _compile_clinical_basic(cfg: dict):
    """Compile the clinical/basic term + pattern lists once per run.
    Returns None when disabled, else a dict of compiled regexes + settings."""
    cfg = cfg or {}
    if not cfg.get("enabled"):
        return None

    def _terms_rx(terms):
        # One alternation regex, case-insensitive. A plain term matches as a
        # whole word. A term ending in "*" is a STEM and matches as a prefix
        # ("epidemiolog*" hits epidemiology / epidemiologic / epidemiologist).
        # Before 2026-09-22 every term was wrapped in \b...\b, so the stem
        # "epidemiolog" could never match anything and an epidemiologist with
        # no other clinical term was classed basic-only.
        parts = []
        for t in (terms or []):
            t = str(t).strip()
            if not t:
                continue
            is_stem = t.endswith("*")
            core = re.escape(normalize(t.rstrip("*")).strip())
            if not core:
                continue
            parts.append(core + (r"\w*" if is_stem else r"\b"))
        if not parts:
            return None
        return re.compile(r"\b(?:" + "|".join(parts) + r")", re.IGNORECASE)

    clinical_required = []
    for pat in cfg.get("clinical_required_patterns", []):
        try:
            clinical_required.append(re.compile(pat, re.IGNORECASE))
        except re.error as e:
            logger.warning(f"Bad clinical_required_patterns regex {pat!r}: {e}")
    # Report-only probe (2026-10-16): center-type calls. Audited, never dropped.
    probe = []
    for pat in cfg.get("clinical_required_report_only_patterns", []):
        try:
            probe.append(re.compile(pat, re.IGNORECASE))
        except re.error as e:
            logger.warning(f"Bad clinical_required_report_only_patterns regex {pat!r}: {e}")

    return {
        "report_only":       bool(cfg.get("report_only", False)),
        "clinical_required": clinical_required,
        "clinical_probe":    probe,
        "basic_rx":          _terms_rx(cfg.get("basic_science_terms")),
        "clinical_rx":       _terms_rx(cfg.get("clinical_science_terms")),
        "min_basic":         int(cfg.get("min_basic_signals", 1)),
    }


def _grant_is_clinical_required(grant: dict, cb) -> bool:
    """True if the grant text/title signals human-subjects/clinical/registry work."""
    if not cb or not cb["clinical_required"]:
        return False
    hay = normalize(f"{grant.get('title','')} {grant.get('searchable_text','')}")
    return any(rx.search(hay) for rx in cb["clinical_required"])


def _grant_clinical_probe_hit(grant: dict, cb):
    """The first report-only probe pattern that matches the grant text, or
    None. Probe hits are audited in the diagnostic but never drop a match."""
    if not cb or not cb.get("clinical_probe"):
        return None
    hay = normalize(f"{grant.get('title','')} {grant.get('searchable_text','')}")
    for rx in cb["clinical_probe"]:
        if rx.search(hay):
            return rx.pattern
    return None


def _faculty_is_basic_only(faculty: dict, cb) -> bool:
    """True if the faculty's keyword pool shows basic-science signals and NO
    clinical signals (the zero-clinical guard protects translational PIs)."""
    if not cb or cb["basic_rx"] is None:
        return False
    pool = normalize(" ; ".join(faculty.get("keywords", []) or []))
    if not pool:
        return False
    if cb["clinical_rx"] is not None and cb["clinical_rx"].search(pool):
        return False  # has clinical involvement → not purely basic
    basic_hits = len(set(m.group(0) for m in cb["basic_rx"].finditer(pool)))
    return basic_hits >= cb["min_basic"]


# ── Semantic distinctive-concept guard (2026-06-26) ───────────────────────────
# Demotes a SEMANTIC-ONLY match when the grant is about a distinctive concept
# (e.g. cancer) but the faculty shows no textual evidence of it — the
# "kidney disease ≠ kidney cancer" confusion that publication-enriched embeddings
# reintroduce on the semantic channel. Keyword/"both" matches are never guarded.

def _compile_semantic_generic_guard(cfg: dict):
    """Compile matching.semantic_generic_guard. Returns None when disabled."""
    cfg = cfg or {}
    if not cfg.get("enabled"):
        return None
    terms = {normalize(t).strip() for t in (cfg.get("generic_terms") or []) if str(t).strip()}
    prefixes = tuple(normalize(t).strip() for t in (cfg.get("ignore_evidence_prefixes") or []) if str(t).strip())
    topicless = []
    for pat in (cfg.get("topicless_grant_patterns") or []):
        try:
            topicless.append(re.compile(pat, re.IGNORECASE))
        except re.error as e:
            logger.warning(f"Bad semantic_generic_guard.topicless_grant_patterns regex {pat!r}: {e}")
    if not terms and not topicless:
        return None
    return {"terms": terms, "ignore_prefixes": prefixes, "topicless": topicless,
            "demote": float(cfg.get("demote_multiplier", 0.4))}


def _grant_is_topicless(grant: dict, guard) -> bool:
    """True for mechanisms that have no research topic to match on (book and
    conference grants, supplements, loan repayment): a semantic-only match on
    one of these is never evidence of fit, whatever the faculty's terms."""
    if not guard or not guard.get("topicless"):
        return False
    hay = f"{grant.get('title', '')} {grant.get('number', '')}"
    return any(rx.search(hay) for rx in guard["topicless"])


def _evidence_is_generic(evidence: list, guard: dict) -> bool:
    """True when a semantic-only match's evidence terms say nothing topical:
    every term is in the generic list, or is an erratum/correction title, or
    there is no evidence at all."""
    if not guard:
        return False
    specific = 0
    for t in evidence or []:
        n = normalize(str(t)).strip()
        if not n:
            continue
        if n in guard["terms"] or n.startswith(guard["ignore_prefixes"]):
            continue
        specific += 1
    return specific == 0


def _compile_semantic_concept_guard(cfg: dict):
    """Compile matching.semantic_concept_guard into compiled regex groups.
    Returns None when disabled/empty."""
    cfg = cfg or {}
    if not cfg.get("enabled"):
        return None
    groups = []
    for g in cfg.get("groups", []):
        try:
            # Markers are STEMS matched as prefixes at a word start: "oncolog"
            # must hit oncology / oncologist / oncological. Until 2026-09-22
            # they were wrapped in \b...\b, so every stem marker (oncolog,
            # leukem, metasta, neoplas, malignan, chemotherap, immunotherap)
            # was dead and the guard only fired on whole-word markers.
            grant_rx = [re.compile(r"\b" + p + r"\w*", re.IGNORECASE)
                        for p in (g.get("grant_markers") or [])]
            ev_rx    = [re.compile(r"\b" + p + r"\w*", re.IGNORECASE)
                        for p in (g.get("evidence_markers") or [])]
        except re.error as e:
            logger.warning(f"Bad semantic_concept_guard regex in group {g.get('name')!r}: {e}")
            continue
        if grant_rx and ev_rx:
            groups.append({"name": g.get("name", ""), "grant": grant_rx, "evidence": ev_rx})
    if not groups:
        return None
    return {"groups": groups, "demote": float(cfg.get("demote_multiplier", 0.4))}


def _active_concept_groups(grant: dict, guard) -> list:
    """Concept groups whose grant_markers fire on this grant's title/text."""
    if not guard:
        return []
    hay = f"{grant.get('title','')} {grant.get('searchable_text','')}"
    return [g for g in guard["groups"] if any(rx.search(hay) for rx in g["grant"])]


# Keyword sources that reflect a faculty member's OWN description of their work.
# The guard trusts these + publication/grant titles, but NOT auto-attached MeSH
# terms (PubMed/RePORTER/EuropePMC/S2/CT.gov): a PKD paper carries MeSH like
# "kidney neoplasms"/"cell line, tumor"/"carcinogenesis" by co-occurrence, which
# would falsely satisfy the cancer guard for a researcher who studies kidney
# DISEASE, not cancer. Labels match faculty_scraper._SOURCE_BASE_LABEL.
_SELF_REPORTED_SOURCE_LABELS = {
    "UMSOM (Keywords)", "UMSOM (Interests)", "Faculty Self-Reported", "ORCID",
}


def _faculty_evidence_text(fac: dict) -> str:
    """Clean faculty text the concept guard checks: publication/grant TITLES
    (evidence_titles, fix #4) + self-reported profile keywords only. Excludes
    noisy auto-attached MeSH/term buckets so cancer-adjacent co-occurrence terms
    on a kidney-DISEASE researcher don't falsely pass the cancer guard. Falls back
    to all keywords when per-source attribution isn't available."""
    parts = list(fac.get("evidence_titles") or [])
    kbs = fac.get("keywords_by_source")
    if kbs:
        for label, kws in kbs.items():
            if label in _SELF_REPORTED_SOURCE_LABELS:
                parts += kws
    else:
        parts += list(fac.get("keywords") or [])
    return " ".join(parts)


# Per-run compiled-pattern cache. Keywords repeat across all faculty and all
# grants (~millions of re.search calls/run over only a few thousand DISTINCT
# patterns), which thrashed Python's 512-entry internal regex cache into
# constant recompilation. Cleared at the start of each find_matches run.
_kw_pattern_cache: dict = {}


def _kw_pattern(kw_norm: str):
    pat = _kw_pattern_cache.get(kw_norm)
    if pat is None:
        pat = re.compile(r"\b" + re.escape(kw_norm) + r"\b")
        _kw_pattern_cache[kw_norm] = pat
    return pat


def _keyword_matches_for_grant(grant, faculty, stop_words, min_kw_len,
                                idf_table, dynamic_stops,
                                context_terms=None, context_dropped=None,
                                scoring_ctx=None, min_idf=None, idf_dropped=None):
    """
    Run regex keyword matching for one grant against all faculty.
    Returns dict keyed by faculty_name for easy merging with semantic pass.

    context_terms: set of normalised generic terms that cannot anchor a match on
    their own (Theme 3). If EVERY matched keyword for a faculty is in this set,
    the match is dropped — they matched only on generic population/method words
    with no disease/domain-specific term. When dropped, an audit entry is
    appended to context_dropped (if provided) for the diagnostic.

    min_idf: IDF floor for a keyword to be allowed to MATCH. Terms so prevalent
    across the roster that their IDF falls below this carry no discriminative
    signal. This floor was advertised in config + diagnostics as
    min_idf_for_match since the June tuning, but never actually enforced —
    low-IDF terms were only softly down-weighted in confidence. Dropped terms
    are collected into idf_dropped (set) for the diagnostic.
    """
    grant_text  = normalize(grant["searchable_text"])
    grant_title = normalize(grant["title"])
    all_stops   = stop_words | dynamic_stops
    context_terms = context_terms or set()
    results     = {}

    for person in faculty:
        keywords = person.get("keywords", [])
        if not keywords:
            continue

        matched = []
        for kw in keywords:
            kw_norm = normalize(kw).strip()
            if len(kw_norm) < min_kw_len or kw_norm in all_stops:
                continue
            # Skip administrative/procedural terms that aren't scientific
            if kw_norm in _ADMIN_KEYWORD_BLOCKLIST:
                continue
            # Suppress phrases where every token is a stop word
            # e.g. "community health centers", "service delivery", "program evaluation"
            if _phrase_is_all_stops(kw_norm, all_stops, min_kw_len):
                continue
            # IDF floor: too-common-across-roster terms can't anchor a match
            if min_idf is not None and idf_table.get(kw_norm, 1.0) < min_idf:
                if idf_dropped is not None:
                    idf_dropped.add(kw_norm)
                continue
            if _kw_pattern(kw_norm).search(grant_text):
                matched.append(kw)

        # Theme 3: a match must rest on ≥1 domain-specific keyword. If every
        # matched term is a generic context-dependent word (pediatric, risk, …)
        # the overall concept wasn't matched — drop and audit.
        if matched and context_terms:
            specific = [kw for kw in matched
                        if normalize(kw).strip() not in context_terms]
            if not specific:
                if context_dropped is not None:
                    context_dropped.append({
                        "faculty": person["name"],
                        "terms":   sorted(set(matched)),
                    })
                continue

        if matched:
            # Legacy raw score (kept for backwards compat / sorting fallback)
            title_bonus_raw = sum(
                1 for kw in matched
                if re.search(r"\b" + re.escape(normalize(kw).strip()) + r"\b", grant_title)
            )
            raw_score = len(matched) + title_bonus_raw

            confidence = _compute_confidence(
                matched, idf_table, grant_text, grant_title,
                similarity_score=0.0, match_type="keyword",
                scoring_ctx=scoring_ctx,
                kw_weights=(scoring_ctx or {}).get("kw_weights_by_name", {}).get(person["name"]),
            )

            results[person["name"]] = Match(
                # NOTE: faculty_name stays EXACTLY as stored — it is the lookup
                # key into faculty_by_name for downstream guards. Only the
                # department (display-only) gets entity-decoded here.
                faculty_name       = person["name"],
                is_staff           = bool(person.get("is_staff")),
                faculty_url        = person.get("url", ""),
                # unescape: cached rosters scraped before 2026-08-04 store
                # entities ("Epidemiology &amp; Public Health"); decode here so
                # reports are clean without waiting for the next re-scrape.
                faculty_department = _html.unescape(person.get("department", "")),
                faculty_email      = person.get("email", ""),
                matched_keywords   = sorted(set(matched)),
                match_score        = raw_score,
                match_type         = "keyword",
                similarity_score   = 0.0,
                confidence_score   = confidence,
            )

    return results


# -- Merge & sort -------------------------------------------------------------

def _merge_match_dicts(keyword_matches, semantic_matches, idf_table,
                        grant_text, grant_title, sim_by_name=None, sem_threshold=None,
                        scoring_ctx=None):
    """
    Merge keyword and semantic matches into a single ranked list.

    keyword_matches and semantic_matches are disjoint by name (the semantic pass
    only adds faculty the keyword pass missed). A keyword match whose faculty ALSO
    has cosine similarity >= sem_threshold is upgraded to match_type="both" and
    rescored with the agreement boost — this is what lets the strongest matches
    (flagged by BOTH channels) rank highest. Sorted by confidence descending.
    """
    sim_by_name = sim_by_name or {}
    all_names = set(keyword_matches) | set(semantic_matches)
    merged = []

    for name in all_names:
        kw  = keyword_matches.get(name)
        sem = semantic_matches.get(name)

        if kw is not None:
            sim = sim_by_name.get(name, 0.0)
            if sem_threshold is not None and sim >= sem_threshold:
                confidence = _compute_confidence(
                    kw.matched_keywords, idf_table, grant_text, grant_title,
                    similarity_score=sim, match_type="both",
                    scoring_ctx=scoring_ctx,
                    kw_weights=(scoring_ctx or {}).get("kw_weights_by_name", {}).get(name),
                )
                merged.append(kw._replace(
                    match_type="both", similarity_score=sim, confidence_score=confidence
                ))
            else:
                merged.append(kw)
        elif sem is not None:
            merged.append(sem)

    # Sort by confidence desc, then match_type priority, then similarity
    merged.sort(key=lambda m: (
        -m.confidence_score,
        0 if m.match_type == "both" else (1 if m.match_type == "keyword" else 2),
        -m.similarity_score,
    ))
    return merged


# -- Main entry point ---------------------------------------------------------

def _fill_semantic_evidence(all_matches, grant, faculty_by_name, evidence_fn,
                            generic_guard=None, min_sem_conf=None,
                            grant_topicless=False):
    """
    Fill the "≈ term" evidence on semantic-only matches and apply the
    generic-evidence guard (2026-09-25): when every evidence term is generic
    academic vocabulary, confidence is multiplied by guard["demote"]; a match
    that then falls under the semantic floor is dropped. Keyword and "both"
    matches are untouched — they are lexically grounded.

    Returns (matches, guarded) where guarded is [(faculty_name, original
    confidence, evidence_terms)] for the diagnostic.
    """
    out, guarded = [], []
    for m in all_matches:
        if m.match_type != "semantic" or m.matched_keywords:
            out.append(m)
            continue
        fac = faculty_by_name.get(m.faculty_name)
        ev = evidence_fn(grant, fac) if fac else []
        if ev:
            m = m._replace(matched_keywords=[f"≈ {t}" for t in ev])
        if generic_guard and (grant_topicless or _evidence_is_generic(ev, generic_guard)):
            guarded.append((m.faculty_name, m.confidence_score, list(ev)))
            new_conf = max(int(round(m.confidence_score * generic_guard["demote"])), 0)
            if min_sem_conf is not None and new_conf < min_sem_conf:
                continue                       # dropped from delivery
            m = m._replace(confidence_score=new_conf)
        out.append(m)
    return out, guarded


def _type_rank(m) -> int:
    """Sort helper: agreement first, then keyword, then semantic-only."""
    return 0 if m.match_type == "both" else (1 if m.match_type == "keyword" else 2)


def _apply_per_faculty_cap(results, cap):
    """
    Keep each faculty member's top `cap` grants for this run, ranked by
    confidence, then match type ("both" > keyword > semantic), then similarity.

    Returns (results, info). `results` keeps its order and length — a grant
    whose matches were all trimmed comes back with an empty match list so the
    caller can keep per-grant diagnostics aligned by index. `info` is one dict
    per capped faculty member, empty when nothing was trimmed.
    """
    per_fac = {}
    for gi, r in enumerate(results):
        for m in r["matches"]:
            per_fac.setdefault(m.faculty_name, []).append(
                (-m.confidence_score, _type_rank(m), -m.similarity_score, gi)
            )
    drop, info = set(), []
    for name, entries in per_fac.items():
        if len(entries) <= cap:
            continue
        entries.sort()
        trimmed = entries[cap:]
        for e in trimmed:
            drop.add((e[3], name))
        info.append({
            "faculty":        name,
            "had":            len(entries),
            "kept":           cap,
            "dropped":        len(trimmed),
            "kept_grants":    [results[e[3]]["grant"]["title"][:60] for e in entries[:cap]],
            "dropped_grants": [f"{results[e[3]]['grant']['title'][:60]} ({-e[0]}%)" for e in trimmed],
        })
    if not drop:
        return results, []
    info.sort(key=lambda c: -c["dropped"])
    capped = [{**r, "matches": [m for m in r["matches"] if (gi, m.faculty_name) not in drop]}
              for gi, r in enumerate(results)]
    return capped, info


def find_matches(grants, faculty, config=None, persist=True):
    """
    Hybrid matching: keyword regex + semantic embeddings.
    Produces IDF-weighted confidence scores (0-100) for each match.
    config is optional -- falls back to defaults if not provided.

    persist=False (2026-09-30) runs the same matching but writes nothing:
    match_results.json, run_stats and the daily diagnostic slot are left
    alone, and the diagnostic goes to get_last_rematch_diagnostic() instead.
    Used by build_weekly_roundup to re-match the week under today's rules
    without double-counting on the dashboard.
    """
    global _run_start_time, _raw_match_count, _faculty_count
    _run_start_time  = time.time()
    _raw_match_count = 0
    _faculty_count   = sum(1 for f in faculty if not f.get("inactive"))

    # Reset per-run caches: compiled keyword patterns (bounded memory) and the
    # embedder's faculty-matrix cache (so this run's faculty list / freshly
    # regenerated embeddings can never be served a stale matrix).
    _kw_pattern_cache.clear()
    try:
        from embedder import reset_similarity_cache
        reset_similarity_cache()
    except ImportError:
        pass

    matching_cfg     = (config or {}).get("matching", {})
    min_kw_len       = matching_cfg.get("min_keyword_length", 4)
    stop_words       = set(w.lower() for w in matching_cfg.get("stop_words", []))
    sem_threshold    = matching_cfg.get("semantic_threshold", DEFAULT_SEMANTIC_THRESHOLD)
    sem_enabled      = matching_cfg.get("semantic_matching", True)
    max_prevalence   = matching_cfg.get("max_kw_prevalence_pct", DEFAULT_MAX_KW_PREVALENCE)
    min_confidence   = matching_cfg.get("min_confidence_score", 35)  # default 35 — raised from 20 to suppress weak matches
    max_per_grant    = matching_cfg.get("max_matches_per_grant", DEFAULT_MAX_MATCHES_PER_GRANT)
    min_idf_match    = matching_cfg.get("min_idf_for_match", DEFAULT_MIN_IDF_FOR_MATCH)
    max_grant_chars  = matching_cfg.get("max_grant_text_chars", 3000)
    # Agency corroboration gate (2026-09-22). On these agencies a keyword-only
    # match is not delivered: the semantic channel must agree ("both") or find
    # the faculty on its own ("semantic"). Case-insensitive substring match on
    # the grant's agency field. Empty list = disabled.
    corroboration_agencies = [str(a).lower().strip()
                              for a in (matching_cfg.get("corroboration_required_agencies") or [])
                              if str(a).strip()]
    # Per-faculty per-run cap (2026-09-22): the most grants one person can be
    # matched to in a single run. 0 = disabled.
    max_per_faculty  = int(matching_cfg.get("max_grants_per_faculty_per_run", 0) or 0)
    # Faculty feedback (2026-09-23): 👎 on a delivered match suppresses that
    # (person, grant) pair for good and down-weights the anchoring keywords
    # for that person; 👍 lifts them. See feedback_store.build_feedback_index.
    feedback_idx = None
    try:
        from feedback_store import load_feedback_index
        feedback_idx = load_feedback_index(config)
    except Exception as e:
        logger.warning(f"Feedback store unavailable — matching without it: {e}")
    if feedback_idx:
        fc = feedback_idx["counts"]
        logger.info(f"Feedback: {fc['applied']} verdict(s) applied "
                    f"({fc['not_relevant']} not relevant, {fc['good']} good, {fc['optout']} opt-out); "
                    f"{len(feedback_idx['kw_weights'])} faculty with keyword weights")
    feedback_suppressed_total = 0
    # Semantic confidence scale (2026-09-22): cosine sim_low -> 0, sim_high -> 100.
    sem_sim_low      = float(matching_cfg.get("semantic_sim_low",  DEFAULT_SEM_SIM_LOW))
    sem_sim_high     = float(matching_cfg.get("semantic_sim_high", DEFAULT_SEM_SIM_HIGH))

    # Phrase-aware scoring config (passed per-grant via scoring_ctx)
    phrase_cfg       = matching_cfg.get("phrase_scoring", {}) or {}
    # Separate floor for semantic-only matches so a paraphrase match that clears
    # semantic_threshold isn't immediately killed by the keyword-oriented
    # min_confidence_score. Falls back to min_confidence when unset (no change).
    # Single-keyword demotion (2026-09-04). 1.0 = disabled.
    single_kw_mult   = float(matching_cfg.get("single_keyword_multiplier", 1.0))
    min_sem_conf     = matching_cfg.get("min_semantic_confidence",
                                        DEFAULT_MIN_SEMANTIC_CONFIDENCE)
    if min_sem_conf is None:
        min_sem_conf = min_confidence

    # Theme 3: generic terms that can't anchor a match alone
    context_terms    = {normalize(t).strip()
                        for t in matching_cfg.get("context_dependent_terms", [])}
    # Theme 2: research track-record weighting + hard gate
    re_cfg           = matching_cfg.get("research_evidence", {}) or {}
    tier_mult        = {
        "nih":     float(re_cfg.get("nih_reporter_multiplier", 1.0)),
        "pub":     float(re_cfg.get("publication_multiplier", 1.0)),
        "none":    float(re_cfg.get("none_multiplier", 1.0)),
        "self":    float(re_cfg.get("self_reported_multiplier", 1.0)),
        "unknown": 1.0,   # never penalize on missing attribution
    }
    gate_major       = bool(re_cfg.get("gate_major_mechanisms", False))
    major_mech_rx    = _compile_major_mechanism_patterns(
        matching_cfg.get("major_mechanism_patterns", [])
    )
    # Stricter PI-track-record gate (K12/KL2/T32/T35): require nih-tier
    gate_pi          = bool(re_cfg.get("gate_pi_track_record", False))
    pi_track_rx      = _compile_major_mechanism_patterns(
        matching_cfg.get("pi_track_record_patterns", [])
    )
    # Semantic distinctive-concept guard (kidney-disease vs kidney-cancer, etc.)
    concept_guard    = _compile_semantic_concept_guard(
        matching_cfg.get("semantic_concept_guard", {})
    )
    concept_guarded_total = 0
    corroboration_gated_total = 0
    # Generic-evidence guard (2026-09-25): a semantic-only match whose closest
    # profile terms are all generic academic vocabulary ("biomedical research",
    # "clinical trials") has no topical basis. See TUNING_LOG 2026-09-25.
    generic_guard = _compile_semantic_generic_guard(
        matching_cfg.get("semantic_generic_guard", {})
    )
    generic_guarded_total = 0
    if concept_guard:
        logger.info(
            f"Semantic concept guard: {len(concept_guard['groups'])} group(s) active "
            f"(demote ×{concept_guard['demote']})"
        )

    # Theme 1: clinical-required-grant vs basic-only-faculty suppression
    cb_filter        = _compile_clinical_basic(matching_cfg.get("clinical_basic_filter", {}))
    basic_only_names = set()
    if cb_filter:
        basic_only_names = {f.get("name", "") for f in faculty
                            if _faculty_is_basic_only(f, cb_filter)}
        logger.info(
            f"Clinical/basic filter: {len(basic_only_names)} faculty classified "
            f"basic-science-only{' (report-only)' if cb_filter['report_only'] else ''}"
        )

    # ── Diagnostic data collector — gathered throughout the run, used by diagnostic email ──
    _diag = {
        "params": {
            "semantic_threshold": sem_threshold,
            "min_confidence": min_confidence,
            "max_kw_prevalence_pct": max_prevalence,
            "max_matches_per_grant": max_per_grant,
            "min_idf_for_match": min_idf_match,
            "semantic_enabled": sem_enabled,
            "single_keyword_multiplier": single_kw_mult,
            "max_grants_per_faculty_per_run": max_per_faculty,
            "semantic_sim_low": sem_sim_low,
            "semantic_sim_high": sem_sim_high,
            "corroboration_required_agencies": corroboration_agencies,
            "feedback_verdicts_applied": (feedback_idx or {}).get("counts", {}).get("applied", 0),
            "self_reported_keyword_multiplier": float(matching_cfg.get("self_reported_keyword_multiplier", 1.0)),
        },
        "stop_words_suppressed": [],
        "per_grant": [],                   # per-grant detail for the diagnostic email
        "semantic_score_distributions": [],  # top semantic scores per grant
        "confidence_histograms": [],        # confidence distribution per grant
        "idf_filtered_keywords": [],        # keywords removed by IDF floor per grant
        "grants_capped": [],                # grants that hit the per-grant cap
        "corroboration_gated": [],          # keyword-only matches dropped on corroboration-required agencies
        "feedback_suppressed": [],          # (faculty, grant) pairs the faculty member rejected
        "faculty_capped": [],               # faculty trimmed by the per-run cap
        # Theme 3 / Theme 2 audit (2026-06-23): matches dropped because every
        # matched keyword was a generic context-dependent term, and matches
        # dropped because a no-research-footprint faculty hit the hard gate on a
        # major-mechanism grant. Samples kept for tuning; counts in summary.
        "context_filtered": [],             # {grant_title, count, sample:[{faculty,terms}]}
        "track_record_gated": [],           # {grant_title, count, sample:[faculty]}
        # Theme 1 audit (2026-06-23): basic-science-only faculty suppressed from
        # clinical/human-subjects-required grants. report_only=true logs without
        # dropping so the classifier can be validated before it affects digests.
        "clinical_basic_suppressed": [],    # {grant_title, report_only, count, sample:[faculty]}
        # Semantic concept guard (2026-06-26): semantic-only matches demoted because
        # the grant is about a distinctive concept (e.g. cancer) the faculty shows
        # no evidence of — the kidney-disease-vs-kidney-cancer confusion.
        "semantic_concept_guarded": [],     # {grant_title, group, count, sample:[faculty]}
        "semantic_generic_guarded": [],     # semantic-only matches whose evidence was all generic
        # Detailed audit lists for grants that were skipped before matching.
        # Counts are in summary.grants_skipped_*; these lists let us go back
        # and verify whether the filters dropped anything that should have
        # passed (or vice versa). Each entry carries the title + agency + link
        # so we can click through to the grant on Grants.gov.
        "skipped_grants": {
            "irrelevant": [],   # filtered by bio-relevance pre-filter
            "ineligible": [],   # filtered by UMB-eligibility patterns (with reason)
            "admin":      [],   # NIH "Notice of Correction" etc. amendments
        },
    }

    # Build IDF table and dynamic stop words from the full faculty pool
    logger.info(f"Building IDF table from {len(faculty)} faculty...")
    idf_table      = build_idf_table(faculty)
    dynamic_stops  = get_dynamic_stop_words(idf_table, len(faculty), max_prevalence)
    _diag["stop_words_suppressed"] = sorted(dynamic_stops)

    # Name → faculty lookup for building semantic matches without re-scanning
    faculty_by_name = {f.get("name", ""): f for f in faculty}

    # Per-person keyword weights (2026-09-23): self-reported keywords get
    # matching.self_reported_keyword_multiplier; feedback verdicts multiply on
    # top. Faculty with neither are absent from the map (weight 1.0).
    self_mult = float(matching_cfg.get("self_reported_keyword_multiplier", 1.0))
    kw_weights_by_name: dict = {}
    fb_kw = (feedback_idx or {}).get("kw_weights", {})
    for f in faculty:
        w: dict = {}
        if self_mult != 1.0:
            for kw in ((f.get("keywords_by_source") or {}).get("Faculty Self-Reported") or []):
                k = normalize(kw).strip()
                if k:
                    w[k] = self_mult
        em = (f.get("email") or "").lower()
        for k, mult in fb_kw.get(em, {}).items():
            w[k] = round(w.get(k, 1.0) * mult, 4)
        if w:
            kw_weights_by_name[f.get("name", "")] = w
    if kw_weights_by_name:
        logger.info(f"Keyword weights: {len(kw_weights_by_name)} faculty "
                    f"(self-reported x{self_mult}, feedback for {len(fb_kw)})")

    faculty_with_embeddings = sum(1 for f in faculty if f.get("embedding"))
    if sem_enabled and faculty_with_embeddings == 0:
        logger.warning(
            "Semantic matching enabled but no faculty have embeddings yet -- "
            "run a full scrape with FORCE_SCRAPE=true to generate them."
        )
        sem_enabled = False

    if sem_enabled:
        logger.info(
            f"Hybrid matching: keyword + semantic "
            f"(threshold={sem_threshold}, {faculty_with_embeddings} faculty with embeddings)"
        )
    else:
        logger.info("Keyword-only matching (semantic matching disabled or embeddings unavailable)")

    if min_confidence > 0:
        logger.info(f"Confidence filter: only reporting matches with confidence >= {min_confidence}%")

    results = []
    kw_only = sem_only = both = 0
    suppressed = 0
    context_filtered_total = 0      # Theme 3: matches dropped (all-generic keywords)
    track_record_gated_total = 0    # Theme 2: no-footprint faculty gated off major grants
    # Cost of the semantic confidence floor, accumulated per grant (2026-08-18)
    _sem_candidates_total = 0       # cleared the similarity threshold
    _sem_above_conf_total = 0       # ...and also cleared min_semantic_confidence
    _sem_lost_total = 0             # ...but were dropped by that floor
    _sem_lost_45_49 = 0             # of those, the band a floor of 45 would recover
    clinical_basic_suppressed_total = 0   # Theme 1: basic-only faculty off clinical grants
    clinical_basic_probe_total = 0        # report-only center-type probe hits (never dropped)

    skipped_irrelevant = 0
    skipped_admin = 0
    skipped_ineligible = 0
    ineligible_breakdown = {}

    # Compile UMB-eligibility patterns once per run (config-driven).
    ineligible_patterns = _compile_ineligible_patterns(
        matching_cfg.get("ineligible_grant_patterns", [])
    )
    ineligible_text_patterns = _compile_ineligible_patterns(
        matching_cfg.get("ineligible_eligibility_text_patterns", [])
    )
    ineligible_synopsis_patterns = _compile_ineligible_patterns(
        matching_cfg.get("ineligible_synopsis_patterns", [])
    )

    for grant in grants:
        # ── Biomedical relevance pre-filter ──────────────────────────────────
        relevant, reason = _is_biomedically_relevant(grant)
        if not relevant:
            logger.info(
                f"  SKIPPED (not biomedical): '{grant['title'][:60]}' — {reason}"
            )
            # Standardised line parsed by grant_matcher_diagnostics.py
            if "nav" in reason.lower() or "navigation" in grant.get("title","").lower():
                print(f"Dropped: nav_page_detected — {grant['title'][:60]}")
            skipped_irrelevant += 1
            _diag["skipped_grants"]["irrelevant"].append({
                "title":  grant.get("title", ""),
                "agency": grant.get("agency", ""),
                "number": grant.get("number", ""),
                "link":   grant.get("link", ""),
                "reason": reason,
            })
            continue

        # ── UMB-specific eligibility filter ──────────────────────────────────
        # Skip grants UMB faculty are not eligible to apply for (resource-limited
        # institutions only, IDeA-state only, sole-source renewals, SuRE program,
        # NCORP Community Sites, trainee/dissertation/F-series fellowships, etc.).
        eligible, reason = _is_institutionally_eligible(
            grant.get("title", ""), ineligible_patterns,
            grant.get("eligibility_desc") or "", ineligible_text_patterns,
            grant.get("synopsis") or "", ineligible_synopsis_patterns)
        if not eligible:
            logger.info(
                f"  SKIPPED (UMB ineligible: {reason}): '{grant['title'][:60]}'"
            )
            skipped_ineligible += 1
            ineligible_breakdown[reason] = ineligible_breakdown.get(reason, 0) + 1
            _diag["skipped_grants"]["ineligible"].append({
                "title":  grant.get("title", ""),
                "agency": grant.get("agency", ""),
                "number": grant.get("number", ""),
                "link":   grant.get("link", ""),
                "reason": reason,
            })
            continue

        # ── Administrative notice filter ─────────────────────────────────────
        # NIH "Notice of Correction/Change/Update" etc. are administrative
        # amendments, not actual funding opportunities faculty can apply to.
        title_lower = grant["title"].lower().strip()
        is_admin_notice = False
        for prefix in _ADMIN_TITLE_PREFIXES:
            if title_lower.startswith(prefix):
                is_admin_notice = True
                break
        if is_admin_notice:
            logger.info(
                f"  SKIPPED (admin notice): '{grant['title'][:60]}'"
            )
            skipped_admin += 1
            skipped_irrelevant += 1  # count in the same bucket for diagnostics
            _diag["skipped_grants"]["admin"].append({
                "title":  grant.get("title", ""),
                "agency": grant.get("agency", ""),
                "number": grant.get("number", ""),
                "link":   grant.get("link", ""),
            })
            continue

        # Cap overly long scraped page text (some NSF/foundation pages carry the
        # whole page) so a single grant can't match hundreds of faculty at
        # inflated confidence. Applied in-place so _keyword_matches_for_grant,
        # which re-reads searchable_text, sees the same bound. searchable_text is
        # internal only (not persisted/emailed), so truncating here is safe.
        if max_grant_chars and grant.get("searchable_text"):
            grant["searchable_text"] = grant["searchable_text"][:max_grant_chars]

        grant_text  = normalize(grant["searchable_text"])
        grant_title = normalize(grant["title"])

        # Per-grant scoring context for phrase-aware confidence. title_tokens are
        # the grant title's meaningful (long, non-stop) words — the components of
        # its core concept, used to demote isolated single-word matches.
        all_stops_ctx = stop_words | dynamic_stops
        title_tokens  = {t for t in grant_title.split()
                         if len(t) >= min_kw_len and t not in all_stops_ctx}
        scoring_ctx = {
            "stops":          all_stops_ctx,
            "min_kw_len":     min_kw_len,
            "title_tokens":   title_tokens,
            "cfg":            phrase_cfg,
            "single_kw_mult": single_kw_mult,
            "sem_conf_range": (sem_sim_low, sem_sim_high),
            "kw_weights_by_name": kw_weights_by_name,
        }

        context_dropped = []
        idf_dropped = set()
        keyword_matches = _keyword_matches_for_grant(
            grant, faculty, stop_words, min_kw_len, idf_table, dynamic_stops,
            context_terms=context_terms, context_dropped=context_dropped,
            scoring_ctx=scoring_ctx, min_idf=min_idf_match, idf_dropped=idf_dropped,
        )
        if idf_dropped:
            _diag["idf_filtered_keywords"].append({
                "grant_title": grant["title"][:80],
                "count":       len(idf_dropped),
                "keywords":    sorted(idf_dropped)[:15],
            })
        if context_dropped:
            context_filtered_total += len(context_dropped)
            _diag["context_filtered"].append({
                "grant_title": grant["title"][:80],
                "count":       len(context_dropped),
                "sample":      context_dropped[:40],
            })

        # ── Semantic pass: one cosine-similarity vector for ALL faculty ──────
        # sim_by_name powers two things: (1) semantic-only matches for faculty the
        # keyword pass missed, and (2) upgrading keyword matches that also clear the
        # threshold to match_type="both" (the agreement boost). See _merge_match_dicts.
        sim_by_name = {}
        semantic_matches = {}
        sem_score_info = None
        if sem_enabled:
            try:
                from embedder import grant_similarity_map, is_available
                if is_available():
                    sim_by_name = grant_similarity_map(grant, faculty)
            except ImportError:
                sim_by_name = {}

            sem_candidate_confidences = []
            if sim_by_name:
                # (1) Semantic-only matches: above threshold and not keyword-matched
                for name, sim in sim_by_name.items():
                    if sim < sem_threshold or name in keyword_matches:
                        continue
                    fac = faculty_by_name.get(name)
                    if fac is None:
                        continue
                    confidence = _compute_confidence(
                        [], idf_table, grant_text, grant_title,
                        similarity_score=sim, match_type="semantic",
                        scoring_ctx=scoring_ctx,
                    )
                    semantic_matches[name] = Match(
                        faculty_name       = name,   # exact key — see keyword-path note
                        is_staff           = bool(fac.get("is_staff")),
                        faculty_url        = fac.get("url", ""),
                        # unescape: see keyword-path note — covers pre-08/04 cache
                        faculty_department = _html.unescape(fac.get("department", "")),
                        faculty_email      = fac.get("email", ""),
                        matched_keywords   = [],
                        match_score        = 0,
                        match_type         = "semantic",
                        similarity_score   = sim,
                        confidence_score   = confidence,
                    )
                    # Record the confidence of every semantic candidate that cleared
                    # the similarity threshold, so the diagnostic can report how many
                    # are then lost at min_semantic_confidence. Without this the
                    # 08-17 review could see that candidates existed but not how
                    # many the floor was costing — the number that decides whether
                    # the pilot floor of 50 is set correctly.
                    sem_candidate_confidences.append(confidence)

                # ── Semantic diagnostic: score distribution ───────────────────
                try:
                    import numpy as np
                    vals  = list(sim_by_name.values())
                    items = sorted(sim_by_name.items(), key=lambda x: -x[1])
                    sem_score_info = {
                        "grant_title": grant["title"][:80],
                        "max": round(float(max(vals)), 4) if vals else 0,
                        "p95": round(float(np.percentile(vals, 95)), 4) if vals else 0,
                        "p90": round(float(np.percentile(vals, 90)), 4) if vals else 0,
                        "median": round(float(np.median(vals)), 4) if vals else 0,
                        "above_threshold": sum(1 for s in vals if s >= sem_threshold),
                        "above_050": sum(1 for s in vals if s >= 0.50),
                        "above_055": sum(1 for s in vals if s >= 0.55),
                        "above_060": sum(1 for s in vals if s >= 0.60),
                        "above_065": sum(1 for s in vals if s >= 0.65),
                        "top_5": [(name, round(float(s), 4)) for name, s in items[:5]],
                        # How the semantic-confidence floor lands on the candidates
                        # that cleared the similarity threshold. `lost_to_floor` is
                        # the cost of min_semantic_confidence for this grant.
                        "candidates": len(sem_candidate_confidences),
                        "above_confidence": sum(1 for c in sem_candidate_confidences
                                                if c >= min_sem_conf),
                        "lost_to_floor": sum(1 for c in sem_candidate_confidences
                                             if c < min_sem_conf),
                        "min_semantic_confidence": min_sem_conf,
                        # Where the losers sit, so it is obvious whether they cluster
                        # just under the floor (floor too high) or far below it.
                        "lost_confidence_bands": {
                            band: sum(1 for c in sem_candidate_confidences
                                      if lo <= c < hi)
                            for band, lo, hi in (("<35", 0, 35), ("35-39", 35, 40),
                                                 ("40-44", 40, 45), ("45-49", 45, 50))
                            if band
                        },
                    }
                    _diag["semantic_score_distributions"].append(sem_score_info)
                    _sem_candidates_total += sem_score_info["candidates"]
                    _sem_above_conf_total += sem_score_info["above_confidence"]
                    _sem_lost_total       += sem_score_info["lost_to_floor"]
                    _sem_lost_45_49       += sem_score_info["lost_confidence_bands"].get("45-49", 0)
                    logger.info(
                        f"  Semantic scores: max={sem_score_info['max']:.3f} "
                        f"p95={sem_score_info['p95']:.3f} "
                        f"above {sem_threshold}={sem_score_info['above_threshold']}"
                    )
                except Exception as e:
                    logger.debug(f"  Semantic diagnostic skipped: {e}")

        all_matches = _merge_match_dicts(
            keyword_matches, semantic_matches, idf_table, grant_text, grant_title,
            sim_by_name=sim_by_name, sem_threshold=sem_threshold,
            scoring_ctx=scoring_ctx,
        )

        # ── Faculty feedback suppression (2026-09-23) ────────────────────────
        # A match the faculty member already rated "Not relevant" — same grant
        # number, or the same call re-posted under the same title — is never
        # delivered to them again. Applied before any scoring so it cannot be
        # out-ranked back in.
        if all_matches and feedback_idx and (feedback_idx["suppress"] or feedback_idx["suppress_titles"]):
            gnum = (grant.get("number") or grant.get("id") or "").strip()
            gtitle_n = feedback_idx["norm_title"](grant.get("title", ""))
            kept, dropped = [], []
            for m in all_matches:
                em = (m.faculty_email or "").lower()
                if em and ((em, gnum) in feedback_idx["suppress"]
                           or (em, gtitle_n) in feedback_idx["suppress_titles"]):
                    dropped.append(m)
                else:
                    kept.append(m)
            if dropped:
                all_matches = kept
                feedback_suppressed_total += len(dropped)
                _diag["feedback_suppressed"].append({
                    "grant_title": grant["title"][:80],
                    "count":       len(dropped),
                    "sample":      [m.faculty_name for m in dropped[:40]],
                })

        # ── Theme 2: research track-record weighting + hard gate ─────────────
        # Re-weight each match by the faculty member's external footprint, then
        # hard-drop faculty whose footprint is too thin for the grant type. Two
        # gate tiers: PI-track-record grants (K12/KL2/T32/T35) require nih-tier
        # (drop "none" AND "pub"); major-mechanism grants (R01/U/P/DoD) drop only
        # "none". Runs before the histogram/filters so weighting flows through.
        grant_requires_nih = gate_pi and _is_major_mechanism(grant, pi_track_rx)
        grant_is_major     = gate_major and _is_major_mechanism(grant, major_mech_rx)
        gate_reason = ("pi-track-record: requires NIH-funded PI" if grant_requires_nih
                       else ("major-mechanism: requires research footprint" if grant_is_major
                             else ""))
        if all_matches:
            gated_here = []
            reweighted = []
            for m in all_matches:
                fac  = faculty_by_name.get(m.faculty_name, {})
                tier = _research_tier(fac)
                if grant_requires_nih and tier in ("none", "self", "pub"):
                    gated_here.append(m.faculty_name)
                    continue
                if grant_is_major and tier in ("none", "self"):
                    gated_here.append(m.faculty_name)
                    continue
                mult = tier_mult.get(tier, 1.0)
                if mult != 1.0:
                    new_conf = min(round(m.confidence_score * mult), 99)
                    m = m._replace(confidence_score=new_conf)
                reweighted.append(m)
            # keep ranking consistent after re-scoring
            reweighted.sort(key=lambda m: (
                -m.confidence_score,
                0 if m.match_type == "both" else (1 if m.match_type == "keyword" else 2),
                -m.similarity_score,
            ))
            all_matches = reweighted
            if gated_here:
                track_record_gated_total += len(gated_here)
                _diag["track_record_gated"].append({
                    "grant_title": grant["title"][:80],
                    "reason":      gate_reason,
                    "count":       len(gated_here),
                    "sample":      gated_here[:40],
                })

        # ── Theme 1: clinical-required grant × basic-only faculty suppression ─
        # When the grant requires human-subjects/clinical/registry/services work,
        # drop matches from faculty classified purely basic-science. report_only
        # logs the would-be drops without removing them (validation mode).
        # 2026-10-16: a second, REPORT-ONLY pattern group (center-type calls:
        # coordinating / engagement / outreach centers) audits the same
        # basic-only faculty without dropping them. The live patterns win
        # when both match. Entries carry probe=<pattern> so the two are
        # distinguishable in the diagnostic.
        if all_matches and cb_filter and basic_only_names:
            live_hit = _grant_is_clinical_required(grant, cb_filter)
            probe_hit = None if live_hit else _grant_clinical_probe_hit(grant, cb_filter)
            if live_hit or probe_hit:
                suppressed_here = [m.faculty_name for m in all_matches
                                   if m.faculty_name in basic_only_names]
                if suppressed_here:
                    drop = live_hit and not cb_filter["report_only"]
                    if drop:
                        all_matches = [m for m in all_matches
                                       if m.faculty_name not in basic_only_names]
                    if live_hit:
                        clinical_basic_suppressed_total += len(suppressed_here)
                    else:
                        clinical_basic_probe_total += len(suppressed_here)
                    _diag["clinical_basic_suppressed"].append({
                        "grant_title": grant["title"][:80],
                        "report_only": not drop,
                        "probe":       probe_hit,
                        "count":       len(suppressed_here),
                        "sample":      suppressed_here[:40],
                    })

        # ── Semantic distinctive-concept guard ───────────────────────────────
        # Demote SEMANTIC-ONLY matches when the grant is about a distinctive
        # concept (e.g. cancer) but the faculty's text shows no evidence of it.
        # This catches the kidney-disease-vs-kidney-cancer confusion that
        # publication-enriched embeddings reintroduce on the semantic channel,
        # which the keyword phrase-scoring fix cannot reach. Keyword/"both"
        # matches are lexically grounded and are left untouched.
        if all_matches and concept_guard:
            active_groups = _active_concept_groups(grant, concept_guard)
            if active_groups:
                guarded_here = []
                rescored = []
                for m in all_matches:
                    if m.match_type == "semantic":
                        txt = _faculty_evidence_text(faculty_by_name.get(m.faculty_name, {}))
                        missing = [g["name"] for g in active_groups
                                   if not any(rx.search(txt) for rx in g["evidence"])]
                        if missing:
                            new_conf = max(int(round(m.confidence_score * concept_guard["demote"])), 0)
                            m = m._replace(confidence_score=new_conf)
                            guarded_here.append((m.faculty_name, missing))
                    rescored.append(m)
                if guarded_here:
                    rescored.sort(key=lambda m: (
                        -m.confidence_score,
                        0 if m.match_type == "both" else (1 if m.match_type == "keyword" else 2),
                        -m.similarity_score,
                    ))
                    all_matches = rescored
                    concept_guarded_total += len(guarded_here)
                    _diag["semantic_concept_guarded"].append({
                        "grant_title": grant["title"][:80],
                        "groups":      sorted({g for _, gs in guarded_here for g in gs}),
                        "count":       len(guarded_here),
                        "sample":      [n for n, _ in guarded_here[:40]],
                    })

        # ── Confidence histogram (before filtering) ──────────────────────────
        if all_matches:
            conf_scores = [m.confidence_score for m in all_matches]
            histogram = {}
            for floor in [20, 25, 30, 35, 40, 45, 50, 60, 70, 80]:
                histogram[f">={floor}%"] = sum(1 for c in conf_scores if c >= floor)
            _diag["confidence_histograms"].append({
                "grant_title": grant["title"][:80],
                "total_before_filter": len(all_matches),
                "histogram": histogram,
                "avg_confidence": round(sum(conf_scores) / len(conf_scores), 1),
            })

        # Apply minimum confidence filter. Semantic-only matches use their own
        # floor (min_sem_conf) so a paraphrase match that cleared semantic_threshold
        # isn't killed by the keyword-oriented min_confidence_score; keyword/both
        # matches use min_confidence.
        if min_confidence > 0 or min_sem_conf > 0:
            before = len(all_matches)
            _raw_match_count += before          # tally before filtering
            all_matches = [
                m for m in all_matches
                if m.confidence_score >= (min_sem_conf if m.match_type == "semantic"
                                          else min_confidence)
            ]
            suppressed += before - len(all_matches)
        else:
            _raw_match_count += len(all_matches)

        # ── Single-keyword quality filter ────────────────────────────────────
        # Matches based on a single keyword are low-signal — require higher
        # confidence (50%) to be included. Multi-keyword matches (2+) are kept
        # at the normal min_confidence threshold.
        # This eliminates noise like matching on "change" or "extension" alone
        # while keeping genuinely specific single-keyword matches.
        single_kw_min = 50
        before_single = len(all_matches)
        all_matches = [
            m for m in all_matches
            if m.match_type != "keyword"                  # semantic/both always pass
            or len(m.matched_keywords) >= 2                # multi-keyword always pass
            or m.confidence_score >= single_kw_min         # high-conf single-kw pass
        ]
        suppressed += before_single - len(all_matches)

        # ── Agency corroboration gate (2026-09-22) ───────────────────────────
        # Programme-delivery agencies (DOJ family) publish calls whose text is
        # full of clinical vocabulary ("traumatic brain injury", "substance
        # use") but whose work is court/programme administration. A keyword hit
        # there is not evidence of fit, so keyword-only matches are dropped;
        # "both" and "semantic" carry embedding evidence and pass. See
        # TUNING_LOG 2026-09-22.
        if all_matches and corroboration_agencies:
            agency_lc = (grant.get("agency") or "").lower()
            hit = next((a for a in corroboration_agencies if a in agency_lc), None)
            if hit:
                gated = [m for m in all_matches if m.match_type == "keyword"]
                if gated:
                    all_matches = [m for m in all_matches if m.match_type != "keyword"]
                    corroboration_gated_total += len(gated)
                    _diag["corroboration_gated"].append({
                        "grant_title": grant["title"][:80],
                        "agency":      (grant.get("agency") or "")[:80],
                        "matched_on":  hit,
                        "count":       len(gated),
                        "kept":        len(all_matches),
                        "sample":      [f"{m.faculty_name} ({m.confidence_score}%)"
                                        for m in gated[:40]],
                    })
                    logger.info(
                        f"  Corroboration gate: dropped {len(gated)} keyword-only match(es) on "
                        f"'{grant['title'][:50]}...' (agency matched '{hit}'); {len(all_matches)} kept"
                    )

        # ── Per-grant match cap ──────────────────────────────────────────────
        if max_per_grant and len(all_matches) > max_per_grant:
            original_count = len(all_matches)
            all_matches.sort(key=lambda m: -m.confidence_score)
            all_matches = all_matches[:max_per_grant]
            _diag["grants_capped"].append({
                "grant_title": grant["title"][:80],
                "original": original_count,
                "capped_to": max_per_grant,
                "min_conf_kept": all_matches[-1].confidence_score if all_matches else 0,
            })
            logger.info(
                f"  Capped '{grant['title'][:50]}...' from {original_count} to {max_per_grant} matches"
            )

        # ── Semantic match evidence (2026-08-04) ─────────────────────────────
        # Fill the blank "Matched Keywords" cell on semantic-only matches with
        # the faculty's own profile terms closest to this grant ("≈ term"), so
        # faculty see WHY they were matched. Runs after the cap so only
        # delivered rows pay the embedding cost; failures leave the cell blank.
        if sem_enabled and sim_by_name:
            try:
                from embedder import semantic_evidence
                topicless = _grant_is_topicless(grant, generic_guard)
                all_matches, guarded_here = _fill_semantic_evidence(
                    all_matches, grant, faculty_by_name, semantic_evidence,
                    generic_guard, min_sem_conf, grant_topicless=topicless,
                )
                if guarded_here:
                    generic_guarded_total += len(guarded_here)
                    _diag["semantic_generic_guarded"].append({
                        "grant_title": grant["title"][:80],
                        "reason":      "topic-less mechanism" if topicless else "generic evidence",
                        "count":       len(guarded_here),
                        "sample":      [f"{n} ({c}%: {', '.join(ev[:3])})"
                                        for n, c, ev in guarded_here[:40]],
                    })
            except Exception as e:
                logger.warning(f"semantic evidence generation failed: {e}")

        if all_matches:
            for m in all_matches:
                if m.match_type == "both":      both    += 1
                elif m.match_type == "keyword": kw_only += 1
                else:                           sem_only += 1

            results.append({"grant": grant, "matches": all_matches})
            avg_conf = round(sum(m.confidence_score for m in all_matches) / len(all_matches))
            logger.info(
                f"  '{grant['title'][:55]}...' -> "
                f"{len(all_matches)} matches "
                f"(kw:{len(keyword_matches)} sem:{len(semantic_matches)}) "
                f"avg confidence: {avg_conf}%"
            )

            # ── Per-grant diagnostic summary ─────────────────────────────────
            _diag["per_grant"].append({
                "grant_title": grant["title"][:120],
                "keyword_matches": len(keyword_matches),
                "semantic_matches": len(semantic_matches),
                "after_confidence_filter": len(all_matches),
                "avg_confidence": avg_conf,
            })

    # ── Per-faculty per-run cap (2026-09-22) ────────────────────────────────
    # A run that lands the same person on many grants at once is almost always
    # one broad vocabulary hit repeated, not many genuine fits. Keep each
    # faculty member's top `max_per_faculty` grants for the run.
    faculty_capped_total = 0
    if max_per_faculty > 0 and results:
        results, capped_info = _apply_per_faculty_cap(results, max_per_faculty)
        if capped_info:
            faculty_capped_total = sum(c["dropped"] for c in capped_info)
            _diag["faculty_capped"] = capped_info
            # Recount delivered matches and refresh the per-grant rollup, which
            # was appended in the same order as `results` (one entry each).
            kw_only = sem_only = both = 0
            per_grant = _diag["per_grant"]
            aligned = len(per_grant) == len(results)
            refreshed, survivors = [], []
            for i, r in enumerate(results):
                ms = r["matches"]
                if not ms:
                    continue
                survivors.append(r)
                for m in ms:
                    if m.match_type == "both":      both    += 1
                    elif m.match_type == "keyword": kw_only += 1
                    else:                           sem_only += 1
                if aligned:
                    pg = per_grant[i]
                    pg["after_confidence_filter"] = len(ms)
                    pg["avg_confidence"] = round(sum(m.confidence_score for m in ms) / len(ms))
                    refreshed.append(pg)
            results = survivors
            if aligned:
                _diag["per_grant"] = refreshed
            logger.info(
                f"  Per-faculty cap ({max_per_faculty}/run): trimmed {faculty_capped_total} "
                f"match(es) across {len(capped_info)} faculty"
            )

    total_matches = kw_only + sem_only + both
    logger.info(
        f"Matching complete: {len(results)}/{len(grants)} grants matched | "
        f"{total_matches} faculty matches "
        f"(keyword-only: {kw_only}, semantic-only: {sem_only}, both: {both})"
    )
    if skipped_irrelevant:
        logger.info(f"  {skipped_irrelevant} grant(s) skipped — not biomedically relevant to UMSOM")
    if skipped_admin:
        logger.info(f"  ({skipped_admin} of those were administrative notices)")
    if suppressed:
        logger.info(f"  {suppressed} faculty matches suppressed by min_confidence={min_confidence}% filter")
    if context_filtered_total:
        logger.info(f"  {context_filtered_total} matches dropped — generic-only keywords (context filter)")
    if track_record_gated_total:
        logger.info(f"  {track_record_gated_total} matches gated — no research footprint on major-mechanism grant")
    if clinical_basic_suppressed_total:
        _ro = " (report-only)" if (cb_filter and cb_filter["report_only"]) else ""
        logger.info(f"  {clinical_basic_suppressed_total} matches suppressed — basic-only faculty on clinical-required grant{_ro}")
    if clinical_basic_probe_total:
        logger.info(f"  {clinical_basic_probe_total} matches flagged (report-only) — basic-only faculty on center-type call")
    if concept_guarded_total:
        logger.info(f"  {concept_guarded_total} semantic matches demoted — distinctive-concept guard (e.g. kidney-disease vs cancer)")
    if corroboration_gated_total:
        logger.info(f"  {corroboration_gated_total} keyword-only matches dropped — agency requires semantic corroboration")
    if generic_guarded_total:
        logger.info(f"  {generic_guarded_total} semantic-only matches demoted — evidence was all generic vocabulary")
    if feedback_suppressed_total:
        logger.info(f"  {feedback_suppressed_total} matches suppressed — faculty rated the pair Not relevant")
    if faculty_capped_total:
        logger.info(f"  {faculty_capped_total} matches trimmed — per-faculty cap of {max_per_faculty} grants per run")

    # ── Standardised diagnostic log lines (parsed by grant_matcher_diagnostics.py) ──
    print(f"Processing {_faculty_count} faculty")
    print(f"Scraped {len(grants)} grants")
    print(f"{_raw_match_count} raw matches found")
    print(f"{total_matches} matches after filter")

    if persist:
        _save_match_results(results, len(grants), sem_enabled, config=config)

    # ── Store diagnostic data for main.py to access ──────────────────────────
    global _last_diagnostic, _last_rematch_diagnostic
    _diag["summary"] = {
        "faculty_count": _faculty_count,
        "grants_checked": len(grants),
        "grants_matched": len(results),
        "grants_skipped_irrelevant": skipped_irrelevant,
        "grants_skipped_admin": skipped_admin,
        "grants_skipped_ineligible": skipped_ineligible,
        "ineligible_breakdown": ineligible_breakdown,
        "raw_matches": _raw_match_count,
        "matches_after_filter": total_matches,
        "suppressed_by_confidence": suppressed,
        "context_filtered": context_filtered_total,
        "track_record_gated": track_record_gated_total,
        "clinical_basic_suppressed": clinical_basic_suppressed_total,
        "clinical_basic_probe": clinical_basic_probe_total,
        "semantic_concept_guarded": concept_guarded_total,
        "corroboration_gated": corroboration_gated_total,
        "faculty_capped": faculty_capped_total,
        "feedback_suppressed": feedback_suppressed_total,
        "semantic_generic_guarded": generic_guarded_total,
        "keyword_only": kw_only,
        "semantic_only": sem_only,
        "both": both,
        # Run-level rollup of what min_semantic_confidence costs. Added 2026-08-18
        # so the floor can be judged on evidence: semantic_candidates cleared the
        # similarity threshold, semantic_lost_to_floor were then dropped by the
        # confidence floor, and semantic_lost_45_49 is the band that a floor of
        # 45 would recover. See TUNING_LOG 2026-08-18.
        "semantic_candidates": _sem_candidates_total,
        "semantic_above_confidence": _sem_above_conf_total,
        "semantic_lost_to_floor": _sem_lost_total,
        "semantic_lost_45_49": _sem_lost_45_49,
        "min_semantic_confidence": min_sem_conf,
        "run_duration_s": round(time.time() - _run_start_time, 1),
    }
    if persist:
        _last_diagnostic = _diag
    else:
        _last_rematch_diagnostic = _diag

    return results


def get_last_diagnostic() -> dict:
    """Return diagnostic data from the most recent find_matches() run."""
    return _last_diagnostic


def get_last_rematch_diagnostic() -> dict:
    """Diagnostic from the most recent find_matches(persist=False) run."""
    return _last_rematch_diagnostic


def load_recent_matched_results(days: int) -> list:
    """
    Rebuild the {"grant": ..., "matches": [...]} structure (as produced by
    find_matches and consumed by emailer.send_email) from the persisted
    match_results.json, limited to matches recorded in the last `days` days.

    Used to build the weekly Tuesday roundup so weekly recipients see every
    grant matched over the past 7 days — not just whatever was newly found on
    the morning the email is sent. Faculty are de-duplicated per grant, keeping
    the highest-confidence entry; matches within each grant are sorted by
    confidence descending.

    Returns a list ordered by each grant's best confidence (descending).
    Returns [] if the store is missing/empty or nothing falls in the window.
    """
    try:
        if not Path(MATCHES_FILE).exists():
            return []
        with open(MATCHES_FILE) as f:
            entries = json.load(f)
    except Exception as e:
        logger.warning(f"Could not read {MATCHES_FILE} for roundup: {e}")
        return []

    if not isinstance(entries, list):
        return []

    cutoff = datetime.utcnow() - timedelta(days=days)

    # Group entries by grant, keeping best confidence per faculty member.
    grants_by_id: dict = {}          # grant_id -> grant dict
    matches_by_grant: dict = {}      # grant_id -> {faculty_name -> match dict}

    for e in entries:
        ts = e.get("timestamp", "")
        try:
            if datetime.fromisoformat(ts) < cutoff:
                continue
        except (ValueError, TypeError):
            continue  # unparseable timestamp — skip rather than guess

        gid = e.get("grant_id", "") or e.get("grant_link", "") or e.get("grant_title", "")
        if not gid:
            continue

        if gid not in grants_by_id:
            grants_by_id[gid] = {
                "id":            e.get("grant_id", ""),
                "title":         e.get("grant_title", ""),
                "agency":        e.get("grant_agency", ""),
                "number":        e.get("grant_number", ""),
                "link":          e.get("grant_link", ""),
                "close_date":    e.get("grant_close_date", ""),
                "open_date":     e.get("grant_open_date", ""),
                "award_ceiling": e.get("grant_award_ceiling", ""),
                "synopsis":      e.get("grant_synopsis", ""),
                "forecast":      bool(e.get("grant_forecast")),
                "forecast_nofo_date": e.get("grant_forecast_nofo_date", ""),
            }
            matches_by_grant[gid] = {}

        fac_key = e.get("faculty_name", "") or e.get("faculty_email", "")
        if not fac_key:
            continue
        match = {
            "faculty_name":       e.get("faculty_name", ""),
            "faculty_url":        e.get("faculty_url", ""),
            "faculty_department": e.get("faculty_department", ""),
            "faculty_email":      e.get("faculty_email", ""),
            "matched_keywords":   e.get("matched_keywords", []),
            "match_score":        e.get("match_score", 0),
            "match_type":         e.get("match_type", "keyword"),
            "similarity_score":   e.get("similarity_score", 0.0),
            "confidence_score":   e.get("confidence_score", 0),
        }
        existing = matches_by_grant[gid].get(fac_key)
        if existing is None or match["confidence_score"] > existing["confidence_score"]:
            matches_by_grant[gid][fac_key] = match

    results = []
    for gid, grant in grants_by_id.items():
        matches = sorted(
            matches_by_grant[gid].values(),
            key=lambda m: -m["confidence_score"],
        )
        if matches:
            results.append({"grant": grant, "matches": matches})

    # Order grants by their best (first) match confidence, descending.
    results.sort(key=lambda r: -(r["matches"][0]["confidence_score"] if r["matches"] else 0))

    logger.info(
        f"Roundup: rebuilt {len(results)} grant(s) with matches from the last {days} days "
        f"({MATCHES_FILE})"
    )
    return results


# ── Weekly roundup: re-match, else re-filter (2026-09-30) ────────────────────
# The Tuesday roundup used to be a replay of match_results.json: every row
# went out exactly as scored on the morning it was found, under whatever rules
# were live that morning. A gate or term shipped on Wednesday could not reach
# it, and most faculty only read the weekly. The 2026-09-29 weekly led with 40
# DOJ rows recorded on 09-22 hours before the corroboration gate went live.
#
# Now: grants fetched in the window are kept with full text (grant_store) and
# re-matched under today's config/roster/feedback. Stored rows whose grant has
# no full text (the first week after deploy, or a store gap) are kept but
# passed through the gates that need only what match_results.json holds.

def _grant_blocked_outright(grant: dict) -> tuple[bool, str]:
    """The unconditional parts of _is_biomedically_relevant only — non-bio
    title terms and the agency block-list. The vocabulary requirement is NOT
    applied: stored rows carry a 500-char synopsis, and a grant that passed on
    a term deeper in its text must not be dropped for the truncation."""
    agency = (grant.get("agency") or "").lower().strip()
    title  = (grant.get("title")  or "").lower()
    for term, pattern in _NONBIO_TITLE_RX:
        if pattern.search(title):
            return True, f"non-biomedical topic term: '{term}'"
    for term, pattern in _AGENCY_ALLOW_OVERRIDE_RX:
        if pattern.search(agency):
            return True, f"blocked agency term: '{term}'"
    for allowed, pattern in _AGENCY_ALLOW_RX:
        if pattern.search(agency):
            return False, ""
    for blocked, pattern in _AGENCY_BLOCK_RX:
        if pattern.search(agency):
            return True, f"blocked agency term: '{blocked}'"
        if blocked not in _AGENCY_ONLY_BLOCK and pattern.search(title):
            return True, f"blocked title term: '{blocked}'"
    return False, ""


def refilter_stored_results(results: list, config: dict = None) -> tuple[list, dict]:
    """Re-apply the cheap current gates to roundup rows rebuilt from
    match_results.json: title/agency block terms, UMB-eligibility patterns,
    faculty feedback suppression, the DOJ corroboration gate, the context
    filter (keyword-only rows whose every term is generic) and the generic-
    evidence guard on semantic-only rows. Scores are not recomputed.

    Returns (results, audit). Rows are dicts as load_recent_matched_results
    produces them."""
    matching_cfg = (config or {}).get("matching", {})
    ineligible_rx = _compile_ineligible_patterns(matching_cfg.get("ineligible_grant_patterns", []))
    ineligible_text_rx = _compile_ineligible_patterns(matching_cfg.get("ineligible_eligibility_text_patterns", []))
    ineligible_syn_rx = _compile_ineligible_patterns(matching_cfg.get("ineligible_synopsis_patterns", []))
    corroboration = [str(a).lower().strip()
                     for a in (matching_cfg.get("corroboration_required_agencies") or [])
                     if str(a).strip()]
    context_terms = {normalize(t).strip() for t in matching_cfg.get("context_dependent_terms", [])}
    guard = _compile_semantic_generic_guard(matching_cfg.get("semantic_generic_guard", {}))
    min_conf = matching_cfg.get("min_confidence_score", 35)
    min_sem_conf = matching_cfg.get("min_semantic_confidence", DEFAULT_MIN_SEMANTIC_CONFIDENCE)
    if min_sem_conf is None:
        min_sem_conf = min_conf
    feedback_idx = None
    try:
        from feedback_store import load_feedback_index
        feedback_idx = load_feedback_index(config)
    except Exception as e:
        logger.warning(f"Feedback store unavailable for re-filter: {e}")

    dropped = {"blocked_grant": 0, "ineligible_grant": 0, "feedback": 0,
               "corroboration": 0, "context": 0, "generic_evidence": 0}
    grants_dropped = []
    out = []
    for r in results:
        grant = r.get("grant", {}) or {}
        title = grant.get("title", "")
        blocked, why = _grant_blocked_outright(grant)
        if blocked:
            dropped["blocked_grant"] += len(r.get("matches", []))
            grants_dropped.append(f"{title[:70]} ({why})")
            continue
        eligible, why = _is_institutionally_eligible(title, ineligible_rx,
                                                     grant.get("eligibility_desc") or "", ineligible_text_rx,
                                                     grant.get("synopsis") or "", ineligible_syn_rx)
        if not eligible:
            dropped["ineligible_grant"] += len(r.get("matches", []))
            grants_dropped.append(f"{title[:70]} (ineligible: {why})")
            continue

        agency_lc = (grant.get("agency") or "").lower()
        corroborate = any(a in agency_lc for a in corroboration)
        gnum = (grant.get("number") or grant.get("id") or "").strip()
        gtitle_n = feedback_idx["norm_title"](title) if feedback_idx else ""
        topicless = _grant_is_topicless(grant, guard)

        kept = []
        for m in r.get("matches", []):
            mt = m.get("match_type", "keyword")
            kws = [str(k) for k in (m.get("matched_keywords") or [])]
            em = (m.get("faculty_email") or "").lower()
            if feedback_idx and em and (
                    (em, gnum) in feedback_idx["suppress"]
                    or (gtitle_n and (em, gtitle_n) in feedback_idx["suppress_titles"])):
                dropped["feedback"] += 1
                continue
            if corroborate and mt == "keyword":
                dropped["corroboration"] += 1
                continue
            if mt == "keyword" and context_terms and kws and all(
                    normalize(k).strip() in context_terms for k in kws):
                dropped["context"] += 1
                continue
            if mt == "semantic" and guard:
                evidence = [k[1:].strip() for k in kws if k.startswith("\u2248")]
                if topicless or (evidence and _evidence_is_generic(evidence, guard)):
                    new_conf = max(int(round(m.get("confidence_score", 0) * guard["demote"])), 0)
                    if new_conf < min_sem_conf:
                        dropped["generic_evidence"] += 1
                        continue
                    m = dict(m, confidence_score=new_conf)
            kept.append(m)
        if kept:
            kept.sort(key=lambda m: -m.get("confidence_score", 0))
            out.append({"grant": grant, "matches": kept})
        else:
            grants_dropped.append(f"{title[:70]} (every row gated)")

    audit = {"rows_dropped": dropped, "grants_dropped": grants_dropped[:20]}
    return out, audit


_REMATCH_GATE_KEYS = ("track_record_gated", "context_filtered", "corroboration_gated",
                      "feedback_suppressed", "clinical_basic_suppressed", "faculty_capped",
                      "semantic_generic_guarded", "semantic_concept_guarded", "grants_capped")


def _rematch_diag_excerpt(rd: dict) -> dict:
    """The part of the weekly re-match diagnostic worth keeping in the archive:
    the summary counters and the gate samples (capped per gate)."""
    out = {"summary": dict(rd.get("summary") or {})}
    for k in _REMATCH_GATE_KEYS:
        out[k] = list(rd.get(k) or [])[:40]
    # 2026-11-16: the per-grant cosine distribution, so a shift in the semantic
    # channel (the v7 embedding inflation went unseen for a week) shows up in
    # the weekly file the week it happens.
    out["semantic_score_distributions"] = list(rd.get("semantic_score_distributions") or [])[:40]
    return out


def _attribute_rematch_rows(stored_by_key: dict, rematched_by_key: dict, covered: set,
                            faculty: list, rd: dict) -> tuple[list, list]:
    """Line the stored rows up against the re-matched rows, grant by grant, and
    say why each stored row did not come back (2026-10-23).

    The 10-20 weekly dropped 27 stored rows and the audit could only report the
    totals; a 99% match that vanished turned out to be a profile that had lost
    its keywords and email on the Sunday re-scrape, which took a day to find by
    hand. The reason is the best the diagnostic can give: not in today's pool,
    no keywords on the roster, the gate whose sample names the person, or (when
    no gate recorded a sample) re-scored below the floor."""
    def _ident(m):
        get = (m.get if isinstance(m, dict) else (lambda k: getattr(m, k, None)))
        em = (get("faculty_email") or "").strip().lower()
        return em or (get("faculty_name") or "").strip().lower()

    pool_by_email, pool_by_name = {}, {}
    for f in faculty or []:
        em = (f.get("email") or "").strip().lower()
        nm = (f.get("name") or "").strip().lower()
        if em:
            pool_by_email[em] = f
        if nm:
            pool_by_name[nm] = f

    # (title[:60], faculty name) -> gate, from the samples each gate recorded.
    # Samples are strings ("Name" or "Name (90%)") or {"faculty": ...} dicts;
    # the per-faculty cap records the dropped grants under the faculty instead.
    # 2026-12-14: both sides of the key go through _tkey. The cap's entries used
    # to be lowercased by _clean while the lookup used the title as stored, so
    # the per-faculty cap was never named: the 12-08 weekly trimmed 38 rows with
    # it and every one of them read "did not re-match today".
    gate_of: dict = {}
    def _clean(name):
        return re.sub(r"\s*\(\d+%\)\s*$", "", str(name or "")).strip().lower()
    def _tkey(t):
        return str(t or "")[:60].strip().lower()
    for gate in _REMATCH_GATE_KEYS:
        for entry in rd.get(gate) or []:
            if entry.get("report_only"):
                # the center-type probe logs who it WOULD have dropped and
                # keeps the row, so it can never be the reason a row is gone
                # (10-27 weekly: Riazuddin's 51% row was mislabelled by it)
                continue
            if gate == "faculty_capped":
                nm = _clean(entry.get("faculty"))
                for dg in entry.get("dropped_grants") or []:
                    gate_of.setdefault((_tkey(_clean(dg)), nm), gate)
                continue
            t = _tkey(entry.get("grant_title"))
            for s in entry.get("sample") or []:
                nm = _clean(s.get("faculty") if isinstance(s, dict) else s)
                gate_of.setdefault((t, nm), gate)

    dropped, added = [], []
    for k, sr in stored_by_key.items():
        if k not in covered:
            continue
        rr = rematched_by_key.get(k)
        new_rows = rr["matches"] if rr else []
        new_ids = {_ident(m) for m in new_rows}
        old_ids = {_ident(m) for m in sr["matches"]}
        title = sr["grant"].get("title") or ""
        for m in sr["matches"]:
            if _ident(m) in new_ids:
                continue
            name = (m.get("faculty_name") or "").strip()
            em = (m.get("faculty_email") or "").strip().lower()
            fac = pool_by_email.get(em) or pool_by_name.get(name.lower())
            if fac is None:
                reason = "not in pool (inactive, excluded or no roster email)"
            elif not fac.get("keywords"):
                reason = "no keywords on roster"
            elif rr is None:
                reason = "grant re-matched to nobody"
            else:
                reason = gate_of.get((_tkey(title), name.lower()),
                                     "did not re-match today (below floor or re-scored; no gate sample)")
            dropped.append({
                "grant": title[:70], "faculty": name,
                "stored_confidence": m.get("confidence_score"),
                "match_type": m.get("match_type"),
                "keywords": list(m.get("matched_keywords") or [])[:4],
                "reason": reason,
            })
        for m in new_rows:
            if _ident(m) in old_ids:
                continue
            added.append({"grant": title[:70], "faculty": m.get("faculty_name"),
                          "confidence": m.get("confidence_score"),
                          "match_type": m.get("match_type")})
    dropped.sort(key=lambda d: -(d["stored_confidence"] or 0))
    added.sort(key=lambda d: -(d["confidence"] or 0))
    return dropped[:80], added[:80]


def build_weekly_roundup(config: dict, faculty: list, days: int = 7) -> tuple[list, dict]:
    """The weekly roundup, computed fresh.

    1. Grants recorded in the last `days` days with full text are re-matched
       against `faculty` under the current config (find_matches, persist=False).
       A grant that re-matches to nobody is gone from the roundup — it was
       re-evaluated and rejected, so its stored rows are NOT used.
    2. Stored rows for grants the store does not cover are kept after
       refilter_stored_results.
    3. Both halves are merged as plain dicts (the shape the fan-outs already
       handle) and ordered by each grant's best confidence.

    Returns (results, audit). The audit is written into the diagnostic JSON
    as `weekly_roundup` so the first Tuesdays can be checked against the
    archive: what the replay would have sent versus what went out."""
    from grant_store import load_recent_grants, grant_key

    stored = load_recent_matched_results(days)
    stored_by_key = {grant_key(r["grant"]): r for r in stored}
    grants = load_recent_grants(days)
    audit = {
        "days": days,
        "stored_grants": len(stored),
        "stored_rows": sum(len(r["matches"]) for r in stored),
        "store_grants_in_window": len(grants),
        "rematched_grants": 0, "rematched_rows": 0,
        "replaced_stored_grants": 0, "replaced_stored_rows": 0,
        "fallback_grants_before": 0, "fallback_rows_before": 0,
        "fallback_grants_after": 0, "fallback_rows_after": 0,
        "rematch_dropped_grants": [], "rematch_error": "",
    }

    rematched: list = []
    covered: set = set()
    if grants and faculty:
        try:
            import copy as _copy
            work = [_copy.deepcopy(g) for g in grants]
            for g in work:
                g.pop("recorded_at", None)
            res = find_matches(work, faculty, config=config, persist=False)
            covered = {grant_key(g) for g in grants}
            for r in res:
                rows = [m._asdict() if hasattr(m, "_asdict") else dict(m) for m in r["matches"]]
                rows.sort(key=lambda m: -m.get("confidence_score", 0))
                rematched.append({"grant": r["grant"], "matches": rows})
            audit["rematched_grants"] = len(rematched)
            audit["rematched_rows"] = sum(len(r["matches"]) for r in rematched)
            hit = [k for k in covered if k in stored_by_key]
            audit["replaced_stored_grants"] = len(hit)
            audit["replaced_stored_rows"] = sum(len(stored_by_key[k]["matches"]) for k in hit)
            rematched_by_key = {grant_key(r["grant"]): r for r in rematched}
            got = set(rematched_by_key)
            audit["rematch_dropped_grants"] = [
                stored_by_key[k]["grant"].get("title", "")[:70]
                + f" ({len(stored_by_key[k]['matches'])} stored row(s))"
                for k in hit if k not in got][:20]
            # Row-level attribution (2026-10-23): the re-match's own diagnostic
            # excerpt plus, for every stored row that did not come back, the
            # best reason the gates can give. See _attribute_rematch_rows.
            rd = get_last_rematch_diagnostic() or {}
            audit["rematch_diagnostic"] = _rematch_diag_excerpt(rd)
            audit["rows_dropped"], audit["rows_added"] = _attribute_rematch_rows(
                stored_by_key, rematched_by_key, covered, faculty, rd)
        except Exception as e:
            logger.error(f"Weekly re-match failed — falling back to stored rows: {e}", exc_info=True)
            audit["rematch_error"] = f"{type(e).__name__}: {e}"
            rematched, covered = [], set()

    fallback = [r for k, r in stored_by_key.items() if k not in covered]
    audit["fallback_grants_before"] = len(fallback)
    audit["fallback_rows_before"] = sum(len(r["matches"]) for r in fallback)
    fallback, fa = refilter_stored_results(fallback, config)
    audit.update({f"fallback_{k}": v for k, v in fa.items()})
    audit["fallback_grants_after"] = len(fallback)
    audit["fallback_rows_after"] = sum(len(r["matches"]) for r in fallback)

    results = rematched + fallback
    results.sort(key=lambda r: -(r["matches"][0].get("confidence_score", 0) if r["matches"] else 0))
    audit["final_grants"] = len(results)
    audit["final_rows"] = sum(len(r["matches"]) for r in results)
    logger.info(
        f"Weekly roundup: {audit['final_grants']} grant(s) / {audit['final_rows']} row(s) — "
        f"re-matched {audit['rematched_grants']} grant(s) from {audit['store_grants_in_window']} stored "
        f"(replacing {audit['replaced_stored_rows']} stored row(s)); "
        f"fallback {audit['fallback_grants_before']}->{audit['fallback_grants_after']} grant(s), "
        f"{audit['fallback_rows_before']}->{audit['fallback_rows_after']} row(s); "
        f"replay would have sent {audit['stored_rows']} row(s)"
    )
    return results, audit


# -- Persistence --------------------------------------------------------------

def _save_match_results(results, total_grants_checked, semantic_used=False, config=None):
    Path("data").mkdir(parents=True, exist_ok=True)
    now = datetime.utcnow().isoformat()

    existing = []
    try:
        if Path(MATCHES_FILE).exists():
            with open(MATCHES_FILE) as f:
                existing = json.load(f)
    except Exception:
        existing = []

    new_entries = []
    for r in results:
        grant = r["grant"]
        for m in r["matches"]:
            new_entries.append({
                "timestamp":           now,
                "grant_id":            grant.get("id", ""),
                "grant_title":         grant.get("title", ""),
                "grant_agency":        grant.get("agency", ""),
                "grant_number":        grant.get("number", ""),
                "grant_link":          grant.get("link", ""),
                "grant_close_date":    grant.get("close_date", ""),
                "grant_open_date":     grant.get("open_date", ""),
                "grant_award_ceiling": grant.get("award_ceiling", ""),
                "grant_synopsis":      grant.get("synopsis", "")[:500],
                "grant_forecast":      bool(grant.get("forecast")),
                "grant_forecast_nofo_date": grant.get("forecast_nofo_date", ""),
                "faculty_name":        m.faculty_name,
                "faculty_department":  m.faculty_department,
                "faculty_email":       m.faculty_email,
                "faculty_url":         m.faculty_url,
                "matched_keywords":    m.matched_keywords,
                "match_score":         m.match_score,
                "match_type":          m.match_type,
                "similarity_score":    round(m.similarity_score, 4),
                "confidence_score":    m.confidence_score,
            })

    # Prune by AGE, not by count. The old flat [:5000] cap was ~2.5-4 days of
    # history at realistic volume (dozens of grants × up to 40 matches/day),
    # which silently starved the 7-day weekly roundup that
    # load_recent_matched_results(7) rebuilds from this file. 14 days retention
    # comfortably covers the roundup window; a high count guard (25k) bounds
    # the file against pathological volume and LOGS when it trims in-window
    # entries instead of dropping them silently.
    _cutoff = (datetime.utcnow() - timedelta(days=14)).isoformat()
    combined = [e for e in (new_entries + existing)
                if e.get("timestamp", "") >= _cutoff]
    aged_out = len(new_entries) + len(existing) - len(combined)
    if len(combined) > 25000:
        logger.warning(
            f"match_results.json count guard trimming {len(combined) - 25000} "
            f"in-window entries (>{25000}) — weekly roundup may be incomplete"
        )
        combined = combined[:25000]
    if aged_out:
        logger.info(f"match_results.json: pruned {aged_out} entries older than 14d")
    from atomic_io import atomic_write_json
    atomic_write_json(MATCHES_FILE, combined, indent=2)

    stats = _load_stats()
    kw_count  = sum(1 for r in results for m in r["matches"] if m.match_type in ("keyword", "both"))
    sem_count = sum(1 for r in results for m in r["matches"] if m.match_type in ("semantic", "both"))
    all_matches_flat = [m for r in results for m in r["matches"]]
    avg_conf = round(sum(m.confidence_score for m in all_matches_flat) / len(all_matches_flat)) if all_matches_flat else 0
    high_conf = sum(1 for m in all_matches_flat if m.confidence_score >= 60)

    stats["last_grants_run"] = {
        "timestamp":              now,
        "grants_checked":         total_grants_checked,
        "grants_with_matches":    len(results),
        "total_faculty_matches":  sum(len(r["matches"]) for r in results),
        "keyword_matches":        kw_count,
        "semantic_matches":       sem_count,
        "semantic_matching_used": semantic_used,
        "avg_confidence":         avg_conf,
        "high_confidence_matches": high_conf,
    }
    _save_stats(stats)

    # ── Diagnostic instrumentation (Step 4) ───────────────────────────────────
    _write_diagnostic_log(results, total_grants_checked, stats, config)
    _write_sqlite_matches(results)


def _write_diagnostic_log(results, total_grants_checked, stats, config):
    """
    Write a structured JSON run log that the daily diagnostic script reads.
    Saved to MATCHER_LOG_DIR/run_YYYY-MM-DD.json.

    This is the primary data source for grant_matcher_diagnostics.py.
    It captures config values, match counts at each pipeline stage,
    and per-faculty/per-grant match details for trend analysis.
    """
    global _run_start_time, _raw_match_count, _faculty_count

    run_date     = date.today().isoformat()
    duration_s   = int(time.time() - _run_start_time) if _run_start_time else 0
    matching_cfg = (config or {}).get("matching", {})
    grants_run   = stats.get("last_grants_run", {})

    # Flatten all matches into a list for the diagnostic script
    flat_matches = []
    for r in results:
        grant = r["grant"]
        for m in r["matches"]:
            flat_matches.append({
                "faculty_id":        m.faculty_email or m.faculty_name,
                "faculty_name":      m.faculty_name,
                "faculty_email":     m.faculty_email,
                "faculty_dept":      m.faculty_department,
                "grant_id":          grant["id"],
                "grant_title":       grant["title"],
                "source":            grant.get("source", grant.get("agency", "")),
                "semantic_score":    round(m.similarity_score, 4),
                "confidence_score":  m.confidence_score,
                "match_type":        m.match_type,
                "matched_keywords":  m.matched_keywords,
            })

    # Source breakdown (grants scraped per source)
    source_counts: dict = {}
    for r in results:
        src = r["grant"].get("source", r["grant"].get("agency", "unknown"))
        source_counts[src] = source_counts.get(src, 0) + 1

    summary = {
        "run_date":             run_date,
        "generated_at":         datetime.utcnow().isoformat(),
        "run_duration_s":       duration_s,
        "faculty_processed":    _faculty_count,
        "grants_scraped":       total_grants_checked,
        "raw_matches":          _raw_match_count,
        "matches_after_filter": grants_run.get("total_faculty_matches", len(flat_matches)),
        "grants_with_matches":  len(results),
        "avg_confidence":       grants_run.get("avg_confidence", 0),
        "high_confidence_matches": grants_run.get("high_confidence_matches", 0),
        # Matched faculty with no published email (verified 2026-08-04: their
        # profile pages genuinely carry none — a source-data gap, not a scraper
        # bug). These faculty can't receive pilot notifications; surface the
        # count so ops can chase addresses out-of-band.
        "matches_missing_email": sum(1 for fm in flat_matches if not fm["faculty_email"]),
        "source_breakdown":     source_counts,
        "config": {
            "semantic_threshold":          matching_cfg.get("semantic_threshold", DEFAULT_SEMANTIC_THRESHOLD),
            "confidence_threshold":        matching_cfg.get("min_confidence_score", 35) / 100.0,
            "max_matches_per_grant":       matching_cfg.get("max_matches_per_grant", DEFAULT_MAX_MATCHES_PER_GRANT),
            "min_idf_for_match":           matching_cfg.get("min_idf_for_match", DEFAULT_MIN_IDF_FOR_MATCH),
            "idf_normalisation":           True,   # always on in v4.0
            "biomedical_relevance_filter": True,   # always on in v4.0
            "active_faculty_filter":       True,   # always on in v4.0
            "max_kw_prevalence_pct":       matching_cfg.get("max_kw_prevalence_pct", DEFAULT_MAX_KW_PREVALENCE),
            "min_confidence_score":        matching_cfg.get("min_confidence_score", 35),
            "semantic_matching_enabled":   matching_cfg.get("semantic_matching", True),
        },
        "matches": flat_matches,
    }

    try:
        from atomic_io import atomic_write_json
        log_path = Path(_LOG_DIR) / f"run_{run_date}.json"
        atomic_write_json(log_path, summary, indent=2)
        logger.info(f"Diagnostic run log written → {log_path}")
    except Exception as e:
        logger.warning(f"Could not write diagnostic run log: {e}")


def _write_sqlite_matches(results):
    """
    Persist match results to SQLite so the diagnostic script can query by date,
    compute score distributions, and track faculty match counts over time.

    Table is created on first run. Subsequent runs append new rows.
    The diagnostic script reads from this DB via MATCHER_DB_PATH env var.
    """
    if not results:
        return

    try:
        Path(_DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(_DB_PATH)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS matches (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                faculty_id       TEXT,
                faculty_name     TEXT,
                grant_id         TEXT,
                grant_title      TEXT,
                source           TEXT,
                semantic_score   REAL,
                confidence_score REAL,
                matched_keywords TEXT,
                match_type       TEXT,
                created_at       DATETIME
            )
        """)
        now = datetime.utcnow().isoformat()
        rows = []
        for r in results:
            grant = r["grant"]
            for m in r["matches"]:
                rows.append((
                    m.faculty_email or m.faculty_name,
                    m.faculty_name,
                    grant["id"],
                    grant["title"],
                    grant.get("source", grant.get("agency", "")),
                    round(m.similarity_score, 4),
                    m.confidence_score,
                    ",".join(m.matched_keywords),
                    m.match_type,
                    now,
                ))
        conn.executemany("""
            INSERT INTO matches
              (faculty_id, faculty_name, grant_id, grant_title, source,
               semantic_score, confidence_score, matched_keywords, match_type, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, rows)
        conn.commit()
        conn.close()
        logger.info(f"SQLite: {len(rows)} match rows written → {_DB_PATH}")
    except Exception as e:
        logger.warning(f"Could not write SQLite matches: {e}")


def _load_stats():
    try:
        if Path(STATS_FILE).exists():
            with open(STATS_FILE) as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def _save_stats(stats):
    from atomic_io import atomic_write_json
    atomic_write_json(STATS_FILE, stats, indent=2)


def record_scrape_stats(faculty_count, with_keywords, dept_pages, errors):
    stats = _load_stats()
    stats["last_scrape"] = {
        "timestamp":                datetime.utcnow().isoformat(),
        "total_faculty":            faculty_count,
        "faculty_with_keywords":    with_keywords,
        "department_pages_scraped": dept_pages,
        "pages_errored":            errors,
    }
    _save_stats(stats)


def record_grants_fetch_stats(grants_retrieved, new_grants, seen_total, status="ok"):
    stats = _load_stats()
    prev = stats.get("last_grants_run", {})
    stats["last_grants_run"] = {
        **prev,
        "timestamp":         datetime.utcnow().isoformat(),
        "grants_retrieved":  grants_retrieved,
        "new_grants_found":  new_grants,
        "seen_grants_total": seen_total,
        # "ok" on a successful fetch (even if it returned 0 grants — a genuinely
        # quiet weekend); a failure string (request_failed / json_decode_error /
        # api_errorcode_N) when the Grants.gov call itself failed. Lets the
        # diagnostic tell "healthy but 0 new" apart from "fetch broke".
        "status":            status,
    }
    _save_stats(stats)


# The fetch recorder writes these; everything else in last_grants_run is match
# stats owned by the match recorder (matcher.py) and consumed by the dashboard.
_GRANTS_FETCH_FIELDS = (
    "timestamp", "status", "grants_retrieved", "new_grants_found", "seen_grants_total",
)


def get_last_grants_fetch_stats():
    """Grants.gov FETCH health from the last run — fetch fields only.

    run_stats.json's last_grants_run is a combined fetch+match summary shared with
    the dashboard (the fetch recorder preserves the match fields via **prev so the
    dashboard view stays complete). For the diagnostic we return ONLY the fetch
    fields, so stale match numbers from a prior run don't ride along beside fresh
    fetch stats in the grants_gov block.
    """
    run = _load_stats().get("last_grants_run", {})
    return {k: run[k] for k in _GRANTS_FETCH_FIELDS if k in run}
