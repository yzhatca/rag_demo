"""Tests for Groq runtime provider routing and failure handling."""

from __future__ import annotations

import unittest

from apps.backend.app.core.errors import AiFriendlyRuntimeError
from apps.backend.app.models.domain import QueryRoute, ReasoningCostMode, RuntimeLlmTask
from apps.backend.app.services.groq_provider import GroqLlmProvider


class AuthenticationError(Exception):
    """Fake Groq authentication error for envelope-mapping tests."""


class RateLimitError(Exception):
    """Fake Groq rate-limit error for envelope-mapping tests."""


class APITimeoutError(Exception):
    """Fake Groq timeout error for envelope-mapping tests."""


class FakeMessage:
    """Fake Groq message object."""

    def __init__(self, content: str) -> None:
        """Store the fake message content.

        Args:
            content: The message content returned by the fake provider.
        """

        self.content = content


class FakeChoice:
    """Fake Groq choice object."""

    def __init__(self, content: str) -> None:
        """Store the fake completion choice content.

        Args:
            content: The choice content returned by the fake provider.
        """

        self.message = FakeMessage(content)


class FakeCompletion:
    """Fake Groq chat-completion response object."""

    def __init__(self, content: str) -> None:
        """Store the fake chat-completion content.

        Args:
            content: The completion content returned by the fake provider.
        """

        self.choices = [FakeChoice(content)]


class FakeModelRecord:
    """Fake Groq models-list entry."""

    def __init__(self, model_id: str) -> None:
        """Store the fake model id.

        Args:
            model_id: The model id returned by the fake provider.
        """

        self.id = model_id


class FakeModelsPayload:
    """Fake Groq models-list payload."""

    def __init__(self, model_ids: list[str]) -> None:
        """Store the fake model ids.

        Args:
            model_ids: The model ids returned by the fake provider.
        """

        self.data = [FakeModelRecord(model_id) for model_id in model_ids]


class FakeGroqClient:
    """Fake Groq SDK client with controllable responses."""

    def __init__(
        self,
        completion_text: str = "runtime completion",
        completion_error: Exception | None = None,
        models_error: Exception | None = None,
        model_ids: list[str] | None = None,
    ) -> None:
        """Store fake Groq client behaviors.

        Args:
            completion_text: Text returned from chat completions.
            completion_error: Optional error raised by chat completions.
            models_error: Optional error raised by model listing.
            model_ids: Optional model ids returned by the fake provider.
        """

        self.completion_text = completion_text
        self.completion_error = completion_error
        self.models_error = models_error
        self.model_ids = model_ids or []
        self.chat = _FakeChatNamespace(owner=self)
        self.models = _FakeModelsNamespace(owner=self)


class _FakeChatNamespace:
    """Fake `chat` namespace for the Groq SDK."""

    def __init__(self, owner: FakeGroqClient) -> None:
        """Store the client owner.

        Args:
            owner: The fake client that owns this namespace.
        """

        self.completions = _FakeCompletionsNamespace(owner=owner)


class _FakeCompletionsNamespace:
    """Fake `chat.completions` namespace for the Groq SDK."""

    def __init__(self, owner: FakeGroqClient) -> None:
        """Store the client owner.

        Args:
            owner: The fake client that owns this namespace.
        """

        self.owner = owner

    def create(
        self,
        model: str,
        temperature: int,
        messages: list[dict[str, str]],
    ) -> FakeCompletion:
        """Return a fake Groq chat-completion response.

        Args:
            model: The selected model id.
            temperature: The configured temperature.
            messages: The prompt messages sent to the provider.

        Returns:
            FakeCompletion: The fake completion response.
        """

        _ = (model, temperature, messages)
        if self.owner.completion_error is not None:
            raise self.owner.completion_error
        return FakeCompletion(self.owner.completion_text)


class _FakeModelsNamespace:
    """Fake `models` namespace for the Groq SDK."""

    def __init__(self, owner: FakeGroqClient) -> None:
        """Store the client owner.

        Args:
            owner: The fake client that owns this namespace.
        """

        self.owner = owner

    def list(self) -> FakeModelsPayload:
        """Return a fake Groq models-list payload.

        Returns:
            FakeModelsPayload: The fake available-model list.
        """

        if self.owner.models_error is not None:
            raise self.owner.models_error
        return FakeModelsPayload(self.owner.model_ids)


