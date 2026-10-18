from fastapi import FastAPI, HTTPException
import requests
from dotenv import load_dotenv
import os
from langchain.tools import tool
from pydantic import BaseModel
from growthbook_client import parse_experiment_result, ExperimentResult
load_dotenv()


@tool
def get_experiment_details(experiment_name: str) -> ExperimentResult:
    """
    Look up a specific A/B test experiment by name and return its full results —
    variation performance, metrics (Conversion, Revenue Per Visitor, AOV), and
    confidence levels.

    Call this whenever the user asks about a specific experiment's results, numbers,
    or performance, or asks to see/pull up/check an experiment by name.

    experiment_name must be the exact experiment name as it appears in GrowthBook —
    the user will typically copy-paste it directly from their dashboard. Do not
    guess, abbreviate, or partially match a name; pass it through exactly as given.

    """
    all_experiments = []
    offset = 0
    limit = 100
    headers = {"Authorization": f"Bearer {os.getenv('GROWTHBOOK_API_KEY')}"}

    try:
        while True:
            response = requests.get(
            "https://api.growthbook.io/api/v1/experiments",
            headers=headers,
            params={"limit": limit, "offset": offset}
            )
            response.raise_for_status()
            data = response.json()
            all_experiments.extend(data["experiments"])

            if not data.get("hasMore"):
                break
            offset = data["nextOffset"]

        if experiment_name in [exp["name"] for exp in all_experiments]:
            returned = [exp for exp in all_experiments if exp["name"] == experiment_name][0]

        response = requests.get(
                        f"https://api.growthbook.io/api/v1/experiments/{returned['id']}/results",
                        headers=headers
                    )
        response.raise_for_status()

        raw_result = response.json()
        result = parse_experiment_result(raw_result)
        return result
    
    except requests.exceptions.RequestException as e:
        raise HTTPException(status_code=500, detail=str(e))

class WebhookNotSentError(Exception):
    """The request definitely never reached Make (DNS/refused/connect-phase timeout) -
    safe to retry, nothing was delivered."""


class WebhookDeliveryUncertainError(Exception):
    """The request may have reached Make before we stopped waiting for a response
    (e.g. it timed out while we were reading the reply) - NOT safe to blindly retry."""


class WebhookFailedError(Exception):
    """Make received the request and returned an error response - safe to retry,
    the call definitely completed (with a failure)."""


@tool
def send_to_make(experiment_result: ExperimentResult):
    """
   Sends a fetched experiment's results to the Make.com automation, which generates
    a formatted report and exports it to Google Slides.

    Only call this when the user explicitly asks to generate, create, export, or
    build a report/slides/presentation for an experiment — not for a general
    question about the experiment's numbers. This tool requires an ExperimentResult
    that has already been fetched — do not call it before get_experiment_details has
    returned real data for the relevant experiment.
    
    """
    make_webhook_url = os.getenv("MAKE_WEBHOOK_URL")
    if not make_webhook_url:
        raise ValueError("MAKE_WEBHOOK_URL is not set in the environment variables.")

    payload={
        "experiment_id": experiment_result.experiment_id,
        "experiment_name": experiment_result.experiment_name,
        "total_users": experiment_result.total_users,
        "metrics": [
            metric.model_dump() for metric in experiment_result.metrics
        ]
    }

    try:
        response = requests.post(make_webhook_url, json=payload, timeout=(15, 15))
        response.raise_for_status()
        # Returned to the LLM as the tool result - gives it the experiment name
        # so it can confirm back to the user which file was created.
        return (
            f"The PPT report was created successfully and saved to your Google Drive "
            f"with the name '{experiment_result.experiment_name}'."
        )
    except requests.exceptions.ConnectTimeout as e:
        # Timed out during the TCP/TLS handshake - no bytes of our request
        # reached Make.
        raise WebhookNotSentError(f"Timed out connecting to Make.com: {e}") from e
    except requests.exceptions.ConnectionError as e:
        # DNS failure, connection refused, etc. - the request was never sent.
        raise WebhookNotSentError(f"Could not connect to Make.com: {e}") from e
    except requests.exceptions.ReadTimeout as e:
        # The connection was established and the request was sent, but no
        # response arrived in time - Make may have received and even
        # processed it; we just don't know.
        raise WebhookDeliveryUncertainError(
            f"Make.com did not respond within the timeout; delivery is unconfirmed: {e}"
        ) from e
    except requests.exceptions.HTTPError as e:
        # We got a real response, so the request definitely arrived - Make is
        # just reporting a failure.
        raise WebhookFailedError(f"Make.com returned an error response: {e}") from e
    except requests.exceptions.RequestException as e:
        # Any other transport-level failure (e.g. connection dropped mid-read).
        # We can't tell whether Make received the request, so be conservative
        # rather than assume it's safe to retry.
        raise WebhookDeliveryUncertainError(
            f"Unexpected error talking to Make.com; delivery is unconfirmed: {e}"
        ) from e

if __name__ == "__main__":
    result = get_experiment_details.invoke({"experiment_name": "FLS US: Flip Homepage Design As Ecommerce Page - 86ex6t6nj"})
    send_to_make.invoke({"experiment_result": result})