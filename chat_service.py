from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
import groq
import os
import uuid
import asyncio
import requests
from datetime import datetime
from google.api_core.exceptions import DeadlineExceeded, RetryError
from langchain.messages import ToolMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableWithMessageHistory
from langchain_community.chat_message_histories import SQLChatMessageHistory
from sqlalchemy import create_engine
from pydantic import BaseModel
from typing import Optional
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from tools import get_experiment_details, send_to_make
import asyncpg
from contextlib import asynccontextmanager
load_dotenv()

DEFAULT_THREAD_NAME = "New Conversation"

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

class ChatResponse(BaseModel):
    reply: str

class ThreadSummary(BaseModel):
    thread_id: uuid.UUID
    name: str
    updated_at: datetime

class ThreadMessage(BaseModel):
    role: str
    content: str

class RenameRequest(BaseModel):
    name: str

# timeout/max_retries bound how long one /chat call can block on Gemini before
# we give up and report an error instead of hanging the request indefinitely.
model=ChatGoogleGenerativeAI(
    model="gemini-3.8-flash",
    api_key=os.getenv("GOOGLE_API_KEY"),
    timeout=60,
    max_retries=2,
)

# Fallback model: if Gemini is down or rate-limited, we retry the same turn
# against Groq's hosted gpt-oss-20b before giving up entirely.
fallback_model = ChatGroq(
    model="openai/gpt-oss-20b",
    api_key=os.getenv("GROQ_API_KEY"),
    timeout=60,
    max_retries=2,
)

all_tools = [get_experiment_details, send_to_make]
tool_model = model.bind_tools(all_tools)
fallback_tool_model = fallback_model.bind_tools(all_tools)

# Errors that mean "the model took too long" vs. any other upstream failure,
# so we can map them to 504 vs 502. Covers both Gemini's and Groq's own
# timeout/retry exception types.
TIMEOUT_ERRORS = (
    DeadlineExceeded,
    RetryError,
    TimeoutError,
    requests.exceptions.Timeout,
    groq.APITimeoutError,
)

def build_human_message(user_message: str) -> HumanMessage:
    return HumanMessage(content=user_message)

def make_thread_name(text: str, limit: int = 50) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "..."

async def run_conversation(bound_model, messages: list) -> str:
    """Runs the invoke -> tool-calls -> invoke loop against one bound model.
    Mutates `messages` in place (appends the model's responses and any tool
    results), same as before - callers that want to retry with a different
    model should pass a fresh copy of the message list."""
    max_rounds = 2
    response = await bound_model.ainvoke(messages)
    messages.append(response)

    for _ in range(max_rounds):
        if not response.tool_calls:
            break

        for tool_call in response.tool_calls:
            try:
                if tool_call["name"] == "get_experiment_details":
                    result = await asyncio.to_thread(get_experiment_details.invoke, tool_call["args"])
                elif tool_call["name"] == "send_to_make":
                    result = await asyncio.to_thread(send_to_make.invoke, tool_call["args"])
                else:
                    result = f"Unknown tool requested: {tool_call['name']}"
            except Exception as e:
                result = f"Tool execution failed: {e}"

            messages.append(ToolMessage(content=str(result), tool_call_id=tool_call["id"]))

        response = await bound_model.ainvoke(messages)

    # Don't return a turn that didn't actually produce a usable reply -
    # either the model returned nothing, or it still wants to call a tool
    # after we've run out of rounds.
    if not response.content or response.tool_calls:
        raise RuntimeError("Model did not return a final reply within the allowed tool-call rounds.")
    # Gemini sometimes returns content as a list of content blocks instead of
    # a plain string (see stringify_message_content) - flatten it here too,
    # so every caller of run_conversation always gets back a plain str.
    return stringify_message_content(response.content)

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
    app.state.db_pool = await asyncpg.create_pool(
        dsn=os.environ["DATABASE_URL"],
        min_size=1,
        max_size=5,  # Cloud Run gives each instance its own pool, so keep this small.
    )
    yield
    await app.state.db_pool.close()
    sql_engine.dispose()

app=FastAPI()
app.router.lifespan_context = lifespan

# Dev frontend origin; override via env once the frontend has a real deploy URL.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/chat", response_model=ChatResponse)
async def chat(chat_request: ChatRequest, request: Request):
    thread_id = chat_request.thread_id

    last_message = chat_request.messages[-1]
    if last_message.role != "user":
        raise HTTPException(
            status_code=422,
            detail=f"Expected last message to be from user, got role={last_message.role}",
        )

    thread_row = await request.app.state.db_pool.fetchrow(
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
    *past_messages,
    build_human_message(chat_request.messages[-1].content),
    ]

    try:
        final_reply = await run_conversation(tool_model, list(messages))
    except Exception as primary_error:
        # Gemini failed (down, rate-limited, timed out, etc.) - retry the
        # exact same turn against the Groq fallback before giving up. Use a
        # fresh copy of `messages` so leftover tool-call state from the
        # failed Gemini attempt doesn't leak into the fallback's context.
        try:
            final_reply = await run_conversation(fallback_tool_model, list(messages))
        except TIMEOUT_ERRORS as fallback_error:
            raise HTTPException(
                status_code=504,
                detail="The model took too long to respond. Nothing was saved - please try again.",
            ) from fallback_error
        except Exception as fallback_error:
            raise HTTPException(
                status_code=502,
                detail=f"The model backend failed to respond: primary={primary_error}; fallback={fallback_error}",
            ) from fallback_error

    await asyncio.to_thread(history.add_user_message, last_message.content)
    await asyncio.to_thread(history.add_ai_message, final_reply)

    new_name = make_thread_name(last_message.content)
    await request.app.state.db_pool.execute(
        """
        UPDATE threads
        SET updated_at = now(),
            name = CASE WHEN name = $2 THEN $3 ELSE name END
        WHERE thread_id = $1
        """,
        thread_id, DEFAULT_THREAD_NAME, new_name,
    )

    return ChatResponse(reply=final_reply)


@app.post("/threads", response_model=ThreadSummary)
async def create_thread(request: Request):
    row = await request.app.state.db_pool.fetchrow(
        "INSERT INTO threads (thread_id, name, updated_at) VALUES ($1, $2, now()) "
        "RETURNING thread_id, name, updated_at",
        uuid.uuid4(), DEFAULT_THREAD_NAME,
    )
    return dict(row)


@app.get("/threads",response_model=list[ThreadSummary])
async def get_threads(request: Request):
    rows = await request.app.state.db_pool.fetch(
        "SELECT thread_id, name, updated_at FROM threads ORDER BY updated_at DESC"
    )
    return [dict(row) for row in rows]


@app.get("/threads/{thread_id}/messages", response_model=list[ThreadMessage])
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


@app.patch("/threads/{thread_id}", response_model=ThreadSummary)
async def rename_thread(thread_id: uuid.UUID, body: RenameRequest, request: Request):
    row = await request.app.state.db_pool.fetchrow(
        "UPDATE threads SET name = $1, updated_at = now() WHERE thread_id = $2 "
        "RETURNING thread_id, name, updated_at",
        body.name, thread_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Thread not found")
    return dict(row)


@app.delete("/threads/{thread_id}", status_code=204)
async def delete_thread(thread_id: uuid.UUID, request: Request):
    result = await request.app.state.db_pool.execute(
        "DELETE FROM threads WHERE thread_id = $1", thread_id
    )
    if result == "DELETE 0":
        raise HTTPException(status_code=404, detail="Thread not found")

    history = SQLChatMessageHistory(
        session_id=str(thread_id),
        connection=sql_engine,
    )
    await asyncio.to_thread(history.clear)