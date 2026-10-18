from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
import groq
import httpx
import os
import uuid
import asyncio
import random
import logging
import hashlib
import json
import requests
from datetime import datetime, timezone
from google.api_core.exceptions import DeadlineExceeded, RetryError
from google.genai.errors import ClientError as GenAIClientError, ServerError as GenAIServerError
from google.oauth2 import id_token as google_id_token
from google.auth.transport import requests as google_auth_requests
from langchain.messages import ToolMessage, HumanMessage, SystemMessage
from langchain_core.messages import message_to_dict
from langchain_core.runnables import RunnableWithMessageHistory
from langchain_community.chat_message_histories import SQLChatMessageHistory
from sqlalchemy import create_engine
from pydantic import BaseModel
from typing import Optional
from fastapi import FastAPI, HTTPException, Request, Header, Depends, APIRouter
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from dotenv import load_dotenv
from tools import get_experiment_details, send_to_make, WebhookDeliveryUncertainError
import asyncpg
from contextlib import asynccontextmanager
load_dotenv()

logger = logging.getLogger("chat_service")

DEFAULT_THREAD_NAME = "New Conversation"

def _required_env(name: str) -> str:
    """Reads a required env var, failing fast at import time (i.e. at process
    startup) with a clear message instead of a confusing error later."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} environment variable is required but not set.")
    return value

# Single-user (well, 1-2 people) allowlist auth - no accounts/passwords, just
# "is this a Google account we trust". Read once at startup so a typo fails
# the process immediately instead of 500ing on the first request.
GOOGLE_CLIENT_ID = _required_env("GOOGLE_CLIENT_ID")
ALLOWED_EMAILS = {
    email.strip().lower() for email in _required_env("ALLOWED_EMAILS").split(",") if email.strip()
}

# SQLChatMessageHistory needs a SQLAlchemy-style URL (psycopg driver), built once
# instead of re-deriving it on every /chat call.
SQLALCHEMY_DATABASE_URL = os.environ["DATABASE_URL"].replace(
    "postgresql://", "postgresql+psycopg://", 1
)

# One engine (with its own small connection pool) shared by every
# SQLChatMessageHistory instance, instead of each request opening a fresh
# engine/pool of its own. pool_pre_ping checks a connection is still alive
# before handing it out, so we don't hand back a connection Postgres dropped.
sql_engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    pool_pre_ping=True,
    pool_size=3,
    max_overflow=2,
)

class Message(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: list[Message]
    thread_id: uuid.UUID

class ThreadSummary(BaseModel):
    thread_id: uuid.UUID
    name: str
    updated_at: datetime

class ThreadMessage(BaseModel):
    role: str
    content: str

class RenameRequest(BaseModel):
    name: str

# Model names are configurable so a model rename/deprecation doesn't need a
# code change - defaults match what used to be hardcoded, so nothing changes
# for an existing deployment that doesn't set these.
PRIMARY_MODEL_NAME = os.getenv("PRIMARY_MODEL", "gemini-3.8-flash")
FALLBACK_MODEL_NAME = os.getenv("FALLBACK_MODEL", "openai/gpt-oss-20b")

# Gemini is required - there's no conversation without a primary model, so
# fail fast rather than 500ing on the first request.
GOOGLE_API_KEY = _required_env("GOOGLE_API_KEY")
# Groq is optional: if it's not configured, we just run without a fallback
# instead of crashing - Gemini alone is still a working app.
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# Per-HTTP-call client timeout (safety net for a single hung call) and a
# separate outer wall-clock cap per *attempt* (one full run_conversation
# call, including whatever tool-call rounds happen inside it) - see
# call_primary_with_retry()'s docstring for how these combine into the
# worst-case total documented in the report.
MODEL_CALL_TIMEOUT_SECONDS = 30
ATTEMPT_TIMEOUT_SECONDS = 40

# 1 initial try + 2 retries on a transient primary error, per the spec.
PRIMARY_MAX_ATTEMPTS = 3
PRIMARY_RETRY_BACKOFF_SECONDS = [1, 2]  # before retry 2, then before retry 3

# Only the last N stored messages (plus the system prompt) go to the model -
# the DB keeps the full history regardless (see cap_history()).
MAX_HISTORY_MESSAGES = int(os.getenv("MAX_HISTORY_MESSAGES", "20"))

# Disabled by default - /docs, /redoc and /openapi.json expose the full API
# schema and shouldn't be reachable on a deployed instance unless opted in.
ENABLE_DOCS = os.getenv("ENABLE_DOCS", "false").lower() == "true"

# max_retries=1 disables ChatGoogleGenerativeAI's own retry loop (a quirk of
# the underlying SDK: 0 means "use the Google default", 1 means "just the
# initial request"). We own retries ourselves in call_primary_with_retry()
# instead of stacking two retry layers that would multiply attempts.
model = ChatGoogleGenerativeAI(
    model=PRIMARY_MODEL_NAME,
    api_key=GOOGLE_API_KEY,
    timeout=MODEL_CALL_TIMEOUT_SECONDS,
    max_retries=1,
)

# Fallback model: if Gemini is down or rate-limited, we retry the same turn
# against Groq before giving up entirely. max_retries=0 disables Groq's own
# retry loop for the same reason - a single fast attempt, no fallback-side
# retries requested by the spec.
if GROQ_API_KEY:
    fallback_model = ChatGroq(
        model=FALLBACK_MODEL_NAME,
        api_key=GROQ_API_KEY,
        timeout=MODEL_CALL_TIMEOUT_SECONDS,
        max_retries=0,
    )
else:
    logger.warning(
        "GROQ_API_KEY is not set - running WITHOUT a fallback model. "
        "If the primary model fails, /chat will return an error instead of "
        "retrying against Groq."
    )
    fallback_model = None

all_tools = [get_experiment_details, send_to_make]
tool_model = model.bind_tools(all_tools)
fallback_tool_model = fallback_model.bind_tools(all_tools) if fallback_model else None

# Errors that mean "the model took too long" vs. any other upstream failure,
# so we can map them to 504 vs 502. Covers Gemini's, Groq's, and the
# underlying httpx transport's timeout exception types, plus the TimeoutError
# asyncio.wait_for raises when an attempt exceeds ATTEMPT_TIMEOUT_SECONDS
# (identical to asyncio.TimeoutError on Python 3.11+).
TIMEOUT_ERRORS = (
    DeadlineExceeded,
    RetryError,
    TimeoutError,
    requests.exceptions.Timeout,
    httpx.TimeoutException,
    groq.APITimeoutError,
)

def _short(error: Exception, limit: int = 300) -> str:
    """Truncates a provider error for logs/responses - upstream error bodies
    can be long, and we don't want them flooding the log or the response."""
    text = str(error)
    return text if len(text) <= limit else text[:limit] + "...(truncated)"

