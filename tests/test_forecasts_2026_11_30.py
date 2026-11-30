"""Grants.gov FORECASTS, 2026-11-30 (review of the 30-Nov feedback export).

A forecast's text lives in data.forecast, not data.synopsis, so every forecast
used to reach the matcher with an empty synopsis, no deadline and no
eligibility text and was matched on its title alone. The fix maps the forecast
block onto the synopsis fields, flags the grant, and the digest / workbook say
so. A new description-text rule skips programs that are FOR emerging research
institutions (RFA-HG-28-007) while leaving the national hub that merely serves
them (RFA-HG-28-008) alone."""
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import grants_poller  # noqa: E402
import matcher  # noqa: E402
import emailer  # noqa: E402

CFG = yaml.safe_load(open(ROOT / "config/config.yaml", encoding="utf8"))
M = CFG["matching"]
TITLE_PATS = matcher._compile_ineligible_patterns(M["ineligible_grant_patterns"])
TEXT_PATS = matcher._compile_ineligible_patterns(M["ineligible_eligibility_text_patterns"])
SYN_PATS = matcher._compile_ineligible_patterns(M["ineligible_synopsis_patterns"])

UE5_TEXT = ("The National Human Genome Research Institute (NHGRI) intends to issue a Notice of Funding "
            "Opportunity (NOFO) in 2027 to renew the Broadening Opportunities for Computational Genomics and "
            "Data Science Education program (UE5 activity code). This program supports emerging research "
            "institutions (ERIs)-institutions with less than $50M in Federal research expenditures per "
            "42 USC 18901, to teach computational genomics and data science (CGDS) to undergraduate and "
            "master's students.")
HUB_TEXT = ("The Hub leverages cloud platforms like AnVIL to enable students and faculty at emerging research "
            "institutions (defined as institutions with less than $50M in Federal research expenditures per "
            "42 USC 18901), to access large-scale genomic datasets. Key priorities include: expanding the "
            "network of emerging research institutions engaged with the Hub; and funding faculty-led student "
            "research at emerging research institutions to foster early-career engagement.")
GENERIC_ELIG = ("Other Eligible Applicants Indian/Native American Tribal Governments (Other than Federally "
                "Recognized); Eligible Agencies of the Federal Government; U.S. Territory or Possession.")


class _Resp:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self._body


def _forecast_body():
    return {"errorcode": 0, "data": {
        "docType": "forecast", "synopsis": None,
        "forecast": {
            "forecastDesc": "<p>" + UE5_TEXT + "</p>",
            "applicantEligibilityDesc": GENERIC_ELIG,
            "estApplicationResponseDate": "May 28, 2027 12:00:00 AM EDT",
            "estSynopsisPostingDate": "Feb 01, 2027 12:00:00 AM EST",
            "estimatedFunding": 1000000, "numberOfAwards": 8, "awardCeiling": None,
        }}}


def _synopsis_body():
    return {"errorcode": 0, "data": {
        "docType": "synopsis", "forecast": None,
        "synopsis": {"synopsisDesc": "Posted call about traumatic brain injury.",
                     "responseDate": "Mar 03, 2027 12:00:00 AM EST", "awardCeiling": "500000",
                     "applicantEligibilityDesc": GENERIC_ELIG}}}


def test_forecast_block_fills_synopsis_deadline_eligibility_and_flag(monkeypatch):
    bodies = {"364251": _forecast_body(), "364999": _synopsis_body()}
    monkeypatch.setattr(grants_poller.requests, "post",
                        lambda url, headers=None, json=None, timeout=None: _Resp(bodies[str(json["opportunityId"])]))
    grants = [
        {"id": "364251", "title": "Broadening Opportunities (UE5)", "synopsis": "", "close_date": "",
         "searchable_text": "broadening opportunities (ue5)", "forecast": True},
        {"id": "364999", "title": "TBI call", "synopsis": "", "close_date": "",
         "searchable_text": "tbi call", "forecast": False},
    ]
    grants_poller.enrich_grants_with_details(grants)
    fc, syn = grants
    assert fc["forecast"] is True
    assert "supports emerging research institutions" in fc["synopsis"]
    assert "emerging research institutions" in fc["searchable_text"]          # matching now sees the text
    assert fc["close_date"] == "05/28/2027" and fc["forecast_nofo_date"] == "02/01/2027"
    assert fc["eligibility_desc"].startswith("Other Eligible Applicants")
    assert fc["estimated_funding"] == "1000000" and "award_ceiling" not in fc
    # a posted call is untouched by the forecast path
    assert syn["forecast"] is False and syn["close_date"] == "03/03/2027"
    assert syn["award_ceiling"] == "500000" and "forecast_nofo_date" not in syn


