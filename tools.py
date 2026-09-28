from fastapi import FastAPI, HTTPException
import requests
from dotenv import load_dotenv
import os
from pydantic import BaseModel
from growthbook_client import parse_experiment_result, ExperimentResult
load_dotenv()



async def get_experiment_details(experiment_name: str) -> ExperimentResult:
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

if __name__ == "__main__":
    import asyncio
    result = asyncio.run(get_experiment_details(experiment_name="Steam Mop US - Checkout Split Test"))
    print(result)