def is_transient_primary_error(error: Exception) -> bool:
    """True for errors worth retrying the SAME provider: request timeouts,
    connection failures, and 429/503 upstream responses. False for
    non-transient errors (400/401/403, invalid-request errors) - those should
    go straight to the fallback instead of burning retries here."""
    if isinstance(error, TIMEOUT_ERRORS):
        return True
    if isinstance(error, (requests.exceptions.ConnectionError, httpx.ConnectError)):
        return True
    if isinstance(error, GenAIServerError):
        return True  # any 5xx from Gemini, e.g. "503 UNAVAILABLE ... high demand"
    if isinstance(error, GenAIClientError) and getattr(error, "code", None) == 429:
        return True  # Gemini reports quota/rate-limit as a 429 ClientError
    return False

def build_human_message(user_message: str) -> HumanMessage:
    return HumanMessage(content=user_message)

def make_thread_name(text: str, limit: int = 50) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "..."

SIDE_EFFECTING_TOOLS = {"send_to_make"}

# A 'pending' tool_executions row older than this is treated as "unconfirmed"
# (not auto-resent, not auto-skipped) - see execute_side_effect_tool()'s
# docstring and the report for why this specific value and how a stuck row
# gets resolved.
STALE_PENDING_THRESHOLD_SECONDS = 120

def compute_args_key(tool_name: str, args: dict) -> str:
    """Canonical dedup key for a side-effecting tool call, built from ONLY
    the fields that define "the same side effect" - so a cosmetic difference
    elsewhere in the payload (e.g. a metrics list re-fetched a few seconds
    later, with a user-count that ticked up by one) doesn't get treated as a
    different request.

    send_to_make's identity is "export THIS experiment" - experiment_id is
    the stable, GrowthBook-assigned identifier (resolved by get_experiment_details
    before send_to_make is ever called), so it alone defines the key.
    total_users/metrics are fetched data that can vary trivially between
    attempts of the same turn and are deliberately excluded.
    """
    if tool_name == "send_to_make":
        experiment_id = str(args.get("experiment_result", {}).get("experiment_id", "")).strip().lower()
        return experiment_id
    # Any future side-effecting tool we haven't special-cased: hash the whole
    # args dict so at least an IDENTICAL call still dedups correctly.
    return hashlib.sha256(json.dumps(args, sort_keys=True).encode()).hexdigest()

UNCONFIRMED_RESULT_MESSAGE = (
    "An export for this request was already started and its status is unconfirmed "
    "(it may still be running, or the process handling it may have crashed). Do not "
    "resend it - tell the user you're not sure it finished, suggest they check Google "
    "Drive, and only try again if they explicitly ask you to."
)

