from langchain_google_genai import ChatGoogleGenerativeAI
import os
import requests
from langchain.messages import ToolMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableWithMessageHistory
from langchain_community.chat_message_histories import SQLChatMessageHistory
from pydantic import BaseModel
from typing import Optional
from fastapi import FastAPI, HTTPException
from dotenv import load_dotenv
from tools import get_experiment_details, send_to_make
load_dotenv()  

app=FastAPI()

class Message(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):   
    messages: list[Message]
    thread_id: str

model=ChatGoogleGenerativeAI(
    model="gemini-3.8-flash",
    api_key=os.getenv("GOOGLE_API_KEY"),
)

def build_human_message(user_message: str) -> HumanMessage:
    return HumanMessage(content=user_message)

@app.post("/chat")
async def chat(chat_request: ChatRequest):
    thread_id=chat_request.thread_id

    history = SQLChatMessageHistory(
        session_id=thread_id,
        connection="postgresql+psycopg://postgres:Aryan2006%@localhost/automation",
    )
    latest_user_message = chat_request.messages[-1].content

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
    *history.messages, 
    build_human_message(chat_request.messages[-1].content),
    ]

    all_tools=[get_experiment_details, send_to_make]

    tool_model=model.bind_tools(all_tools)

    max_rounds = 2
    response = tool_model.invoke(messages)  
    messages.append(response)

    for _ in range(max_rounds):
        if not response.tool_calls:
            break

        for tool_call in response.tool_calls:
            try:
                if tool_call["name"] == "get_experiment_details":
                    result = get_experiment_details.invoke(tool_call["args"])
                elif tool_call["name"] == "send_to_make":
                    result = send_to_make.invoke(tool_call["args"])
                else:
                    result = f"Unknown tool requested: {tool_call['name']}"
            except Exception as e:
                result = f"Tool execution failed: {e}"

            messages.append(ToolMessage(content=str(result), tool_call_id=tool_call["id"]))

        response = tool_model.invoke(messages)
    final_reply = response.content

    last_message = chat_request.messages[-1]
    if last_message.role != "user":
        raise ValueError(f"Expected last message to be from user, got role={last_message.role}")

    history.add_user_message(last_message.content)
    history.add_ai_message(final_reply)  

    return final_reply
