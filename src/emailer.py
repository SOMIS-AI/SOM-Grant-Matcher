"""
Email Notification Module
Sends an HTML digest via SendGrid API.

Required environment variables (set in Azure Application Settings):
  SENDGRID_API_KEY    - SendGrid API key
  SENDGRID_FROM_EMAIL - Verified sender email address
  ALERT_RECIPIENTS    - Comma-separated recipient list
Optional:
  DASHBOARD_URL       - Full URL to your Azure Web App dashboard
"""

import logging
import os
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from urllib.parse import quote
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail, To, Bcc

logger = logging.getLogger(__name__)


# ── Recipient resolution ─────────────────────────────────────────────────────
# Recipients are configured per delivery cadence via Azure Application Settings:
#   DAILY_RECIPIENTS   - comma-separated; receive the daily 6am digest
#   WEEKLY_RECIPIENTS  - comma-separated; receive the Tuesday 6am 7-day roundup
#   DIAGNOSTIC_RECIPIENTS - admin-only diagnostic email (handled separately below)
# The legacy ALERT_RECIPIENTS variable has been retired in favour of these.

def _parse_env_recipients(var_name: str) -> list:
    """Parse a comma-separated recipient env var into a clean list of addresses."""
    raw = os.environ.get(var_name, "")
    return [r.strip() for r in raw.split(",") if r.strip()]


def get_daily_recipients() -> list:
    """Recipients of the daily digest (DAILY_RECIPIENTS env var)."""
    return _parse_env_recipients("DAILY_RECIPIENTS")


def get_weekly_recipients() -> list:
    """Recipients of the weekly Tuesday roundup (WEEKLY_RECIPIENTS env var)."""
    return _parse_env_recipients("WEEKLY_RECIPIENTS")


def get_restart_recipients() -> list:
    """Admins who get a health email when the app starts/restarts (RESTART_RECIPIENTS)."""
    return _parse_env_recipients("RESTART_RECIPIENTS")


def get_manual_recipients() -> list:
    """Default recipients for a manually-triggered digest (MANUAL_RECIPIENTS env var)."""
    return _parse_env_recipients("MANUAL_RECIPIENTS")


# UMSOM logo embedded as base64 so it renders in all email clients without
# needing a publicly-hosted URL.
LOGO_SRC = "data:image/gif;base64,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"


def format_currency(value) -> str:
    try:
        amount = int(str(value).replace(",", "").replace("$", ""))
        return f"${amount:,}"
    except (ValueError, TypeError):
        return str(value) if value else "Not specified"


def _days_until(close_date_str: str) -> str:
    """Return a colour-coded days-until HTML snippet for a close date."""
    if not close_date_str:
        return ""
    try:
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%B %d, %Y"):
            try:
                close = datetime.strptime(close_date_str, fmt).replace(tzinfo=timezone.utc)
                break
            except ValueError:
                continue
        else:
            return close_date_str
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        days = (close - today).days
        if days < 0:
            return "<span style='color:#c0392b;font-weight:bold;'>Closed</span>"
        if days == 0:
            return "<span style='color:#c0392b;font-weight:bold;'>Closes TODAY</span>"
        if days <= 7:
            return f"<span style='color:#e67e22;font-weight:bold;'>{days}d left</span>"
        if days <= 30:
            return f"<span style='color:#f39c12;'>{days}d left</span>"
        return f"<span style='color:#27ae60;'>{days}d left</span>"
    except Exception:
        return close_date_str


def _match_field(m, field: str, default=""):
    """Read one field from a match that may be a Match namedtuple OR a plain
    dict. The daily path carries namedtuples; the weekly 7-day roundup is
    rebuilt from match_results.json as dicts, and getattr() on a dict silently
    returns the default — which is how every weekly opt-out and "none of these
    are relevant" link went out with no email attached (found 2026-09-22).
    Mirrors main._match_field."""
    if isinstance(m, dict):
        return m.get(field, default)
    return getattr(m, field, default)


def _get_conf(m) -> int:
    """Extract confidence score from a Match object or dict, with legacy fallback."""
    c = getattr(m, "confidence_score", None)
    if c is None:
        c = m.get("confidence_score") if isinstance(m, dict) else None
    if c is None:
        raw = getattr(m, "match_score", None)
        if raw is None and isinstance(m, dict):
            raw = m.get("match_score", 0)
        c = min(round((raw or 0) * 8), 99)
    return int(c)


def _conf_color(conf: int) -> str:
    if conf >= 60:
        return "#2e7d32"   # green
    if conf >= 35:
        return "#e65100"   # orange
    return "#757575"       # grey


def _conf_bg(conf: int) -> str:
    if conf >= 60:
        return "#e8f5e9"
    if conf >= 35:
        return "#fff3e0"
    return "#f5f5f5"


def _get_matched_keywords(m) -> list:
    kws = getattr(m, "matched_keywords", None)
    if kws is None and isinstance(m, dict):
        kws = m.get("matched_keywords", [])
    return kws or []


def _get_match_type(m) -> str:
    mt = getattr(m, "match_type", None)
    if mt is None and isinstance(m, dict):
        mt = m.get("match_type", "keyword")
    return mt or "keyword"


# ── Faculty feedback links (2026-08-04, pilot) ────────────────────────────────
# Per-match 👍/👎 links in the faculty digest, wired to a prefilled Microsoft
# Form. The config supplies a URL TEMPLATE built once from the Form's
# "Get pre-filled link" feature with three placeholders the app substitutes:
#   {match}   → "email|grant_number|run_date|confidence|match_type" (the label
#               record — carries everything needed to join feedback back to the
#               diagnostics for calibration)
#   {verdict} → "Good match" / "Not relevant" (must EXACTLY equal the Form's
#               choice labels)
# set_feedback_config() is called from main.load_config() so every entry point
# (scheduler, --send-digest, manual) picks it up. Empty template = links off.

_FEEDBACK_CFG: dict = {}
# Count of 👍/👎 link pairs actually rendered this run. Reported in the diagnostic
# so a run that silently emits no feedback links is visible (2026-08-19).
_feedback_links_rendered = 0
# Feedback links rendered for a faculty member with NO email on their profile.
# Those fall back to a name and need a manual lookup to attribute, so the count
# is reported in the diagnostic to keep the underlying data gap visible rather
# than letting it quietly degrade the feedback set (2026-09-04).
_feedback_links_no_email = 0
_ABOUT_URL: str = ""


def reset_feedback_counters() -> None:
    """Zero the per-run feedback counters. Called once at the top of each
    pipeline run.

    These are module-level globals, and the scheduler is a long-lived process —
    so without this they accumulated across every run since the last container
    restart, while the diagnostic reported them under the name
    `links_rendered_this_run`. Observed 2026-09-08..09-13: 362, 362, 375, 410,
    410, 410 — monotonic, with each delta equal to that run's actual matches,
    and a drop to 0 only when the container restarted. The field over-reported
    by up to an order of magnitude on a quiet day following a busy one.
    """
    global _feedback_links_rendered, _feedback_links_no_email
    _feedback_links_rendered = 0
    _feedback_links_no_email = 0


def set_feedback_config(feedback_cfg: dict):
    global _FEEDBACK_CFG
    _FEEDBACK_CFG = feedback_cfg or {}
    # Surface a broken template at startup rather than leaving it to be inferred
    # from a digest nobody can submit. Only complain when one was actually
    # supplied — an unset URL is a normal "feature off" state, not a fault.
    if (_FEEDBACK_CFG.get("form_url_template") or "").strip():
        usable, problem = _feedback_template_status()
        if not usable:
            logger.warning(f"Feedback form URL unusable: {problem}")
        else:
            quote_warning = _feedback_verdict_quote_warning()
            if quote_warning:
                logger.warning(f"Feedback form URL suspicious: {quote_warning}")


def set_about_url(url: str):
    """Faculty-facing 'learn more' page (goals, screenshots, how to train the
    matcher). Registered from main.load_config via about_url / ABOUT_URL env;
    empty = the footer link is simply omitted."""
    global _ABOUT_URL
    _ABOUT_URL = (url or "").strip()


def _about_link_html(color: str = "#c8a84b") -> str:
    if not _ABOUT_URL:
        return ""
    return (f'<p style="margin:0 0 10px;font-size:12px;">'
            f'<a href="{esc(_ABOUT_URL)}" target="_blank" style="color:{color};font-weight:600;">'
            f'Learn more about the UMSOM AI Grant Matcher &rarr;</a></p>')


# A template can be present, non-empty and completely useless. On 2026-09-02
# FEEDBACK_FORM_URL was set to the Form's ordinary *share* link, which carries no
# answer parameters at all: every 👍 and 👎 then resolved to the same blank form,
# and because the diagnostic only asked "is the string non-empty?" it reported
# configured=true over a dead pipeline. Worse, questions 1 and 2 are Required, so
# faculty landing there could not submit at all — the first thing they would have
# seen of the feedback loop was a dead end.
#
# The fix is to check for the substitution placeholders rather than for mere
# presence. The pre-filled template must come from the Form's "Get Pre-filled
# URL" (⋯ menu on the design toolbar, behind an "Enable pre-filled answers"
# toggle) — not from "Copy link" in the Collect responses panel.
_FEEDBACK_PLACEHOLDERS = (
    ("{match}",   "%7Bmatch%7D"),      # either raw or pre-encoded braces is fine
    ("{verdict}", "%7Bverdict%7D"),
)


def _feedback_template_status() -> tuple[bool, str]:
    """Return (usable, problem). `problem` is '' when the template is usable."""
    tmpl = (_FEEDBACK_CFG.get("form_url_template") or "").strip()
    if not tmpl:
        return False, "FEEDBACK_FORM_URL is not set"
    missing = [variants[0] for variants in _FEEDBACK_PLACEHOLDERS
               if not any(v in tmpl for v in variants)]
    if missing:
        return False, (
            "template is missing the " + " and ".join(missing) + " placeholder"
            + (" s" if len(missing) > 1 else "").strip()
            + " — every feedback link would resolve to the same blank form. Use the"
              " Form's 'Get Pre-filled URL' (⋯ menu, 'Enable pre-filled answers'"
              " toggle), then replace the two answer VALUES with {match} and"
              " {verdict}, keeping any %22 quotes the Form put around a choice."
        )
    return True, ""


