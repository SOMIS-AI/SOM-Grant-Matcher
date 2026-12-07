"""2026-12-07 review of the 12-01..12-07 files: tenth context wave, U42 /
resource-center topicless pattern, first-word candidate for particle surnames."""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import faculty_scraper as fs  # noqa: E402
import matcher  # noqa: E402

CFG = yaml.safe_load(open(ROOT / "config/config.yaml", encoding="utf8"))
M = CFG["matching"]
AFF = ' AND "University of Maryland"[Affiliation]'


def test_tenth_wave_terms_present():
    terms = {t.lower() for t in M["context_dependent_terms"]}
    for t in ("decision making", "decision-making", "clinical decision-making", "clinical decision",
              "diagnosis", "consensus", "clinical relevance", "therapeutic agents",
              "potential therapeutic", "biologics", "in vitro", "long-term", "phase 1", "drug development"):
        assert t in terms, t
    # deliberately left out, and real topic words must not have crept in
    for t in ("biomarkers", "proteomics", "genomics", "addiction", "opioid", "swine", "cancer"):
        assert t not in terms, t


def test_tenth_wave_drops_only_rows_made_of_procedure_words():
    terms = {matcher.normalize(t).strip() for t in M["context_dependent_terms"]}
    def all_context(kws):
        return all(matcher.normalize(k).strip() in terms for k in kws)
    assert all_context(["decision making", "decision-making", "translation"])   # Strickland, CPTAC
    assert all_context(["therapeutic agents"])                                   # Toapanta
    assert all_context(["phase 1", "safety"])                                    # Schmitz
    assert all_context(["aging", "long-term"])                                   # Yun Li
    assert all_context(["consensus", "diagnosis"])                               # Shorofsky, ClinGen
    assert not all_context(["biomarkers", "translation"])                        # Owonikoko stays
    assert not all_context(["drug development", "medication"])                   # Kelly Dunn stays
    assert not all_context(["addiction", "opioid"])
    assert not all_context(["swine"])


def test_resource_centers_are_topicless():
    pats = [re.compile(p, re.I) for p in M["semantic_generic_guard"]["topicless_grant_patterns"]]
    for title in ("Research Resource for a National Swine Resource and Research Center (U42 Clinical Trial Not Allowed)",
                  "Testing Centers for Evaluation of Somatic Cell Genome Editing Approaches for Translational Applications (U42 Clinical Trial Not Allowed)"):
        assert any(p.search(title) for p in pats), title
    for title in ("NEI Collaborative Clinical Vision Research (UG1 - Clinical Trial Optional)",
                  "Characterization and Data Analysis Centers for the Clinical Proteomic Tumor Analysis Consortium (U24 Clinical Trial Not Allowed)",
                  "ClinGen Genomic Curation Expert Panels (R24 Clinical Trial Not Allowed)",
                  "Translational Centers for the Clinical Proteomic Tumor Analysis Consortium (U01 Clinical Trial Not Allowed)"):
        assert not any(p.search(title) for p in pats), title
    # the matcher's own guard agrees and keyword rows are never its business
    guard = matcher._compile_semantic_generic_guard(M["semantic_generic_guard"])
    assert matcher._grant_is_topicless(
        {"title": "Research Resource for a National Swine Resource and Research Center (U42 Clinical Trial Not Allowed)",
         "searchable_text": ""}, guard)
    assert not matcher._grant_is_topicless(
        {"title": "ClinGen Genomic Curation Expert Panels (R24 Clinical Trial Not Allowed)", "searchable_text": ""}, guard)


def test_particle_surname_first_word_is_queried():
    assert fs._pubmed_surname_candidates(["Alexandre", "E.", "Medina", "de", "Jesus"]) == [
        "Medina de Jesus", "de Jesus", "Medina", "Jesus"]
    assert fs._pubmed_surname_candidates(["Joana", "Carneiro", "da", "Silva"]) == [
        "Carneiro da Silva", "da Silva", "Carneiro", "Silva"]
    # a bare initial before the particle is not a surname candidate
    assert fs._pubmed_surname_candidates(["Erik", "C.", "von", "Rosenvinge"]) == [
        "C. von Rosenvinge", "von Rosenvinge", "Rosenvinge"]
    assert fs._pubmed_surname_candidates(["Erik", "von", "Rosenvinge"]) == ["von Rosenvinge", "Rosenvinge"]
    assert fs._pubmed_surname_candidates(["Junfang", "Wu"]) == ["Wu"]
    qs = fs._pubmed_name_queries("Alexandre E. Medina de Jesus")
    assert "Medina Alexandre[Author]" + AFF in qs
    assert qs.index("Medina Alexandre[Author]" + AFF) < qs.index("Jesus A[Author]" + AFF)
    # the identity guard accepts the record form PubMed actually uses
    assert fs._author_is_faculty("Alexandre E. Medina de Jesus", "Medina", "Alexandre E")
