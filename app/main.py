"""FastAPI application — serves the UI and the analysis API.

Runs entirely on localhost with no outbound network calls: ephemeris data ships
with `stellium`, the city database is a bundled GeoNames dump, and the
interpretation engine is local Python.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import logging
import os
import re
import uuid
from dataclasses import asdict
from pathlib import Path

from starlette.middleware.sessions import SessionMiddleware

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import (
    FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import analytics, auth, billing, emailed_answers, geo, guest, llm, pdf_report
from . import i18n as i18n  # DIVASTRO-121: language registry (index.html picker + inline strings)
from .api_account import router as account_router
from .api_feedback import router as feedback_router
from .api_traffic import router as traffic_router
from .sample_reports import router as samples_router
from .api_tools import router as tools_router
from .legal import router as legal_router
from .seo_pages import router as seo_router
from .rashifal_pages import router as rashifal_router
from .nakshatra_pages import router as nakshatra_router
from .katha import router as katha_router
from .bhakti import router as bhakti_router
from .naam_milan import router as naam_milan_router
from .site_hub import router as site_hub_router
from . import indexnow
from .share import router as share_router
from .muhurat_pages import router as muhurat_pages_router
from .vrat_pages import router as vrat_pages_router
from .vrat_city_pages import router as vrat_city_pages_router
from .recurring_pages import router as recurring_pages_router
from .learn_pages import router as learn_router
from .pricing_pages import router as pricing_router
from .push import router as push_router, start_sender as start_push_sender
from .guest_checkout import router as guest_checkout_router
from .astro.names_hi import KARANA_HI, NAKSHATRAS_HI, TITHI_HI, YOGA_HI
from .chart_service import BirthData, build, solar_return, timing_snapshot, transits, wheel_svg
from .person_name import display_name
from .db import (
    EntryKind, QuestionLog, User, balance, email_balance, grant, init_db, session as db_session,
)
from .interpret import analyse
from . import wiki
from .interpret.topics import TOPICS

STATIC = Path(__file__).parent / "static"

BRAND = os.environ.get("ASTRO_BRAND", "Divine Astro")
SITE_URL = os.environ.get("ASTRO_SITE_URL", "https://divineastro.org")

@contextlib.asynccontextmanager
async def _lifespan(_app):
    # DIVASTRO-112: the daily web-push sender, an in-process loop (see push.py
    # for why, and why it assumes ONE worker). A no-op while push is off.
    task = start_push_sender()
    # DIVASTRO-155: the Starter's emailed-answer worker (app/emailed_answers.py), one
    # job at a time, DB-backed. ASTRO_EMAIL_ANSWER_WORKER=0 turns it off.
    worker = emailed_answers.start_worker()
    try:
        yield
    finally:
        for t in (task, worker):
            if t is not None:
                t.cancel()


app = FastAPI(title=BRAND, description="Vedic chart analysis", version="2.0.0",
              lifespan=_lifespan)
# Authlib keeps the OAuth state/nonce in this session between the redirect out
# and the callback back. It is separate from the login cookie in auth.py.
app.add_middleware(
    SessionMiddleware,
    secret_key=auth.SECRET,
    session_cookie="gd_oauth",
    same_site="lax",
    https_only=os.environ.get("ASTRO_COOKIE_SECURE", "0") == "1",
    max_age=600,
)


class _HeadAsGet:
    """Answer HEAD like GET without the body (RFC 9110). FastAPI's GET routes
    otherwise reply 405 to HEAD, which is what crawlers and validators (the
    AdSense ads.txt check among them) may send for /, /ads.txt, /robots.txt
    and /sitemap.xml. API routes are left alone: a HEAD to them is not a
    browser or crawler request worth serving."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "HEAD" or scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        scope = dict(scope, method="GET")

        async def send_headers_only(message):
            if message["type"] == "http.response.body":
                if message.get("more_body", False):
                    return  # drop every chunk until the last one
                message = {"type": "http.response.body", "body": b"", "more_body": False}
            await send(message)

        await self.app(scope, receive, send_headers_only)


app.add_middleware(_HeadAsGet)
init_db()
app.include_router(account_router)
app.include_router(feedback_router)
app.include_router(traffic_router)
app.include_router(tools_router)
app.include_router(legal_router)
app.include_router(seo_router)     # /panchang, /rahu-kaal, /choghadiya, /kundali-milan, sitemap, robots
app.include_router(rashifal_router)  # /rashifal, /hi/rashifal (DIVASTRO-105)
app.include_router(nakshatra_router)  # /nakshatra, /rashi + /hi/ copies (DIVASTRO-115)
app.include_router(bhakti_router)     # /bhakti, /bhakti/<slug> (aarti, chalisa, stotra, vidhi)
app.include_router(katha_router)      # /katha, /katha/<slug> (evening channel story)
app.include_router(site_hub_router)    # /sitemap: crawlable HTML site map (DIVASTRO-133)
app.include_router(indexnow.make_router())   # /<ASTRO_INDEXNOW_KEY>.txt, only when the key is set (DIVASTRO-133)
app.include_router(naam_milan_router)  # /naam-se-kundali-milan + /hi/ (DIVASTRO-115)
app.include_router(share_router)   # /api/share/cities (DIVASTRO-107 WhatsApp share buttons)
app.include_router(muhurat_pages_router)  # /muhurat/vivah-2026 etc. + /hi/ copies (DIVASTRO-109)
app.include_router(vrat_city_pages_router)  # /tyohar/<festival>-2026/<city> (DIVASTRO-140)
app.include_router(vrat_pages_router)  # /vrat-tyohar, /tyohar/<x>-2026, /ekadashi-2026, /api/vrat/today (DIVASTRO-111)
app.include_router(recurring_pages_router)  # /purnima-2026, /amavasya-2026, /pradosh-vrat-2026 ... (DIVASTRO-141)
app.include_router(samples_router)  # /samples/<sku>.pdf: free sample reports (DIVASTRO-151)
app.include_router(pricing_router)  # /pricing + /hi/pricing: every product and its price (DIVASTRO-149)
app.include_router(learn_router)  # /learn, /learn/what-is-... + /hi/ copies; 404 unless ASTRO_LEARN_PAGES=1 (DIVASTRO-142)
app.include_router(push_router)   # /sw.js, /api/push/* daily web push (DIVASTRO-112); 404 while VAPID keys are unset
app.include_router(guest_checkout_router)  # /api/guest/*: buying without signing in (DIVASTRO-158)


class InsufficientCredits(HTTPException):
    def __init__(self, credits: int):
        super().__init__(status_code=402, detail={
            "error": "no_credits",
            "credits": credits,
            "message": "You have used all your questions. Choose a pack to continue.",
        })


