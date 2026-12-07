"""PubMed recall package, 2026-11-30 (review of the 11-27 scrape): full-given-
name author query tried before the historical initial form, accent-folded
identity guard, multi-word surnames, and the initials+Maryland nickname rule."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import faculty_scraper as fs  # noqa: E402

fs.PUBMED_SLEEP = 0  # no politeness pause between query forms in tests

AFF = ' AND "University of Maryland"[Affiliation]'


def test_query_forms_full_name_first_then_initial():
    assert fs._pubmed_name_queries("Elana J. Fertig") == [
        "Fertig Elana[Author]" + AFF, "Fertig E[Author]" + AFF]
    assert fs._pubmed_name_queries("Junfang Wu, PhD") == [
        "Wu Junfang[Author]" + AFF, "Wu J[Author]" + AFF]
    # initial-first roster names keep the initial in the full form
    assert fs._pubmed_name_queries("R. Frank Henn") == [
        "Henn R Frank[Author]" + AFF, "Henn R[Author]" + AFF]
    assert fs._pubmed_name_queries("T.Chase Francis")[0] == "Francis T Chase[Author]" + AFF
    # accents are folded in the given name, hyphens become a space
    assert fs._pubmed_name_queries("Hervé Tettelin")[0] == "Tettelin Herve[Author]" + AFF
    assert fs._pubmed_name_queries("Mei-Yi Wu")[0] == "Wu Mei[Author]" + AFF
    # a 1-2 letter given name has no full form at all
    assert fs._pubmed_name_queries("Wei Li") == ["Li Wei[Author]" + AFF, "Li W[Author]" + AFF]
    assert fs._pubmed_name_queries("Solo") == [] and fs._pubmed_name_queries("") == []
    # the historical helper still answers with the initial form
    assert fs._pubmed_name_query("Elana J. Fertig") == "Fertig E[Author]" + AFF


def test_query_forms_for_multi_word_surnames():
    qs = fs._pubmed_name_queries("Alexandre E. Medina de Jesus")
    assert qs == ["Medina de Jesus Alexandre[Author]" + AFF,
                  "de Jesus Alexandre[Author]" + AFF,
                  "Medina Alexandre[Author]" + AFF,       # 2026-12-07: PubMed indexes him as "Medina AE"
                  "Jesus Alexandre[Author]" + AFF,
                  "Jesus A[Author]" + AFF]
    assert fs._pubmed_name_queries("Joana Carneiro da Silva")[0] == "Carneiro da Silva Joana[Author]" + AFF


def test_identity_guard_folds_accents_and_multi_word_surnames():
    assert fs._author_is_faculty("Herve Tettelin", "Tettelin", "Hervé")
    assert fs._author_is_faculty("Hervé Tettelin", "Tettelin", "Herve")
    assert fs._author_is_faculty("Jose M. Lemme Dumit", "Lemme Dumit", "José M")
    for last in ("Medina de Jesus", "Medina", "de Jesus", "Jesus"):
        assert fs._author_is_faculty("Alexandre E. Medina de Jesus", last, "Alexandre E"), last
    assert not fs._author_is_faculty("Alexandre E. Medina de Jesus", "Medina", "Carlos")
    # the pre-existing matrix still holds
    assert fs._author_is_faculty("Maria A. Martino-Gomez", "Martino-Gomez", "Maria")
    assert not fs._author_is_faculty("Rachel B. Johnson", "Johnson", "Robert")
    assert not fs._author_is_faculty("Stuart S. Martin", "Martin", "Stella")


def test_nickname_rule_needs_matching_initials():
    assert fs._author_initials_match("Richard G. Wilkerson", "Wilkerson", "R Gentry")
    assert not fs._author_initials_match("Richard G. Wilkerson", "Wilkerson", "R Gary D")   # RGD != RG
    assert not fs._author_initials_match("Richard G. Wilkerson", "Wilkerson", "Robert")     # one initial only
    assert not fs._author_initials_match("Rachel Johnson", "Johnson", "R B")                # faculty has one given name
    assert not fs._author_initials_match("Richard G. Wilkerson", "Wilkinson", "R Gentry")


# ── enrich_from_pubmed end to end ───────────────────────────────────────────

class _Resp:
    def __init__(self, text):
        self.text, self.status_code, self.headers = text, 200, {}

    def raise_for_status(self):
        pass

    def json(self):
        return json.loads(self.text)


def _ids(*ids):
    return json.dumps({"esearchresult": {"idlist": list(ids)}})


def _article(title, last, fore, affiliation, mesh):
    aff = f"<AffiliationInfo><Affiliation>{affiliation}</Affiliation></AffiliationInfo>" if affiliation else ""
    return (f"<PubmedArticle><MedlineCitation><Article><ArticleTitle>{title}</ArticleTitle>"
            f"<AuthorList><Author><LastName>{last}</LastName><ForeName>{fore}</ForeName>{aff}</Author></AuthorList>"
            f"</Article><MeshHeadingList><MeshHeading><DescriptorName>{mesh}</DescriptorName></MeshHeading>"
            f"</MeshHeadingList></MedlineCitation></PubmedArticle>")


def _set(*articles):
    return '<?xml version="1.0"?><PubmedArticleSet>' + "".join(articles) + "</PubmedArticleSet>"


class _Session:
    """Answers esearch by query term and efetch by id list."""
    def __init__(self, search, fetch):
        self.search, self.fetch, self.terms = search, fetch, []

    def get(self, url, params=None, **kw):
        if "esearch" in url:
            self.terms.append(params["term"])
            return _Resp(self.search.get(params["term"], _ids()))
        return _Resp(self.fetch[params["id"]])


STRANGERS = _set(_article("Higgs boson pair production", "Wu", "J", "CERN, Geneva", "Particle Physics"),
                 _article("Soil microbiome of College Park", "Wu", "Jing", "University of Maryland, College Park", "Soil"))
JUNFANG = _set(_article("Isoflurane and APOE4 lipid dysregulation", "Wu", "Junfang",
                        "University of Maryland School of Medicine", "Anesthesia"),
               _article("Traumatic brain injury in mice", "Wu", "Junfang", "", "Brain Injuries"))


def test_full_name_query_is_used_when_it_answers():
    s = _Session({"Wu Junfang[Author]" + AFF: _ids("1", "2"), "Wu J[Author]" + AFF: _ids("8", "9")},
                 {"1,2": JUNFANG, "8,9": STRANGERS})
    fac = {"name": "Junfang Wu", "keywords": []}
    fs.enrich_from_pubmed(s, fac)
    assert fac["pubmed_status"] == "ok" and fac["pubmed_query"] == "Wu Junfang"
    assert s.terms == ["Wu Junfang[Author]" + AFF], s.terms            # never fell back
    assert set(fac["keywords"]) == {"anesthesia", "brain injuries"}
    assert fac["evidence_titles"] == ["Isoflurane and APOE4 lipid dysregulation", "Traumatic brain injury in mice"]


def test_falls_back_to_the_initial_form_when_the_full_name_finds_nothing():
    initials_only = _set(_article("Cardiac arrest outcomes", "Wu", "J",
                                  "Shock Trauma, University of Maryland", "Heart Arrest"))
    s = _Session({"Wu J[Author]" + AFF: _ids("5")}, {"5": initials_only})
    fac = {"name": "Junfang Wu", "keywords": []}
    fs.enrich_from_pubmed(s, fac)
    assert fac["pubmed_status"] == "ok" and fac["pubmed_query"] == "Wu J"
    assert s.terms == ["Wu Junfang[Author]" + AFF, "Wu J[Author]" + AFF]
    assert fac["keywords"] == ["heart arrest"]


def test_falls_back_when_the_full_name_hits_only_strangers():
    s = _Session({"Wu Junfang[Author]" + AFF: _ids("8", "9"), "Wu J[Author]" + AFF: _ids("1", "2")},
                 {"8,9": STRANGERS, "1,2": JUNFANG})
    fac = {"name": "Junfang Wu", "keywords": []}
    fs.enrich_from_pubmed(s, fac)
    assert fac["pubmed_status"] == "ok" and fac["pubmed_query"] == "Wu J"
    assert "particle physics" not in fac["keywords"] and "anesthesia" in fac["keywords"]


def test_status_when_every_form_fails():
    fac = {"name": "Junfang Wu", "keywords": []}
    fs.enrich_from_pubmed(_Session({}, {}), fac)
    assert fac["pubmed_status"] == "no_results" and "pubmed_query" not in fac
    s = _Session({"Wu Junfang[Author]" + AFF: _ids("8", "9"), "Wu J[Author]" + AFF: _ids("8", "9")},
                 {"8,9": STRANGERS})
    fac = {"name": "Junfang Wu", "keywords": []}
    fs.enrich_from_pubmed(s, fac)
    assert fac["pubmed_status"] == "no_author_match" and fac["keywords"] == []


def test_nickname_record_needs_a_maryland_affiliation():
    gentry_md = _set(_article("Emergency Severity Index 2", "Wilkerson", "R Gentry",
                              "Department of Emergency Medicine, University of Maryland School of Medicine", "Triage"))
    gentry_elsewhere = _set(_article("Triage in Texas", "Wilkerson", "R Gentry", "UT Southwestern, Dallas", "Triage"))
    s = _Session({"Wilkerson Richard[Author]" + AFF: _ids("1")}, {"1": gentry_md})
    fac = {"name": "Richard G. Wilkerson", "keywords": []}
    fs.enrich_from_pubmed(s, fac)
    assert fac["pubmed_status"] == "ok" and fac["keywords"] == ["triage"]
    s = _Session({"Wilkerson Richard[Author]" + AFF: _ids("1")}, {"1": gentry_elsewhere})
    fac = {"name": "Richard G. Wilkerson", "keywords": []}
    fs.enrich_from_pubmed(s, fac)
    assert fac["pubmed_status"] == "no_author_match" and fac["keywords"] == []


def test_accented_record_is_attributed():
    herve = _set(_article("Pangenome of Streptococcus", "Tettelin", "Hervé",
                          "Institute for Genome Sciences, University of Maryland", "Genomics"))
    s = _Session({"Tettelin Herve[Author]" + AFF: _ids("1")}, {"1": herve})
    fac = {"name": "Herve Tettelin", "keywords": []}
    fs.enrich_from_pubmed(s, fac)
    assert fac["pubmed_status"] == "ok" and fac["keywords"] == ["genomics"]