# Advisory, not a hard failure. Microsoft Forms wraps CHOICE answers in double
# quotes in its pre-filled URLs (…=%22Good%20match%22) while leaving text answers
# bare. Stripping those quotes while swapping in {verdict} is the easy mistake,
# and it fails in the nastiest possible way: the match record still fills, so the
# link looks like it works, but the verdict silently fails to select and every
# response arrives with no verdict at all. We only warn — the quoting is specific
# to Forms choice questions, so a template without it is suspicious rather than
# provably wrong.
def _feedback_verdict_quote_warning() -> str:
    tmpl = (_FEEDBACK_CFG.get("form_url_template") or "").strip()
    for raw in ("{verdict}", "%7Bverdict%7D"):
        i = tmpl.find(raw)
        if i == -1:
            continue
        before, after = tmpl[:i], tmpl[i + len(raw):]
        if before.endswith("%22") and after.startswith("%22"):
            return ""                      # correctly quoted
        if before.endswith('"') and after.startswith('"'):
            return ""                      # literal quotes, also fine
        return ("{verdict} is not wrapped in %22 quotes. Microsoft Forms quotes "
                "choice answers in pre-filled URLs — if the Form's own link had "
                "%22 around the verdict, keep them: ...=%22{verdict}%22. Without "
                "them the match record still fills but no option is selected, so "
                "responses arrive with an empty verdict.")
    return ""


def _feedback_links_diagnostic() -> dict:
    """The feedback_links block of the daily diagnostic. `configured` means the
    template can actually carry a match record and a verdict — NOT merely that
    some string was supplied. When it is false, `problem` says what to fix;
    `warning` flags a template that is structurally valid but probably wrong."""
    usable, problem = _feedback_template_status()
    block = {
        "enabled": bool(_FEEDBACK_CFG.get("enabled", True)),
        "configured": usable,
        "links_rendered_this_run": _feedback_links_rendered,
    }
    if _feedback_links_no_email:
        # Not an error — these links work and record a verdict. But the faculty
        # member has no email on their profile, so the response identifies them
        # by name and needs a manual lookup. Chase the gap in the roster.
        block["links_without_email"] = _feedback_links_no_email
    if not usable:
        block["problem"] = problem
    else:
        warning = _feedback_verdict_quote_warning()
        if warning:
            block["warning"] = warning
    return block


def _feedback_url(match_id: str, verdict: str) -> str:
    """Build one 👍/👎 link. Returns '' — no link rendered — when feedback is
    disabled or the template cannot actually carry the answers. Failing closed
    is deliberate: a link that lands every rater on the same blank Required form
    is worse than no link, and it keeps links_rendered_this_run at 0 so the
    diagnostic shows the fault twice over."""
    if not _FEEDBACK_CFG.get("enabled", True):
        return ""
    usable, _ = _feedback_template_status()
    if not usable:
        return ""
    tmpl = (_FEEDBACK_CFG.get("form_url_template") or "").strip()
    return (tmpl.replace("%7Bmatch%7D", quote(match_id, safe=""))   # tolerate pre-encoded template
                .replace("%7Bverdict%7D", quote(verdict, safe=""))
                .replace("{match}", quote(match_id, safe=""))
                .replace("{verdict}", quote(verdict, safe="")))


def _match_feedback_id(m, grant: dict, run_date: str, rater: str = "self") -> str:
    """Label record: email|grant#|run_date|confidence|match_type|rater.

    rater values, in descending order of how much the verdict should be trusted:
      'self'   — the faculty member themselves, from their personalized digest.
      'admin'  — a department research administrator answering ON BEHALF of that
                 faculty member, from the per-department digest.
      'som_admin' — a school-wide SOM Research Administrator, from the
                 all-school weekly digest (added 2026-09-05). Like 'admin' they
                 answer on a faculty member's behalf, but across every
                 department rather than their own.
      'digest' — someone on the shared DAILY_RECIPIENTS/WEEKLY_RECIPIENTS list
                 rating a match that is not theirs (added 2026-09-03). Useful
                 signal, but a third party's read of someone else's fit — filter
                 or down-weight these before drawing threshold conclusions."""
    email = getattr(m, "faculty_email", None) or (m.get("faculty_email", "") if isinstance(m, dict) else "")
    email = (email or "").strip()

    # Not every faculty profile exposes an email — 4 of 42 delivered matches on
    # 2026-09-04 had none. Previously that produced a record beginning with an
    # empty field ("|O-BJA-2026-172724|..."), so the verdict arrived attached to
    # nobody and was unusable: the one thing this record exists to carry is WHO
    # rated the match. Fall back to the faculty name, tagged so it is obvious in
    # the responses sheet that this row needs a manual lookup and is not an
    # address. Better a name than a blank.
    if not email:
        name = (getattr(m, "faculty_name", None)
                or (m.get("faculty_name", "") if isinstance(m, dict) else "")
                or "").strip()
        email = f"name:{name}" if name else "unknown"

    gid = grant.get("number") or grant.get("id") or grant.get("title", "")[:60]

    # The record is pipe-delimited and read back with Excel's Text-to-Columns, so
    # a literal pipe inside any field silently misaligns every later column. Rare
    # but real: the keyword store contains a faculty name of the form
    # "Sagheer | UMMS Ahmed", which would have shipped a 7-field record the
    # moment the name fallback above fired. Strip pipes rather than escape them —
    # nothing downstream needs to reconstruct the original character.
    def _clean(v) -> str:
        return str(v if v is not None else "").replace("|", "/").strip()

    return "|".join(_clean(x) for x in (
        email, gid, run_date, _get_conf(m), _get_match_type(m), rater,
    ))


def _feedback_links_html(m, grant: dict, run_date: str, rater: str = "self") -> str:
    """Two compact 👍/👎 links for one match row; '' when feedback is not
    configured or run_date is missing."""
    if not run_date:
        return ""
    mid = _match_feedback_id(m, grant, run_date, rater)
    up = _feedback_url(mid, "Good match")
    down = _feedback_url(mid, "Not relevant")
    if not up:
        return ""
    global _feedback_links_rendered, _feedback_links_no_email
    _feedback_links_rendered += 1
    if mid.startswith("name:") or mid.startswith("unknown|"):
        _feedback_links_no_email += 1
    return (
        f"<div style='margin-top:6px;font-size:11px;'>"
        f"<a href='{esc(up)}' target='_blank' style='color:#2e7d32;text-decoration:none;"
        f"border:1px solid #a5d6a7;background:#e8f5e9;border-radius:10px;padding:2px 8px;margin-right:6px;"
        f"font-weight:600;'>&#128077; Good match</a>"
        f"<a href='{esc(down)}' target='_blank' style='color:#c62828;text-decoration:none;"
        f"border:1px solid #ef9a9a;background:#ffebee;border-radius:10px;padding:2px 8px;"
        f"font-weight:600;'>&#128078; Not relevant</a></div>"
    )


def _optout_link_html(recipient_email: str, run_date: str, rater: str = "self",
                      color: str = "#94a3b8") -> str:
    """Opt-out link recorded through the same Microsoft Form (Verdict choice
    'Opt out of emails' — the Form must carry that third choice). Falls back to
    a mailto link when no form template is configured, so recipients always
    have a way out."""
    mid = f"{recipient_email}|OPTOUT|{run_date}|-|-|{rater}"
    url = _feedback_url(mid, "Opt out of emails")
    if url:
        return (f'<a href="{esc(url)}" target="_blank" style="color:{color};">'
                f'Opt out of these emails</a>')
    return (f'<a href="mailto:help@som.umaryland.edu?subject=Grant%20Matcher%20opt-out" '
            f'style="color:{color};">Opt out of these emails</a>')


# ── NOFO series clustering (2026-08-04) ────────────────────────────────────────
# Agencies often post near-identical NOFOs as a series (2026-08-04: nine CDC-GHC
# "global health security … in <Country>" grants produced 9 near-duplicate cards
# and 70 overlapping faculty rows in one digest). Cluster same-agency grants
# whose titles are near-identical (token-Jaccard OR difflib ratio) and render
# ONE card per series: union of faculty (max confidence each) + a link list of
# every variant. Excel keeps one tab per grant — this is presentation-only.

def _series_title_tokens(title: str) -> set:
    toks = re.findall(r"[a-z]{3,}", (title or "").lower())
    out = set()
    for t in toks:
        for suf in ("ships", "ing", "ers", "s"):   # light stemming: partnerships/partners
            if len(t) > 5 and t.endswith(suf):
                t = t[: -len(suf)]
                break
        out.add(t)
    return out


def _series_similar(t1: str, t2: str,
                    jaccard_min: float = 0.5, ratio_min: float = 0.48) -> bool:
    a, b = _series_title_tokens(t1), _series_title_tokens(t2)
    if len(a & b) / max(1, len(a | b)) >= jaccard_min:
        return True
    return SequenceMatcher(None, (t1 or "").lower(), (t2 or "").lower()).ratio() >= ratio_min


def cluster_grant_series(matched_results: list) -> list:
    """Group {grant, matches} results into series (single-linkage, same agency
    only). Returns a list of clusters, each a list of results. Validated
    2026-08-04 against the Aug-4 digest: the 9 CDC-GHC country NOFOs form one
    cluster; four distinct same-family CDC grants all stay separate."""
    clusters: list[list] = []
    for r in matched_results:
        g = r["grant"]
        ag = (g.get("agency") or "").strip().lower()
        placed = False
        for c in clusters:
            if ag != (c[0]["grant"].get("agency") or "").strip().lower():
                continue
            if any(_series_similar(g.get("title", ""), m["grant"].get("title", ""))
                   for m in c):
                c.append(r)
                placed = True
                break
        if not placed:
            clusters.append([r])
    return clusters


def merge_series_cluster(cluster: list) -> dict:
    """Collapse one cluster into a single {grant, matches, series} result.
    Primary grant = most matches (ties → best confidence). Faculty union keeps
    each person's highest-confidence row so nobody disappears. `series` lists
    every variant for link rendering ([] for singleton clusters)."""
    if len(cluster) == 1:
        return {**cluster[0], "series": []}
    primary = max(cluster, key=lambda r: (len(r["matches"]),
                                          _get_conf(r["matches"][0]) if r["matches"] else 0))
    best_by_name: dict = {}
    for r in cluster:
        for m in r["matches"]:
            name = getattr(m, "faculty_name", None) or (m.get("faculty_name", "") if isinstance(m, dict) else "")
            if name not in best_by_name or _get_conf(m) > _get_conf(best_by_name[name]):
                best_by_name[name] = m
    merged = sorted(best_by_name.values(), key=_get_conf, reverse=True)
    series = [{"title": r["grant"].get("title", ""),
               "link": r["grant"].get("link", ""),
               "matches": len(r["matches"])} for r in cluster]
    return {"grant": primary["grant"], "matches": merged, "series": series}