def _charge_and_log(db, user, question: str, result: dict, birth_id: int | None,
                    log_ids: list | None = None) -> int:
    """Debit one credit and record the Q&A. Called only after a successful answer.

    Charging after the analysis — never before — means a crash or a model
    failure cannot take a customer's credit. `log_ids`, if given, receives the
    new QuestionLog id (the stream endpoint updates its answer once the
    rewrite has finished).
    """
    grant(db, user.id, -1, EntryKind.question, note=question[:200])
    row = QuestionLog(
        user_id=user.id, birth_id=birth_id, question=question,
        answer=result.get("answer", ""), answer_engine=result.get("answer_engine", ""),
        topic=result.get("topic", ""), verdict=result.get("verdict", ""),
        score=float(result.get("score") or 0.0), language=result.get("language", "en"),
    )
    db.add(row)
    db.commit()
    if log_ids is not None:
        log_ids.append(row.id)
    return balance(db, user.id)


def _queue_emailed(request: Request, user_id: int, session, question: str,
                   language: str, birth_id: int | None, when: dt.datetime) -> dict:
    """DIVASTRO-155: the customer has no instant questions left but holds Starter
    emailed answers. Debit one, queue the question for the background worker and
    return at once with what the app shows ("emailed to <email> within 30 minutes").
    The chart session has already been checked to belong to this user."""
    visitor = analytics.event_visitor(request)
    with db_session() as db:
        user = db.get(User, user_id)
        if email_balance(db, user.id) <= 0:          # spent by a parallel request
            raise InsufficientCredits(balance(db, user.id))
        job = emailed_answers.enqueue(db, user, session, question, language,
                                      birth_id, when, visitor=visitor)
        out = emailed_answers.queued_payload(db, job)
        out["credits"] = balance(db, user.id)
    if visitor:
        analytics.record_server_event("email_answer_queued", out["language"], visitor)
    return out


def _starter_inline_fields(db, user, result: dict, question: str) -> None:
    """DIVASTRO-157: what the app needs to put the Starter line under this answer.
    offer_topic: the line's topic (billing.STARTER_INLINE_TOPICS), from the engine's
    topic; starter_inline: whether this answer gets the line at all (a free answer and
    the Starter still buyable; the guest answer while the Starter is on sale)."""
    result["offer_topic"] = billing.starter_topic(result.get("topic"), question)
    try:
        result["starter_inline"] = billing.starter_inline(db, user)
    except Exception as exc:                     # noqa: BLE001 — an offer never breaks an answer
        logging.getLogger(__name__).warning("starter_inline: %s", exc)
        result["starter_inline"] = False


def _record_polished(log_id: int | None, text: str) -> None:
    """Store the rewritten answer on an already-logged question (DIVASTRO-119).

    /api/ask/stream logs and charges before the rewrite streams, so the row
    held only the engine's wording — the admin stream and the next question's
    conversation history never saw what the customer actually read.
    `answer_engine` keeps the engine text. Best-effort: a failure here must
    never break a stream the customer has already received.
    """
    if not log_id or not text.strip():
        return
    try:
        with db_session() as db:
            row = db.get(QuestionLog, log_id)
            if row is not None:
                row.answer = text.strip()
                db.commit()
    except Exception as exc:                     # noqa: BLE001 — never fatal
        logging.getLogger(__name__).warning("could not store polished answer: %s", exc)

# Chart sessions live in memory for the life of the process — nothing is written
# to disk, which is the right default for birth data.
#
# Each entry is keyed to the account that created it. Session ids travel through
# URLs and browser history, so treating possession of an id as proof of
# entitlement would let anyone holding one read another person's birth details —
# personal data under the DPDP Act. Ownership is checked on every access.
SESSIONS: dict[str, dict] = {}
SESSION_TTL = dt.timedelta(hours=12)


def _remember(sid: str, session, user_id: int | None) -> None:
    _expire_sessions()
    SESSIONS[sid] = {"session": session, "user_id": user_id, "created": dt.datetime.now()}


def _expire_sessions() -> None:
    """Drop charts nobody has touched for a while, so birth data does not
    accumulate in memory for the life of the process."""
    cutoff = dt.datetime.now() - SESSION_TTL
    for sid in [s for s, v in SESSIONS.items() if v["created"] < cutoff]:
        SESSIONS.pop(sid, None)


# --------------------------------------------------------------------------
# Schemas
# --------------------------------------------------------------------------

class ChartRequest(BaseModel):
    name: str = ""
    date: str = Field(..., description="YYYY-MM-DD")
    time: str = Field("12:00", description="HH:MM, 24-hour")
    place: str = ""
    latitude: float
    longitude: float
    timezone: str = ""
    # Vedic defaults — see the note on BirthData. A client that omits these
    # must get a kundali, not a Western chart.
    zodiac: str = "sidereal"
    ayanamsa: str = "lahiri"
    house_system: str = "Whole Sign"
    time_known: bool = True


def _engine_lang(lang: str | None) -> str:
    """The language the deterministic engines and PDFs write: Hindi or English.
    Every other registry language (DIVASTRO-121) gets the English text until
    those engines are translated — accepted, never a 422."""
    return "hi" if lang == "hi" else "en"


def _wiki_answer(session, result: dict, lang: str | None) -> None:
    """ASTRO_QA_ENGINE=wiki: the engine's answer plus cited book readings; no model writes it."""
    result["answer"], result["citations"] = wiki.qa_answer(
        session.bundle["objects"]["ASC"]["sign"], result, hi=_engine_lang(lang) == "hi")
    result["polished_by"] = "wiki"
    result["llm_error"] = None


def _pdf_lang(lang: str | None) -> str:
    """The language a kundali (chart) PDF is printed in: English, Hindi, or one
    of the regional languages whose script font this machine has
    (pdf_report.pdf_languages(), DIVASTRO-124). Anything else gets English."""
    code = i18n.normalize(lang)
    return code if code in pdf_report.pdf_languages() else "en"


def _fallback_note(lang: str | None) -> str | None:
    """DIVASTRO-124: for a language the engine cannot write (kn/te/ta/ml/bn/or),
    the one line, in that language, shown when the reading on screen is the
    engine's English rather than the AI's answer in that language."""
    if lang in llm.REGIONAL:
        return i18n.get(lang).english_answer
    return None


