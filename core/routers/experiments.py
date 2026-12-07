"""Admin: the teacher's hands-on experiments (spoken side: core/services/lesson_service.py).

Experiments are stored with the lessons (kind="experiment") and have no quiz. An experiment can
be made from an uploaded "Sparky Experiment" sheet by reading its sections directly
(core/services/experiment_sheets.py), so its steps are exactly the sheet's. Under /admin, so
every change needs the CSRF token (core/main.py).
"""

import logging
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from ..repositories.lesson_repository import LEVELS, LessonRepository, level_for_grade

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/experiments", tags=["experiments"])
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


def _repo() -> LessonRepository:
    from ..repositories.factory import RepositoryFactory

    return RepositoryFactory.create_production_repository().lessons


class ExperimentContent(BaseModel):
    hook: str = Field(default="", max_length=400)            # what the experiment is
    materials: List[str] = Field(default_factory=list, max_length=12)
    steps: List[str] = Field(default_factory=list, max_length=12)
    expect: str = Field(default="", max_length=400)          # what the learner should see
    safety: str = Field(default="", max_length=400)
    recap: str = Field(default="", max_length=400)           # why it works


class ExperimentBody(BaseModel):
    id: Optional[int] = None
    title: str = Field(min_length=1, max_length=80)
    topic: str = Field(default="", max_length=40)
    levels: List[str] = Field(default_factory=lambda: list(LEVELS))
    available: bool = False
    source_document_id: Optional[int] = None
    content: ExperimentContent


class FromSheetBody(BaseModel):
    document_id: int


class AvailableBody(BaseModel):
    available: bool


async def _experiment(repo: LessonRepository, experiment_id: int):
    item = await repo.get_lesson(experiment_id)
    if not item or item.get("kind") != "experiment":
        raise HTTPException(status_code=404, detail="Experiment not found")
    return item


@router.get("/view", response_class=HTMLResponse)
async def experiments_page(request: Request):
    return templates.TemplateResponse("experiments.html", {"request": request})


@router.get("")
async def list_experiments():
    from ..services.simple_rag_service import load_learner_grade

    repo = _repo()
    grade = load_learner_grade()
    return {
        "experiments": await repo.list_lessons(kind="experiment"),
        "documents": await repo.list_documents(),
        "grade": grade,
        "level": level_for_grade(grade),
        "levels": list(LEVELS),
    }


@router.post("")
async def save_experiment(body: ExperimentBody):
    item = body.model_dump()
    item["kind"] = "experiment"
    item["levels"] = [x for x in LEVELS if x in body.levels] or list(LEVELS)
    for key in ("steps", "materials"):
        item["content"][key] = [s.strip() for s in item["content"][key] if s.strip()]
    if not item["content"]["steps"]:
        raise HTTPException(status_code=400, detail="An experiment needs at least one step.")
    repo = _repo()
    if body.id:
        await _experiment(repo, body.id)
    experiment_id = await repo.save_lesson(item)
    return {"id": experiment_id, "experiment": await repo.get_lesson(experiment_id)}


@router.post("/from-sheet")
async def from_sheet(body: FromSheetBody):
    """An experiment read from an uploaded experiment sheet. Not saved: the teacher checks it first."""
    from ..services.experiment_sheets import parse_experiment_sheet

    repo = _repo()
    text = await repo.document_text(body.document_id)
    if not text.strip():
        raise HTTPException(status_code=404, detail="That document has no text.")
    item = parse_experiment_sheet(text, await repo.document_name(body.document_id))
    if not item:
        raise HTTPException(status_code=422, detail="That document isn't laid out like a Sparky experiment "
                                                    "sheet (it needs 'You need' and numbered 'Steps').")
    item["content"].pop("troubleshooting", None)
    return {**item, "levels": list(LEVELS), "source_document_id": body.document_id}


@router.post("/{experiment_id}/available")
async def set_available(experiment_id: int, body: AvailableBody):
    repo = _repo()
    await _experiment(repo, experiment_id)
    await repo.set_available(experiment_id, body.available)
    return {"id": experiment_id, "available": body.available}


@router.delete("/{experiment_id}")
async def delete_experiment(experiment_id: int):
    repo = _repo()
    await _experiment(repo, experiment_id)
    await repo.delete_lesson(experiment_id)
    return {"deleted": experiment_id}


@router.get("/results")
async def results():
    """Experiments learners started; one in detail comes from /admin/lessons/results/{id}."""
    return {"results": await _repo().list_results(kind="experiment")}