def _grant_cards_html(sorted_results: list, run_date: str = "",
                      fb_rater: str = "") -> str:
    """The branded grant-card stack shared by the admin digest, the personal
    faculty email, and the dept-admin email. Each card: navy grant header +
    faculty match table + optional series strip. When fb_rater is set
    ('self'/'admin'), every faculty row carries Good match / Not relevant
    feedback links tagged with that rater."""
    cards = ""
    for result in sorted_results:
        grant   = result["grant"]
        matches = result["matches"]
        series  = result.get("series") or []

        # Series strip: every variant NOFO in the cluster, each with its own link
        series_html = ""
        if series:
            items = "".join(
                f'<div style="font-size:12px;color:#334155;margin:3px 0;">&#8226; '
                f'<a href="{esc(s["link"] or "#")}" style="color:#1a3a6b;text-decoration:none;">'
                f'{esc(s["title"][:110])}</a>'
                f' <span style="color:#94a3b8;">({s["matches"]} match{"es" if s["matches"] != 1 else ""})</span></div>'
                for s in series
            )
            series_html = (
                f'<div style="background:#f6f8fb;border-top:1px solid #e8edf5;padding:10px 20px 12px;">'
                f'<div style="font-size:11px;color:#888;font-weight:600;text-transform:uppercase;'
                f'letter-spacing:0.5px;margin-bottom:4px;">'
                f'Grant series &mdash; {len(series)} similar opportunities (faculty matches combined above)</div>'
                f'{items}</div>'
            )

        deadline_html = _days_until(grant.get("close_date", ""))
        award_str  = format_currency(grant.get("award_ceiling")) if grant.get("award_ceiling") else ""
        agency_str = grant.get("agency", "") or ""
        number_str = grant.get("number", "") or ""

        meta_parts = []
        if agency_str: meta_parts.append(agency_str)
        if number_str: meta_parts.append(number_str)
        if award_str:  meta_parts.append(f"Up to {award_str}")
        meta_html = " &nbsp;&middot;&nbsp; ".join(esc(p) for p in meta_parts)

        deadline_cell = deadline_html if deadline_html else esc(grant.get("close_date", "") or "—")
        if grant.get("forecast"):
            # Grants.gov FORECAST (2026-11-30): nothing can be filed yet; the
            # date is the agency's estimate and the NOFO is still to come.
            nofo = grant.get("forecast_nofo_date") or ""
            badge = ('<span style="background:#f39c12;color:#1a2e45;font-size:11px;font-weight:700;'
                     'padding:1px 6px;border-radius:3px;">FORECAST</span>')
            meta_html = badge + (" &nbsp;&middot;&nbsp; " + meta_html if meta_html else "")
            est = esc(grant.get("close_date", "") or "TBD")
            deadline_cell = (f'<span style="color:#f6d365;font-size:12px;">NOFO expected {esc(nofo)} &middot; est. close {est}</span>'
                             if nofo else f'<span style="color:#f6d365;font-size:12px;">est. close {est}</span>')

        faculty_rows_html = ""
        for m in matches:
            conf   = _get_conf(m)
            col    = _conf_color(conf)
            bg     = _conf_bg(conf)
            mtype  = _get_match_type(m)
            kws    = _get_matched_keywords(m)

            # UMSOM staff (2026-09-03) are matched in the same pool as faculty and
            # appear in the same cards, so the reader needs to tell them apart at a
            # glance — a staff member is not a candidate PI.
            is_staff = bool(getattr(m, "is_staff", None)
                            or (m.get("is_staff") if isinstance(m, dict) else False))
            staff_badge = ('<span style="background:#fff3e0;color:#8a5200;border:1px solid #ffcc80;'
                           'padding:1px 6px;border-radius:4px;font-size:10px;font-weight:600;'
                           'margin-left:6px;">Staff</span>') if is_staff else ""

            fname = getattr(m, "faculty_name", None) or (m.get("faculty_name", "") if isinstance(m, dict) else "")
            furl  = getattr(m, "faculty_url",  None) or (m.get("faculty_url", "") if isinstance(m, dict) else "")
            fdept = getattr(m, "faculty_department", None) or (m.get("faculty_department", "") if isinstance(m, dict) else "")

            if mtype == "both":
                type_badge = '<span style="background:#e8f5e9;color:#2e7d32;border:1px solid #a5d6a7;padding:1px 6px;border-radius:4px;font-size:10px;font-weight:600;">keyword + AI</span>'
            elif mtype == "semantic":
                type_badge = '<span style="background:#e3f2fd;color:#1565c0;border:1px solid #90caf9;padding:1px 6px;border-radius:4px;font-size:10px;font-weight:600;">AI match</span>'
            else:
                type_badge = '<span style="background:#f3e5f5;color:#6a1b9a;border:1px solid #ce93d8;padding:1px 6px;border-radius:4px;font-size:10px;font-weight:600;">keyword</span>'

            if kws:
                kw_html = "".join(
                    f'<span style="display:inline-block;background:#f0f4ff;color:#1a3a6b;border:1px solid #c5d0e8;'                    f'padding:2px 8px;border-radius:10px;font-size:11px;margin:2px 2px 2px 0;">{esc(kw)}</span>'
                    for kw in kws
                )
            else:
                kw_html = '<span style="color:#aaa;font-size:11px;font-style:italic;">semantic similarity match</span>'

            fb_html = _feedback_links_html(m, grant, run_date, rater=fb_rater) if fb_rater else ""

            if furl:
                name_html = f'<a href="{esc(furl)}" style="color:#1a3a6b;text-decoration:none;font-weight:600;font-size:13px;">{esc(fname)}</a>{staff_badge}'
            else:
                name_html = f'<span style="font-weight:600;font-size:13px;color:#1a3a6b;">{esc(fname)}</span>{staff_badge}'

            dept_html = f'<div style="color:#777;font-size:11px;margin-top:1px;">{esc(fdept)}</div>' if fdept else ""

            faculty_rows_html += f"""
            <tr>
              <td style="padding:8px 12px 8px 0;vertical-align:top;width:34%;border-bottom:1px solid #f0f0f0;">
                {name_html}{dept_html}
              </td>
              <td style="padding:8px 12px;vertical-align:top;width:14%;border-bottom:1px solid #f0f0f0;text-align:center;">
                <span style="display:inline-block;background:{bg};color:{col};border:1px solid {col}44;
                  padding:4px 10px;border-radius:20px;font-size:13px;font-weight:700;">{conf}%</span>
                <div style="margin-top:4px;">{type_badge}</div>
              </td>
              <td style="padding:8px 0 8px 8px;vertical-align:top;border-bottom:1px solid #f0f0f0;">
                {kw_html}{fb_html}
              </td>
            </tr>"""

        cards += f"""
      <div style="background:#fff;border:1px solid #dde4ed;border-radius:8px;margin-bottom:20px;overflow:hidden;">

        <!-- Grant header -->
        <div style="background:#1a2e45;padding:14px 20px;">
          <a href="{esc(grant.get('link','#'))}" style="color:#ffffff;text-decoration:none;font-size:15px;font-weight:700;line-height:1.4;display:block;">
            {esc(grant['title'][:160])}{'...' if len(grant.get('title','')) > 160 else ''}
          </a>
          <div style="margin-top:6px;display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            <span style="color:#a8c4e0;font-size:12px;">{meta_html}</span>
            <span style="margin-left:auto;white-space:nowrap;">{deadline_cell}</span>
          </div>
        </div>

        <!-- Faculty match table -->
        <div style="padding:12px 20px 4px;">
          <div style="font-size:11px;color:#888;font-weight:600;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:8px;">
            {len(matches)} Faculty Match{'es' if len(matches) != 1 else ''}
          </div>
          <table style="width:100%;border-collapse:collapse;">
            <thead>
              <tr style="border-bottom:2px solid #e8edf5;">
                <th style="padding:4px 12px 6px 0;text-align:left;font-size:11px;color:#555;font-weight:600;text-transform:uppercase;letter-spacing:0.4px;">Faculty Member</th>
                <th style="padding:4px 12px 6px;text-align:center;font-size:11px;color:#555;font-weight:600;text-transform:uppercase;letter-spacing:0.4px;">Confidence</th>
                <th style="padding:4px 0 6px 8px;text-align:left;font-size:11px;color:#555;font-weight:600;text-transform:uppercase;letter-spacing:0.4px;">Matched Keywords</th>
              </tr>
            </thead>
            <tbody>
              {faculty_rows_html}
            </tbody>
          </table>
        </div>
        {series_html}
      </div>"""
    return cards


def _branded_shell(title_gold_line: str, date_line: str, content_html: str,
                   footer_extra_html: str = "") -> str:
    """The navy/gold UMSOM chrome (logo bar, title band, footer) shared by all
    notification emails."""
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#eef1f5;font-family:Arial,sans-serif;">
  <div style="max-width:860px;margin:0 auto;padding:24px 16px;">

    <!-- Header -->
    <div style="background:#1a2e45;border-radius:8px 8px 0 0;overflow:hidden;">
      <div style="background:#ffffff;padding:14px 24px;border-bottom:3px solid #c8a84b;">
        <img src="{LOGO_SRC}" alt="University of Maryland School of Medicine" width="200" height="50"
             style="display:block;" />
      </div>
      <div style="padding:20px 24px 18px;">
        <h1 style="margin:0;font-size:18px;font-weight:700;color:#ffffff;letter-spacing:0.3px;line-height:1.3;">
          University of Maryland School of Medicine<br>
          <span style="color:#c8a84b;">{title_gold_line}</span>
        </h1>
        <p style="margin:8px 0 0;color:#a8c4e0;font-size:13px;">{date_line}</p>
      </div>
    </div>

    {content_html}

    <!-- Footer -->
    <div style="background:#1a2e45;padding:20px 24px;border-radius:8px;margin-top:8px;">
      <img src="{LOGO_SRC}" alt="University of Maryland School of Medicine" width="160" height="40"
           style="display:block;margin-bottom:14px;opacity:0.9;" />
      {_about_link_html()}
      <p style="margin:0 0 10px;color:#a8c4e0;font-size:12px;line-height:1.6;">
        Grant data sourced from over 30 funding organizations and matched to SOM Faculty Profiles.
      </p>
      <p style="margin:0 0 10px;color:#a8c4e0;font-size:12px;line-height:1.6;">
        The information provided in this application is intended to notify SOM faculty of potential grant
        opportunities that may align with their subject matter expertise. This tool should be used in
        conjunction with other methods for identifying funding opportunities and should not serve as the
        sole source for grant discovery.
      </p>
      <p style="margin:0;color:#c8a84b;font-size:12px;line-height:1.6;font-style:italic;">
        To optimize AI-driven grant recommendations used in this app, please periodically review and
        refine the keywords in your SOM Faculty Profile.
      </p>
      {footer_extra_html}
    </div>

  </div>
