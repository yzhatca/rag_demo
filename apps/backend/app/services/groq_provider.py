"""Groq-backed runtime LLM provider and model-routing helpers."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Callable

from apps.backend.app.core.errors import AiFriendlyRuntimeError, build_error_envelope
from apps.backend.app.interfaces.providers import LLMProvider
from apps.backend.app.models.domain import (
    ProviderReadiness,
    QueryRoute,
    ReasoningCostMode,
    RuntimeLlmTask,
    RuntimeModelSelection,
)

DEFAULT_GROQ_REASONING_MODEL = "openai/gpt-oss-120b"
DEFAULT_GROQ_REASONING_MODEL_COST_OPTIMIZED = "meta-llama/llama-4-scout-17b-16e-instruct"
DEFAULT_GROQ_SYNTHESIS_MODEL = "llama-3.1-8b-instant"
DEFAULT_GROQ_SELECTION_POLICY = "task_complexity_plus_cost_mode"
DEFAULT_GROQ_TIMEOUT_SECONDS = 20.0

try:  # pragma: no cover - exercised through import-guard tests.
    from groq import Groq as _GroqClient  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - exercised through import-guard tests.
    _GroqClient = None  # type: ignore[assignment,misc]


GroqClientFactory = Callable[[str, float], Any]


@dataclass(slots=True)
class GroqLlmProvider(LLMProvider):
    """Call Groq for runtime synthesis and bounded reasoning."""

    api_key: str
    reasoning_model_default: str = DEFAULT_GROQ_REASONING_MODEL
    reasoning_model_cost_optimized: str = DEFAULT_GROQ_REASONING_MODEL_COST_OPTIMIZED
    synthesis_model: str = DEFAULT_GROQ_SYNTHESIS_MODEL
    timeout_seconds: float = DEFAULT_GROQ_TIMEOUT_SECONDS
    selection_policy: str = DEFAULT_GROQ_SELECTION_POLICY
    client_factory: GroqClientFactory | None = None
    _client: Any | None = field(default=None, init=False, repr=False)

    @classmethod
    def from_env(
        cls,
        client_factory: GroqClientFactory | None = None,
    ) -> "GroqLlmProvider":
        """Build a Groq provider from product-runtime environment variables.

        Args:
            client_factory: Optional client factory used by tests.

        Returns:
            GroqLlmProvider: The configured provider instance.
        """

        return cls(
            api_key=os.getenv("GROQ_API_KEY", ""),
            reasoning_model_default=os.getenv(
                "GROQ_REASONING_MODEL_DEFAULT",
                DEFAULT_GROQ_REASONING_MODEL,
            ),
            reasoning_model_cost_optimized=os.getenv(
                "GROQ_REASONING_MODEL_COST_OPTIMIZED",
                DEFAULT_GROQ_REASONING_MODEL_COST_OPTIMIZED,
            ),
            synthesis_model=os.getenv(
                "GROQ_SYNTHESIS_MODEL",
                DEFAULT_GROQ_SYNTHESIS_MODEL,
            ),
            timeout_seconds=float(
                os.getenv("GROQ_TIMEOUT_SECONDS", str(DEFAULT_GROQ_TIMEOUT_SECONDS))
            ),
            client_factory=client_factory,
        )

    def select_model(
        self,
        route: QueryRoute,
        task: RuntimeLlmTask,
        cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD,
    ) -> RuntimeModelSelection:
        """Resolve the exact Groq model for one runtime task.

        Args:
            route: The routed query path requesting a model call.
            task: The runtime task category.
            cost_mode: The requested reasoning-cost mode.

        Returns:
            RuntimeModelSelection: The resolved provider and model selection.
        """

        if task == RuntimeLlmTask.SYNTHESIS:
            model_id = self.synthesis_model
            effective_cost_mode = ReasoningCostMode.STANDARD
        elif cost_mode == ReasoningCostMode.OPTIMIZED:
            model_id = self.reasoning_model_cost_optimized
            effective_cost_mode = ReasoningCostMode.OPTIMIZED
        else:
            model_id = self.reasoning_model_default
            effective_cost_mode = ReasoningCostMode.STANDARD
        return RuntimeModelSelection(
            provider_name="groq",
            model_id=model_id,
            task=task,
            route=route,
            cost_mode=effective_cost_mode,
            selection_policy=self.selection_policy,
        )

    def generate(
        self,
        prompt: str,
        route: QueryRoute,
        task: RuntimeLlmTask,
        cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD,
    ) -> str:
        """Generate a runtime completion through Groq.

        Args:
            prompt: The task prompt sent to the provider.
            route: The routed query path requesting the model call.
            task: The runtime task category.
            cost_mode: The requested reasoning-cost mode.

        Returns:
            str: The generated model text.

        Raises:
            AiFriendlyRuntimeError: Raised when configuration or provider calls fail.
        """

        self._validate_configuration(task=task)
        selection = self.select_model(route=route, task=task, cost_mode=cost_mode)
        client = self._get_client()
        try:
            completion = client.chat.completions.create(
                model=selection.model_id,
                temperature=0,
                messages=self._build_messages(prompt=prompt, task=task),
            )
        except Exception as error:  # pragma: no cover - exercised by targeted tests.
            raise self._map_provider_error(
                error=error,
                route=route,
                task=task,
                model_id=selection.model_id,
                stage="generate",
            ) from error
        content = self._extract_completion_text(completion=completion)
        if not content:
            raise AiFriendlyRuntimeError(
                envelope=build_error_envelope(
                    error_code="provider.invalid_response",
                    message="The Groq runtime provider returned an empty completion.",
                    cause="The provider response did not include usable message content.",
                    suggested_fix=(
                        "Inspect the Groq model response payload and retry the query."
                    ),
                    retryable=True,
                    context={
                        "provider": "groq",
                        "route": route.value,
                        "task": task.value,
                        "model_id": selection.model_id,
                    },
                )
            )
        return content

    def healthcheck(self, feature_enabled: bool = False) -> ProviderReadiness:
        """Report Groq readiness without leaking secret material.

        Args:
            feature_enabled: Whether the Groq runtime-answer feature flag is enabled.

        Returns:
            ProviderReadiness: The redacted provider-readiness report.
        """

        configuration_error = self._build_configuration_error()
        if configuration_error is not None:
            return ProviderReadiness(
                provider_name="groq",
                feature_enabled=feature_enabled,
                ready=False,
                auth_configured=bool(self.api_key),
                reachable=False,
                synthesis_model=self.synthesis_model,
                reasoning_model_default=self.reasoning_model_default,
                reasoning_model_cost_optimized=self.reasoning_model_cost_optimized,
                selection_policy=self.selection_policy,
                error=configuration_error.envelope,
            )
        try:
            models_payload = self._get_client().models.list()
        except Exception as error:  # pragma: no cover - exercised by targeted tests.
            readiness_error = self._map_provider_error(
                error=error,
                route=QueryRoute.DETERMINISTIC,
                task=RuntimeLlmTask.SYNTHESIS,
                model_id=self.synthesis_model,
                stage="healthcheck",
            )
            return ProviderReadiness(
                provider_name="groq",
                feature_enabled=feature_enabled,
                ready=False,
                auth_configured=True,
                reachable=False,
                synthesis_model=self.synthesis_model,
                reasoning_model_default=self.reasoning_model_default,
                reasoning_model_cost_optimized=self.reasoning_model_cost_optimized,
                selection_policy=self.selection_policy,
                error=readiness_error.envelope,
            )

        available_model_ids = self._extract_model_ids(models_payload=models_payload)
        missing_models = sorted(
            model_id
            for model_id in {
                self.synthesis_model,
                self.reasoning_model_default,
                self.reasoning_model_cost_optimized,
            }
            if available_model_ids and model_id not in available_model_ids
        )
        if missing_models:
            return ProviderReadiness(
                provider_name="groq",
                feature_enabled=feature_enabled,
                ready=False,
                auth_configured=True,
                reachable=True,
                synthesis_model=self.synthesis_model,
                reasoning_model_default=self.reasoning_model_default,
                reasoning_model_cost_optimized=self.reasoning_model_cost_optimized,
                selection_policy=self.selection_policy,
                error=build_error_envelope(
                    error_code="provider.model_unavailable",
                    message="One or more configured Groq model ids are not available.",
                    cause="The runtime healthcheck could not find every configured model id.",
                    suggested_fix=(
                        "Update the GROQ_* model environment variables to active Groq "
                        "model ids."
                    ),
                    retryable=False,
                    context={
                        "provider": "groq",
                        "missing_models": missing_models,
                    },
                ),
            )
        return ProviderReadiness(
            provider_name="groq",
            feature_enabled=feature_enabled,
            ready=True,
            auth_configured=True,
            reachable=True,
            synthesis_model=self.synthesis_model,
            reasoning_model_default=self.reasoning_model_default,
            reasoning_model_cost_optimized=self.reasoning_model_cost_optimized,
            selection_policy=self.selection_policy,
        )

    def _get_client(self) -> Any:
        """Resolve or initialize the Groq SDK client.

        Returns:
            Any: The initialized Groq SDK client.

        Raises:
            AiFriendlyRuntimeError: Raised when the Groq SDK is unavailable.
        """

        if self._client is not None:
            return self._client
        if self.client_factory is not None:
            self._client = self.client_factory(self.api_key, self.timeout_seconds)
            return self._client
        if _GroqClient is None:
            raise AiFriendlyRuntimeError(
                envelope=build_error_envelope(
                    error_code="provider.sdk_unavailable",
                    message="The Groq Python SDK is not installed in the runtime environment.",
                    cause="The product runtime could not import the `groq` package.",
                    suggested_fix="Install the Groq Python SDK before enabling runtime answers.",
                    retryable=False,
                    context={"provider": "groq"},
                )
            )
        self._client = _GroqClient(
            api_key=self.api_key,
            max_retries=0,
            timeout=self.timeout_seconds,
        )
        return self._client

    def _validate_configuration(self, task: RuntimeLlmTask) -> None:
        """Raise when required Groq runtime configuration is missing.

        Args:
            task: The runtime task that requires configuration.

        Raises:
            AiFriendlyRuntimeError: Raised when env-backed configuration is incomplete.
        """

        configuration_error = self._build_configuration_error()
        if configuration_error is not None:
            raise configuration_error
        selection = self.select_model(
            route=QueryRoute.DETERMINISTIC,
            task=task,
            cost_mode=ReasoningCostMode.OPTIMIZED if task == RuntimeLlmTask.REASONING else ReasoningCostMode.STANDARD,
        )
        if not selection.model_id.strip():
            raise AiFriendlyRuntimeError(
                envelope=build_error_envelope(
                    error_code="provider.model_not_configured",
                    message="A required Groq model id is not configured.",
                    cause="The selected runtime task does not have a configured Groq model id.",
                    suggested_fix="Set the documented GROQ_* model environment variables.",
                    retryable=False,
                    context={"provider": "groq", "task": task.value},
                )
            )

    def _build_configuration_error(self) -> AiFriendlyRuntimeError | None:
        """Build a configuration error when required env state is missing.

        Returns:
            AiFriendlyRuntimeError | None: The configuration error, or ``None`` when valid.
        """

        missing_fields: list[str] = []
        if not self.api_key.strip():
            missing_fields.append("GROQ_API_KEY")
        if not self.reasoning_model_default.strip():
            missing_fields.append("GROQ_REASONING_MODEL_DEFAULT")
        if not self.reasoning_model_cost_optimized.strip():
            missing_fields.append("GROQ_REASONING_MODEL_COST_OPTIMIZED")
        if not self.synthesis_model.strip():
            missing_fields.append("GROQ_SYNTHESIS_MODEL")
        if not missing_fields:
            return None
        return AiFriendlyRuntimeError(
            envelope=build_error_envelope(
                error_code="provider.not_configured",
                message="The Groq runtime provider is not fully configured.",
                cause="One or more required Groq environment variables are missing.",
                suggested_fix="Set the documented GROQ_* runtime environment variables.",
                retryable=False,
                context={
                    "provider": "groq",
                    "missing_fields": missing_fields,
                    "auth_boundary": "product_service_env",
                },
            )
        )

    def _build_messages(self, prompt: str, task: RuntimeLlmTask) -> list[dict[str, str]]:
        """Construct a deterministic message set for Groq chat completions.

        Args:
            prompt: The caller-supplied task prompt.
            task: The runtime task category.

        Returns:
            list[dict[str, str]]: The chat-completions message payload.
        """

        if task == RuntimeLlmTask.SYNTHESIS:
            system_prompt = (
                "You are a grounded answer synthesizer. Use only the supplied evidence, "
                "do not invent facts, and keep the answer concise."
            )
        else:
            system_prompt = (
                "You are a bounded retrieval planner. Return short retrieval subquestions "
                "or a concise reasoning plan without claiming unsupported facts."
            )
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

    def _extract_completion_text(self, completion: Any) -> str:
        """Extract message content from a Groq chat-completions response.

        Args:
            completion: The raw Groq SDK response object.

        Returns:
            str: The normalized response text, or an empty string when absent.
        """

        choices = getattr(completion, "choices", None)
        if not isinstance(choices, list) or not choices:
            return ""
        message = getattr(choices[0], "message", None)
        content = getattr(message, "content", "")
        if isinstance(content, str):
            return content.strip()
        return str(content).strip()

    def _extract_model_ids(self, models_payload: Any) -> set[str]:
        """Extract model ids from a Groq models-list payload.

        Args:
            models_payload: The raw Groq SDK models payload.

        Returns:
            set[str]: Every discovered model id.
        """

        data = getattr(models_payload, "data", None)
        if not isinstance(data, list):
            return set()
        model_ids: set[str] = set()
        for item in data:
            model_id = getattr(item, "id", "")
            if isinstance(model_id, str) and model_id:
                model_ids.add(model_id)
        return model_ids

    def _map_provider_error(
        self,
        error: Exception,
        route: QueryRoute,
        task: RuntimeLlmTask,
        model_id: str,
        stage: str,
    ) -> AiFriendlyRuntimeError:
        """Map Groq-specific failures into the standard AI-friendly envelope.

        Args:
            error: The original provider exception.
            route: The routed query path that triggered the call.
            task: The runtime task category.
            model_id: The selected Groq model id.
            stage: The provider stage that failed.

        Returns:
            AiFriendlyRuntimeError: The wrapped AI-friendly provider failure.
        """

        context = {
            "provider": "groq",
            "route": route.value,
            "task": task.value,
            "model_id": model_id,
            "stage": stage,
            "auth_boundary": "product_service_env",
        }
        if self._matches_exception(error=error, class_name="AuthenticationError"):
            envelope = build_error_envelope(
                error_code="provider.authentication_failed",
                message="The Groq runtime provider rejected the configured credentials.",
                cause="Groq returned an authentication failure for the runtime request.",
                suggested_fix="Verify GROQ_API_KEY and the Groq project permissions.",
                retryable=False,
                context=context,
            )
        elif self._matches_exception(error=error, class_name="RateLimitError"):
            envelope = build_error_envelope(
                error_code="provider.rate_limited",
                message="The Groq runtime provider rate-limited the request.",
                cause="Groq returned a rate-limit response for the runtime request.",
                suggested_fix="Retry later or reduce concurrent Groq runtime traffic.",
                retryable=True,
                context=context,
            )
        elif self._matches_exception(error=error, class_name="APITimeoutError") or self._matches_exception(
            error=error,
            class_name="APIConnectionError",
        ):
            envelope = build_error_envelope(
                error_code="provider.timeout",
                message="The Groq runtime provider did not respond before the timeout.",
                cause=f"{error.__class__.__name__} interrupted the outbound Groq request.",
                suggested_fix="Retry the request and inspect Groq network reachability.",
                retryable=True,
                context=context,
            )
        else:
            envelope = build_error_envelope(
                error_code="provider.failed",
                message="The Groq runtime provider failed to complete the request.",
                cause=f"{error.__class__.__name__} interrupted the outbound Groq request.",
                suggested_fix="Inspect the Groq response, model id, and provider health before retrying.",
                retryable=True,
                context=context,
            )
        return AiFriendlyRuntimeError(envelope=envelope)

    def _matches_exception(self, error: Exception, class_name: str) -> bool:
        """Check whether an exception matches a Groq SDK error class by name.

        Args:
            error: The exception being inspected.
            class_name: The Groq SDK class name to match.

        Returns:
            bool: True when the exception class hierarchy contains the requested name.
        """

        return any(item.__name__ == class_name for item in type(error).__mro__)
