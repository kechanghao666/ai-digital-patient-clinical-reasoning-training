from __future__ import annotations

from functools import cached_property

import httpx

from ..adapters import PatientAdapter, SimulatorPatientAdapter
from ..assessment_conditions import AssessmentConditionsStore
from .appeals import AppealStore
from .case_training import CaseTrainingStore
from .config import IntegrationSettings
from .embedding import BasisSemanticSearch, EmbeddingClient
from .ocr import OcrClient
from .rerank import RerankClient
from .feedback import FeedbackService, FeedbackStore
from .knowledge import KnowledgeStore
from .nexent_client import NexentClient, NexentError
from .patient_adapter import NexentPatientAdapter
from .score_reviews import ScoreReviewStore
from .turns import TurnStore


class IntegrationRuntime:
    """Lazily built integration objects, so importing the API never touches integration files."""

    def __init__(self, settings: IntegrationSettings | None = None, nexent_transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._transport = nexent_transport

    @cached_property
    def settings(self) -> IntegrationSettings:
        # Read once per process; changing the environment requires a restart.
        return self._settings or IntegrationSettings.from_env()

    @cached_property
    def turns(self) -> TurnStore:
        return TurnStore(self.settings.integration_db_path)

    @cached_property
    def knowledge(self) -> KnowledgeStore:
        return KnowledgeStore(self.settings.knowledge_dir)

    @cached_property
    def feedback_store(self) -> FeedbackStore:
        return FeedbackStore(self.settings.integration_db_path)

    @cached_property
    def case_training(self) -> CaseTrainingStore:
        # Per-version training windows live beside the other integration records, so a process
        # restart keeps a stopped version stopped without touching the case file itself.
        return CaseTrainingStore(self.settings.integration_db_path)

    @cached_property
    def score_reviews(self) -> ScoreReviewStore:
        return ScoreReviewStore(self.settings.integration_db_path)

    @cached_property
    def appeals(self) -> AppealStore:
        # Student score appeals live beside score reviews in the same integration
        # database: one store, one backup/restore surface, append-only on both sides.
        return AppealStore(self.settings.integration_db_path)

    @cached_property
    def assessment_conditions(self) -> AssessmentConditionsStore:
        # Frozen exam conditions (one row per training, never rewritten) share the same
        # integration database so one backup/restore covers them too.
        return AssessmentConditionsStore(self.settings.integration_db_path)

    @cached_property
    def basis_search(self) -> BasisSemanticSearch:
        # Process-level so the fixed teaching-basis library is embedded once and its vectors are
        # reused across queries; only the query text is embedded per search request.
        return BasisSemanticSearch(EmbeddingClient(self.settings))

    @cached_property
    def reranker(self) -> RerankClient:
        # Read-only rerank helper over the already-narrowed candidate list; stateless per call.
        return RerankClient(self.settings)

    @cached_property
    def ocr(self) -> OcrClient:
        # Read-only OCR helper; each call is independent and nothing extracted is ever persisted.
        return OcrClient(self.settings)

    @cached_property
    def feedback_service(self) -> FeedbackService:
        client = None
        if self.settings.uses_nexent and self._transport is not None:
            client = NexentClient(self.settings, self._transport)
        return FeedbackService(self.settings, self.turns, self.feedback_store, self.knowledge, client,
                               conditions=self.assessment_conditions)

    def patient_adapter(self) -> PatientAdapter:
        settings = self.settings
        if settings.mode == "spark":
            from .spark_direct import SparkPatientAdapter
            return SparkPatientAdapter(settings)
        if settings.mode == "simulator":
            return SimulatorPatientAdapter()
        if settings.mode == "nexent":
            return NexentPatientAdapter(settings, self.turns, NexentClient(settings, self._transport))
        raise NexentError("unavailable", "unsupported NEXENT_MODE")
