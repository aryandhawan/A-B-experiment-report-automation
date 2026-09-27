from pydantic import BaseModel
from typing import Optional

class VariationAnalysis(BaseModel):
    variation_name: str
    users: int
    mean: float
    percent_change: float
    chance_to_beat_control: float
    error_message: Optional[str] = None


class MetricResult(BaseModel):
    metric_id: str
    metric_name: Optional[str] = None  
    variations: list[VariationAnalysis]

class ExperimentResult(BaseModel):
    experiment_id: str
    experiment_name: str
    total_users: int
    metrics: list[MetricResult]

METRIC_NAME_LOOKUP = {
    "fact__2Ccd7i2UzBrkQ8QkiacEMm": "Conversion Rate",
    "fact__2CciFLm8Nbgvav1bHtekB5": "Revenue Per Visitor",
    "fact__2CeBy8RmAxEaCuZUoozgHd": "AOV",
    "fact__2CbwG43RNpEDJzAGDrci3c": "Page Views per User",
    "fact__2CbwG46LkFjx2WjxCSbNjB": "Sessions per User",
    "fact__2CbwG49R3CNm4Ry7n2uT5G": "Pages per Session",
    "fact__2CcCMM7P7mKeTCWmNV3Kn8": "Click on Checkout",
    "fact__2CcCrn4hDBd1mjCEcSKMgh": "purchase_complete",
    "fact__2CcKSwW5v65Sw7FEAwP1Dy": "order_complete_os",
    "fact__2CcXqMK6trtr92kta15TKN": "Reach to Payment Page",
    "fact__2CcZMdbkTEnghH74FMMiJv": "Purchase",
    "fact__2CcZfQwy7UkTNGsQUr41Nw": "SubscribedButtonClick",
    "fact__2CcakVRL6kbmrTZnJGCP2Z": "Checkout Page Views",
    "fact__2CciCiAjg8JwmBTHYeJrm4": "Buy Now Click",
    "fact__2CciCnFEAVNNFVqF1RSX5f": "Engagement Rate",
    "fact__2CciCp7rhz2rUEHuLZ8PQz": "Bounce Rate",
    "fact__2CdtstbQKjRkHAsLHn8XqC": "New Users",
    "fact__2CdtsvWMWvp5d3XxzeehZA": "Returning Users",
    "fact__2CdzbXNcTWmYBiuyDYjJit": "Checkout Completion Rate",
    "fact__2Ccd5jZiV2YeqJecP9BhiT": "Not Relevant Metric",
}



def parse_experiment_result(raw: dict) -> ExperimentResult:
    metrics_list = []

    for metric_raw in raw["result"]["results"][0]["metrics"]:
        variations_list = []
        for var_raw in metric_raw["variations"]:
            analysis = var_raw["analyses"][0]  
            variations_list.append(VariationAnalysis(
                variation_name=var_raw["variationName"],
                users=var_raw["users"],
                mean=analysis["mean"],
                percent_change=analysis["percentChange"],
                chance_to_beat_control=analysis["chanceToBeatControl"],
                error_message=analysis.get("errorMessage")
            ))

        metrics_list.append(MetricResult(
            metric_id=metric_raw["metricId"],
            metric_name=metric_raw.get("metricName") or METRIC_NAME_LOOKUP.get(metric_raw["metricId"], "Unknown Metric"),
            variations=variations_list
        ))

    return ExperimentResult(
        experiment_id=raw["experiment"]["id"],
        experiment_name=raw["experiment"]["name"],
        total_users=raw["result"]["results"][0]["totalUsers"],
        metrics=metrics_list
    )