class GroqProviderTests(unittest.TestCase):
    """Validate Groq runtime model routing and error normalization."""

    def build_provider(self, client: FakeGroqClient) -> GroqLlmProvider:
        """Build a provider around one fake Groq client.

        Args:
            client: The fake Groq client to wrap.

        Returns:
            GroqLlmProvider: The configured provider instance.
        """

        return GroqLlmProvider(
            api_key="test-key",
            client_factory=lambda api_key, timeout_seconds: client,
        )

    def test_model_selection_uses_documented_defaults(self) -> None:
        """Ensure synthesis and reasoning calls use the documented default model ids."""

        provider = self.build_provider(FakeGroqClient())
        synthesis_selection = provider.select_model(
            route=QueryRoute.DETERMINISTIC,
            task=RuntimeLlmTask.SYNTHESIS,
        )
        reasoning_selection = provider.select_model(
            route=QueryRoute.AGENTIC,
            task=RuntimeLlmTask.REASONING,
        )
        optimized_reasoning_selection = provider.select_model(
            route=QueryRoute.AGENTIC,
            task=RuntimeLlmTask.REASONING,
            cost_mode=ReasoningCostMode.OPTIMIZED,
        )
        self.assertEqual(synthesis_selection.model_id, "llama-3.1-8b-instant")
        self.assertEqual(reasoning_selection.model_id, "openai/gpt-oss-120b")
        self.assertEqual(
            optimized_reasoning_selection.model_id,
            "meta-llama/llama-4-scout-17b-16e-instruct",
        )

    def test_healthcheck_reports_readiness_without_secret_leakage(self) -> None:
        """Ensure healthcheck reports model readiness without exposing the API key."""

        client = FakeGroqClient(
            model_ids=[
                "llama-3.1-8b-instant",
                "openai/gpt-oss-120b",
                "meta-llama/llama-4-scout-17b-16e-instruct",
            ]
        )
        provider = self.build_provider(client)
        readiness = provider.healthcheck(feature_enabled=True)
        self.assertTrue(readiness.ready)
        self.assertTrue(readiness.reachable)
        self.assertIsNone(readiness.error)
        self.assertNotIn("test-key", str(readiness))

    def test_generate_maps_authentication_failures_to_ai_friendly_envelopes(self) -> None:
        """Ensure authentication failures are normalized into the shared error envelope."""

        provider = self.build_provider(FakeGroqClient(completion_error=AuthenticationError()))
        with self.assertRaises(AiFriendlyRuntimeError) as error_context:
            provider.generate(
                prompt="Answer the question.",
                route=QueryRoute.DETERMINISTIC,
                task=RuntimeLlmTask.SYNTHESIS,
            )
        self.assertEqual(
            error_context.exception.envelope.error_code,
            "provider.authentication_failed",
        )
        self.assertEqual(error_context.exception.envelope.context["provider"], "groq")

    def test_generate_maps_rate_limit_and_timeout_failures(self) -> None:
        """Ensure Groq rate-limit and timeout failures stay operator-friendly."""

        rate_limited_provider = self.build_provider(FakeGroqClient(completion_error=RateLimitError()))
        with self.assertRaises(AiFriendlyRuntimeError) as rate_limit_context:
            rate_limited_provider.generate(
                prompt="Plan the retrieval steps.",
                route=QueryRoute.AGENTIC,
                task=RuntimeLlmTask.REASONING,
            )
        self.assertEqual(rate_limit_context.exception.envelope.error_code, "provider.rate_limited")

        timeout_provider = self.build_provider(FakeGroqClient(completion_error=APITimeoutError()))
        with self.assertRaises(AiFriendlyRuntimeError) as timeout_context:
            timeout_provider.generate(
                prompt="Plan the retrieval steps.",
                route=QueryRoute.AGENTIC,
                task=RuntimeLlmTask.REASONING,
            )
        self.assertEqual(timeout_context.exception.envelope.error_code, "provider.timeout")


if __name__ == "__main__":
    unittest.main()
