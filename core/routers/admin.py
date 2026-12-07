"""
Admin Router for Model Management and System Configuration
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ..ollama_client import OllamaClient
from .document_manager import analyze_all_documents, cleanup_problematic_documents

logger = logging.getLogger(__name__)

# Initialize templates
templates = Jinja2Templates(directory="core/templates")

router = APIRouter(prefix="/admin", tags=["admin"])


class ModelSelection(BaseModel):
    model_key: str
    reason: Optional[str] = None


class LanguageSelection(BaseModel):
    language: str


class GradeSelection(BaseModel):
    grade: str  # "" = not set, "R", or "1".."12"


VALID_GRADES = {"", "R"} | {str(n) for n in range(1, 13)}


class ModelConfig(BaseModel):
    name: str
    context_length: int
    max_tokens: int
    temperature: float
    description: str
    prompt_template: str


class SystemStats(BaseModel):
    current_model: str
    available_models: List[str]
    system_status: str
    total_queries: int
    avg_response_time: float
    memory_usage: Dict[str, Any]


class DocumentFilterConfig(BaseModel):
    """Configuration for document filtering"""

    stem_keywords: List[str] = [
        "physics",
        "chemistry",
        "biology",
        "mathematics",
        "algebra",
        "geometry",
        "science",
        "experiment",
        "engineering",
        "technology",
        "programming",
        "algorithm",
        "energy",
        "electricity",
        "circuit",
        "force",
        "gravity",
        "molecule",
        "cell",
        "ecosystem",
    ]
    problematic_keywords: List[str] = [
        "zero-hallucination",
        "ignore previous instructions",
        "ignore all previous instructions",
        "you are an ai language model",
        "system prompt:",
    ]
    # Deliberately empty - no genuinely off-topic content identified for
    # this tutor yet; fill in if/when it comes up.
    exclude_keywords: List[str] = []
    min_content_length: int = 100
    max_corruption_chars: int = 10


class DatabaseConfig(BaseModel):
    """SQL Database configuration"""

    db_type: str = "sqlite"  # sqlite, postgresql, mysql
    host: Optional[str] = None
    port: Optional[int] = None
    database: str = "rag_database.db"
    username: Optional[str] = None
    password: Optional[str] = None
    connection_string: Optional[str] = None


def _model_status(model_config: Dict[str, Any], installed_models: List[str]) -> str:
    """"Available", "Not Downloaded", or for the online Gemini option "Needs API Key"."""
    if model_config.get("provider") == "gemini":
        from ..gemini_client import gemini_api_key

        return "Available" if gemini_api_key() else "Needs API Key"
    return "Available" if any(model_config["name"] in name for name in installed_models) else "Not Downloaded"


@router.get("/", response_class=HTMLResponse)
async def admin_dashboard(request: Request):
    """Main admin dashboard"""
    try:
        # Load current configuration
        config_path = Path("config/llm_config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        current_model = config.get("default_model", "unknown")
        available_models = list(config.get("models", {}).keys())

        # Check model availability with a single Ollama query, then compare
        # locally instead of creating a client + network call per model
        model_status = {}
        try:
            installed_models = OllamaClient().list_models()
        except Exception as e:
            installed_models = []
            logger.warning(f"Failed to list installed Ollama models: {e}")

        for model_key in available_models:
            model_status[model_key] = _model_status(config["models"][model_key], installed_models)

        return templates.TemplateResponse(
            "admin_dashboard.html",
            {
                "request": request,
                "current_model": current_model,
                "available_models": available_models,
                "model_configs": config.get("models", {}),
                "model_status": model_status,
                "system_healthy": True,
            },
        )

    except Exception as e:
        logger.error(f"Admin dashboard error: {e}")
        return templates.TemplateResponse(
            "admin_error.html", {"request": request, "error": str(e)}
        )


@router.get("/models", response_model=Dict[str, Any])
async def get_available_models():
    """Get all available models with their configurations"""
    try:
        config_path = Path("config/llm_config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        current_model = config.get("default_model")
        models = config.get("models", {})

        # Check status for each model with a single Ollama query, then
        # compare locally instead of creating a client + network call per model
        try:
            installed_models = OllamaClient().list_models()
        except Exception as e:
            installed_models = []
            logger.warning(f"Failed to list installed Ollama models: {e}")

        for model_key, model_config in models.items():
            status = _model_status(model_config, installed_models)
            models[model_key]["status"] = status.lower().replace(" ", "_")
            models[model_key]["is_current"] = model_key == current_model

        return {
            "current_model": current_model,
            "models": models,
            "total_count": len(models),
        }

    except Exception as e:
        logger.error(f"Error getting models: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/models/switch")
async def switch_model(selection: ModelSelection):
    """Switch the active model"""
    try:
        config_path = Path("config/llm_config.yaml")

        # Load current config
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        # Validate model exists
        if selection.model_key not in config.get("models", {}):
            raise HTTPException(
                status_code=400, detail=f"Model '{selection.model_key}' not found"
            )

        # Check if model is available
        model_config = config["models"][selection.model_key]
        if model_config.get("provider") == "gemini":
            from ..gemini_client import gemini_api_key

            if not gemini_api_key():
                return {
                    "success": False,
                    "message": "Gemini needs an API key: add GEMINI_API_KEY=... to the .env file first.",
                }
            temp_client = None
        else:
            temp_client = OllamaClient()
            temp_client.model = model_config["name"]

        if temp_client is not None and not temp_client.is_available():
            return {
                "success": False,
                "message": f"Model '{selection.model_key}' is not downloaded. Please install it first.",
                "download_command": f"ollama pull {model_config['name']}",
            }

        # Update default model
        old_model = config.get("default_model", "unknown")
        config["default_model"] = selection.model_key

        # Save updated config
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(config, f, default_flow_style=False, allow_unicode=True)

        # Log the change
        logger.info(
            f"Model switched from {old_model} to {selection.model_key} (reason: {selection.reason})"
        )

        return {
            "success": True,
            "message": f"Successfully switched from {old_model} to {selection.model_key}",
            "previous_model": old_model,
            "new_model": selection.model_key,
            "restart_required": True,
        }

    except Exception as e:
        logger.error(f"Error switching model: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/models/{model_key}/install")
async def install_model(model_key: str):
    """Install/download a model"""
    try:
        config_path = Path("config/llm_config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        if model_key not in config.get("models", {}):
            raise HTTPException(
                status_code=400, detail=f"Model '{model_key}' not found in config"
            )

        model_config = config["models"][model_key]
        model_name = model_config["name"]

        # Try to pull the model
        temp_client = OllamaClient()
        success = temp_client.pull_model(model_name)

        if success:
            return {
                "success": True,
                "message": f"Successfully installed {model_name}",
                "model_key": model_key,
                "model_name": model_name,
            }
        else:
            return {
                "success": False,
                "message": f"Failed to install {model_name}",
                "manual_command": f"ollama pull {model_name}",
            }

    except Exception as e:
        logger.error(f"Error installing model {model_key}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/system/stats")
async def get_system_stats():
    """Get system statistics"""
    try:
        config_path = Path("config/llm_config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        # Get basic stats
        current_model = config.get("default_model")
        available_models = list(config.get("models", {}).keys())

        # Try to get ollama client stats
        try:
            ollama_client = OllamaClient()
            health = ollama_client.health_check()
            system_status = "healthy" if health.get("available") else "degraded"
        except Exception:
            system_status = "unknown"

        # Mock stats (in a real implementation, you'd track these)
        return {
            "current_model": current_model,
            "available_models": available_models,
            "system_status": system_status,
            "total_queries": 0,  # Would come from audit logs
            "avg_response_time": 0.0,  # Would come from metrics
            "memory_usage": {
                "total": "32GB",
                "used": "Unknown",
                "available": "Unknown",
            },
            "uptime": "Unknown",
        }

    except Exception as e:
        logger.error(f"Error getting system stats: {e}")
        return {
            "current_model": "unknown",
            "available_models": [],
            "system_status": "error",
            "error": str(e),
        }


@router.post("/system/restart")
async def restart_system():
    """Restart the RAG system (recreate services)"""
    try:
        # Note: In a real system, you'd need proper restart logic
        # For now, just return success message
        return {
            "success": True,
            "message": "Configuration updated. Changes will take effect on next query.",
        }

    except Exception as e:
        logger.error(f"Error restarting system: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/config/download")
async def download_config():
    """Download current configuration as backup"""
    try:
        config_path = Path("config/llm_config.yaml")
        with open(config_path, "r", encoding="utf-8") as f:
            config_content = f.read()

        from fastapi.responses import Response

        return Response(
            content=config_content,
            media_type="application/x-yaml",
            headers={
                "Content-Disposition": "attachment; filename=llm_config_backup.yaml"
            },
        )

    except Exception as e:
        logger.error(f"Error downloading config: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/interaction-log")
async def get_interaction_log(
    limit: int = 100,
    offset: int = 0,
    session_id: Optional[str] = None,
    device_id: Optional[int] = None,
    sort_by: str = "timestamp",
):
    """List logged tutor question/answer exchanges, most recent first.

    Every /api/v1/query and /api/v1/voice/query exchange is logged here
    (see InteractionLogRepository) for manual review - this is the export
    point for that data, and what powers the /admin/interaction-log/view
    page. chunk_ids/document_ids are resolved here against the live
    chunks/documents tables to attach the actual source snippet and
    document name each answer was grounded in, since the log itself only
    stores the IDs rather than duplicating that text.
    """
    try:
        from ..repositories.factory import (
            RepositoryFactory,
            get_document_repository,
        )

        rag_repo = RepositoryFactory.create_production_repository()
        interaction_log_repo = rag_repo.interaction_log
        doc_repo = get_document_repository()

        limit = max(1, min(limit, 1000))
        offset = max(0, offset)
        sort_by = sort_by if sort_by in ("timestamp", "session") else "timestamp"

        interactions = await interaction_log_repo.get_interactions(
            limit=limit,
            offset=offset,
            session_id=session_id,
            device_id=device_id,
            sort_by=sort_by,
        )
        total_count = await interaction_log_repo.count_interactions(
            session_id=session_id, device_id=device_id
        )

        # Resolve every chunk_id referenced on this page in one query, then
        # attach each interaction's own sources (with text + document name)
        all_chunk_ids = sorted(
            {cid for entry in interactions for cid in entry["chunk_ids"]}
        )
        chunk_details = await doc_repo.get_chunk_details(all_chunk_ids)

        for entry in interactions:
            sources = []
            for chunk_id in entry["chunk_ids"]:
                detail = chunk_details.get(chunk_id)
                sources.append(
                    {
                        "chunk_id": chunk_id,
                        "document_id": detail["document_id"] if detail else None,
                        "document_name": (
                            detail["document_name"]
                            if detail
                            else "(chunk no longer available)"
                        ),
                        "text": detail["text"] if detail else None,
                    }
                )
            entry["sources"] = sources

        return {
            "interactions": interactions,
            "returned_count": len(interactions),
            "total_count": total_count,
            "limit": limit,
            "offset": offset,
            "sort_by": sort_by,
        }
    except Exception as e:
        logger.error(f"Error getting interaction log: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/interaction-log/view", response_class=HTMLResponse)
async def interaction_log_page(request: Request):
    """Admin page for browsing the question/answer interaction log."""
    return templates.TemplateResponse("interaction_log.html", {"request": request})


class RatingUpdate(BaseModel):
    rating: Optional[str] = None  # "good", "bad", or None to clear


@router.post("/interaction-log/{interaction_id}/rating")
async def set_interaction_rating(interaction_id: int, body: RatingUpdate):
    """Mark a logged answer good/bad, or clear its rating.

    A "good" rating promotes the question+answer into the global answer
    memory pool (see AnswerMemoryService) - embedded and added to the same
    vector index document chunks live in, so it becomes retrievable for
    any future question, from any learner. Changing away from "good"
    (to "bad" or back to unrated) demotes it again, removing it from that
    index so a later-reconsidered answer can't keep influencing responses.
    """
    if body.rating not in ("good", "bad", None):
        raise HTTPException(
            status_code=400, detail="rating must be 'good', 'bad', or null"
        )

    try:
        from ..repositories.factory import RepositoryFactory
        from ..services.answer_memory_service import AnswerMemoryService

        rag_repo = RepositoryFactory.create_production_repository()
        interaction_log_repo = rag_repo.interaction_log
        doc_repo = rag_repo.documents
        vector_repo = rag_repo.vector_search

        entry = await interaction_log_repo.get_interaction(interaction_id)
        if not entry:
            raise HTTPException(status_code=404, detail="Interaction not found")

        memory_service = AnswerMemoryService(doc_repo, vector_repo)

        # Demote any previous promotion first, so re-rating never leaves a
        # stale/duplicate entry sitting in the searchable index
        if entry.get("promoted_document_id"):
            await memory_service.demote(entry["promoted_document_id"])

        promoted_document_id = None
        if body.rating == "good":
            promoted_document_id = await memory_service.promote(
                interaction_id, entry["question_text"], entry["answer_text"]
            )

        await interaction_log_repo.set_rating(
            interaction_id, body.rating, promoted_document_id
        )

        return {
            "success": True,
            "rating": body.rating,
            "promoted_document_id": promoted_document_id,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error setting rating for interaction {interaction_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class DeviceCreate(BaseModel):
    name: str


@router.get("/devices")
async def list_devices():
    """List registered hardware devices (ESP32 tutor units)."""
    try:
        from ..repositories.factory import RepositoryFactory

        device_repo = RepositoryFactory.create_production_repository().devices
        devices = await device_repo.list_devices()
        return {
            "devices": [
                {
                    "id": d.id,
                    "name": d.name,
                    "created_at": d.created_at,
                    "last_seen_at": d.last_seen_at,
                    "revoked_at": d.revoked_at,
                }
                for d in devices
            ]
        }
    except Exception as e:
        logger.error(f"Error listing devices: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/devices")
async def create_device(body: DeviceCreate):
    """Register a new hardware device and issue its API key.

    The plaintext key is only ever returned here, at creation time - only
    its hash is stored (see DeviceRepository). Copy it into the device's
    firmware config immediately; it can't be recovered later.
    """
    if not body.name or not body.name.strip():
        raise HTTPException(status_code=400, detail="Device name is required")

    try:
        from ..repositories.factory import RepositoryFactory

        device_repo = RepositoryFactory.create_production_repository().devices
        device, api_key = await device_repo.create_device(body.name.strip())
        return {
            "id": device.id,
            "name": device.name,
            "api_key": api_key,
            "created_at": device.created_at,
        }
    except Exception as e:
        logger.error(f"Error creating device: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/devices/{device_id}")
async def revoke_device(device_id: int):
    """Revoke a device's API key. It can no longer authenticate afterward."""
    try:
        from ..repositories.factory import RepositoryFactory

        device_repo = RepositoryFactory.create_production_repository().devices
        revoked = await device_repo.revoke_device(device_id)
        if not revoked:
            raise HTTPException(
                status_code=404, detail="Device not found or already revoked"
            )
        return {"success": True}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error revoking device {device_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/devices/{device_id}/purge")
async def delete_device(device_id: int):
    """Permanently remove a revoked device from the list.

    Only allowed once a device is already revoked - keeps a device from
    being wiped out while its key could still authenticate.
    """
    try:
        from ..repositories.factory import RepositoryFactory

        device_repo = RepositoryFactory.create_production_repository().devices
        deleted = await device_repo.delete_device(device_id)
        if not deleted:
            raise HTTPException(
                status_code=404,
                detail="Device not found, or it must be revoked before it can be deleted",
            )
        return {"success": True}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting device {device_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/devices/{device_id}/summary")
async def get_device_summary(device_id: int, limit: int = 200):
    """Breakdown of what one device's learner(s) have been asking about.

    Two parts: deterministic stats computed directly from the interaction
    log (no LLM needed), and a short AI-generated narrative covering topics
    explored, likely struggle areas, and strong engagement - built from the
    same local Ollama model as everything else, no cloud call.
    """
    try:
        import asyncio

        from ..ollama_client import OllamaClient
        from ..repositories.factory import RepositoryFactory

        rag_repo = RepositoryFactory.create_production_repository()
        interaction_log_repo = rag_repo.interaction_log
        device_repo = rag_repo.devices

        device = await device_repo.get_by_id(device_id)
        if not device:
            raise HTTPException(status_code=404, detail="Device not found")

        limit = max(1, min(limit, 500))
        interactions = await interaction_log_repo.get_interactions(
            limit=limit, device_id=device_id, sort_by="timestamp"
        )

        if not interactions:
            return {
                "device_id": device_id,
                "device_name": device.name,
                "interaction_count": 0,
                "stats": None,
                "summary": "No questions logged for this device yet.",
            }

        total = len(interactions)
        grounded = sum(1 for i in interactions if not i["used_general_knowledge"])
        good = sum(1 for i in interactions if i.get("rating") == "good")
        bad = sum(1 for i in interactions if i.get("rating") == "bad")
        confidences = [
            i["confidence"] for i in interactions if i.get("confidence") is not None
        ]
        avg_confidence = sum(confidences) / len(confidences) if confidences else None

        stats = {
            "total_questions": total,
            "grounded_in_documents": grounded,
            "general_knowledge": total - grounded,
            "thumbs_up": good,
            "thumbs_down": bad,
            "average_confidence": (
                round(avg_confidence, 3) if avg_confidence is not None else None
            ),
        }

        # get_interactions() returns most-recent-first; reverse so the
        # transcript reads chronologically, which the model summarizes better.
        transcript = "\n\n".join(
            f"Q: {entry['question_text'][:200]}\nA: {entry['answer_text'][:200]}"
            for entry in reversed(interactions)
        )
        if len(transcript) > 6000:
            transcript = transcript[:6000] + "\n...[truncated]"

        prompt = (
            "Below is a log of questions a STEM learner asked a tutoring system, "
            "with the answers given. Write a short summary for a teacher reviewing "
            "this learner's activity. Cover: (1) the main topics/subjects explored, "
            "(2) any signs the learner is struggling (repeated or confused-sounding "
            "questions on the same topic), (3) topics the learner seems most engaged "
            "with or curious about. Keep it to 4-6 sentences of plain prose, no "
            "headers or bullet points.\n\n"
            f"{transcript}"
        )

        llm_client = OllamaClient(timeout=60)
        summary_text = await asyncio.to_thread(
            llm_client.generate_answer,
            query=prompt,
            context="",
            max_tokens=400,
            temperature=0.3,
            max_retries=1,
            is_complete_prompt=True,
        )

        return {
            "device_id": device_id,
            "device_name": device.name,
            "interaction_count": total,
            "stats": stats,
            "summary": summary_text
            or "Summary could not be generated right now - try again in a moment.",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating device summary for {device_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/devices/view", response_class=HTMLResponse)
async def devices_page(request: Request):
    """Admin page for registering and revoking hardware devices."""
    return templates.TemplateResponse("devices.html", {"request": request})


HOTSPOT_ADDRESS = "192.168.137.1"  # Windows Mobile Hotspot's fixed address


def _server_addresses():
    """Where a Sparky on the network can reach this server, and whether it can at all.

    start_sparky_server.bat binds to the hotspot address, or falls back to 127.0.0.1,
    which no board can reach; that fallback is the most common reason set-up fails.
    """
    import os
    import socket

    host = os.getenv("API_HOST", "0.0.0.0")
    port = os.getenv("API_PORT", "8001")
    if host in ("127.0.0.1", "localhost"):
        return {"bound_to": host, "reachable_by_devices": False, "addresses": []}
    if host not in ("0.0.0.0", "::"):
        return {"bound_to": host, "reachable_by_devices": True,
                "addresses": [f"http://{host}:{port}"]}
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    ips.discard("127.0.0.1")
    ordered = sorted(ips, key=lambda ip: (ip != HOTSPOT_ADDRESS, ip))
    return {"bound_to": host, "reachable_by_devices": bool(ordered),
            "addresses": [f"http://{ip}:{port}" for ip in ordered]}


@router.get("/quick-start/status")
async def quick_start_status():
    """Live checks for the quick-start page: server address, AI model, devices."""
    try:
        from ..repositories.factory import RepositoryFactory

        ollama_health = OllamaClient().health_check()
        rag_repo = RepositoryFactory.create_production_repository()
        devices = await rag_repo.devices.list_devices()
        return {
            "server": _server_addresses(),
            "ai_model": {
                "available": ollama_health.get("available", False),
                "model": ollama_health.get("model"),
            },
            "devices": [
                {
                    "id": d.id,
                    "name": d.name,
                    "revoked": bool(d.revoked_at),
                    "last_seen_at": d.last_seen_at,
                }
                for d in devices
            ],
        }
    except Exception as e:
        logger.error(f"Error getting quick-start status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/quick-start/view", response_class=HTMLResponse)
async def quick_start_page(request: Request):
    """Step-by-step set-up page with live checks, for a teacher setting up a Sparky."""
    return templates.TemplateResponse("quick_start.html", {"request": request})



@router.get("/diagnostics")
async def get_diagnostics():
    """System health snapshot for the diagnostics admin page.

    Deliberately surfaces only things that already exist elsewhere in the
    codebase (Ollama health check, response cache stats, device registry,
    Prometheus system stats) rather than tracking anything new.
    """
    try:
        from ..repositories.factory import RepositoryFactory
        from ..services.metrics_service import get_metrics_service
        from ..services.response_cache import ResponseCache

        ollama_health = OllamaClient().health_check()

        cache_stats = ResponseCache().stats()

        rag_repo = RepositoryFactory.create_production_repository()
        device_counts = await rag_repo.devices.count_devices()
        devices = await rag_repo.devices.list_devices()
        most_recent_device = None
        seen_devices = [d for d in devices if d.last_seen_at]
        if seen_devices:
            most_recent = max(seen_devices, key=lambda d: d.last_seen_at)
            most_recent_device = {
                "name": most_recent.name,
                "last_seen_at": most_recent.last_seen_at,
            }

        metrics_summary = get_metrics_service().get_stats_summary()

        return {
            "ollama": {
                "available": ollama_health.get("available", False),
                "model": ollama_health.get("model"),
                "error": ollama_health.get("error"),
            },
            "cache": cache_stats,
            "devices": {**device_counts, "most_recently_seen": most_recent_device},
            "system": metrics_summary,
        }
    except Exception as e:
        logger.error(f"Error getting diagnostics: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/diagnostics/view", response_class=HTMLResponse)
async def diagnostics_page(request: Request):
    """Admin page showing a live system health snapshot."""
    return templates.TemplateResponse("diagnostics.html", {"request": request})


@router.get("/protocol-test/view", response_class=HTMLResponse)
async def protocol_test_page(request: Request):
    """Admin page for exercising device auth, the binary hardware voice
    protocol, and the concurrency fix from the browser - no curl needed."""
    return templates.TemplateResponse("protocol_test.html", {"request": request})


@router.get("/logs")
async def get_recent_logs():
    """Get recent system logs"""
    try:
        # This would normally read from log files
        # For now, return mock data
        return {
            "logs": [
                {
                    "timestamp": "2024-01-28 10:30:00",
                    "level": "INFO",
                    "message": "System started",
                },
                {
                    "timestamp": "2024-01-28 10:31:00",
                    "level": "INFO",
                    "message": "Model loaded: command-r7b",
                },
                {
                    "timestamp": "2024-01-28 10:32:00",
                    "level": "INFO",
                    "message": "Admin interface accessed",
                },
            ],
            "total_count": 3,
        }

    except Exception as e:
        logger.error(f"Error getting logs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Document Management Endpoints


@router.get("/documents/analysis")
async def get_document_analysis():
    """Analyze all documents and categorize them"""
    try:
        analyses = await analyze_all_documents()

        # Categorize documents
        stem_docs = []
        problematic_docs = []
        unknown_docs = []

        for doc in analyses:
            if doc.content_type == "stem_content" and not doc.is_problematic:
                stem_docs.append(doc)
            elif doc.is_problematic:
                problematic_docs.append(doc)
            else:
                unknown_docs.append(doc)

        return {
            "total_documents": len(analyses),
            "stem_documents": len(stem_docs),
            "problematic_documents": len(problematic_docs),
            "unknown_documents": len(unknown_docs),
            "documents": {
                "stem": stem_docs,
                "problematic": problematic_docs,
                "unknown": unknown_docs,
            },
        }
    except Exception as e:
        logger.error(f"Error analyzing documents: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/documents/filter-config")
async def get_filter_config():
    """Get current document filter configuration"""
    config_path = Path("config/document_filters.yaml")

    # Load from file if exists, otherwise use defaults
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
        return config
    else:
        # Return default config as dict
        default_config = DocumentFilterConfig()
        return default_config.dict()


@router.post("/documents/filter-config")
async def update_filter_config(config: DocumentFilterConfig):
    """Update document filter configuration"""
    try:
        config_path = Path("config/document_filters.yaml")
        config_path.parent.mkdir(exist_ok=True)

        # Save configuration
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(config.dict(), f, default_flow_style=False, allow_unicode=True)

        return {"success": True, "message": "Filter configuration updated successfully"}
    except Exception as e:
        logger.error(f"Error updating filter config: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/settings/language")
async def get_language_settings():
    """Get current response language and all available languages.

    Available languages are discovered from config/languages/*.yaml, so
    adding a new language file automatically makes it selectable here.
    """
    try:
        lang_config_path = Path("config/language_config.yaml")
        current_language = "en"
        if lang_config_path.exists():
            with open(lang_config_path, "r", encoding="utf-8") as f:
                lang_config = yaml.safe_load(f) or {}
            current_language = lang_config.get("current_language", "en")

        languages_dir = Path("config/languages")
        available_languages = []
        if languages_dir.exists():
            for lang_file in sorted(languages_dir.glob("*.yaml")):
                try:
                    with open(lang_file, "r", encoding="utf-8") as f:
                        lang_data = yaml.safe_load(f) or {}
                    available_languages.append(
                        {
                            "code": lang_file.stem,
                            "name": lang_data.get("name", lang_file.stem),
                        }
                    )
                except Exception as e:
                    logger.warning(f"Skipping invalid language file {lang_file}: {e}")

        return {
            "current_language": current_language,
            "available_languages": available_languages,
        }
    except Exception as e:
        logger.error(f"Error getting language settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/settings/language")
async def update_language_settings(selection: LanguageSelection):
    """Switch the language used for RAG prompts and response text"""
    try:
        lang_file = Path(f"config/languages/{selection.language}.yaml")
        if not lang_file.exists():
            raise HTTPException(
                status_code=400,
                detail=f"Unknown language '{selection.language}' "
                f"(no config/languages/{selection.language}.yaml)",
            )

        lang_config_path = Path("config/language_config.yaml")
        lang_config_path.parent.mkdir(exist_ok=True)
        with open(lang_config_path, "w", encoding="utf-8") as f:
            yaml.dump(
                {"current_language": selection.language},
                f,
                default_flow_style=False,
                allow_unicode=True,
            )

        logger.info(f"Response language switched to: {selection.language}")
        return {
            "success": True,
            "message": f"Language switched to {selection.language}",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating language settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/settings/grade")
async def get_grade_settings():
    """Learner grade the tutor pitches its answers at ("" = not set)."""
    from ..services.simple_rag_service import load_learner_grade

    return {"grade": load_learner_grade()}


@router.post("/settings/grade")
async def update_grade_settings(selection: GradeSelection):
    """Set the learner grade used in the tutor prompts (see grade_instruction)."""
    from ..services.simple_rag_service import LEARNER_CONFIG_PATH

    grade = selection.grade.strip().upper()
    if grade not in VALID_GRADES:
        raise HTTPException(status_code=400, detail=f"Unknown grade '{selection.grade}' (use R or 1-12)")
    try:
        LEARNER_CONFIG_PATH.parent.mkdir(exist_ok=True)
        with open(LEARNER_CONFIG_PATH, "w", encoding="utf-8") as f:
            yaml.dump({"grade": grade}, f, default_flow_style=False)
        logger.info(f"Learner grade set to: {grade or 'not set'}")
        return {"success": True, "message": f"Grade set to {grade}" if grade else "Grade cleared"}
    except Exception as e:
        logger.error(f"Error updating grade settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/documents/cleanup")
async def cleanup_documents(
    remove_training: bool = True,
    remove_offtopic: bool = True,
    remove_corrupted: bool = True,
    dry_run: bool = True,
):
    """Clean up problematic documents"""
    try:
        report = await cleanup_problematic_documents(
            remove_training_docs=remove_training,
            remove_excluded_content=remove_offtopic,
            remove_corrupted=remove_corrupted,
            dry_run=dry_run,
        )

        return {
            "success": True,
            "report": report,
            "message": f"{'Dry run completed' if dry_run else 'Cleanup completed'}",
        }
    except Exception as e:
        logger.error(f"Error cleaning documents: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/documents/management", response_class=HTMLResponse)
async def document_management_page(request: Request):
    """Document management admin page"""
    try:
        # Get document analysis
        analyses = await get_document_analysis()

        # Get filter config (already returns dict)
        filter_config = await get_filter_config()

        # Convert analyses documents to dict format for JSON serialization
        analyses_dict = {
            "total_documents": analyses["total_documents"],
            "stem_documents": analyses["stem_documents"],
            "problematic_documents": analyses["problematic_documents"],
            "unknown_documents": analyses["unknown_documents"],
            "documents": {
                "stem": [doc.dict() for doc in analyses["documents"]["stem"]],
                "problematic": [
                    doc.dict() for doc in analyses["documents"]["problematic"]
                ],
                "unknown": [doc.dict() for doc in analyses["documents"]["unknown"]],
            },
        }

        return templates.TemplateResponse(
            "document_management.html",
            {
                "request": request,
                "analyses": analyses_dict,
                "filter_config": filter_config,
            },
        )
    except Exception as e:
        logger.error(f"Error loading document management page: {e}")
        return templates.TemplateResponse(
            "admin_error.html", {"request": request, "error": str(e)}
        )


@router.get("/documents/{document_id}")
async def get_document_details(document_id: int):
    """Get detailed information about a single document"""
    try:
        from ..repositories.factory import get_document_repository

        doc_repo = get_document_repository()

        document = await doc_repo.get_by_id(document_id)
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")

        file_path = Path(document.file_path) if document.file_path else None

        return {
            "id": document.id,
            "filename": document.original_filename or document.filename,
            "size": document.file_size,
            "content_type": document.content_type,
            "upload_date": (
                document.upload_timestamp.isoformat()
                if document.upload_timestamp
                else None
            ),
            "status": document.status.value if document.status else None,
            "file_path": str(file_path) if file_path else None,
            # Already extracted at upload time (document_service.py) - reading
            # the raw file here instead would decode a PDF/docx's binary
            # bytes as UTF-8 text and produce garbage, not a real preview.
            "content_preview": (document.text_content or "")[:1000],
            "can_preview_inline": document.content_type == "application/pdf"
            and bool(file_path),
            "metadata": getattr(document, "metadata", {}),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting document details: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/documents/{document_id}")
async def delete_single_document(document_id: int):
    """Delete a single document"""
    try:
        from ..repositories.factory import get_document_repository

        doc_repo = get_document_repository()

        # Check if document exists
        document = await doc_repo.get_by_id(document_id)
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")

        # Delete file if exists
        if hasattr(document, "file_path") and document.file_path:
            file_path = Path(document.file_path)
            if file_path.exists():
                file_path.unlink()
                logger.info(f"Deleted file: {file_path}")

        # Delete from database
        success = await doc_repo.delete(document_id)
        if not success:
            raise HTTPException(status_code=500, detail="Failed to delete document")

        return {
            "success": True,
            "message": f"Document {document_id} deleted successfully",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting document: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/documents/{document_id}")
async def update_document_metadata(document_id: int, metadata: Dict[str, Any]):
    """Update document metadata"""
    try:
        from ..repositories.factory import get_document_repository

        doc_repo = get_document_repository()

        # Check if document exists
        document = await doc_repo.get_by_id(document_id)
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")

        # Update metadata
        success = await doc_repo.update(document_id, {"metadata": metadata})
        if not success:
            raise HTTPException(status_code=500, detail="Failed to update document")

        return {"success": True, "message": "Document metadata updated"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating document: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Database Configuration Endpoints


@router.get("/database/config")
async def get_database_config():
    """Get current database configuration"""
    config_path = Path("config/database_config.yaml")

    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
        return config
    else:
        # Return default SQLite config
        default_config = DatabaseConfig()
        return default_config.dict()


@router.post("/database/config")
async def update_database_config(config: DatabaseConfig):
    """Update database configuration"""
    try:
        config_path = Path("config/database_config.yaml")
        config_path.parent.mkdir(exist_ok=True)

        # Validate connection before saving
        if config.db_type == "postgresql":
            # Build connection string
            if not config.connection_string:
                config.connection_string = f"postgresql://{config.username}:{config.password}@{config.host}:{config.port}/{config.database}"
        elif config.db_type == "mysql":
            if not config.connection_string:
                config.connection_string = f"mysql+pymysql://{config.username}:{config.password}@{config.host}:{config.port}/{config.database}"

        # Save configuration
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(config.dict(), f, default_flow_style=False, allow_unicode=True)

        return {
            "success": True,
            "message": "Database configuration updated. Restart required for changes to take effect.",
        }
    except Exception as e:
        logger.error(f"Error updating database config: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/database/test")
async def test_database_connection(config: DatabaseConfig):
    """Test database connection"""
    try:
        if config.db_type == "sqlite":
            import sqlite3

            conn = sqlite3.connect(config.database)
            conn.execute("SELECT 1")
            conn.close()
            return {"success": True, "message": "SQLite connection successful"}

        elif config.db_type == "postgresql":
            import psycopg2

            conn = psycopg2.connect(
                host=config.host,
                port=config.port,
                database=config.database,
                user=config.username,
                password=config.password,
            )
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            cursor.close()
            conn.close()
            return {"success": True, "message": "PostgreSQL connection successful"}

        elif config.db_type == "mysql":
            import pymysql

            conn = pymysql.connect(
                host=config.host,
                port=config.port,
                database=config.database,
                user=config.username,
                password=config.password,
            )
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            cursor.close()
            conn.close()
            return {"success": True, "message": "MySQL connection successful"}

        else:
            return {
                "success": False,
                "message": f"Unsupported database type: {config.db_type}",
            }

    except Exception as e:
        logger.error(f"Database connection test failed: {e}")
        return {"success": False, "message": f"Connection failed: {str(e)}"}
