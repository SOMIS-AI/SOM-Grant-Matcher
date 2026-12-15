"""2026-12-14 review of the 12-08..12-14 files: eleventh context wave, State
Department ECA agency block, block grants ineligible, NNLM postings topicless,
and the weekly attribution finally names the per-faculty cap."""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import matcher  # noqa: E402

CFG = yaml.safe_load(open(ROOT / "config/config.yaml", encoding="utf8"))
M = CFG["matching"]


def _all_context(kws):
    terms = {matcher.normalize(t).strip() for t in M["context_dependent_terms"]}
    return all(matcher.normalize(k).strip() in terms for k in kws)


def test_eleventh_wave_terms_present():
    terms = {t.lower() for t in M["context_dependent_terms"]}
    for t in ("artificial intelligence (ai)", "application of artificial", "reproducibility", "robustness",
              "food and drug administration", "united states food and drug administration", "regulation",
              "utility", "awareness", "engagement", "evaluate", "ability", "achieve", "monitor",
              "consultation", "communication", "data collection", "environmental factors",
              "high throughput screening", "outreach"):
        assert t in terms, t
    # considered and left out
    for t in ("biomarkers", "neuroscience", "animal models", "mouse models", "immune responses",
              "drugs", "medications", "regulatory science", "brain", "tobacco", "transplantation"):
        assert t not in terms, t


def test_eleventh_wave_drops_the_rows_it_was_written_for():
    assert _all_context(["Artificial Intelligence (AI)"])                              # Vesselinov
    assert _all_context(["artificial intelligence", "artificial intelligence (ai)"])   # Doo
    assert _all_context(["application of artificial", "artificial intelligence"])      # Mendoza 91%
    assert _all_context(["aging", "high throughput screening"])                        # Li Zhang 99%
    assert _all_context(["high-throughput screening"])                                 # Harraz (hyphen form)
    assert _all_context(["regulation", "united states food and drug administration"])  # A. Singh 99%
    assert _all_context(["food and drug administration"])                              # Doo on HEAL
    assert _all_context(["awareness", "opportunities"])                                # NNLM
    assert _all_context(["evaluate", "serve"])                                         # NNLM
    assert _all_context(["infrastructure", "utility"])                                 # Ghneim, gene editing
    assert _all_context(["consultation", "impact", "youth"])                           # Sports Visitor
    assert _all_context(["essential", "monitor"])
    assert _all_context(["environmental factors"])


def test_eleventh_wave_keeps_rows_with_a_real_topic_word():
    assert not _all_context(["food and drug administration", "regulatory science",
                             "united states food and drug administration"])            # tobacco REGULATORY SCIENCE
    assert not _all_context(["mixed methods", "reproducibility"])                      # Kaplan on the R34
    assert not _all_context(["data coordination", "metadata", "outreach"])             # Giglio on SenNet
    assert not _all_context(["biomarkers", "translation"])                             # Owonikoko stays
    assert not _all_context(["aging", "healthy aging"])                                # Shardell
    assert not _all_context(["drugs", "pain"])
    assert not _all_context(["brain", "neuroscience"])


def test_state_department_eca_is_a_blocked_agency():
    ok, reason = matcher._is_biomedically_relevant(
        {"title": "FY 2027 Sports Visitor Program", "agency": "Bureau Of Educational and Cultural Affairs",
         "description": "sports diplomacy exchange for youth athletes and coaches; health and wellness"})
    assert not ok and "educational and cultural affairs" in reason, reason
    ok, _ = matcher._is_biomedically_relevant(
        {"title": "High-Priority Research in Tobacco Regulatory Science (R01 Clinical Trial Optional)",
         "agency": "National Institutes of Health", "description": "tobacco products research"})
    assert ok


def test_block_grants_are_ineligible():
    pats = [(re.compile(p["pattern"], re.I), p["reason"]) for p in M["ineligible_grant_patterns"]]
    for title in ("Preventive Health and Health Services Block Grant - 2027",
                  "Community Services Block Grant (CSBG) Communities of Practice (COP)",
                  "Maternal and Child Health Services Block Grants to the States"):
        ok, reason = matcher._is_institutionally_eligible(title, pats)
        assert not ok and "block grant" in reason, (title, reason)
    for title in ("Pediatric Emergency Care Applied Research Network (PECARN)",
                  "Nerve Block Education Research Grants (R01)",
                  "Autism Secondary Data Analysis Research (Autism SDAR)"):
        ok, reason = matcher._is_institutionally_eligible(title, pats)
        assert ok, (title, reason)


def test_nnlm_postings_are_topicless():
    guard = matcher._compile_semantic_generic_guard(M["semantic_generic_guard"])
    for title in ("Network of the National Library of Medicine Regional Medical Libraries (UG4 Clinical Trial Not Allowed)",
                  "Network of the National Library of Medicine Coordinating Center (U24 Clinical Trial Optional)",
                  "Network of the National Library of Medicine Training Center (U24 Clinical Trial Not Allowed)"):
        assert matcher._grant_is_topicless({"title": title, "searchable_text": ""}, guard), title
    for title in ("NLM Research Grants in Biomedical Informatics and Data Science (R01 Clinical Trial Optional)",
                  "The NIDDK Inflammatory Bowel Disease Genetics Consortium (IBDGC) Data Coordinating Center (U24 Clinical Trial Not Allowed)"):
        assert not matcher._grant_is_topicless({"title": title, "searchable_text": ""}, guard), title


def test_attribution_names_the_per_faculty_cap():
    """12-08 weekly: 38 rows trimmed by the cap, every one labelled 'did not
    re-match today' because the cap's key was lowercased and the lookup was not."""
    title = "Innovation Grants to Nurture Initial Translational Efforts (IGNITE): Therapeutic Agents (R61/R33)"
    grant = {"id": "IG", "title": title, "link": "http://x/IG"}
    stored_by_key = {"IG": {"grant": grant, "matches": [
        {"faculty_name": "Peter M", "faculty_email": "pm@x.edu", "confidence_score": 76,
         "match_type": "both", "matched_keywords": ["addiction"]},
        {"faculty_name": "Other O", "faculty_email": "oo@x.edu", "confidence_score": 52,
         "match_type": "keyword", "matched_keywords": ["opioid"]},
        {"faculty_name": "Ctx C", "faculty_email": "cc@x.edu", "confidence_score": 57,
         "match_type": "keyword", "matched_keywords": ["therapeutic agents"]},
    ]}}
    rematched_by_key = {"IG": {"grant": grant, "matches": []}}
    faculty = [{"name": "Peter M", "email": "pm@x.edu", "keywords": ["addiction"]},
               {"name": "Other O", "email": "oo@x.edu", "keywords": ["opioid"]},
               {"name": "Ctx C", "email": "cc@x.edu", "keywords": ["therapeutic agents"]}]
    rd = {
        "faculty_capped": [{"faculty": "Peter M", "had": 4, "kept": 3, "dropped": 1,
                            "kept_grants": ["A", "B", "C"],
                            "dropped_grants": [f"{title[:60]} (76%)"]}],
        "context_filtered": [{"grant_title": title[:80], "count": 1,
                              "sample": [{"faculty": "Ctx C", "terms": ["therapeutic agents"]}]}],
    }
    dropped, _ = matcher._attribute_rematch_rows(stored_by_key, rematched_by_key, {"IG"}, faculty, rd)
    by = {d["faculty"]: d["reason"] for d in dropped}
    assert by["Peter M"] == "faculty_capped", by
    assert by["Ctx C"] == "context_filtered", by
    assert by["Other O"].startswith("did not re-match today"), by