class AskRequest(BaseModel):
    session_id: str
    question: str
    date: str | None = None       # analyse "as of" a date; defaults to today
    # Any i18n registry code (DIVASTRO-121). The rule engine writes en/hi
    # (_engine_lang); the narration is written in the asked language
    # (llm.LANGUAGES), English for anything it doesn't know. Never a 422.
    language: str = "en"
    # 'off' | 'ollama:<model>' | 'anthropic'. None means "not chosen" and
    # resolves to llm.default_provider() — distinct from an explicit 'off', so a
    # stale cached script that omits the field still gets the good narration.
    provider: str | None = None
    birth_id: int | None = None   # links the answer to a saved birth profile


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------

@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "cities": len(geo.get_index())}


@app.get("/api/places")
def places(q: str, limit: int = 8) -> dict:
    return {"results": [p.to_dict() for p in geo.search(q, limit)]}


@app.get("/api/topics")
def topics() -> dict:
    return {
        "topics": [
            {"key": t.key, "label": t.label, "houses": list(t.primary_houses)}
            for t in TOPICS
        ]
    }


@app.post("/api/chart")
def create_chart(req: ChartRequest, request: Request) -> dict:
    tz = req.timezone or geo.timezone_for(req.latitude, req.longitude)
    try:
        birth = BirthData(
            name=req.name.strip(),
            date=req.date,
            time=req.time or "12:00",
            latitude=req.latitude,
            longitude=req.longitude,
            timezone=tz,
            place=req.place or f"{req.latitude:.4f}, {req.longitude:.4f}",
            # Forced, not taken from the request. This is a Jyotish product and
            # every Vedic feature is derived from the sidereal Moon: a tropical
            # chart yields no Vimshottari dasha, no nakshatra and no vargas, so
            # "when will X happen" has nothing to answer from — the reading then
            # refuses rather than inventing dates. Honouring a tropical request
            # meant honouring a request for a broken chart. Stale clients and
            # birth profiles saved before this change are corrected here too.
            zodiac="sidereal",
            ayanamsa="lahiri",
            house_system="Whole Sign",
            time_known=req.time_known,
        )
        session = build(birth)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not build chart: {exc}") from exc

    # A full-entropy id: 16 hex chars is only 64 bits, and these travel in URLs.
    sid = uuid.uuid4().hex
    with db_session() as db:
        owner = auth.current_user(request, db)
    _remember(sid, session, owner.id if owner else None)

    return {
        "session_id": sid,
        "chart": session.bundle,
        "svg": wheel_svg(session),
        "now": timing_snapshot(session, dt.datetime.now()),
    }


def _session(sid: str, request: Request):
    """Fetch a chart session, refusing anyone it does not belong to.

    An anonymous session (cast before signing in) is claimed by the first
    signed-in user to touch it, so casting a chart and then signing in to ask
    a question still works.
    """
    entry = SESSIONS.get(sid)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail="Chart session not found — please recast the chart.")

    with db_session() as db:
        viewer = auth.current_user(request, db)
    viewer_id = viewer.id if viewer else None

    if entry["user_id"] is None and viewer_id is not None:
        entry["user_id"] = viewer_id            # claim on first authenticated use
    elif entry["user_id"] != viewer_id:
        # Deliberately 404 rather than 403: confirming that an id exists would
        # itself leak that somebody else has a chart under it.
        raise HTTPException(
            status_code=404,
            detail="Chart session not found — please recast the chart.")

    return entry["session"]


@app.post("/api/ask")
def ask(req: AskRequest, request: Request) -> dict:
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Ask something.")

    when = dt.datetime.now()
    if req.date:
        try:
            when = dt.datetime.fromisoformat(req.date)
        except ValueError:
            pass

    # Auth first, then ownership: a signed-out visitor should be told to sign in
    # (401, actionable) rather than that the chart does not exist. Only once we
    # know who is asking does a wrong owner become a 404.
    with db_session() as db:
        user = auth.require_user(request, db)
        credits = balance(db, user.id)
        if credits <= 0:
            if email_balance(db, user.id) <= 0:
                raise InsufficientCredits(credits)
            # DIVASTRO-155: answered by email instead (202: accepted, not yet done).
            session = _session(req.session_id, request)
            out = _queue_emailed(request, user.id, session, question, req.language,
                                 req.birth_id, when)
            return JSONResponse(out, status_code=202)

        # Retrieve last 5 questions for context
        hist_stmt = select(QuestionLog).where(QuestionLog.user_id == user.id)
        if req.birth_id:
            hist_stmt = hist_stmt.where(QuestionLog.birth_id == req.birth_id)
        history_rows = db.execute(
            hist_stmt.order_by(QuestionLog.created_at.desc()).limit(5)
        ).scalars().all()
        history = [{"question": r.question, "answer": r.answer, "topic": r.topic}
                   for r in reversed(history_rows)]

        session = _session(req.session_id, request)
        result = analyse(session, question, when, language=_engine_lang(req.language),
                         previous=history[-1] if history else None).to_dict()
        result["vedic"] = _vedic_context(session)
        result.update(_about_person(session, when))

        # The engine's own wording is always kept, so the UI can show both and
        # the user can see exactly what the model changed.
        result["answer_engine"] = result["answer"]
        provider = req.provider if req.provider is not None else llm.default_provider()
        from_wiki = wiki.qa_from_wiki()
        if from_wiki:
            _wiki_answer(session, result, req.language)
        else:
            polished, error = llm.polish(result, req.language, provider, question, history=history)
            result["answer"] = polished
            result["polished_by"] = provider if not error and provider != "off" else None
            result["llm_error"] = error
        result["language"] = req.language
        if not from_wiki and (error or provider in ("off", "", None)):
            # The engine's English is what this visitor reads; say so in their language.
            note = _fallback_note(req.language)
            if note:
                result["fallback_note"] = note

        result["credits"] = _charge_and_log(db, user, question, result, req.birth_id)
        _starter_inline_fields(db, user, result, question)
    return result


@app.get("/api/llm")
def llm_status() -> dict:
    # `default` is what the browser should pick when the visitor has never
    # chosen. Deciding it here rather than in JS means turning Claude on is a
    # server-side change alone — no cached script has to expire first.
    return {
        "providers": [asdict(p) for p in llm.providers()],
        "default": llm.default_provider(),
    }


