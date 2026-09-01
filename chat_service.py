from fastapi import FastAPI, HTTPException
import requests
from dotenv import load_dotenv
import os
from pydantic import BaseModel
from growthbook_client import parse_experiment_result, ExperimentResult
load_dotenv()

_metric_name_cache = {}
_cache_loaded = False


class ExperimentSummary(BaseModel):
    id: str
    name: str
    status: str
    date_updated: str


app = FastAPI(title="Digital Marketing Automation Chat Service", version="1.0.0")


@app.get('/experiments', response_model=list[ExperimentSummary])
async def list_of_experiments():
    """
    Returns a filtered list of completed experiments, ready for the UI picker.
    """
    headers = {"Authorization": f"Bearer {os.getenv('GROWTHBOOK_API_KEY')}"}
    try:
        response = requests.get("https://api.growthbook.io/api/v1/experiments", headers=headers)
        response.raise_for_status()
        raw_experiments = response.json().get("experiments", [])

        filtered = [
            ExperimentSummary(
                id=exp["id"],
                name=exp["name"],
                status=exp["status"],
                date_updated=exp["dateUpdated"]
            )
            for exp in raw_experiments
            if exp.get("status") == "stopped" and not exp.get("archived", False)
        ]
        return filtered

    except requests.exceptions.RequestException as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get('/experiments/{experiment_id}')
async def get_experiment_details(experiment_id: str):
    """
    Fetches and parses the results for a specific experiment.
    """
    headers = {"Authorization": f"Bearer {os.getenv('GROWTHBOOK_API_KEY')}"}
    try:
        response = requests.get(
            f"https://api.growthbook.io/api/v1/experiments/{experiment_id}/results",
            headers=headers
        )
        response.raise_for_status()

        result = parse_experiment_result(response.json())
        return result

    except requests.exceptions.RequestException as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get('/metrics')
async def get_metrics():
    """
    Fetches the full metrics list from GrowthBook and caches it in memory,
    so it's only fetched once per server run rather than on every request.
    """
    global _cache_loaded

    if _cache_loaded:
        return _metric_name_cache

    headers = {"Authorization": f"Bearer {os.getenv('GROWTHBOOK_API_KEY')}"}
    response = requests.get(
        "https://api.growthbook.io/api/v1/fact-metrics",
        headers=headers,
        params={"limit": 50}
    )
    response.raise_for_status()

    for metric in response.json().get("factMetrics", []):
        _metric_name_cache[metric["id"]] = metric["name"]

    _cache_loaded = True
    return _metric_name_cache

@app.post("/webhook")
async def webhook_handler(request: ExperimentResult):
    payload=request.model_dump()
    try:
        send_data = requests.post(os.getenv('MAKE_WEBHOOK_URL'), json=payload, timeout=30)
        send_data.raise_for_status()
        if not send_data.text:
            raise HTTPException(status_code=502, detail="Make.com returned an empty response")
        return send_data.json()
    except requests.exceptions.RequestException as e:
        raise HTTPException(status_code=500, detail=str(e))