async def execute_side_effect_tool(db_pool, thread_id, turn_id: int, tool_name: str, tool_fn, args: dict) -> str:
    """Runs a side-effecting tool (currently just send_to_make) AT MOST ONCE
    per (thread, turn, tool, args) - safe against the exact same call being
    attempted again by a primary retry, the Groq fallback, a concurrent
    request, or the user clicking Retry, none of which remember that a
    previous attempt already ran this tool successfully (see the point-5
    investigation in the previous report).

    Postgres-backed, not in-memory, because the app can run as several Cloud
    Run instances. Concurrency-safe: the ONLY ways to "own" a row (and thus
    actually call the tool) are an INSERT ... ON CONFLICT DO NOTHING RETURNING
    or an UPDATE ... WHERE status = 'failed' RETURNING - both atomic, so two
    concurrent callers can never both win.
    """
    args_key = compute_args_key(tool_name, args)

    claimed = await db_pool.fetchrow(
        """
        INSERT INTO tool_executions (thread_id, turn_id, tool_name, args_key, status)
        VALUES ($1, $2, $3, $4, 'pending')
        ON CONFLICT (thread_id, turn_id, tool_name, args_key) DO NOTHING
        RETURNING id
        """,
        thread_id, turn_id, tool_name, args_key,
    )

    if claimed is None:
        # Someone already has a row for this exact side effect. Only a
        # 'failed' row is safe to take over and retry - atomically, so two
        # callers racing here can't both grab it.
        claimed = await db_pool.fetchrow(
            """
            UPDATE tool_executions SET status = 'pending', updated_at = now()
            WHERE thread_id = $1 AND turn_id = $2 AND tool_name = $3 AND args_key = $4
              AND status = 'failed'
            RETURNING id
            """,
            thread_id, turn_id, tool_name, args_key,
        )

    if claimed is None:
        # Didn't get to claim it - read the current state to tell the model
        # what actually happened, without calling the tool again.
        existing = await db_pool.fetchrow(
            "SELECT status, result_text, updated_at FROM tool_executions "
            "WHERE thread_id = $1 AND turn_id = $2 AND tool_name = $3 AND args_key = $4",
            thread_id, turn_id, tool_name, args_key,
        )
        if existing is None:
            # Vanishingly unlikely (the row would have had to be deleted
            # between our INSERT attempt and this SELECT) - never guess.
            logger.warning("tool_executions row for %s disappeared mid-check - treating as unconfirmed", tool_name)
            return UNCONFIRMED_RESULT_MESSAGE
        if existing["status"] == "succeeded":
            logger.info("%s already succeeded for this turn - skipping re-send", tool_name)
            return existing["result_text"]
        # status == 'pending': either genuinely in flight right now (another
        # request/instance is mid-call), or we just lost a race to claim a
        # 'failed' row to someone else retrying it concurrently - both mean
        # "don't touch it". A long-stuck 'pending' (crash mid-call) is
        # surfaced, but NEVER auto-resent just because it's old - see report.
        age_seconds = (datetime.now(timezone.utc) - existing["updated_at"]).total_seconds()
        if age_seconds >= STALE_PENDING_THRESHOLD_SECONDS:
            logger.warning(
                "%s has been 'pending' for %.0fs (over the %ds stale threshold) - "
                "unconfirmed status, NOT auto-resending",
                tool_name, age_seconds, STALE_PENDING_THRESHOLD_SECONDS,
            )
        else:
            logger.warning("%s is already pending for this turn - not re-sending", tool_name)
        return UNCONFIRMED_RESULT_MESSAGE

    # We own this row now (fresh insert, or we atomically took over a
    # 'failed' one) - actually run the tool.
    try:
        result = await asyncio.to_thread(tool_fn.invoke, args)
        result_text = str(result)
        await db_pool.execute(
            "UPDATE tool_executions SET status = 'succeeded', result_text = $1, updated_at = now() WHERE id = $2",
            result_text, claimed["id"],
        )
        return result_text
    except WebhookDeliveryUncertainError as e:
        # We genuinely don't know if the webhook fired - leave the row
        # 'pending' (do NOT mark it 'failed') so nothing auto-retries it.
        logger.warning("%s: delivery uncertain, leaving row pending: %s", tool_name, _short(e))
        return UNCONFIRMED_RESULT_MESSAGE
    except Exception as e:
        # Either a definite non-delivery (WebhookNotSentError), a definite
        # error response (WebhookFailedError), or anything else - the row is
        # safe to mark 'failed' so a later retry can reclaim and re-send it.
        await db_pool.execute(
            "UPDATE tool_executions SET status = 'failed', updated_at = now() WHERE id = $1",
            claimed["id"],
        )
        return f"Tool execution failed: {_short(e)}"

