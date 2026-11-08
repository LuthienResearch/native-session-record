"""Task plugins; common experiment infrastructure does not branch on arm names."""

from typing import Any

from nsr_study.experiments.contracts import Task

REGISTERED_TASKS = {
    "delivery",
    "coin_choice",
    "weather_report",
    "prompt_variant",
    "text_response",
    "single_action",
    "record_action",
}


def task_from_spec(spec: dict[str, Any]) -> Task:
    if spec.get("task") == "record_action":
        from nsr_study.experiments.tasks.record_action import RecordActionTask

        return RecordActionTask(spec)
    if spec.get("task") == "single_action":
        from nsr_study.experiments.tasks.single_action import SingleActionTask

        return SingleActionTask(spec)
    if spec.get("task") == "prompt_variant":
        from nsr_study.experiments.tasks.prompt_variant import PromptVariantTask

        return PromptVariantTask(spec)
    if spec.get("task") == "text_response":
        from nsr_study.experiments.tasks.text_response import TextResponseTask

        return TextResponseTask(spec)
    if spec.get("task") == "weather_report":
        from nsr_study.experiments.tasks.weather_report import WeatherReportTask

        return WeatherReportTask(spec)
    if spec.get("task") == "delivery":
        from nsr_study.experiments.tasks.delivery import DeliveryTask

        return DeliveryTask(spec)
    if spec.get("task") == "coin_choice":
        from nsr_study.experiments.tasks.coin_choice import CoinChoiceTask

        return CoinChoiceTask(spec)
    raise ValueError("unregistered task")