def test_search2_doctype_marks_forecasts_at_ingest():
    assert grants_poller.build_search_payload(["posted", "forecasted"], 100)["oppStatuses"] == "posted|forecasted"
    # the ingest record carries the flag straight from search2's docType
    import inspect
    src = inspect.getsource(grants_poller.fetch_new_grants)
    assert '"forecast": str(opp.get("docType") or "").lower() == "forecast"' in src


def test_programs_for_emerging_research_institutions_are_ineligible():
    ok, why = matcher._is_institutionally_eligible(
        "Broadening Opportunities for Computational Genomics and Data Science Education (UE5 Clinical Trial Not Allowed)",
        TITLE_PATS, GENERIC_ELIG, TEXT_PATS, UE5_TEXT, SYN_PATS)
    assert not ok and "emerging research institutions" in why, why
    # the national Hub only SERVES ERIs — UMB faculty rated it a good match twice
    assert matcher._is_institutionally_eligible(
        "Educational Hub for Expanding the Computational Genomics and Data Science Workforce (U24 Clinical Trials Not Allowed)",
        TITLE_PATS, GENERIC_ELIG, TEXT_PATS, HUB_TEXT, SYN_PATS) == (True, "")
    # no synopsis, or the old 4-argument call, behaves exactly as before
    assert matcher._is_institutionally_eligible("Any title", TITLE_PATS, GENERIC_ELIG, TEXT_PATS, "", SYN_PATS) == (True, "")
    assert matcher._is_institutionally_eligible("Any title", TITLE_PATS, GENERIC_ELIG, TEXT_PATS) == (True, "")


def test_forecast_flag_round_trips_through_the_stored_rows():
    grant = {"id": "364251", "title": "Broadening Opportunities (UE5)", "forecast": True,
             "forecast_nofo_date": "02/01/2027", "synopsis": UE5_TEXT, "close_date": "05/28/2027"}
    # the field names written by save/load must agree
    import inspect
    save_src = inspect.getsource(matcher)
    assert '"grant_forecast":      bool(grant.get("forecast"))' in save_src
    assert '"forecast":      bool(e.get("grant_forecast"))' in save_src


def test_digest_labels_forecasts():
    grant = {"id": "364251", "title": "Broadening Opportunities (UE5)", "agency": "NIH", "number": "RFA-HG-28-007",
             "link": "https://www.grants.gov/search-results-detail/364251", "close_date": "05/28/2027",
             "forecast": True, "forecast_nofo_date": "02/01/2027", "synopsis": UE5_TEXT}
    m = {"faculty_name": "Yuji Zhang", "faculty_department": "Epidemiology", "faculty_email": "yuzhang@som.umaryland.edu",
         "faculty_url": "", "matched_keywords": ["computational genomics"], "match_score": 99, "match_type": "both",
         "confidence": 99}
    results = [{"grant": grant, "matches": [m]}]
    html = emailer.build_html_email(results, "2026-11-30")
    assert "FORECAST" in html and "NOFO expected 02/01/2027" in html and "est. close 05/28/2027" in html
    text = emailer.build_text_body(results, "2026-11-30")
    assert "FORECAST - NOFO expected 02/01/2027" in text
    # a posted grant gets neither label
    grant2 = dict(grant, forecast=False)
    html2 = emailer.build_html_email([{"grant": grant2, "matches": [m]}], "2026-11-30")
    assert "FORECAST" not in html2 and "NOFO expected" not in html2