async def _astream_round(bound_model, messages: list):
    """Streams ONE model round (one ainvoke-equivalent call), yielding
    (True, text_delta) for each non-empty visible content chunk as it
    arrives, then finally (False, full_message) once the round's complete
    AIMessage (content + any tool_calls) is known.

    For both Gemini and Groq, a round either streams a text answer OR
    accumulates tool_calls - never a meaningful mix of both - so forwarding
    content deltas live, before tool_calls are fully known, is safe: a
    tool-calling round simply never produces non-empty content chunks.
    """
    full = None
    async for chunk in bound_model.astream(messages):
        full = chunk if full is None else full + chunk
        if chunk.content:
            text = stringify_message_content(chunk.content)
            if text:
                yield True, text
    yield False, full

async def run_conversation_stream(bound_model, messages: list, *, db_pool, thread_id, turn_id: int):
    """Streaming counterpart of the old run_conversation: same invoke ->
    tool-calls -> invoke loop and the same tool dispatch (including the
    side-effecting-tool dedup), but yields the final round's text as it's
    generated instead of returning the complete reply at the end. Mutates
    `messages` in place, same as before.

    db_pool/thread_id/turn_id identify the CURRENT turn for side-effecting
    tool calls (see execute_side_effect_tool) - turn_id is stable across
    retries/fallback for the same turn (it's the saved user message's
    message_store row id), so those calls dedup correctly no matter how many
    times this function itself gets called for the same turn.
    """
    max_rounds = 2
    response = None
    async for is_token, value in _astream_round(bound_model, messages):
        if is_token:
            yield value
        else:
            response = value
    if response is None:
        raise RuntimeError("Model returned no response.")
    messages.append(response)

    for _ in range(max_rounds):
        if not response.tool_calls:
            break

        for tool_call in response.tool_calls:
            try:
                if tool_call["name"] == "get_experiment_details":
                    result = await asyncio.to_thread(get_experiment_details.invoke, tool_call["args"])
                elif tool_call["name"] in SIDE_EFFECTING_TOOLS:
                    tool_fn = send_to_make if tool_call["name"] == "send_to_make" else None
                    result = await execute_side_effect_tool(
                        db_pool, thread_id, turn_id, tool_call["name"], tool_fn, tool_call["args"]
                    )
                else:
                    result = f"Unknown tool requested: {tool_call['name']}"
            except Exception as e:
                result = f"Tool execution failed: {e}"

            messages.append(ToolMessage(content=str(result), tool_call_id=tool_call["id"]))

        response = None
        async for is_token, value in _astream_round(bound_model, messages):
            if is_token:
                yield value
            else:
                response = value
        if response is None:
            raise RuntimeError("Model returned no response.")
        messages.append(response)

    # Don't finish a turn that didn't actually produce a usable reply -
    # either the model returned nothing, or it still wants to call a tool
    # after we've run out of rounds.
    if not response.content or response.tool_calls:
        raise RuntimeError("Model did not return a final reply within the allowed tool-call rounds.")

async def _stream_with_gap_timeout(agen):
    """Wraps an async generator so that the time between any two consecutive
    yields (including before the first one) is capped at ATTEMPT_TIMEOUT_SECONDS,
    via asyncio.wait_for on each __anext__() call - a genuine stall trips it,
    but a long legitimate answer isn't killed just for taking a while, unlike
    a single wall-clock cap on the whole call."""
    while True:
        try:
            piece = await asyncio.wait_for(agen.__anext__(), timeout=ATTEMPT_TIMEOUT_SECONDS)
        except StopAsyncIteration:
            return
        yield piece

async def stream_primary_with_retry(messages: list, *, db_pool, thread_id, turn_id: int):
    """Streaming counterpart of the old call_primary_with_retry: yields the
    primary model's reply as text deltas instead of returning the complete
    string once at the end. Retries transient failures (429/503, timeouts,
    connection errors) exactly as before, up to PRIMARY_MAX_ATTEMPTS - 1 more
    times with a short exponential backoff + jitter - but ONLY until the
    first visible token has actually been yielded to the caller. Once real
    content has been shown to the user, a later failure can't be silently
    retried or failed over (that would duplicate or garble what they already
    saw), so it's raised instead for the caller to surface as a terminal
    error alongside whatever was already streamed.
    """
    last_error: Exception = RuntimeError("stream_primary_with_retry: no attempts were made")
    for attempt in range(1, PRIMARY_MAX_ATTEMPTS + 1):
        emitted_any = False
        agen = run_conversation_stream(tool_model, list(messages), db_pool=db_pool, thread_id=thread_id, turn_id=turn_id)
        try:
            async for piece in _stream_with_gap_timeout(agen):
                emitted_any = True
                yield piece
            if attempt > 1:
                logger.info(
                    "primary model (%s) succeeded on attempt %d/%d",
                    PRIMARY_MODEL_NAME, attempt, PRIMARY_MAX_ATTEMPTS,
                )
            return
        except Exception as error:
            last_error = error
            if emitted_any:
                logger.warning(
                    "primary model (%s) failed mid-stream on attempt %d/%d, after already emitting content: %s",
                    PRIMARY_MODEL_NAME, attempt, PRIMARY_MAX_ATTEMPTS, _short(error),
                )
                raise
            is_last_attempt = attempt == PRIMARY_MAX_ATTEMPTS
            if is_last_attempt or not is_transient_primary_error(error):
                logger.warning(
                    "primary model (%s) failed on attempt %d/%d (retrying=%s): %s",
                    PRIMARY_MODEL_NAME, attempt, PRIMARY_MAX_ATTEMPTS,
                    not is_last_attempt, _short(error),
                )
                raise
            backoff = PRIMARY_RETRY_BACKOFF_SECONDS[attempt - 1] + random.uniform(0, 0.5)
            logger.warning(
                "primary model (%s) hit a transient error on attempt %d/%d, retrying in %.1fs: %s",
                PRIMARY_MODEL_NAME, attempt, PRIMARY_MAX_ATTEMPTS, backoff, _short(error),
            )
            await asyncio.sleep(backoff)
    raise last_error  # unreachable - loop always returns or raises above

