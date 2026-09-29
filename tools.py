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
    Fetches and parses the results for a specific experiment.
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
            
        result = parse_experiment_result(response.json())
        return result
    
    except requests.exceptions.RequestException as e:
        raise HTTPException(status_code=500, detail=str(e))

@tool
def send_to_make(experiment_result: ExperimentResult):
    """
    Sends the experiment result to a Make.com webhook.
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
    result = get_experiment_details.invoke({"experiment_name": "Steam Mop US - Checkout Split Test"})
    send_to_make.invoke({"experiment_result": result})