@app.post("/api/ask/stream")
def ask_stream(req: AskRequest, request: Request) -> StreamingResponse:
    """Server-sent events: the engine's verdict immediately, then the rewrite.

    The deterministic analysis is sent first so the reading is on screen at once;
    the LLM's version streams in behind it. On a local model running at a few
    tokens a second that is the difference between watching text arrive and
    staring at a spinner for minutes.
    """
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Ask something.")

    when = dt.datetime.now()
    if req.date:
        try:
            when = dt.datetime.fromisoformat(req.date)
        except ValueError:
            pass

    # Auth, then ownership, then the credit check — all before any work. The
    # debit happens after the analysis succeeds, so a failure never costs the
    # customer a question.
    user_id = None
    denied: HTTPException | None = None
    history: list[dict] = []
    by_email = False
    with db_session() as db:
        try:
            user = auth.require_user(request, db)
        except HTTPException as exc:
            if exc.status_code != 401:
                raise
            user, denied = None, exc
        if user is not None:
            credits = balance(db, user.id)
            if credits <= 0:
                if email_balance(db, user.id) <= 0:
                    raise InsufficientCredits(credits)
                by_email = True          # DIVASTRO-155: a Starter emailed answer
            user_id = user.id

            # Retrieve last 5 questions for context
            hist_stmt = select(QuestionLog).where(QuestionLog.user_id == user.id)
            if req.birth_id:
                hist_stmt = hist_stmt.where(QuestionLog.birth_id == req.birth_id)
            history_rows = db.execute(
                hist_stmt.order_by(QuestionLog.created_at.desc()).limit(5)
            ).scalars().all()
            history = [{"question": r.question, "answer": r.answer, "topic": r.topic}
                   for r in reversed(history_rows)]

    # DIVASTRO-154: signed out. One real answer per guest (app/guest.py: signed cookie +
    # day-scoped visitor hash + per-address and global caps; never for bots or cloud
    # addresses), then 401 as before, which opens the sign-in sheet. Nothing is charged.
    claim = None
    if user_id is None:
        try:
            if not guest.answers_left(request):
                raise denied
            # Only a chart this guest cast (and that still exists) is answered; anything
            # else stays the 401 it always was. Checked before the allowance is taken.
            session = _session(req.session_id, request)
        except HTTPException:
            analytics.record_unregistered_question(request, question, req.language)  # DIVASTRO-131
            raise denied from None
        claim = guest.claim(request, question, req.language)
        if claim is None:                              # lost a race, or a cap was just reached
            analytics.record_unregistered_question(request, question, req.language)
            raise denied
    else:
        session = _session(req.session_id, request)
    if by_email:
        # Nothing is analysed here: the worker does it. One "queued" event, then done.
        queued = _queue_emailed(request, user_id, session, question, req.language,
                                req.birth_id, when)

        def queued_events():
            yield f"event: queued\ndata: {json.dumps(queued)}\n\n"
            yield "event: done\ndata: {}\n\n"

        return StreamingResponse(queued_events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    try:
        result = analyse(session, question, when, language=_engine_lang(req.language),
                         previous=history[-1] if history else None).to_dict()
        # Every real chat answer goes through this endpoint (the frontend only
        # ever calls /api/ask/stream, never /api/ask), so without this the
        # narration prompt's _vedic_block() is always empty — no yogas, dashas,
        # sade sati, vargottama — despite /api/ask setting it correctly. See
        # _vedic_block()'s own docstring for why that content matters.
        result["vedic"] = _vedic_context(session)
        result.update(_about_person(session, when))
    except Exception:
        guest.release(claim)            # no answer was produced: the allowance is not spent
        raise
    result["answer_engine"] = result["answer"]
    from_wiki = wiki.qa_from_wiki()
    if from_wiki:
        _wiki_answer(session, result, req.language)
    result["language"] = req.language
    # Shown by the app only while the engine's English is what is on screen
    # (narration off, or it failed) — never above the AI's answer.
    note = _fallback_note(req.language)
    if note and not from_wiki:
        result["fallback_note"] = note

    log_ids: list[int] = []
    if claim is None:
        with db_session() as db:
            asker = db.get(User, user_id)
            result["credits"] = _charge_and_log(
                db, asker, question, result, req.birth_id, log_ids=log_ids)
            _starter_inline_fields(db, asker, result, question)
    else:
        # A guest's answer: no credit moves, no QuestionLog row (there is no account).
        # The app reads these to say "sign up to ask N more free questions".
        result["guest"] = True
        result["free_questions"] = billing.FREE_QUESTIONS
        _starter_inline_fields(None, None, result, question)
        guest.record_answer(claim, result["answer"])
    log_id = log_ids[0] if log_ids else None

    def keep_polished(text: str) -> None:
        if claim is None:
            _record_polished(log_id, text)
        else:
            guest.record_answer(claim, text)

    provider = "off" if from_wiki else (req.provider if req.provider is not None else llm.default_provider())

    def events():
        yield f"event: analysis\ndata: {json.dumps(result)}\n\n"
        if provider in ("off", ""):
            yield "event: done\ndata: {}\n\n"
            return
        try:
            produced = 0
            parts: list[str] = []
            meta: dict = {}
            for chunk in llm.stream_polish(result, req.language, provider, question,
                                            history=history, meta=meta):
                produced += len(chunk)
                parts.append(chunk)
                yield f"event: delta\ndata: {json.dumps({'text': chunk})}\n\n"
            if produced < 120:
                yield ("event: error\ndata: "
                       + json.dumps({"error": "The model returned too little text to trust."})
                       + "\n\n")
            else:
                # The customer read the rewrite, so that is what the log keeps
                # (the same threshold the UI uses to accept it).
                keep_polished("".join(parts))
                if meta.get("truncated"):
                    yield "event: truncated\ndata: {}\n\n"
        except Exception as exc:
            yield ("event: error\ndata: "
                   + json.dumps({"error": f"{type(exc).__name__}: {exc}"}) + "\n\n")
        yield "event: done\ndata: {}\n\n"

    resp = StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
    if claim is not None:
        guest.set_cookie(resp, request)     # this browser's guest answer is spent
    return resp


def _about_person(session, when) -> dict:
    """The asker's birth date and the day they asked, for the narration prompt's
    "they are 30 years old" line (DIVASTRO-161, llm._person_line). Every path
    that narrates an answer sets these: /api/ask, /api/ask/stream (guests too)
    and the emailed answers."""
    out = {"birth_date": session.birth.date}
    try:
        out["as_of"] = when.date().isoformat()
    except AttributeError:
        pass
    return out


def _vedic_context(session) -> dict:
    """The classical apparatus an Indian reader expects, for the writing layer.

    The scoring engine is untouched by this — these are facts handed to the
    narration so it can cite the Navamsa and the yogas that actually formed,
    rather than describing a chart in purely Western terms. Failure here must
    never cost someone a reading they paid for, so everything is best-effort.
    """
    out: dict = {}
    try:
        from .astro import vargas

        analysis = vargas.analyse(session)
        out["yogas"] = [
            {"name": y.get("name"), "note": y.get("note")}
            for y in analysis["yogas"]["yogas"]
        ]
        d9 = analysis["vargas"]["D9"]
        moon = (d9.get("positions") or {}).get("Moon", {})
        out["navamsa"] = {
            "lagna": (d9.get("lagna") or {}).get("sign"),
            "moon": moon.get("sign"),
            "moon_vargottama": moon.get("same_as_rashi"),
        }
        out["vargottama"] = analysis["vargottama"]["planets"]

        divs = {}
        for dk in ["D3", "D7", "D9", "D10", "D12"]:
            d_meta = analysis["vargas"].get(dk)
            if d_meta:
                positions = d_meta.get("positions") or {}
                pls = {}
                for pl, info in positions.items():
                    if pl != "Lagna":
                        pls[pl] = f"{info['sign']} (H{info['house']})"
                divs[dk] = {
                    "name": d_meta["name"],
                    "lagna": (d_meta.get("lagna") or {}).get("sign"),
                    "placements": pls
                }
        out["divisional_charts"] = divs
    except Exception as exc:                     # noqa: BLE001 — never fatal
        logging.getLogger(__name__).warning("vedic context unavailable: %s", exc)

    try:
        from .astro import panchang as panchang_engine

        out["sade_sati"] = panchang_engine.sade_sati(session).get("current_period")
    except Exception as exc:                     # noqa: BLE001
        logging.getLogger(__name__).warning("sade sati unavailable: %s", exc)

    try:
        from .astro import delineation

        classical = delineation.delineate(session)
        out["dignities"] = {
            name: {"state": p["dignity"]["state"], "note": p["dignity"]["note"],
                   "house": p["house"], "house_note": p["house_text"],
                   "avastha": p["avastha"]["state"], "avastha_note": p["avastha"]["note"]}
            for name, p in classical["planets"].items()
        }
        out["career_significators"] = classical["career"]
        out["conjunctions"] = classical["conjunctions"]

        from .chart_service import vimshottari
        import datetime as _dt
        now = _dt.datetime.now(_dt.timezone.utc)
        antar_lord = vimshottari(session, now).get("antardasha", {}).get("lord")
        antar_reading = delineation.antardasha_reading(antar_lord) if antar_lord else None
        if antar_reading:
            out["antardasha_reading"] = {"lord": antar_lord, "note": antar_reading}

        from .chart_service import yogini_dasha
        yd = yogini_dasha(session, now)
        maha, antar = yd.get("mahadasha"), yd.get("antardasha")
        if maha:
            out["yogini_dasha"] = {
                "mahadasha": {**maha, "reading": delineation.yogini_dasha_reading(maha["name"])},
                "antardasha": ({**antar, "reading": delineation.yogini_dasha_reading(antar["name"])}
                                if antar else None),
            }
    except Exception as exc:                     # noqa: BLE001 — never fatal
        logging.getLogger(__name__).warning("classical delineation unavailable: %s", exc)

    return out


PLANET_HI = {
    "Sun": "सूर्य", "Moon": "चंद्रमा", "Mars": "मंगल", "Mercury": "बुध",
    "Jupiter": "बृहस्पति", "Venus": "शुक्र", "Saturn": "शनि",
    "Rahu": "राहु", "Ketu": "केतु"
}


@app.get("/api/doshas/{sid}")
def chart_doshas(sid: str, request: Request) -> dict:
    """Sade Sati, Kaal Sarp and Manglik Dosha analysis for a chart already on screen."""
    from .astro import panchang as panchang_engine
    from .astro.doshas import analyze_manglik

    session = _session(sid, request)
    return {
        "sade_sati": panchang_engine.sade_sati(session),
        "kaal_sarp": panchang_engine.kaal_sarp(session),
        "manglik": analyze_manglik(session)
    }


@app.get("/api/remedies/{sid}")
def chart_remedies(sid: str, request: Request, language: str = "en") -> dict:
    """Get gemstone recommendations and dasha-specific remedies."""
    from .astro.remedies import recommend_remedies
    session = _session(sid, request)
    data = recommend_remedies(session)
    if language == "hi":
        role_map = {
            "Life Stone": "लग्न रत्न (जीवन रत्न)",
            "Lucky Stone": "भाग्य रत्न (पंचमेश)",
            "Fortune Stone": "भाग्येश रत्न (नवमेश)"
        }
        gem_hi = {
            "Ruby (Manik)": "माणिक्य (Ruby)",
            "Pearl (Moti)": "मोती (Pearl)",
            "Red Coral (Moonga)": "मूंगा (Red Coral)",
            "Emerald (Panna)": "पन्ना (Emerald)",
            "Yellow Sapphire (Pukhraj)": "पुखराज (Yellow Sapphire)",
            "Diamond or White Sapphire": "हीरा अथवा सफेद पुखराज",
            "Blue Sapphire (Neelam)": "नीलम (Blue Sapphire)",
            "Hessonite (Gomed)": "गोमेद (Hessonite)",
            "Cat's Eye (Lehsuniya)": "लहसुनिया (Cat's Eye)"
        }
        translated_gems = {}
        for k, v in data.get("gemstones", {}).items():
            translated_gems[k] = {
                **v,
                "role": role_map.get(v.get("role"), v.get("role")),
                "name": gem_hi.get(v.get("name"), v.get("name")),
                "metal": "सोना या तांबा" if "Gold" in v.get("metal", "") else ("चांदी" if "Silver" in v.get("metal", "") else v.get("metal")),
                "finger": "अनामिका (Ring Finger)" if "Ring" in v.get("finger", "") else ("कनिष्ठिका (Little Finger)" if "Little" in v.get("finger", "") else ("तर्जनी (Index Finger)" if "Index" in v.get("finger", "") else "मध्यमा (Middle Finger)"))
            }
        dr = data.get("dasha_remedies", {})
        translated_dr = {
            **dr,
            "mahadasha_lord": PLANET_HI.get(dr.get("mahadasha_lord"), dr.get("mahadasha_lord"))
        }
        return {
            **data,
            "gemstones": translated_gems,
            "dasha_remedies": translated_dr
        }
    return data


@app.get("/api/dashboard/{sid}")
def get_dashboard(sid: str, request: Request, language: str = "en") -> dict:
    """Get daily personalized cosmic dashboard for the native."""
    from .astro import panchang as panchang_engine
    from .chart_service import vimshottari
    import swisseph as swe
    from zoneinfo import ZoneInfo

    session = _session(sid, request)
    birth = session.birth
    now = dt.datetime.now(ZoneInfo(birth.timezone))
    
    # Calculate daily panchang at the birth place/timezone
    p_data = panchang_engine.daily_panchang(
        date=now.date(),
        latitude=birth.latitude,
        longitude=birth.longitude,
        timezone=birth.timezone,
        ayanamsa=birth.ayanamsa
    )

    # Calculate current transit Moon sign
    swe.set_ephe_path(None)
    julian_day = swe.julday(now.year, now.month, now.day, now.hour + now.minute/60.0 + now.second/3600.0)
    from stellium.core.ayanamsa import get_ayanamsa_value
    ayan_val = get_ayanamsa_value(julian_day, birth.ayanamsa)
    
    res, err = swe.calc_ut(julian_day, swe.MOON)
    moon_lon = (res[0] - ayan_val) % 360.0
    from .chart_service import sign_of
    moon_sign_now = sign_of(moon_lon)

    natal_moon_sign = session.bundle["objects"]["Moon"]["sign"]
    natal_lagna_sign = session.bundle["objects"]["ASC"]["sign"]

    from .astro.vargas import _sign_distance
    dist_moon = _sign_distance(natal_moon_sign, moon_sign_now)
    dist_lagna = _sign_distance(natal_lagna_sign, moon_sign_now)

    if language == "hi":
        transit_score = "सामान्य"
        transit_advice = "चंद्रमा का गोचर सामान्य फलदायी है। नित्य कार्यों को योजनाबद्ध रूप से करने और आत्म-चिंतन के लिए उत्तम दिन है।"
        if dist_moon in (3, 6, 10, 11):
            transit_score = "उत्तम"
            transit_advice = "आज का दिन अत्यंत शुभ और फलदायी है। नए कार्यों की शुरुआत, सामाजिक लाभ और महत्वपूर्ण निर्णयों के लिए समय अनुकूल है।"
        elif dist_moon in (4, 8, 12):
            transit_score = "सावधानी"
            transit_advice = "चंद्रमा आपकी जन्म राशि से अशुभ (४, ८, १२वें) भाव में गोचर कर रहा है। व्यर्थ के विवादों से बचें, वाहन सावधानी से चलाएं और धैर्य रखें।"
    else:
        transit_score = "Neutral"
        transit_advice = "The Moon brings an ordinary day. Good for routine tasks and reflection."
        if dist_moon in (3, 6, 10, 11):
            transit_score = "Excellent"
            transit_advice = "A highly productive and auspicious day. Great for initiating new tasks, social gains, and actions."
        elif dist_moon in (4, 8, 12):
            transit_score = "Caution"
            transit_advice = "Moon is transiting a dusthana house from your natal Moon. Avoid starting major conflicts, drive carefully, and rest."

    dasha_info = vimshottari(session, now)
    
    from .pdf_report import _dasha_ladder
    ladder = []
    try:
        ladder = _dasha_ladder(session, now)
    except Exception:
        pass

    tithis = p_data.get("tithi", [])
    tithi_name = tithis[0].get("name") if (isinstance(tithis, list) and len(tithis) > 0) else "—"
    
    nakshatras = p_data.get("nakshatra", [])
    nakshatra_name = nakshatras[0].get("name") if (isinstance(nakshatras, list) and len(nakshatras) > 0) else "—"
    
    yogas = p_data.get("yoga", [])
    yoga_name = yogas[0].get("name") if (isinstance(yogas, list) and len(yogas) > 0) else "—"
    
    karanas = p_data.get("karana", [])
    karana_name = karanas[0].get("name") if (isinstance(karanas, list) and len(karanas) > 0) else "—"

    if language == "hi":
        tithi_name = TITHI_HI.get(tithi_name, tithi_name)
        nakshatra_name = NAKSHATRAS_HI.get(nakshatra_name, nakshatra_name)
        yoga_name = YOGA_HI.get(yoga_name, yoga_name)
        karana_name = KARANA_HI.get(karana_name, karana_name)

        maha = dasha_info.get("mahadasha")
        if maha:
            maha = {**maha, "lord": PLANET_HI.get(maha.get("lord"), maha.get("lord"))}
        antar = dasha_info.get("antardasha")
        if antar:
            antar = {**antar, "lord": PLANET_HI.get(antar.get("lord"), antar.get("lord"))}
        
        status_map = {"past": "गत काल", "current": "सक्रिय", "ahead": "आगामी"}
        translated_ladder = []
        for row in ladder:
            r = list(row)
            if len(r) > 0:
                r[0] = PLANET_HI.get(r[0], r[0])
            if len(r) > 4:
                r[4] = status_map.get(r[4], r[4])
            translated_ladder.append(r)
        ladder = translated_ladder
    else:
        maha = dasha_info.get("mahadasha")
        antar = dasha_info.get("antardasha")

    return {
        "panchang": {
            "tithi": tithi_name,
            "nakshatra": nakshatra_name,
            "yoga": yoga_name,
            "karana": karana_name,
            "sunrise": p_data.get("sun", {}).get("rise"),
            "sunset": p_data.get("sun", {}).get("set"),
            "muhurtha": {
                "abhijit": {
                    "start": p_data.get("muhurta", {}).get("abhijit", {}).get("start") if p_data.get("muhurta", {}).get("abhijit") else None,
                    "end": p_data.get("muhurta", {}).get("abhijit", {}).get("end") if p_data.get("muhurta", {}).get("abhijit") else None,
                },
                "rahu_kaal": {
                    "start": p_data.get("muhurta", {}).get("rahu_kaal", {}).get("start") if p_data.get("muhurta", {}).get("rahu_kaal") else None,
                    "end": p_data.get("muhurta", {}).get("rahu_kaal", {}).get("end") if p_data.get("muhurta", {}).get("rahu_kaal") else None,
                }
            }
        },
        "daily_transit": {
            "moon_sign_now": moon_sign_now,
            "house_from_moon": dist_moon,
            "house_from_lagna": dist_lagna,
            "score": transit_score,
            "advice": transit_advice
        },
        "dasha": {
            "mahadasha": maha,
            "antardasha": antar,
            "ladder": ladder
        }
    }



@app.get("/api/transits/{sid}")
def current_transits(sid: str, request: Request, date: str | None = None) -> dict:
    session = _session(sid, request)
    when = dt.datetime.fromisoformat(date) if date else dt.datetime.now()
    return {
        "date": when.strftime("%d %B %Y"),
        "transits": transits(session, when)[:20],
        "timing": timing_snapshot(session, when),
    }


@app.get("/api/solar-return/{sid}")
def solar(sid: str, request: Request, year: int | None = None) -> dict:
    session = _session(sid, request)
    return solar_return(session, year or dt.datetime.now().year)


@app.get("/api/report/{sid}")
def report(sid: str, request: Request) -> dict:
    """The chart as the library's own LLM-ready prompt text — handy for export."""
    session = _session(sid, request)
    return {"text": session.chart.to_prompt_text()}


@app.get("/api/ashtakavarga/{sid}")
def ashtakavarga_endpoint(sid: str, request: Request, lang: str = "en") -> dict:
    """Sarvashtakavarga (337 bindus) and Bhinnashtakavarga matrix and house strengths."""
    from .astro.ashtakavarga import calculate_ashtakavarga
    session = _session(sid, request)
    return calculate_ashtakavarga(session, lang=_engine_lang(lang))


@app.get("/api/vargas/{sid}")
def shodashvarga_endpoint(sid: str, request: Request, lang: str = "en") -> dict:
    """Classical Parashari Shodashvarga divisional charts (D1 to D60)."""
    from .astro.vargas import get_shodashvarga_data
    session = _session(sid, request)
    return get_shodashvarga_data(session, lang=_engine_lang(lang))


@app.get("/api/jaimini/{sid}")
def jaimini_endpoint(sid: str, request: Request, lang: str = "en") -> dict:
    """Jaimini 7 Chara Karakas, Karakamsha Lagna, and 12 Arudha Padas."""
    from .astro.jaimini import get_jaimini_data
    session = _session(sid, request)
    return get_jaimini_data(session, lang=_engine_lang(lang))


@app.get("/api/sudarshana/{sid}")
def sudarshana_endpoint(sid: str, request: Request, lang: str = "en") -> dict:
    """Sudarshana Chakra 3-tier synthesis across Janma, Moon, and Sun Lagnas."""
    from .astro.sudarshana import get_sudarshana_data
    session = _session(sid, request)
    return get_sudarshana_data(session, lang=_engine_lang(lang))


@app.delete("/api/session/{sid}")
def forget(sid: str, request: Request) -> dict:
    _session(sid, request)          # only the owner may discard it
    SESSIONS.pop(sid, None)
    return {"ok": True}


# --------------------------------------------------------------------------
# PDF export
#
# Both routes require a signed-in user. The question export is scoped to that
# user's own rows in SQL — `?ids=` is intersected with `user_id`, never trusted
# on its own — so no id a caller can invent reaches another account's answers.
# --------------------------------------------------------------------------

MAX_PDF_QUESTIONS = 500


def _pdf_response(data: bytes, filename: str) -> Response:
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


def _requested_ids(ids: str) -> list[int]:
    out: list[int] = []
    for token in ids.split(","):
        token = token.strip()
        if not token:
            continue
        try:
            out.append(int(token))
        except ValueError:
            raise HTTPException(400, f"'{token}' is not a question id.") from None
    return out


@app.get("/api/pdf/questions")
def pdf_questions(request: Request, limit: int = 200, ids: str = "") -> Response:
    """The signed-in user's questions and answers as a PDF.

    ?limit=N   keep the N most recent (default 200, capped at 500)
    ?ids=1,2,3 export just those questions — still only ones the caller owns
    """
    wanted = _requested_ids(ids)
    with db_session() as db:
        user = auth.require_user(request, db)
        stmt = select(QuestionLog).where(QuestionLog.user_id == user.id)
        if wanted:
            stmt = stmt.where(QuestionLog.id.in_(wanted))
        rows = db.execute(
            stmt.order_by(QuestionLog.created_at.desc(), QuestionLog.id.desc())
            .limit(max(1, min(limit, MAX_PDF_QUESTIONS)))
        ).scalars().all()
        name, email = user.name, user.email

    if not rows:
        raise HTTPException(404, "There are no questions to export yet.")
    rows = list(reversed(rows))          # a record reads oldest-first

    try:
        data = pdf_report.questions_pdf(
            rows, brand=BRAND, site=SITE_URL, user_name=name, user_email=email)
    except Exception as exc:
        raise HTTPException(500, f"Could not build the PDF: {exc}") from exc
    return _pdf_response(data, pdf_report.safe_filename(BRAND, "questions", name or email))


@app.get("/api/pdf/chart/{sid}")
def pdf_chart(sid: str, request: Request, date: str | None = None, lang: str = "en") -> Response:
    """A full chart report PDF for an active chart session."""
    with db_session() as db:
        auth.require_user(request, db)
    session = _session(sid, request)      # and it must be this user's chart

    when = dt.datetime.now()
    if date:
        try:
            when = dt.datetime.fromisoformat(date)
        except ValueError:
            pass

    try:
        data = pdf_report.chart_pdf(session, brand=BRAND, site=SITE_URL, when=when, language=_pdf_lang(lang))
    except Exception as exc:
        raise HTTPException(500, f"Could not build the PDF: {exc}") from exc
    return _pdf_response(
        data, pdf_report.safe_filename(BRAND, "chart", display_name(session.birth.name) or "chart"))


@app.get("/api/pdf/remedies/{sid}")
def pdf_remedies(sid: str, request: Request, lang: str = "en") -> Response:
    """A full remedies and gemstones PDF report for an active chart session."""
    with db_session() as db:
        auth.require_user(request, db)
    session = _session(sid, request)      # and it must be this user's chart

    try:
        data = pdf_report.remedies_pdf(session, brand=BRAND, site=SITE_URL, language=_engine_lang(lang))
    except Exception as exc:
        raise HTTPException(500, f"Could not build the PDF: {exc}") from exc
    return _pdf_response(
        data, pdf_report.safe_filename(BRAND, "remedies", display_name(session.birth.name) or "remedies"))


@app.get("/api/pdf/single-question/{sid}")
def pdf_single_question(sid: str, request: Request, sku: str = "sq_career", lang: str = "en") -> Response:
    """Download a purchased single-question consultation report (Career, Marriage, Wealth)."""
    with db_session() as db:
        user = auth.require_user(request, db)
        order = billing.has_paid_report(db, user, sku=sku, topic=sku)
        if not order:
            raise HTTPException(402, "This single-question report requires purchase before downloading.")

    session = _session(sid, request)
    try:
        data = pdf_report.single_question_pdf(session, topic=sku, brand=BRAND, site=SITE_URL, language=_engine_lang(lang))
    except Exception as exc:
        raise HTTPException(500, f"Could not build the PDF: {exc}") from exc
    return _pdf_response(
        data, pdf_report.safe_filename(BRAND, sku, display_name(session.birth.name) or "report"))


@app.get("/api/pdf/life-book/{sid}")
def pdf_life_book(sid: str, request: Request, lang: str = "en") -> Response:
    """Download the Vedic Life Book PDF (about 8 pages from the rule engine; more when a narration model is on)."""
    with db_session() as db:
        user = auth.require_user(request, db)
        # By sku only. The store's checkout never sends a report_topic for the
        # Life Book (billing.create_order sets one only for single-question
        # products), so also requiring topic == "life_book" refused every
        # customer who had paid through the app. The sku, the paid status and
        # the owner are all still required.
        order = billing.has_paid_report(db, user, sku="life_book")
        if not order:
            raise HTTPException(402, "The Comprehensive Life Book requires purchase before downloading.")

    session = _session(sid, request)
    try:
        data = pdf_report.life_book_pdf(session, brand=BRAND, site=SITE_URL, language=_engine_lang(lang))
    except Exception as exc:
        raise HTTPException(500, f"Could not build the Life Book PDF: {exc}") from exc
    return _pdf_response(
        data, pdf_report.safe_filename(BRAND, "life-book", display_name(session.birth.name) or "horoscope"))



@app.get("/api/pdf/milan/{order_id}")
def pdf_milan(order_id: int, request: Request, lang: str = "") -> Response:
    """DIVASTRO-156: the detailed Kundali Milan report of a paid order, written from the
    two people's birth details frozen on the order (no chart session involved). Only
    the order's owner may download it; the same PDF is emailed to the order's address."""
    from . import milan_report
    from .db import Order, OrderStatus
    with db_session() as db:
        user = auth.require_user(request, db)
        order = db.get(Order, order_id)
        if order is None or order.user_id != user.id or order.sku != billing.MILAN_SKU:
            raise HTTPException(404, "Order not found.")
        if order.status != OrderStatus.paid:
            raise HTTPException(402, "The Kundali Milan report requires purchase before downloading.")
    try:
        data = milan_report.order_pdf(order, _engine_lang(lang) if lang else None,
                                      brand=BRAND, site=SITE_URL.split("://")[-1])
    except milan_report.MilanDataError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"Could not build the PDF: {exc}") from exc
    return _pdf_response(data, milan_report.filename(order))


