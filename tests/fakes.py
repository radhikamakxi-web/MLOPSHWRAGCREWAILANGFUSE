"""Explicit test doubles; these do not measure real model semantic quality."""
from math import sqrt

from app.embeddings import EmbeddingProvider
from app.llm import ABSTENTION_MESSAGE


class FixtureEmbedding(EmbeddingProvider):
    """Known corpus topics map to orthogonal directions for retrieval tests."""

    model_name = "fixture-topics-not-a-runtime-model"

    def embed_query(self, text):
        if not text or not text.strip():
            raise ValueError("Cannot embed empty text")
        text = text.lower()
        topics = ("mlflow", "registry", "serving", "pasta", "australia", "weather")
        values = [float(topic in text) for topic in topics]
        if not any(values):
            values.append(1.0)
        else:
            values.append(0.0)
        norm = sqrt(sum(value * value for value in values))
        return [value / norm for value in values] + [0.0] * (384 - len(values))

    def embed_texts(self, texts):
        if not texts:
            raise ValueError("Cannot embed empty list")
        return [self.embed_query(text) for text in texts]


class EvidenceLLM:
    """Record prompts and respond only for a specified evidence/question pair."""

    model_name = "offline-evidence-fixture"

    def __init__(self):
        self.calls = []

    def generate(self, system_prompt, user_prompt):
        self.calls.append((system_prompt, user_prompt))
        context, question = user_prompt.rsplit("Question: ", 1)
        if "what does mlflow tracking record?" in question.lower() and "MLflow Tracking records" in context:
            return "MLflow Tracking records parameters, metrics, and artifacts."
        return ABSTENTION_MESSAGE
