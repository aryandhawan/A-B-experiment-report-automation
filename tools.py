from fastapi import FastAPI, HTTPException
import requests
import json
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
        # DEBUG: dump the raw GrowthBook payload so we can see exactly what
        # it sends per metric (e.g. why some show as untracked/no data).
        # Remove once the metric-tracking issue is sorted out.
        print("=== DEBUG: raw GrowthBook /results response ===")
        print(json.dumps(raw_result, indent=2))
        print("=== END DEBUG ===")

        result = parse_experiment_result(raw_result)
        return result
    
    except requests.exceptions.RequestException as e:
        raise HTTPException(status_code=500, detail=str(e))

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
        response = requests.post(make_webhook_url, json=payload)
        response.raise_for_status()
        print(f"Successfully sent experiment result to Make.com: {response.status_code}")
    except requests.exceptions.RequestException as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    result = get_experiment_details.invoke({"experiment_name": "FLS US: Flip Homepage Design As Ecommerce Page - 86ex6t6nj"})
    send_to_make.invoke({"experiment_result": result})