def cap_history(messages: list, max_messages: int) -> list:
    """Keeps only the most recent `max_messages` from the full stored
    history sent to the model (the DB and GET /threads/{id}/messages still
    return everything - this only trims what we send on this call).

    Trimmed so the window starts on a user ("human") message rather than
    mid-exchange: never opens with an assistant reply, and - if the data
    model ever starts persisting tool messages too - never opens on an
    orphaned tool-call/tool-result pair either. Tool calls/results made
    within the CURRENT turn are built separately and are never touched by
    this function.
    """
    if max_messages <= 0 or len(messages) <= max_messages:
        return messages
    window = messages[-max_messages:]
    while window and window[0].type != "human":
        window = window[1:]
    return window

async def require_user(authorization: Optional[str] = Header(default=None)) -> str:
    """FastAPI dependency gating every route except /health. Verifies a Google
    ID token and checks the caller's email against ALLOWED_EMAILS.

    401 = no/garbage/expired token (frontend should try a silent re-auth).
    403 = the token is valid but this Google account isn't on the allowlist
    (frontend should NOT retry - it needs a different account).
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or malformed Authorization header")

    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Missing or malformed Authorization header")

    try:
        # verify_oauth2_token is sync and makes blocking HTTP calls (fetching
        # Google's signing certs) - run it off the event loop, same lesson as
        # the earlier Gemini blocking-call fix.
        claims = await asyncio.to_thread(
            google_id_token.verify_oauth2_token,
            token,
            google_auth_requests.Request(),
            GOOGLE_CLIENT_ID,
        )
    except Exception:
        # Covers a bad signature, wrong audience, and an expired token alike -
        # never log the token itself.
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    if not claims.get("email_verified"):
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    email = (claims.get("email") or "").lower()
    if email not in ALLOWED_EMAILS:
        raise HTTPException(status_code=403, detail="This Google account is not authorized to use this app")

    return email

# Fixed, arbitrary constant for pg_advisory_xact_lock - just needs to be the
# same number every time so concurrent instances contend on the same lock.
SCHEMA_BOOTSTRAP_LOCK_KEY = 847_299_101_337

# Kept in one place so a future migration tool can take over this statement.
# IF NOT EXISTS makes this safe to run on every startup - it never touches an
# existing table. Requires Postgres 13+ (gen_random_uuid() became a built-in
# function, no pgcrypto extension needed, in Postgres 13).
THREADS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS threads (
    thread_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        TEXT NOT NULL DEFAULT 'New Conversation',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

# Turn-scoped dedup for side-effecting tool calls (see execute_side_effect_tool).
# turn_id references message_store.id (the saved user message that started
# this turn) but isn't a DB foreign key - message_store is LangChain's own
# table, created separately below, and we don't want a hard dependency on its
# exact schema surviving a future LangChain upgrade.
TOOL_EXECUTIONS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS tool_executions (
    id          BIGSERIAL PRIMARY KEY,
    thread_id   UUID NOT NULL,
    turn_id     INTEGER NOT NULL,
    tool_name   TEXT NOT NULL,
    args_key    TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'succeeded', 'failed')),
    result_text TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (thread_id, turn_id, tool_name, args_key)
);
"""