@app.get("/api/pdf/fonts")
def pdf_fonts(request: Request) -> dict:
    """Whether this machine can render Devanagari in a PDF. Ops diagnostic."""
    with db_session() as db:
        auth.require_user(request, db)
    return pdf_report.pdf_font_report()


# --------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------

_ASSET_REF = re.compile(r'(/static/[\w./-]+\.(?:css|js))')


def _page(name: str) -> HTMLResponse:
    """Serve an HTML shell with its CSS and JS references version-stamped.

    Without this a deploy is invisible to anyone holding a cached stylesheet:
    the filenames never change, so the browser has no reason to re-fetch, and
    the site looks unchanged however many times it is redeployed. The stamp is
    the newest mtime in the static directory, so it moves on every release and
    only then. The HTML itself must not be cached, or it would keep handing out
    the old stamp.
    """
    version = _static_version()
    html = (STATIC / name).read_text(encoding="utf-8")
    html = _ASSET_REF.sub(rf"\1?v={version}", html)
    html = _lang_inline(html, version)
    # DIVASTRO-154: the free allowance in a page's static text (index.html's
    # og:description) is the setting, never a number typed into the file.
    html = html.replace("__FREE_QUESTIONS__", str(billing.FREE_QUESTIONS))
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


def _static_version() -> str:
    """Newest mtime under static/ — the i18n/*.json files included (DIVASTRO-121),
    since the app fetches those with this stamp too."""
    files = [*STATIC.glob("*"), *STATIC.glob("i18n/*.json")]
    return str(max(int(p.stat().st_mtime) for p in files))


