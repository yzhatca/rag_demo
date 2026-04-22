"""Eval route definitions."""

from fastapi import APIRouter

from apps.backend.app.models.api import EvalRunResponse


router = APIRouter()


@router.get("/evals/runs/{run_id}", response_model=EvalRunResponse)
def get_eval_run(run_id: str) -> EvalRunResponse:
    """Return a starter eval run payload.

    Args:
        run_id: The identifier of the evaluation run.

    Returns:
        EvalRunResponse: Placeholder eval data for the current starter phase.
    """

    return EvalRunResponse(
        run_id=run_id,
        suite="golden-e2e",
        status="pending",
        summary="Eval pipeline scaffolding is in place; dataset execution is pending.",
    )