</body>
</html>"""


def build_html_email(matched_results: list, run_date: str, dashboard_url: str = "",
                     digest_label: str = "Daily", fb_rater: str = "digest") -> str:
    """School-wide digest: every grant, every matched faculty member.

    `fb_rater` labels who is answering on the 👍/👎 links. Defaults to 'digest'
    (the shared DAILY_RECIPIENTS / WEEKLY_RECIPIENTS list). SOM Research
    Administrators receive the same content under rater 'som_admin', because
    they know the faculty personally and are answering on their behalf — a
    materially different signal from an anonymous distribution list, and one
    worth being able to separate later (2026-09-05)."""
    total_grants = len(matched_results)
    total_faculty_matches = sum(len(r["matches"]) for r in matched_results)

    # Collapse NOFO series (e.g. per-country CDC twins) into one card each,
    # then sort by best confidence score descending, then by faculty count
    def _best_conf(r):
        return _get_conf(r["matches"][0]) if r["matches"] else 0
    merged_results = [merge_series_cluster(c) for c in cluster_grant_series(matched_results)]
    sorted_results = sorted(merged_results, key=lambda r: (_best_conf(r), len(r["matches"])), reverse=True)

    # --- Stats bar: top agencies ---
    agencies = {}
    for r in matched_results:
        ag = r["grant"].get("agency", "Unknown") or "Unknown"
        agencies[ag] = agencies.get(ag, 0) + 1
    top_agencies = sorted(agencies.items(), key=lambda x: x[1], reverse=True)[:4]
    agency_pills = "".join(
        f'<span style="background:#e8f4fd;color:#1a4b6e;padding:3px 10px;border-radius:12px;'        f'font-size:12px;margin:2px;display:inline-block;">{esc(ag)} ({n})</span>'
        for ag, n in top_agencies
    )

    # Feedback links on the MAIN digest too (2026-09-03). Until now 👍/👎 links
    # existed only in the opt-in personalized per-faculty and per-dept digests,
    # so with nobody enrolled the diagnostic reported configured=true with
    # links_rendered_this_run=0 — a correctly configured form collecting nothing.
    # rater='digest' (not 'self'/'admin') because this digest goes to a shared
    # distribution list, so the rater is neither the faculty member nor their
    # department's administrator. Keeping it a distinct value means feedback from
    # the central list can be weighted differently — or excluded — when the
    # verdicts are used to tune thresholds.
    grant_cards_html = _grant_cards_html(sorted_results, run_date, fb_rater=fb_rater)

    stats_row = f"""
    <!-- Stats row -->
    <div style="background:#fff;padding:16px 24px;border-left:1px solid #dde4ed;border-right:1px solid #dde4ed;
                border-bottom:2px solid #e8edf2;display:flex;gap:0;">
      <div style="flex:1;text-align:center;padding:8px 0;">
        <div style="font-size:30px;font-weight:bold;color:#1a2e45;">{total_grants}</div>
        <div style="font-size:12px;color:#666;margin-top:2px;">Grant Opportunities</div>
      </div>
      <div style="flex:1;text-align:center;padding:8px 0;border-left:1px solid #eee;">
        <div style="font-size:30px;font-weight:bold;color:#1a2e45;">{total_faculty_matches:,}</div>
        <div style="font-size:12px;color:#666;margin-top:2px;">Faculty Matches</div>
      </div>
      <div style="flex:2;padding:12px 20px;border-left:1px solid #eee;">
        <div style="font-size:11px;color:#888;margin-bottom:6px;font-weight:600;text-transform:uppercase;letter-spacing:0.5px;">Funding Organizations</div>
        <div>{agency_pills}</div>
      </div>
    </div>

    <!-- Grant cards -->
    <div style="margin-top:16px;">
      {grant_cards_html}
    </div>"""

    return _branded_shell(
        f"AI Grant Match Application Notification &mdash; {digest_label} Email",
        run_date, stats_row)


def build_text_body(matched_results: list, run_date: str, dashboard_url: str = "",
                    digest_label: str = "Daily") -> str:
    total_grants = len(matched_results)
    total_faculty = sum(len(r["matches"]) for r in matched_results)
    lines = [
        "University of Maryland School of Medicine",
        f"AI Grant Match Application Notification — {digest_label} Email",
        f"Report Date: {run_date}",
        "=" * 70,
        f"{total_grants} grant opportunit{'ies' if total_grants != 1 else 'y'} matched to {total_faculty:,} SOM faculty members.",
        "",
    ]
    if dashboard_url:
        lines += [f"Full dashboard: {dashboard_url}", ""]

    merged_results = [merge_series_cluster(c) for c in cluster_grant_series(matched_results)]
    sorted_results = sorted(merged_results, key=lambda r: len(r["matches"]), reverse=True)
    for result in sorted_results:
        grant   = result["grant"]
        matches = result["matches"]
        series  = result.get("series") or []
        lines.append(f"GRANT: {grant['title']}")
        if series:
            lines.append(f"  (series of {len(series)} similar opportunities — faculty matches combined)")
            for s in series:
                lines.append(f"    * {s['title'][:90]} — {s['link']}")
        lines.append(f"  Link:    {grant.get('link','N/A')}")
        if grant.get("agency"):
            lines.append(f"  Agency:  {grant['agency']}")
        if grant.get("forecast"):
            nofo = grant.get("forecast_nofo_date") or "TBD"
            lines.append(f"  Status:  FORECAST - NOFO expected {nofo}; the close date below is the agency's estimate")
        if grant.get("close_date"):
            lines.append(f"  Closes:  {grant['close_date']}")
        if grant.get("award_ceiling"):
            lines.append(f"  Award:   {format_currency(grant['award_ceiling'])}")
        lines.append(f"  Matched Faculty ({len(matches)}):")
        for m in matches:
            conf  = _get_conf(m)
            fname = getattr(m, "faculty_name", None) or (m.get("faculty_name","") if isinstance(m, dict) else "")
            fdept = getattr(m, "faculty_department", None) or (m.get("faculty_department","") if isinstance(m, dict) else "")
            kws   = _get_matched_keywords(m)
            kw_str = ", ".join(kws) if kws else "semantic similarity match"
            dept_str = f" ({fdept})" if fdept else ""
            lines.append(f"    - {fname}{dept_str}  [{conf}% confidence]")
            lines.append(f"      Keywords: {kw_str}")
        lines.append("")

    lines += [
        "-" * 70,
        "Grant data sourced from over 30 funding organizations and matched to SOM Faculty Profiles.",
        "",
        "The information provided in this application is intended to notify SOM faculty of potential",
        "grant opportunities that may align with their subject matter expertise. This tool should be",
        "used in conjunction with other methods for identifying funding opportunities and should not",
        "serve as the sole source for grant discovery.",
        "",
        "To optimize AI-driven grant recommendations used in this app, please periodically review",
        "and refine the keywords in your SOM Faculty Profile.",
    ]
    return "\n".join(lines)


def send_email(config: dict, matched_results: list, recipients: list = None,
               digest_label: str = "Daily"):
    """
    Send HTML digest via SendGrid API.

    Args:
      config:          loaded config dict
      matched_results: list of {"grant": ..., "matches": [...]} entries
      recipients:      explicit recipient list for this digest. The scheduler
                       passes DAILY_RECIPIENTS or WEEKLY_RECIPIENTS so each
                       cadence goes to the right group. If None, falls back to
                       config["email"]["recipients"] (used by --test-email).

    Required Azure Application Settings:
      SENDGRID_API_KEY    - SendGrid API key
      SENDGRID_FROM_EMAIL - Verified sender email address
    Optional:
      DASHBOARD_URL       - Full URL to your Azure Web App dashboard
    """
    if not matched_results:
        logger.info("No matches to email.")
        return

    api_key    = os.environ.get("SENDGRID_API_KEY",    config["email"].get("sendgrid_api_key", ""))
    from_email = os.environ.get("SENDGRID_FROM_EMAIL", config["email"].get("sender", ""))
    if recipients is None:
        recipients = config["email"].get("recipients", [])
    subject_prefix = config["email"].get("subject_prefix", "[Grant Match]")
    dashboard_url  = os.environ.get("DASHBOARD_URL", "")

    if not recipients:
        logger.info("No recipients for this digest — skipping send.")
        return
    if not api_key:
        raise ValueError("SENDGRID_API_KEY environment variable is not set.")
    if not from_email:
        raise ValueError("SENDGRID_FROM_EMAIL environment variable is not set.")

    # Distribution lists (DAILY/WEEKLY/MANUAL_RECIPIENTS) go in BCC so recipients
    # don't see each other's addresses. The visible To address is a single mailbox
    # so the message has a real To header (spam-filter-friendly). Override at the
    # env layer via DIGEST_VISIBLE_TO if needed.
    visible_to = os.environ.get("DIGEST_VISIBLE_TO",
                                "somgrantmatcher@som.umaryland.edu")

    run_date      = datetime.utcnow().strftime("%B %d, %Y")
    total_grants  = len(matched_results)
    total_matches = sum(len(r["matches"]) for r in matched_results)

    subject = (
        f"{subject_prefix} {digest_label} Email — {total_grants} new grant opportunit{'ies' if total_grants != 1 else 'y'} "
        f"matched to {total_matches:,} SOM faculty - {run_date}"
    )

    html_body = build_html_email(matched_results, run_date, dashboard_url, digest_label=digest_label)
    text_body = build_text_body(matched_results, run_date, dashboard_url, digest_label=digest_label)

    html_kb = len(html_body.encode("utf-8")) / 1024
    logger.info(f"Email body size: {html_kb:.1f} KB HTML / {len(text_body)/1024:.1f} KB plain text")

    message = Mail(
        from_email=from_email,
        to_emails=[To(visible_to)],
        subject=subject,
        plain_text_content=text_body,
        html_content=html_body,
    )

    # BCC every actual recipient. SendGrid rejects duplicates between To and BCC,
    # so skip any recipient address that matches the visible To (case-insensitive).
    visible_to_lower = visible_to.lower()
    for r in recipients:
        if r.lower() != visible_to_lower:
            message.add_bcc(Bcc(r))

    # Attach the Excel match report (Summary tab + one tab per grant).
    try:
        from excel_report import build_workbook_bytes, report_filename
        xlsx = build_workbook_bytes(matched_results, run_date, label=digest_label)
        if xlsx:
            import base64
            from sendgrid.helpers.mail import (Attachment, FileContent, FileName,
                                               FileType, Disposition)
            message.attachment = Attachment(
                FileContent(base64.b64encode(xlsx).decode()),
                FileName(report_filename(datetime.utcnow(), digest_label)),
                FileType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                Disposition("attachment"),
            )
            logger.info(f"Attached Excel report ({len(xlsx)//1024} KB)")
    except Exception as e:
        logger.warning(f"Could not build/attach Excel report: {e}")

    try:
        sg = SendGridAPIClient(api_key)
        response = sg.send(message)
        logger.info(
            f"Email sent via SendGrid: To={visible_to}, BCC={len(recipients)} recipient(s) "
            f"({', '.join(recipients)}) (status {response.status_code})"
        )
        _ledger("digest", recipients, subject)
    except Exception as e:
        logger.error(f"Failed to send email via SendGrid: {e}")
        raise


# ═══════════════════════════════════════════════════════════════════════════════
# INDIVIDUALIZED NOTIFICATIONS (added 2026-06-05)
# ═══════════════════════════════════════════════════════════════════════════════
#
# Two new email types layered on top of the existing admin digest:
#
#   build_faculty_email     → one faculty's personal digest (only their matches)
#   build_dept_admin_email  → one dept admin's digest (all matches for dept faculty)
#
# Both use a lighter HTML than the admin digest (no Excel attachment, smaller body,
# manual-unsubscribe footer). Senders log every send to subscriptions.email_log
# for audit + the SendGrid free-tier daily-cap accounting.

# (UNSUB_NOTICE retired 2026-08-05 — replaced by the form-recorded opt-out
# link + help contact in _footer_optout_html.)

import html as _html_mod

def esc(s) -> str:
    """HTML-escape a value for safe interpolation into the personalized
    email templates. Tolerates None / non-string inputs."""
    if s is None:
        return ""
    return _html_mod.escape(str(s), quote=True)


def _ledger(kind: str, recipients: list, subject: str):
    """Record a non-personalized send in the subscriptions audit log so the
    SendGrid daily-cap budget counts EVERY send at its true recipient cost.
    Previously only the personalized fan-out was logged — the BCC digest,
    diagnostic, restart, and alert emails silently consumed budget the ledger
    never saw, so remaining_budget_today() over-committed and later
    personalized sends hit SendGrid's hard reject. Never raises."""
    try:
        import subscriptions
        subscriptions.log_email(
            kind=kind,
            to=(recipients[0] if recipients else ""),
            subject=subject or "",
            recipients_count=len(recipients or []),
        )
    except Exception as e:
        logger.warning(f"Email ledger record failed ({kind}): {e}")


