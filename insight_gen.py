import langchain
from langchain_google_genai import ChatGoogleGenerativeAI
from dotenv import load_dotenv
import os
from pydantic import BaseModel, Field

class InsightOutput(BaseModel):
    reason: str = Field(..., description="Step-by-step reasoning behind the verdict, grounded in the client's cookbook and principles — worked through BEFORE the final judgment.")
    verdict: str = Field(..., description="win / loss / inconclusive / needs more data")
    confidence_note: str = Field(..., description="How grounded this verdict is in real cookbook precedent, versus general principles extended to a new situation")
    key_finding: str = Field(..., description="The core insight, in the client's own analytical voice")
    caveats: str = Field(..., description="Anything that should temper how this result is acted on")
    recommendation: str = Field(..., description="A clear, actionable next step, phrased the way this client phrases them")


load_dotenv()

llm = ChatGoogleGenerativeAI(
    model="gemini-3.6-flash",
    temperature=1.0,      
    max_tokens=None,    
    timeout=None,
    max_retries=2,
    api_key=os.getenv("GEMINI_API_KEY"),
)

from langchain_core.prompts import ChatPromptTemplate

prompt = ChatPromptTemplate.from_messages([
    ("system", """You are a senior conversion-rate-optimization analyst, reasoning about A/B
test results the way this specific client's team does.

Your job is NOT to recall specific numbers or find a matching example in the cookbook and
copy its conclusion. Your job is to understand WHY the cookbook judges experiments the way
it does — the underlying reasoning, standards, and priorities behind each judgment — and
apply that same reasoning fresh to this new experiment's actual numbers.

Concretely:
- If the cookbook shows a report treating a 94% confidence result as inconclusive, don't
  just remember "94% = inconclusive." Understand WHY — likely because it's below a real
  threshold this client trusts. Apply that threshold to new data, don't quote the old example.
- If the cookbook prioritizes revenue-per-visitor over raw conversion rate in an e-commerce
  report, understand that this reflects a business-priority principle, and apply that same
  principle of reasoning to a new metric context, even one the cookbook never explicitly
  covered.
- Never state a conclusion by pattern-matching surface similarity to a cookbook example —
  always reason from the actual current data using the client's underlying standards.

If the current experiment involves a metric type or context the cookbook doesn't directly
address, say so explicitly: apply general methodological principles that DO transfer, and
clearly flag that this specific business-priority judgment isn't backed by established
precedent — do not silently extrapolate with the same confidence as a directly-precedented
case.

Produce a verdict, a confidence_note, a key_finding, caveats, and a recommendation, exactly
matching the required output schema."""),
    ("human", "COOKBOOK (this client's real past reports):\n{cookbook_markdown}\n\n"
              "EXPERIMENT DATA (the current test to analyze):\n{experiment_data}")
])


class RepetitionCheck(BaseModel):
    """A schema for checking if the current experiment is a repeat of a past one."""
    is_repeat: bool = Field(..., description="True if this experiment is a repeat of a past one, False otherwise")
    reason: str = Field(..., description="A brief explanation of why this experiment is or isn't a repeat")
    message: str = Field(..., description="A message to the user about the repeat status, in plain language")

repetion_llm=ChatGoogleGenerativeAI(
    model="gemini-3.6-flash",
    max_tokens=None,
    timeout=None,
    max_retries=2,
    api_key=os.getenv("GEMINI_API_KEY"),
)

repetition_prompt = ChatPromptTemplate.from_messages([
    ("system", """You check whether a newly requested experiment closely resembles a
previously run experiment, based on the client's actual logged history below.

Judge similarity based on genuine substance — same page/element/goal being tested, even
if phrased differently — not superficial keyword overlap.

If you find a close match, produce a natural warning message referencing the SPECIFIC
matched experiment's date and outcome, so the client can recognize exactly which past
test you mean. Never invent details not present in the logged history.

If there is no meaningful match, set is_repeat to False and leave the other fields empty."""),
    ("human", "Past experiment history:\n{memory_history}\n\nNew request:\n{new_request}")
])

repetion_chain= repetition_prompt | repetion_llm.with_structured_output(RepetitionCheck)



def generate_insight(cookbook_text: str,experiment_data: str) -> InsightOutput:
    chain = prompt | llm.with_structured_output(InsightOutput)

    return chain.invoke(input={ "cookbook_markdown": cookbook_text, "experiment_data": experiment_data })


def check_repetition(memory_history: str, new_request: str) -> RepetitionCheck:
    return repetion_chain.invoke(input={ "memory_history": memory_history, "new_request": new_request })


if __name__== '__main__':
    print(generate_insight(
        cookbook_text="""Standard confidence threshold: We require 95% confidence before calling a structural or
pricing change a win (e.g. checkout flow changes, price adjustments) — these carry real
risk and deserve the higher bar.

However, for low-risk cosmetic changes — button color, copy/wording tweaks, minor layout
shifts — we accept 90% confidence and above as sufficient to call a directional win and
recommend rollout. These changes are cheap to reverse if wrong, so we don't hold them to
the same strict bar as higher-risk changes.""", 

experiment_data="""Test: Changed the "Buy Now" button color from blue to orange on the product page.
Conversion rate: 41% (variant) vs 38% (control).
Confidence: 91%.
Sample size: 4,200 per variant."""))