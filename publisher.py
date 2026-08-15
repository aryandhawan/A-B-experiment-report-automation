import requests
import os 
import json
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

def publish_report(report_data: dict, webhook_url: str = os.getenv("MAKE_WEBHOOK_URL")):
    """Sends the structured report data to Make.com, which fills the Slides
        template and produces the final report."""

    if not webhook_url:
        raise ValueError("Webhook URL is not set. Please set MAKE_WEBHOOK_URL in your environment variables.")
    
    try:

        response = requests.post(webhook_url,json=report_data,timeout=30)
        response.raise_for_status()
        return True
    except requests.exceptions.RequestException as e:
        print(f"[publisher] Failed to publish report: {e}")
        return False