def _intro_panel_html(paragraphs: list) -> str:
    """White intro panel that sits between the navy header and the grant
    cards (same visual language as the digest's stats row)."""
    ps = "".join(
        f'<p style="margin:0 0 10px;font-size:13.5px;color:#334155;line-height:1.6;">{p}</p>'
        for p in paragraphs
    )
    return (f'<div style="background:#fff;padding:18px 24px 10px;'
            f'border-left:1px solid #dde4ed;border-right:1px solid #dde4ed;'
            f'border-bottom:2px solid #e8edf2;">{ps}</div>')


def _footer_optout_html(recipient_email: str, run_date: str, rater: str) -> str:
    """Opt-out + contact line for the navy footer."""
    return (f"<p style='margin:10px 0 0;color:#a8c4e0;font-size:12px;line-height:1.6;'>"
            f"{_optout_link_html(recipient_email, run_date, rater, color='#a8c4e0')}"
            f" &nbsp;&middot;&nbsp; Questions or help: "
            f"<a href='mailto:help@som.umaryland.edu' style='color:#a8c4e0;'>help@som.umaryland.edu</a></p>")


def build_faculty_email(faculty_name: str, matches_for_faculty: list,
                        run_date: str, dashboard_url: str = "",
                        digest_label: str = "Daily") -> tuple[str, str]:
    """Build (subject, html_body) for ONE faculty member's personal digest, in
    the same branded navy/gold card style as the admin digest. Every match row
    carries Good match / Not relevant links (rater 'self'); the footer carries
    a form-recorded opt-out link.

    `matches_for_faculty` is the same {grant, matches:[Match]} shape used by
    send_email, already filtered to grants that THIS faculty matched on, and
    each grant's `matches` list contains exactly this faculty member.

    `digest_label` is "Daily" (today's run) or "Weekly" (7-day roundup).
    """
    n = len(matches_for_faculty)
    is_weekly = digest_label.lower() == "weekly"
    period_phrase = "over the past week" if is_weekly else "in today's run"
    subject_suffix = " (Weekly roundup)" if is_weekly else ""
    subject = (f"[SOM Grant Matcher] {n} grant match{'' if n==1 else 'es'} "
               f"for you - {run_date}{subject_suffix}")

    # Recipient email: needed for the feedback ids and opt-out link
    fb_email = ""
    for r in matches_for_faculty:
        for m in r["matches"]:
            fb_email = str(_match_field(m, "faculty_email", "") or "").strip()
            if fb_email:
                break
        if fb_email:
            break

    merged = [merge_series_cluster(c) for c in cluster_grant_series(matches_for_faculty)]
    cards = _grant_cards_html(merged, run_date, fb_rater="self")

    intro = _intro_panel_html([
        f"Hello {esc(faculty_name.split()[0]) if faculty_name else 'Doctor'},",
        (f"You have <strong>{n}</strong> new grant match{'' if n==1 else 'es'} "
         f"{period_phrase}, selected by the SOM Grant Matcher's hybrid keyword + AI "
         f"matching against your research profile."),
        ("Please click <strong>&#128077; Good match</strong> or "
         "<strong>&#128078; Not relevant</strong> on each match &mdash; one click, no "
         "login &mdash; your feedback directly improves what you're sent next."),
    ])

    none_url = _feedback_url(f"{fb_email}|ALL|{run_date}|-|-|self", "Not relevant")
    none_link = (
        f'<p style="text-align:center;margin:4px 0 0;font-size:12px;">'
        f'<a href="{esc(none_url)}" target="_blank" style="color:#5a6b80;">'
        f'None of these matches are relevant to my research &rarr;</a></p>'
    ) if none_url else ""

    content = (f"{intro}"
               f'<div style="margin-top:16px;">{cards}</div>'
               f"{none_link}")

    html = _branded_shell(
        f"AI Grant Match Application Notification &mdash; {digest_label} Email",
        run_date, content,
        footer_extra_html=_footer_optout_html(fb_email, run_date, "self"))
    return subject, html


def build_dept_admin_email(department: str, dept_matches: list,
                           run_date: str, dashboard_url: str = "",
                           digest_label: str = "Daily",
                           recipient_email: str = "") -> tuple[str, str]:
    """Build (subject, html_body) for a department research administrator, in
    the same branded card style as the admin digest. `dept_matches` is the
    {grant, matches:[Match]} shape filtered to grants where at least one
    matched faculty is in this department; each grant's `matches` is also
    filtered to ONLY those dept-faculty (avoiding leaking other depts' info).

    Every faculty row carries Good match / Not relevant links recorded ON
    BEHALF of that faculty member (rater 'admin'), and the footer carries the
    recipient's own opt-out link.

    `digest_label` is "Daily" or "Weekly"."""
    n = len(dept_matches)
    total_faculty = sum(len(r["matches"]) for r in dept_matches)
    is_weekly = digest_label.lower() == "weekly"
    period_phrase = "over the past week" if is_weekly else "in today's run"
    subject_suffix = " (Weekly roundup)" if is_weekly else ""
    subject = (f"[SOM Grant Matcher] {n} grant match{'' if n==1 else 'es'} "
               f"across {department} faculty - {run_date}{subject_suffix}")

    merged = [merge_series_cluster(c) for c in cluster_grant_series(dept_matches)]
    cards = _grant_cards_html(merged, run_date, fb_rater="admin")

    intro = _intro_panel_html([
        (f"You are receiving this <strong>research administrator</strong> email on "
         f"behalf of faculty in your department. It shows every grant that matched "
         f"faculty in <strong>{esc(department)}</strong> {period_phrase}: "
         f"<strong>{n}</strong> grant{'' if n==1 else 's'} matching "
         f"<strong>{total_faculty}</strong> faculty member{'' if total_faculty==1 else 's'}."),
        ("If you know whether an opportunity fits a listed faculty member, please click "
         "<strong>&#128077; Good match</strong> or <strong>&#128078; Not relevant</strong> "
         "on their row &mdash; your answer is recorded on their behalf and helps tune "
         "the matcher for the whole department."),
    ])

    content = (f"{intro}"
               f'<div style="margin-top:16px;">{cards}</div>')

    html = _branded_shell(
        f"AI Grant Match Application Notification &mdash; {esc(department)}",
        f"{'Department Weekly Roundup' if is_weekly else 'Department Daily Digest'} &middot; {run_date}",
        content,
        footer_extra_html=_footer_optout_html(recipient_email, run_date, "admin"))
    return subject, html


def send_personal_email(config: dict, to_email: str, subject: str, html: str) -> bool:
    """Send one personalized email via SendGrid. Returns True on success, False
    on failure (so the caller can keep going with the next recipient). All
    sends are logged by the caller via subscriptions.log_email — this function
    only handles the SendGrid mechanics."""
    api_key    = os.environ.get("SENDGRID_API_KEY",    config["email"].get("sendgrid_api_key", ""))
    from_email = os.environ.get("SENDGRID_FROM_EMAIL", config["email"].get("sender", ""))
    if not api_key or not from_email:
        logger.error("send_personal_email: SENDGRID_API_KEY or SENDGRID_FROM_EMAIL not set")
        return False
    if not to_email or "@" not in to_email:
        logger.warning(f"send_personal_email: invalid recipient {to_email!r}")
        return False
    try:
        msg = Mail(
            from_email=from_email,
            to_emails=[To(to_email)],
            subject=subject,
            html_content=html,
        )
        sg = SendGridAPIClient(api_key)
        resp = sg.send(msg)
        if 200 <= resp.status_code < 300:
            return True
        logger.warning(f"send_personal_email: SendGrid {resp.status_code} for {to_email}")
        return False
    except Exception as e:
        logger.error(f"send_personal_email failed for {to_email}: {e}")
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# RESTART / HEALTH EMAIL — Sent on startup so admins can confirm a deploy is live
# ═══════════════════════════════════════════════════════════════════════════════

def send_restart_email(config: dict, info_rows: list, recipients: list = None,
                       subject: str = None):
    """
    Send a lightweight startup/health notification (e.g. after a deploy or
    restart) so admins can confirm the app came back up. This does NOT run the
    matching pipeline — it only reports that the process started.

    Args:
      info_rows:  list of (label, value) tuples rendered as a small table.
      recipients: explicit list; defaults to RESTART_RECIPIENTS.
      subject:    optional subject override.
    """
    api_key    = os.environ.get("SENDGRID_API_KEY",    config["email"].get("sendgrid_api_key", ""))
    from_email = os.environ.get("SENDGRID_FROM_EMAIL", config["email"].get("sender", ""))
    if recipients is None:
        recipients = get_restart_recipients()

    if not recipients:
        logger.info("No RESTART_RECIPIENTS configured — skipping restart email.")
        return
    if not api_key:
        logger.warning("SENDGRID_API_KEY not set — skipping restart email.")
        return
    if not from_email:
        logger.warning("SENDGRID_FROM_EMAIL not set — skipping restart email.")
        return

    run_date = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
    subject = subject or f"[Grant Matcher] App started / restarted — {run_date}"

    rows_html = "".join(
        f'<tr><td style="padding:5px 16px 5px 0;color:#666;font-size:13px;">{label}</td>'
        f'<td style="padding:5px 0;font-weight:600;font-size:13px;">{value}</td></tr>'
        for label, value in info_rows
    )
    html_body = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,sans-serif;">
  <div style="max-width:640px;margin:0 auto;padding:24px 16px;">
    <div style="background:#1a2e45;border-radius:8px 8px 0 0;padding:18px 24px;">
      <h1 style="margin:0;font-size:17px;color:#ffffff;">Grant Matcher — Restart Notification</h1>
      <p style="margin:6px 0 0;color:#a8c4e0;font-size:13px;">{run_date}</p>
    </div>
    <div style="background:#fff;border:1px solid #ddd;border-top:none;border-radius:0 0 8px 8px;padding:16px 24px;">
      <p style="font-size:13px;color:#333;margin:0 0 12px;">
        The UMSOM Grant Matcher process has started. No grant emails are sent on restart —
        the next faculty notification will go out at the scheduled time shown below.
      </p>
      <table style="border-collapse:collapse;width:100%;">{rows_html}</table>
    </div>
    <p style="text-align:center;color:#999;font-size:11px;margin-top:12px;">
      Sent to RESTART_RECIPIENTS for deployment/health monitoring.
    </p>
  </div>