def _lang_inline(html: str, version: str) -> str:
    """DIVASTRO-121: fill index.html's two language placeholders.

    <!--LANG_PICKER--> becomes the header language picker, written by the same
    i18n.picker() every server-rendered page uses (one component, one source).
    <!--LANG_DATA--> becomes the language registry plus the English and Hindi UI
    strings, inline, so the first paint never waits on a fetch; the other
    languages' JSON is fetched on demand from /static/i18n/<code>.json?v=<version>."""
    if "<!--LANG_PICKER-->" in html:
        # English too carries ?lang=, so it overrides a stored choice even without JS.
        links = {code: f"/?lang={code}" for code in i18n.CODES}
        html = html.replace("<!--LANG_PICKER-->", i18n.picker("en", links), 1)
    if "<!--LANG_DATA-->" in html:
        tables = {code: json.loads((STATIC / "i18n" / f"{code}.json").read_text(encoding="utf-8"))
                  for code in ("en", "hi")}
        payload = (f"window.DA_LANGS={json.dumps(i18n.client_registry(), ensure_ascii=False)};"
                   f"window.DA_I18N={json.dumps(tables, ensure_ascii=False)};"
                   f"window.DA_I18N_V={json.dumps(version)};"
                   # DIVASTRO-124: the kundali PDF's language buttons offer these.
                   f"window.DA_PDF_LANGS={json.dumps(pdf_report.pdf_languages())};")
        # "</" inside a JSON string would end the <script> element early.
        html = html.replace("<!--LANG_DATA-->", "<script>" + payload.replace("</", "<\\/") + "</script>", 1)
    return html