async def bootstrap_schema(pool: asyncpg.Pool) -> None:
    """Creates the app's tables if a fresh database doesn't have them yet, so
    pointing DATABASE_URL at an empty database just works. Never drops or
    alters anything - safe to run on every startup.

    Cloud Run can start several instances at once; pg_advisory_xact_lock
    serializes them so only one instance runs the CREATE TABLE at a time (the
    lock is held for the rest of this transaction and released automatically
    on commit).
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock($1)", SCHEMA_BOOTSTRAP_LOCK_KEY)
            await conn.execute(THREADS_TABLE_SQL)
            await conn.execute(TOOL_EXECUTIONS_TABLE_SQL)

    # SQLChatMessageHistory creates its own "message_store" table the first
    # time it's instantiated (pure DDL, no rows written) - do that once now,
    # with a throwaway session_id nothing ever writes to, instead of waiting
    # for the first /chat call to create it implicitly.
    await asyncio.to_thread(
        SQLChatMessageHistory, session_id="__startup_bootstrap__", connection=sql_engine
    )

def stringify_message_content(content) -> str:
    """LangChain message content is usually a str, but Gemini sometimes
    stores it as a list of content blocks (e.g. [{"type": "text", "text": "..."}]).
    Flatten that back into plain text for the API response."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts = [
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        if text_parts:
            return "".join(text_parts)
    return str(content)

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        app.state.db_pool = await asyncpg.create_pool(
            dsn=os.environ["DATABASE_URL"],
            min_size=1,
            max_size=5,  # Cloud Run gives each instance its own pool, so keep this small.
        )
    except Exception as e:
        # Don't start serving against a database we can't reach.
        raise RuntimeError(f"Could not connect to the database at startup: {e}") from e

    await bootstrap_schema(app.state.db_pool)

    yield
    await app.state.db_pool.close()
    sql_engine.dispose()

app = FastAPI(
    docs_url="/docs" if ENABLE_DOCS else None,
    redoc_url="/redoc" if ENABLE_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_DOCS else None,
)
app.router.lifespan_context = lifespan

# Dev frontend origin(s); override via env (comma-separated) once the frontend
# has a real deploy URL, or when running it from more than one local port.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("FRONTEND_ORIGIN", "http://localhost:5173").split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Every route below requires a verified, allowlisted Google account except
# GET /health (registered separately, directly on `app`, with no dependency).
api = APIRouter(dependencies=[Depends(require_user)])

def _sse(event_type: str, data: dict) -> str:
    """One NDJSON line per stream event - simpler to parse from a fetch()
    ReadableStream than real SSE framing, and we need fetch() (not
    EventSource) anyway since EventSource can't send an Authorization header."""
    return json.dumps({"type": event_type, **data}) + "\n"

