"""Classifier: IRR events -> RMA stage, effect, mechanism, originating tool call, HIW
(dictionary §4; ROADMAP V4). Entry points: :func:`load_recording`, :func:`classify`."""

from nsr_study.classifier.classify import CLASSIFIER_VERSION, classify
from nsr_study.classifier.inputs import EpisodeInput, Snapshot, ToolCall, load_recording

__all__ = [
    "CLASSIFIER_VERSION",
    "EpisodeInput",
    "Snapshot",
    "ToolCall",
    "classify",
    "load_recording",
]
