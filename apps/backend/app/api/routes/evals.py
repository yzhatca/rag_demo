"""Eval route definitions."""

from fastapi import APIRouter, Depends, HTTPException

from apps.backend.app.api.dependencies import get_eval_service
from apps.backend.app.evals.service import EvalService
from apps.backend.app.models.api import EvalRunDetailResponse, EvalRunListResponse, EvalRunSummaryModel


router = APIRouter()


@router.get("/evals/runs", response_model=EvalRunListResponse)
def list_eval_runs(eval_service: EvalService = Depends(get_eval_service)) -> EvalRunListResponse:
    """Return persisted eval runs for the read-only dashboard.

    Args:
        eval_service: The file-backed eval persistence service.

    Returns:
        EvalRunListResponse: Persisted eval-run summaries.
    """

    return EvalRunListResponse(
        runs=[EvalRunSummaryModel.from_domain(item) for item in eval_service.list_runs()]
    )


@router.get("/evals/runs/{run_id}", response_model=EvalRunDetailResponse)
def get_eval_run(
    run_id: str,
    eval_service: EvalService = Depends(get_eval_service),
) -> EvalRunDetailResponse:
    """Return one persisted eval run.

    Args:
        run_id: The identifier of the evaluation run.
        eval_service: The file-backed eval persistence service.

    Returns:
        EvalRunDetailResponse: The persisted eval-run detail payload.
    """

    try:
        return EvalRunDetailResponse.from_domain(eval_service.get_run(run_id=run_id))
    except KeyError as error:
        raise HTTPException(status_code=404, detail=f"Unknown eval run: {run_id}") from error