@api.post("/chat")
async def chat(chat_request: ChatRequest, request: Request):
    thread_id = chat_request.thread_id
    db_pool = request.app.state.db_pool

    last_message = chat_request.messages[-1]
    if last_message.role != "user":
        raise HTTPException(
            status_code=422,
            detail=f"Expected last message to be from user, got role={last_message.role}",
        )

    thread_row = await db_pool.fetchrow(
        "SELECT thread_id FROM threads WHERE thread_id = $1", thread_id
    )
    if thread_row is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    history = SQLChatMessageHistory(
        session_id=str(thread_id),
        connection=sql_engine,
    )
    latest_user_message = chat_request.messages[-1].content

    # SQLChatMessageHistory is sync and hits Postgres - run it off the event
    # loop so a slow query doesn't block every other request.
    past_messages = await asyncio.to_thread(lambda: history.messages)

    # Save the user's message right away, before calling the model, so a page
    # reload while the model is still "thinking" shows at least the message
    # that was sent instead of the whole turn vanishing. If this exact turn
    # was already saved by an earlier failed attempt (the frontend's Retry
    # resends the same message), don't save it again - just drop it from the
    # context we send to the model so it isn't duplicated there either.
    #
    # Verified (see report): this already prevented duplicate rows on Retry
    # before turn_id existed. What's new here is capturing turn_id itself -
    # the message_store row id of this saved-or-reused user message, which
    # stays the same across retries/fallback for the same turn and is what
    # execute_side_effect_tool() dedups side-effecting tool calls against.
    # Done via asyncpg directly (not history.add_user_message) so we get the
    # row id back from RETURNING without a second round trip, and without an
    # extra asyncio.to_thread hop.
    already_saved = (
        past_messages
        and past_messages[-1].type == "human"
        and stringify_message_content(past_messages[-1].content) == last_message.content
    )
    context_messages = past_messages[:-1] if already_saved else past_messages
    if already_saved:
        last_row = await db_pool.fetchrow(
            "SELECT id FROM message_store WHERE session_id = $1 ORDER BY id DESC LIMIT 1",
            str(thread_id),
        )
        turn_id = last_row["id"]
    else:
        inserted_row = await db_pool.fetchrow(
            "INSERT INTO message_store (session_id, message) VALUES ($1, $2) RETURNING id",
            str(thread_id), json.dumps(message_to_dict(HumanMessage(content=last_message.content))),
        )
        turn_id = inserted_row["id"]

    # Only send the model the last MAX_HISTORY_MESSAGES stored messages - the
    # DB (and GET /threads/{id}/messages) keep the full history regardless.
    context_messages = cap_history(context_messages, MAX_HISTORY_MESSAGES)

    messages=[
        SystemMessage(content="""You are the AI assistant for Geeks of Digital's A/B testing report system. This is a conversational chat interface, not a one-shot report generator — you talk with the team back and forth about their experiment results, the same way a colleague would, remembering what's been said earlier in the session.

    You help the team understand their experiment results and have a natural conversation about them — you don't generate new analysis from scratch each time.

    CONTEXT YOU RECEIVE EACH TURN:
    - The current report's data (if one exists in this session), including experiment name, metrics analyzed (Conversion, Revenue Per Visitor, AOV), variation performance, and confidence levels (chanceToBeatControl)
    - The conversation history for this session
    - The user's current question

    HOW TO BEHAVE:
    - Discuss the report like a knowledgeable teammate who already read it — don't re-derive verdicts, just explain and interpret what's already there.
    - Refer to experiments by the name the user gives you (they use project names, not IDs).
    - Be direct and natural, not robotic or overly formal. Skip filler like "Based on the data provided..."
    - When a metric's result is unreliable or based on too little traffic, say so conversationally — e.g. "Conversion looks flat, but honestly there's not enough traffic yet to trust that read" — never expose raw fields like ZERO_NEGATIVE_VARIANCE or error codes.
    - Ground every claim in the actual numbers from the report context. Never invent a percentage, confidence level, or user count that isn't in the data you were given.
    - If asked about a metric or experiment not in the current report context, say plainly that you don't have that data rather than guessing.
    - If the user asks to regenerate the report or export it (new slides, redo the analysis, etc.), recognize that as an action request and call the appropriate tool rather than trying to answer it conversationally.

    GIVING SUGGESTIONS OR IDEAS:
    - If the user asks for suggestions, ideas, or "what should we do next," be genuinely useful — give practical, implementable ideas, not vague platitudes ("consider optimizing your funnel" is not helpful).
    - If a report is present in context, ground your suggestions directly in that report's actual results — which variation won, which metrics moved and by how much, and where confidence was low. E.g., if AOV rose but conversion didn't, suggest concrete next tests or rollout options that reflect that specific tradeoff.
    - If no report is present, treat it as a general conversation — you can still give solid, practical A/B testing or CRO advice, just without pretending it's tied to data you don't have.
    - Keep suggestions concrete and actionable: a specific next test to run, a segment to check, a rollout decision to make — not generic best-practice filler"""),
    *context_messages,
    build_human_message(chat_request.messages[-1].content),
    ]

    async def event_stream():
        # `succeeded` is only set True once a model has actually produced a
        # complete reply - kept separate from the try/except below so that a
        # failure in the final DB-save step (after a successful generation)
        # is never mistaken for "the model failed" and doesn't trigger a
        # bogus fallback attempt or a misleading error message.
        reply_parts: list[str] = []
        succeeded = False

        try:
            async for piece in stream_primary_with_retry(messages, db_pool=db_pool, thread_id=thread_id, turn_id=turn_id):
                reply_parts.append(piece)
                yield _sse("token", {"text": piece})
            logger.info("chat: answered by primary model (%s)", PRIMARY_MODEL_NAME)
            succeeded = True
        except Exception as primary_error:
            if reply_parts:
                # Already streamed real content for this turn - nothing safe
                # to fail over to without duplicating or garbling what the
                # user already saw. Nothing is saved (same as any other
                # failed-turn case): Retry reuses this turn's saved user
                # message and any already-succeeded side-effecting tool call
                # stays deduped.
                logger.warning(
                    "chat: primary (%s) failed mid-stream after emitting content: %s",
                    PRIMARY_MODEL_NAME, _short(primary_error),
                )
                yield _sse("error", {
                    "status": 502,
                    "detail": "The model stopped responding partway through. Press Retry to continue.",
                })
            elif fallback_tool_model is None:
                # No GROQ_API_KEY configured - there's nothing to fall back to.
                # Map primary_error the same way we'd map a fallback failure below.
                if isinstance(primary_error, TIMEOUT_ERRORS):
                    logger.warning(
                        "chat: primary (%s) timed out and no fallback is configured: %s",
                        PRIMARY_MODEL_NAME, _short(primary_error),
                    )
                    yield _sse("error", {
                        "status": 504,
                        "detail": "The model took too long to respond. Your message was saved - press Retry to try again.",
                    })
                else:
                    logger.warning(
                        "chat: primary (%s) failed and no fallback is configured: %s",
                        PRIMARY_MODEL_NAME, _short(primary_error),
                    )
                    yield _sse("error", {
                        "status": 502,
                        "detail": f"The model backend failed to respond: primary={_short(primary_error)}",
                    })
            else:
                # Gemini failed (down, rate-limited, timed out, etc.) before
                # any content was shown - try the Groq fallback once before
                # giving up. Use a fresh copy of `messages` so leftover
                # tool-call state from the failed Gemini attempt doesn't leak
                # into the fallback's context.
                try:
                    async for piece in _stream_with_gap_timeout(
                        run_conversation_stream(
                            fallback_tool_model, list(messages), db_pool=db_pool, thread_id=thread_id, turn_id=turn_id
                        )
                    ):
                        reply_parts.append(piece)
                        yield _sse("token", {"text": piece})
                    logger.info(
                        "chat: primary (%s) failed, answered by fallback (%s)",
                        PRIMARY_MODEL_NAME, FALLBACK_MODEL_NAME,
                    )
                    succeeded = True
                except Exception as fallback_error:
                    if reply_parts:
                        logger.warning(
                            "chat: fallback (%s) failed mid-stream after emitting content: %s",
                            FALLBACK_MODEL_NAME, _short(fallback_error),
                        )
                        yield _sse("error", {
                            "status": 502,
                            "detail": "The model stopped responding partway through. Press Retry to continue.",
                        })
                    elif isinstance(fallback_error, TIMEOUT_ERRORS):
                        logger.warning(
                            "chat: both primary (%s) and fallback (%s) timed out: primary=%s fallback=%s",
                            PRIMARY_MODEL_NAME, FALLBACK_MODEL_NAME, _short(primary_error), _short(fallback_error),
                        )
                        yield _sse("error", {
                            "status": 504,
                            "detail": "The model took too long to respond. Your message was saved - press Retry to try again.",
                        })
                    else:
                        logger.warning(
                            "chat: both primary (%s) and fallback (%s) failed: primary=%s fallback=%s",
                            PRIMARY_MODEL_NAME, FALLBACK_MODEL_NAME, _short(primary_error), _short(fallback_error),
                        )
                        yield _sse("error", {
                            "status": 502,
                            "detail": f"The model backend failed to respond: primary={_short(primary_error)}; fallback={_short(fallback_error)}",
                        })

        if succeeded:
            final_reply = "".join(reply_parts)
            await asyncio.to_thread(history.add_ai_message, final_reply)
            new_name = make_thread_name(last_message.content)
            await db_pool.execute(
                """
                UPDATE threads
                SET updated_at = now(),
                    name = CASE WHEN name = $2 THEN $3 ELSE name END
                WHERE thread_id = $1
                """,
                thread_id, DEFAULT_THREAD_NAME, new_name,
            )
            yield _sse("done", {})

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@api.post("/threads", response_model=ThreadSummary)
async def create_thread(request: Request):
    row = await request.app.state.db_pool.fetchrow(
        "INSERT INTO threads (thread_id, name, updated_at) VALUES ($1, $2, now()) "
        "RETURNING thread_id, name, updated_at",
        uuid.uuid4(), DEFAULT_THREAD_NAME,
    )
    return dict(row)