</body>
</html>"""

    text_body = "Grant Matcher — Restart Notification\n" + f"{run_date}\n" + "=" * 50 + "\n"
    text_body += "The process has started. No grant emails are sent on restart.\n\n"
    text_body += "\n".join(f"  {label}: {value}" for label, value in info_rows)

    message = Mail(
        from_email=from_email,
        to_emails=[To(r) for r in recipients],
        subject=subject,
        plain_text_content=text_body,
        html_content=html_body,
    )
    try:
        sg = SendGridAPIClient(api_key)
        response = sg.send(message)
        logger.info(
            f"Restart email sent via SendGrid to {len(recipients)} recipient(s): "
            f"{', '.join(recipients)} (status {response.status_code})"
        )
        _ledger("restart", recipients, subject)
    except Exception as e:
        logger.error(f"Failed to send restart email via SendGrid: {e}")
        # Don't raise — a restart-notice failure shouldn't crash the scheduler.


def send_failure_alert(config: dict, stage: str, detail: str, extra_rows: list = None):
    """Notify admins that a scheduled run FAILED.

    Before this existed, every failure path was silent: the pipeline logged and
    `continue`d, and since a quiet no-match day also sends nothing, an admin
    could not distinguish "quiet week" from "broken for two weeks" without
    noticing the *diagnostic* email had stopped arriving. This sends a short,
    explicit failure notice instead.

    Recipients: DIAGNOSTIC_RECIPIENTS, else RESTART_RECIPIENTS, else
    DAILY_RECIPIENTS. Never raises — an alert failure must not take down the
    scheduler it is reporting on.
    """
    try:
        api_key    = os.environ.get("SENDGRID_API_KEY",    config["email"].get("sendgrid_api_key", ""))
        from_email = os.environ.get("SENDGRID_FROM_EMAIL", config["email"].get("sender", ""))
        recipients = (_parse_env_recipients("DIAGNOSTIC_RECIPIENTS")
                      or get_restart_recipients()
                      or get_daily_recipients())
        if not (api_key and from_email and recipients):
            logger.error(f"FAILURE ALERT (unsendable — no key/sender/recipients): {stage}: {detail}")
            return

        now_str = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
        rows = [("Failed stage", stage), ("Time (UTC)", now_str)] + (extra_rows or [])
        rows_html = "".join(
            f'<tr><td style="padding:5px 16px 5px 0;color:#666;font-size:13px;vertical-align:top;">{esc(str(l))}</td>'
            f'<td style="padding:5px 0;font-weight:600;font-size:13px;">{esc(str(v))}</td></tr>'
            for l, v in rows
        )
        html_body = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,sans-serif;">
  <div style="max-width:640px;margin:0 auto;padding:24px 16px;">
    <div style="background:#8b1a1a;border-radius:8px 8px 0 0;padding:18px 24px;">
      <h1 style="margin:0;font-size:17px;color:#ffffff;">Grant Matcher — RUN FAILED</h1>
      <p style="margin:6px 0 0;color:#f0c0c0;font-size:13px;">{now_str}</p>
    </div>
    <div style="background:#fff;border:1px solid #ddd;border-top:none;border-radius:0 0 8px 8px;padding:16px 24px;">
      <p style="font-size:13px;color:#333;margin:0 0 12px;">
        A scheduled run did not complete. Faculty digests may not have gone out.
        Check the container logs / dashboard for details.
      </p>
      <table style="border-collapse:collapse;width:100%;">{rows_html}</table>
      <pre style="background:#f7f7f7;border:1px solid #eee;border-radius:4px;padding:10px;
                  font-size:12px;white-space:pre-wrap;word-break:break-word;">{esc(detail[:2000])}</pre>
    </div>
  </div>
</body></html>"""
        text_body = (f"Grant Matcher — RUN FAILED ({now_str})\n" + "=" * 50 + "\n"
                     + "\n".join(f"  {l}: {v}" for l, v in rows)
                     + f"\n\n{detail[:2000]}")
        message = Mail(
            from_email=from_email,
            to_emails=[To(r) for r in recipients],
            subject=f"[Grant Matcher] ⚠ RUN FAILED — {stage} — {now_str}",
            plain_text_content=text_body,
            html_content=html_body,
        )
        SendGridAPIClient(api_key).send(message)
        logger.info(f"Failure alert sent to {len(recipients)} recipient(s): {stage}")
        _ledger("alert", recipients, f"RUN FAILED — {stage}")
    except Exception as e:
        # Last-resort: never let alerting crash the scheduler.
        logger.error(f"Could not send failure alert ({stage}): {e}")


# ═══════════════════════════════════════════════════════════════════════════════
# DIAGNOSTIC EMAIL — Separate from the grant match email
# ═══════════════════════════════════════════════════════════════════════════════