@app.get("/")
def index() -> HTMLResponse:
    resp = _page("index.html")
    # DIVASTRO-133: index.html has no <link rel="canonical">, so "/?open=panchang",
    # "/?lang=hi" and utm-tagged links are separate URLs to a crawler. Google
    # honours the same hint as an HTTP header; every variant canonicalises to "/".
    resp.headers["Link"] = f'<{SITE_URL.rstrip("/")}/>; rel="canonical"'
    return resp


ADSENSE_PUBLISHER = "pub-1593974697916149"


@app.get("/ads.txt")
def ads_txt() -> PlainTextResponse:
    """Authorised Digital Sellers file. Google expects it at the site root and
    limits ad serving when it is missing; f08c47fec0942fa0 is Google's own
    certification-authority ID, the same for every AdSense publisher."""
    return PlainTextResponse(f"google.com, {ADSENSE_PUBLISHER}, DIRECT, f08c47fec0942fa0\n")


@app.get("/feedback")
def feedback_page() -> HTMLResponse:
    """The page is public; sending feedback needs an account, which the page
    itself checks (and the API enforces)."""
    return _page("feedback.html")


@app.get("/admin")
def admin_page() -> HTMLResponse:
    """Operator console. The page itself is public — every endpoint behind it
    is gated by the `admin` dependency, so serving the shell reveals nothing."""
    return _page("admin.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