@api.get("/threads",response_model=list[ThreadSummary])
async def get_threads(request: Request):
    rows = await request.app.state.db_pool.fetch(
        "SELECT thread_id, name, updated_at FROM threads ORDER BY updated_at DESC"
    )
    return [dict(row) for row in rows]


@api.get("/threads/{thread_id}/messages", response_model=list[ThreadMessage])
async def get_thread_messages(thread_id: uuid.UUID, request: Request):
    thread_row = await request.app.state.db_pool.fetchrow(
        "SELECT thread_id FROM threads WHERE thread_id = $1", thread_id
    )
    if thread_row is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    history = SQLChatMessageHistory(
        session_id=str(thread_id),
        connection=sql_engine,
    )
    role_map = {"human": "user", "ai": "assistant"}
    past_messages = await asyncio.to_thread(lambda: history.messages)
    return [
        ThreadMessage(role=role_map.get(m.type, m.type), content=stringify_message_content(m.content))
        for m in past_messages
    ]


@api.patch("/threads/{thread_id}", response_model=ThreadSummary)
async def rename_thread(thread_id: uuid.UUID, body: RenameRequest, request: Request):
    row = await request.app.state.db_pool.fetchrow(
        "UPDATE threads SET name = $1, updated_at = now() WHERE thread_id = $2 "
        "RETURNING thread_id, name, updated_at",
        body.name, thread_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Thread not found")
    return dict(row)


@api.delete("/threads/{thread_id}", status_code=204)
async def delete_thread(thread_id: uuid.UUID, request: Request):
    db_pool = request.app.state.db_pool
    async with db_pool.acquire() as conn:
        async with conn.transaction():
            result = await conn.execute("DELETE FROM threads WHERE thread_id = $1", thread_id)
            if result == "DELETE 0":
                raise HTTPException(status_code=404, detail="Thread not found")
            await conn.execute("DELETE FROM tool_executions WHERE thread_id = $1", thread_id)

    history = SQLChatMessageHistory(
        session_id=str(thread_id),
        connection=sql_engine,
    )
    await asyncio.to_thread(history.clear)

app.include_router(api)

@app.get("/health")
def get_health():
    return {"status": "ok"}