def build_diagnostic_html(matcher_diag: dict, scraper_health: dict, run_date: str) -> str:
    """Build HTML body for the daily diagnostic email."""
    summary = matcher_diag.get("summary", {})
    params = matcher_diag.get("params", {})

    # ── Section 1: Run Summary ───────────────────────────────────────────────
    run_summary_html = f"""
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a2e45;">Run Summary</h2>
      <table style="font-size:13px;color:#333;border-collapse:collapse;width:100%;">
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Faculty processed</td><td style="padding:4px 0;font-weight:600;">{summary.get('faculty_count', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Grants checked</td><td style="padding:4px 0;font-weight:600;">{summary.get('grants_checked', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Grants skipped (not biomedical)</td><td style="padding:4px 0;font-weight:600;">{summary.get('grants_skipped_irrelevant', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Grants matched</td><td style="padding:4px 0;font-weight:600;">{summary.get('grants_matched', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Raw matches (before filters)</td><td style="padding:4px 0;font-weight:600;">{summary.get('raw_matches', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Matches after confidence filter</td><td style="padding:4px 0;font-weight:600;">{summary.get('matches_after_filter', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Suppressed by confidence</td><td style="padding:4px 0;font-weight:600;">{summary.get('suppressed_by_confidence', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Keyword-only / Semantic-only / Both</td><td style="padding:4px 0;font-weight:600;">{summary.get('keyword_only', 0)} / {summary.get('semantic_only', 0)} / {summary.get('both', 0)}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Run duration</td><td style="padding:4px 0;font-weight:600;">{summary.get('run_duration_s', '?')}s</td></tr>
      </table>
    </div>"""

    # ── Section 2: Parameters ────────────────────────────────────────────────
    params_html = f"""
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a2e45;">Active Parameters</h2>
      <table style="font-size:13px;color:#333;border-collapse:collapse;width:100%;">
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Semantic threshold</td><td style="padding:4px 0;font-weight:600;">{params.get('semantic_threshold', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Min confidence</td><td style="padding:4px 0;font-weight:600;">{params.get('min_confidence', '?')}%</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Max kw prevalence (stop word)</td><td style="padding:4px 0;font-weight:600;">{params.get('max_kw_prevalence_pct', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Max matches per grant</td><td style="padding:4px 0;font-weight:600;">{params.get('max_matches_per_grant', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Min IDF for match</td><td style="padding:4px 0;font-weight:600;">{params.get('min_idf_for_match', '?')}</td></tr>
        <tr><td style="padding:4px 16px 4px 0;color:#666;">Semantic enabled</td><td style="padding:4px 0;font-weight:600;">{params.get('semantic_enabled', '?')}</td></tr>
      </table>
    </div>"""

    # ── Section 3: Dynamic Stop Words ────────────────────────────────────────
    stop_words = matcher_diag.get("stop_words_suppressed", [])
    stop_pills = "".join(
        f'<span style="display:inline-block;background:#fff3e0;color:#e65100;border:1px solid #ffcc80;'
        f'padding:3px 10px;border-radius:12px;font-size:12px;margin:3px 3px 3px 0;">{w}</span>'
        for w in stop_words
    ) if stop_words else '<span style="color:#999;font-size:13px;">None suppressed</span>'

    stop_words_html = f"""
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a2e45;">Dynamic Stop Words ({len(stop_words)} suppressed)</h2>
      <div>{stop_pills}</div>
    </div>"""

    # ── Section 4: Per-Grant Matching Detail ─────────────────────────────────
    per_grant = matcher_diag.get("per_grant", [])
    grant_rows = ""
    for g in per_grant:
        grant_rows += f"""
        <tr>
          <td style="padding:6px 12px 6px 0;border-bottom:1px solid #eee;font-size:12px;max-width:300px;overflow:hidden;text-overflow:ellipsis;">{esc(g['grant_title'][:80])}</td>
          <td style="padding:6px 8px;border-bottom:1px solid #eee;font-size:12px;text-align:center;">{g['keyword_matches']}</td>
          <td style="padding:6px 8px;border-bottom:1px solid #eee;font-size:12px;text-align:center;">{g['semantic_matches']}</td>
          <td style="padding:6px 8px;border-bottom:1px solid #eee;font-size:12px;text-align:center;font-weight:600;">{g['after_confidence_filter']}</td>
          <td style="padding:6px 8px;border-bottom:1px solid #eee;font-size:12px;text-align:center;">{g['avg_confidence']}%</td>
        </tr>"""

    per_grant_html = f"""
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a2e45;">Per-Grant Matching Detail</h2>
      <table style="width:100%;border-collapse:collapse;">
        <thead>
          <tr style="border-bottom:2px solid #ddd;">
            <th style="padding:6px 12px 6px 0;text-align:left;font-size:11px;color:#666;">Grant</th>
            <th style="padding:6px 8px;text-align:center;font-size:11px;color:#666;">Keyword</th>
            <th style="padding:6px 8px;text-align:center;font-size:11px;color:#666;">Semantic</th>
            <th style="padding:6px 8px;text-align:center;font-size:11px;color:#666;">After Filter</th>
            <th style="padding:6px 8px;text-align:center;font-size:11px;color:#666;">Avg Conf</th>
          </tr>
        </thead>
        <tbody>{grant_rows}</tbody>
      </table>
    </div>""" if per_grant else ""

    # ── Section 4b: Skipped Grants Audit ─────────────────────────────────────
    # Lists every grant that was filtered BEFORE matching, by category.
    # Lets the admin verify the bio-relevance / UMB-eligibility / admin-notice
    # filters aren't dropping anything they should keep.
    skipped = matcher_diag.get("skipped_grants", {}) or {}

    def _skip_table(rows: list, show_reason: bool) -> str:
        if not rows:
            return '<div style="color:#999;font-size:12px;padding:6px 0;">none this run</div>'
        out = ['<table style="width:100%;border-collapse:collapse;margin-top:4px;">']
        for r in rows:
            title  = (r.get("title", "") or "").strip()
            agency = (r.get("agency", "") or "").strip()
            link   = r.get("link", "") or ""
            reason = (r.get("reason", "") or "").strip()
            title_html = (f'<a href="{esc(link)}" style="color:#1a2e45;text-decoration:none;">{esc(title[:90])}</a>'
                          if link else esc(title[:90]))
            meta = esc(agency) or "—"
            reason_html = (f'<div style="font-size:11px;color:#b03a2e;margin-top:2px;">↳ {esc(reason)}</div>'
                           if (show_reason and reason) else "")
            out.append(
                f'<tr><td style="padding:5px 12px 5px 0;border-bottom:1px solid #f0f0f0;font-size:12px;">'
                f'<div>{title_html}</div>'
                f'<div style="font-size:11px;color:#888;">{meta}</div>'
                f'{reason_html}'
                f'</td></tr>'
            )
        out.append('</table>')
        return "".join(out)

    irrel = skipped.get("irrelevant", []) or []
    inelig = skipped.get("ineligible", []) or []
    admin_skipped = skipped.get("admin", []) or []
    total_skipped = len(irrel) + len(inelig) + len(admin_skipped)

    skipped_html = f"""
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 4px;font-size:16px;color:#1a2e45;">Skipped Grants Audit ({total_skipped})</h2>
      <p style="margin:0 0 14px;font-size:12px;color:#666;">
        Grants filtered before matching. Review these to verify the pre-filters aren't
        dropping anything that should reach the matcher.
      </p>

      <h3 style="margin:0 0 4px;font-size:13px;color:#444;">Filtered as not biomedical ({len(irrel)})</h3>
      {_skip_table(irrel, show_reason=True)}

      <h3 style="margin:14px 0 4px;font-size:13px;color:#444;">Filtered as UMB-ineligible ({len(inelig)})</h3>
      {_skip_table(inelig, show_reason=True)}

      <h3 style="margin:14px 0 4px;font-size:13px;color:#444;">Filtered as administrative notice ({len(admin_skipped)})</h3>
      {_skip_table(admin_skipped, show_reason=False)}
    </div>"""

    # ── Section 5: Confidence Histograms ─────────────────────────────────────
    histograms = matcher_diag.get("confidence_histograms", [])
    hist_html = ""
    if histograms:
        hist_rows = ""
        for h in histograms:
            hg = h.get("histogram", {})
            hist_rows += f"""
            <tr>
              <td style="padding:4px 8px 4px 0;border-bottom:1px solid #eee;font-size:11px;">{esc(h['grant_title'][:60])}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{h['total_before_filter']}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{hg.get('>=60%', 0)}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{hg.get('>=50%', 0)}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{hg.get('>=40%', 0)}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{hg.get('>=35%', 0)}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{hg.get('>=30%', 0)}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{hg.get('>=20%', 0)}</td>
            </tr>"""
        hist_html = f"""
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a2e45;">Confidence Distributions (before filter)</h2>
      <table style="width:100%;border-collapse:collapse;">
        <thead>
          <tr style="border-bottom:2px solid #ddd;">
            <th style="padding:4px 8px 4px 0;text-align:left;font-size:10px;color:#666;">Grant</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">Total</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">&ge;60%</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">&ge;50%</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">&ge;40%</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">&ge;35%</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">&ge;30%</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">&ge;20%</th>
          </tr>
        </thead>
        <tbody>{hist_rows}</tbody>
      </table>
    </div>"""

    # ── Section 6: Semantic Score Analysis ────────────────────────────────────
    sem_dists = matcher_diag.get("semantic_score_distributions", [])
    sem_html = ""
    if sem_dists:
        sem_rows = ""
        for sd in sem_dists:
            top5 = sd.get("top_5", [])
            top5_str = ", ".join(f"{name} ({score:.3f})" for name, score in top5[:3])
            sem_rows += f"""
            <tr>
              <td style="padding:4px 8px 4px 0;border-bottom:1px solid #eee;font-size:11px;">{esc(sd['grant_title'][:50])}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;font-weight:600;">{sd['max']}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{sd['p95']}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{sd['p90']}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{sd['median']}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;font-weight:600;">{sd['above_threshold']}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{sd['above_060']}</td>
              <td style="padding:4px 6px;border-bottom:1px solid #eee;font-size:11px;text-align:center;">{sd['above_065']}</td>
            </tr>"""

        sem_html = f"""
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a2e45;">Semantic Score Analysis (threshold = {params.get('semantic_threshold', '?')})</h2>
      <table style="width:100%;border-collapse:collapse;">
        <thead>
          <tr style="border-bottom:2px solid #ddd;">
            <th style="padding:4px 8px 4px 0;text-align:left;font-size:10px;color:#666;">Grant</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">Max</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">p95</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">p90</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">Median</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">Above thresh</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">&ge;0.60</th>
            <th style="padding:4px 6px;text-align:center;font-size:10px;color:#666;">&ge;0.65</th>
          </tr>
        </thead>
        <tbody>{sem_rows}</tbody>
      </table>
      <div style="margin-top:10px;font-size:11px;color:#666;">
        Top matches per grant: {esc('; '.join(f"{sd['grant_title'][:30]}: {sd['top_5'][0][0]} ({sd['top_5'][0][1]:.3f})" for sd in sem_dists if sd.get('top_5'))) or 'none'}
      </div>
    </div>"""
    else:
        sem_html = """
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a2e45;">Semantic Score Analysis</h2>
      <p style="color:#999;font-size:13px;">No semantic diagnostic data collected this run. Check if semantic matching is enabled and faculty have embeddings.</p>
    </div>"""

    # ── Section 7: Grants Capped ─────────────────────────────────────────────
    capped = matcher_diag.get("grants_capped", [])
    capped_html = ""
    if capped:
        capped_rows = "".join(
            f'<tr><td style="padding:4px 8px 4px 0;border-bottom:1px solid #eee;font-size:12px;">{esc(c["grant_title"][:60])}</td>'
            f'<td style="padding:4px 8px;border-bottom:1px solid #eee;font-size:12px;text-align:center;">{c["original"]}</td>'
            f'<td style="padding:4px 8px;border-bottom:1px solid #eee;font-size:12px;text-align:center;">{c["capped_to"]}</td>'
            f'<td style="padding:4px 8px;border-bottom:1px solid #eee;font-size:12px;text-align:center;">{c["min_conf_kept"]}%</td></tr>'
            for c in capped
        )
        capped_html = f"""
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#e65100;">Grants Capped ({len(capped)} hit limit of {params.get('max_matches_per_grant', '?')})</h2>
      <table style="width:100%;border-collapse:collapse;">
        <thead><tr style="border-bottom:2px solid #ddd;">
          <th style="text-align:left;font-size:11px;color:#666;padding:4px 8px 4px 0;">Grant</th>
          <th style="text-align:center;font-size:11px;color:#666;padding:4px 8px;">Original</th>
          <th style="text-align:center;font-size:11px;color:#666;padding:4px 8px;">Capped To</th>
          <th style="text-align:center;font-size:11px;color:#666;padding:4px 8px;">Min Conf Kept</th>
        </tr></thead>
        <tbody>{capped_rows}</tbody>
      </table>
    </div>"""

    # ── Section 8: Foundation Scraper Health ──────────────────────────────────
    per_source = scraper_health.get("per_source", {})
    health_alerts = scraper_health.get("health_alerts", [])

    source_rows = ""
    for src, count in sorted(per_source.items()):
        color = "#2e7d32" if count > 0 else ("#c62828" if count < 0 else "#999")
        status = f"{count} new" if count >= 0 else "ERROR"
        source_rows += (
            f'<tr><td style="padding:3px 12px 3px 0;border-bottom:1px solid #eee;font-size:12px;">{src}</td>'
            f'<td style="padding:3px 0;border-bottom:1px solid #eee;font-size:12px;color:{color};font-weight:600;">{status}</td></tr>'
        )

    alert_html = ""
    if health_alerts:
        def _alert_label(a):
            status = a.get("status", "alert")
            return "ERROR" if status == "error" else ("LIKELY BROKEN" if status == "likely_broken" else status.upper())
        alert_items = "".join(
            f'<div style="background:#fff3e0;border-left:3px solid #e65100;padding:8px 12px;margin-bottom:6px;font-size:12px;">'
            f'<strong>{a["source"]}</strong> — {_alert_label(a)}: {a.get("detail","")} '
            f'({a.get("consecutive_zeros", 0)} runs without new results; last success: {a.get("last_success","never")})</div>'
            for a in health_alerts
        )
        alert_html = f'<div style="margin-bottom:12px;">{alert_items}</div>'

    scraper_html = f"""
    <div style="background:#fff;border:1px solid #ddd;border-radius:6px;padding:16px 20px;margin-bottom:16px;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a2e45;">Foundation Scraper Health ({scraper_health.get('sources_succeeded', 0)}/{scraper_health.get('sources_tried', 0)} succeeded)</h2>
      {alert_html}
      <table style="width:100%;border-collapse:collapse;">
        <tbody>{source_rows}</tbody>
      </table>
    </div>"""

    # ── Assemble full email ──────────────────────────────────────────────────
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,sans-serif;">
  <div style="max-width:860px;margin:0 auto;padding:24px 16px;">

    <div style="background:#1a2e45;border-radius:8px 8px 0 0;padding:20px 24px;">
      <h1 style="margin:0;font-size:18px;color:#ffffff;">Grant Matcher — Daily Diagnostic Report</h1>
      <p style="margin:6px 0 0;color:#a8c4e0;font-size:13px;">{run_date}</p>
    </div>

    <div style="padding:16px 0;">
      {run_summary_html}
      {params_html}
      {stop_words_html}
      {per_grant_html}
      {skipped_html}
      {capped_html}
      {hist_html}
      {sem_html}
      {scraper_html}
    </div>

    <div style="background:#f0f0f0;padding:12px 20px;border-radius:6px;font-size:11px;color:#999;text-align:center;">
      This diagnostic email is sent to the system administrator only.
      Forward to Claude for analysis and tuning recommendations.
    </div>

  </div>
</body>
</html>"""


def build_diagnostic_text(matcher_diag: dict, scraper_health: dict, run_date: str) -> str:
    """Build plain text body for the diagnostic email."""
    summary = matcher_diag.get("summary", {})
    params = matcher_diag.get("params", {})

    lines = [
        "GRANT MATCHER — DAILY DIAGNOSTIC REPORT",
        f"Date: {run_date}",
        "=" * 60,
        "",
        "RUN SUMMARY",
        f"  Faculty processed:         {summary.get('faculty_count', '?')}",
        f"  Grants checked:            {summary.get('grants_checked', '?')}",
        f"  Grants skipped:            {summary.get('grants_skipped_irrelevant', '?')}",
        f"  Grants matched:            {summary.get('grants_matched', '?')}",
        f"  Raw matches:               {summary.get('raw_matches', '?')}",
        f"  After confidence filter:   {summary.get('matches_after_filter', '?')}",
        f"  Suppressed by confidence:  {summary.get('suppressed_by_confidence', '?')}",
        f"  KW-only / Sem-only / Both: {summary.get('keyword_only', 0)} / {summary.get('semantic_only', 0)} / {summary.get('both', 0)}",
        f"  Run duration:              {summary.get('run_duration_s', '?')}s",
        "",
        "PARAMETERS",
        f"  Semantic threshold:        {params.get('semantic_threshold', '?')}",
        f"  Min confidence:            {params.get('min_confidence', '?')}%",
        f"  Max kw prevalence:         {params.get('max_kw_prevalence_pct', '?')}",
        f"  Max matches/grant:         {params.get('max_matches_per_grant', '?')}",
        f"  Min IDF for match:         {params.get('min_idf_for_match', '?')}",
        "",
        f"DYNAMIC STOP WORDS ({len(matcher_diag.get('stop_words_suppressed', []))} suppressed)",
        f"  {', '.join(matcher_diag.get('stop_words_suppressed', [])) or 'None'}",
        "",
    ]

    # Per-grant detail
    per_grant = matcher_diag.get("per_grant", [])
    if per_grant:
        lines.append("PER-GRANT MATCHING DETAIL")
        for g in per_grant:
            lines.append(f"  {g['grant_title'][:70]}")
            lines.append(f"    KW:{g['keyword_matches']} Sem:{g['semantic_matches']} "
                        f"After filter:{g['after_confidence_filter']} Avg conf:{g['avg_confidence']}%")
        lines.append("")

    # Skipped grants audit (mirrors the HTML "Skipped Grants Audit" section)
    skipped = matcher_diag.get("skipped_grants", {}) or {}
    irrel = skipped.get("irrelevant", []) or []
    inelig = skipped.get("ineligible", []) or []
    admin_sk = skipped.get("admin", []) or []
    total_skipped = len(irrel) + len(inelig) + len(admin_sk)
    if total_skipped:
        lines.append(f"SKIPPED GRANTS AUDIT ({total_skipped} total)")
        if irrel:
            lines.append(f"  Filtered as not biomedical ({len(irrel)}):")
            for r in irrel:
                lines.append(f"    - {r.get('title','')[:80]}  ({r.get('agency','')})")
                if r.get("reason"):
                    lines.append(f"        ↳ {r['reason']}")
        if inelig:
            lines.append(f"  Filtered as UMB-ineligible ({len(inelig)}):")
            for r in inelig:
                lines.append(f"    - {r.get('title','')[:80]}  ({r.get('agency','')})")
                if r.get("reason"):
                    lines.append(f"        ↳ {r['reason']}")
        if admin_sk:
            lines.append(f"  Filtered as administrative notice ({len(admin_sk)}):")
            for r in admin_sk:
                lines.append(f"    - {r.get('title','')[:80]}  ({r.get('agency','')})")
        lines.append("")

    # Grants capped
    capped = matcher_diag.get("grants_capped", [])
    if capped:
        lines.append("GRANTS CAPPED")
        for c in capped:
            lines.append(f"  {c['grant_title'][:60]}: {c['original']} -> {c['capped_to']} "
                        f"(min conf kept: {c['min_conf_kept']}%)")
        lines.append("")

    # Semantic scores
    sem_dists = matcher_diag.get("semantic_score_distributions", [])
    if sem_dists:
        lines.append("SEMANTIC SCORE ANALYSIS")
        for sd in sem_dists:
            lines.append(f"  {sd['grant_title'][:50]}")
            lines.append(f"    Max={sd['max']} p95={sd['p95']} p90={sd['p90']} Median={sd['median']}")
            lines.append(f"    Above threshold: {sd['above_threshold']}  >=0.60: {sd['above_060']}  >=0.65: {sd['above_065']}")
            if sd.get("top_5"):
                top3 = ", ".join(f"{n} ({s:.3f})" for n, s in sd["top_5"][:3])
                lines.append(f"    Top 3: {top3}")
        lines.append("")

    # Confidence histograms
    histograms = matcher_diag.get("confidence_histograms", [])
    if histograms:
        lines.append("CONFIDENCE HISTOGRAMS (before filter)")
        for h in histograms:
            hg = h.get("histogram", {})
            lines.append(f"  {h['grant_title'][:50]} (total: {h['total_before_filter']})")
            lines.append(f"    >=60%:{hg.get('>=60%',0)}  >=50%:{hg.get('>=50%',0)}  "
                        f">=40%:{hg.get('>=40%',0)}  >=35%:{hg.get('>=35%',0)}  "
                        f">=30%:{hg.get('>=30%',0)}  >=20%:{hg.get('>=20%',0)}")
        lines.append("")

    # Scraper health
    per_source = scraper_health.get("per_source", {})
    lines.append(f"FOUNDATION SCRAPER HEALTH ({scraper_health.get('sources_succeeded', 0)}/{scraper_health.get('sources_tried', 0)} succeeded)")
    for src, count in sorted(per_source.items()):
        status = f"{count} new" if count >= 0 else "ERROR"
        lines.append(f"  {src:<35} {status}")

    alerts = scraper_health.get("health_alerts", [])
    if alerts:
        lines.append("")
        lines.append("HEALTH ALERTS:")
        for a in alerts:
            label = a.get("status", "alert").upper()
            lines.append(f"  {label}: {a['source']} — {a.get('detail','')} "
                        f"({a.get('consecutive_zeros', 0)} runs w/o new results; "
                        f"last success: {a.get('last_success','never')})")

    lines.append("")
    lines.append("-" * 60)
    lines.append("Forward this email to Claude for analysis and tuning recommendations.")
    return "\n".join(lines)


def send_diagnostic_email(config: dict, matcher_diag: dict, scraper_health: dict):
    """
    Send a separate diagnostic email to the system admin only.
    Uses DIAGNOSTIC_RECIPIENTS env var if set, otherwise falls back to the
    first address in ALERT_RECIPIENTS.
    """
    api_key    = os.environ.get("SENDGRID_API_KEY",    config["email"].get("sendgrid_api_key", ""))
    from_email = os.environ.get("SENDGRID_FROM_EMAIL", config["email"].get("sender", ""))

    # Diagnostic email goes to admin only — not all grant alert recipients
    diag_recipients_str = os.environ.get("DIAGNOSTIC_RECIPIENTS", "")
    if diag_recipients_str:
        recipients = [r.strip() for r in diag_recipients_str.split(",") if r.strip()]
    else:
        # Fallback: first recipient from the main alert list
        all_recipients = config["email"].get("recipients", [])
        recipients = [all_recipients[0]] if all_recipients else []

    if not recipients:
        logger.warning("No diagnostic email recipients configured. Skipping diagnostic email.")
        return

    if not api_key:
        logger.warning("SENDGRID_API_KEY not set — skipping diagnostic email.")
        return
    if not from_email:
        logger.warning("SENDGRID_FROM_EMAIL not set — skipping diagnostic email.")
        return

    run_date = datetime.utcnow().strftime("%B %d, %Y")
    summary = matcher_diag.get("summary", {})
    total_matches = summary.get("matches_after_filter", 0)
    sem_only = summary.get("semantic_only", 0)

    subject = (
        f"[Grant Matcher Diagnostic] "
        f"{summary.get('grants_matched', 0)} grants, "
        f"{total_matches} matches "
        f"({sem_only} semantic) — {run_date}"
    )

    html_body = build_diagnostic_html(matcher_diag, scraper_health, run_date)
    text_body = build_diagnostic_text(matcher_diag, scraper_health, run_date)

    message = Mail(
        from_email=from_email,
        to_emails=[To(r) for r in recipients],
        subject=subject,
        plain_text_content=text_body,
        html_content=html_body,
    )

    # Attach the full diagnostic data as machine-readable JSON so it can be
    # forwarded and analysed directly (far easier than parsing the HTML email).
    try:
        import base64
        import json as _json
        from sendgrid.helpers.mail import (Attachment, FileContent, FileName,
                                           FileType, Disposition)
        payload = _json.dumps({
            "generated_at": datetime.utcnow().isoformat(),
            "matcher_diagnostic": matcher_diag,
            "scraper_health": scraper_health,
            # Whether 👍/👎 links are actually going out. The verdicts themselves
            # land in an external form, not in this app, so the diagnostic cannot
            # report counts — but it CAN report whether the links were rendered
            # at all. If configured=false, no feedback is being collected and any
            # decision waiting on 👍/👎 data (e.g. the semantic confidence floor)
            # is waiting for something that will never arrive. Added 2026-08-19
            # after finding form_url_template empty in config; it is supplied at
            # runtime via the FEEDBACK_FORM_URL app setting.
            "feedback_links": _feedback_links_diagnostic(),
        }, indent=2, default=str)
        message.attachment = Attachment(
            FileContent(base64.b64encode(payload.encode("utf-8")).decode()),
            FileName(f"grant_matcher_diagnostic_{datetime.utcnow().strftime('%Y-%m-%d')}.json"),
            FileType("application/json"),
            Disposition("attachment"),
        )
        logger.info(f"Attached diagnostic JSON ({len(payload)//1024} KB)")
    except Exception as e:
        logger.warning(f"Could not attach diagnostic JSON: {e}")

    try:
        sg = SendGridAPIClient(api_key)
        response = sg.send(message)
        logger.info(
            f"Diagnostic email sent via SendGrid to {len(recipients)} recipient(s): "
            f"{', '.join(recipients)} (status {response.status_code})"
        )
        _ledger("diagnostic", recipients, subject)
    except Exception as e:
        logger.error(f"Failed to send diagnostic email via SendGrid: {e}")
        # Don't raise — diagnostic email failure shouldn't stop the main flow
