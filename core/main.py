#!/usr/bin/env python3
"""
Modular RAG System API Server
Main application entry point with router-based architecture
"""
import asyncio
import hashlib
import hmac
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

# Import routers
from .routers import (
    admin,
    async_processing,
    device_pack,
    document_manager,
    documents,
    experiments,
    lessons,
    llm,
    metrics,
    query,
    studio,
    system,
    tenants,
    voice,
)

# Import DI system
from .di.services import ServiceConfiguration, initialize_services, shutdown_services

# Import multi-tenancy
from .middleware import initialize_tenant_resolver, tenant_middleware
from .middleware.metrics_middleware import MetricsMiddleware
from .processors import register_document_processors
from .repositories.tenant_repository import TenantRepository

# Import async processing
from .services.async_processing_service import (
    initialize_async_processor,
    shutdown_async_processor,
)

# Import metrics
from .services.metrics_service import init_metrics_service
from .utils.encryption import setup_encryption_from_config

# Import security
from .utils.security import initialize_id_obfuscator

# Logger setup
logger = logging.getLogger(__name__)

# Optional routers (may not be available in all environments)
try:
    from .routers import progress

    PROGRESS_ROUTER_AVAILABLE = True
except ImportError:
    PROGRESS_ROUTER_AVAILABLE = False

try:
    from .routers import cache

    CACHE_ROUTER_AVAILABLE = True
except ImportError:
    CACHE_ROUTER_AVAILABLE = False

# Import progress tracking
try:
    from .services.progress_tracking_service import initialize_progress_tracker

    PROGRESS_TRACKING_AVAILABLE = True
except ImportError as e:
    logger.warning(f"Progress tracking not available: {e}")
    PROGRESS_TRACKING_AVAILABLE = False

    async def initialize_progress_tracker(*args, **kwargs):
        return None


# Import cache service
try:
    from .services.redis_cache_service import (
        initialize_cache_service,
        shutdown_cache_service,
    )

    CACHE_SERVICE_AVAILABLE = True
except ImportError as e:
    logger.warning(f"Cache service not available: {e}")
    CACHE_SERVICE_AVAILABLE = False

    async def initialize_cache_service(*args, **kwargs):
        return None

    async def shutdown_cache_service():
        pass


# Import configuration
try:
    from config.config import config

    CONFIG_AVAILABLE = True
except ImportError:
    config = None
    CONFIG_AVAILABLE = False

# Configure logging
logging.basicConfig(level=logging.INFO)


async def _warm_up_voice_and_search() -> None:
    """Load the speech and search models now, so the first question isn't the slow one."""
    try:
        from .repositories.factory import RepositoryFactory

        await RepositoryFactory.create_production_repository().vector_search.search_similar_text(
            query="warm up", limit=1, threshold=0.99
        )
        from .services import voice_service

        await asyncio.to_thread(voice_service._get_whisper_model)
        await asyncio.to_thread(voice_service._get_piper_voice)
        logger.info("Speech and search models are ready")
    except Exception as e:  # voice support is optional, and this only saves time
        logger.warning(f"Couldn't load the speech and search models ahead of time: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan events"""
    # Startup
    logger.info("Starting modular RAG API server...")

    try:
        # Configure and initialize all services via DI
        logger.info("Configuring dependency injection...")
        ServiceConfiguration.configure_all()

        logger.info("Initializing services...")
        success = await initialize_services()

        if not success:
            logger.error("Service initialization failed!")
            raise RuntimeError("Failed to initialize services")

        logger.info("All services initialized successfully")

        # Warm up the LLM in the background, so the first question isn't the one that waits
        # for the model to load (~60 s cold, more than a Sparky device waits for an answer).
        from .ollama_client import OllamaClient

        asyncio.create_task(asyncio.to_thread(lambda: OllamaClient().preload_model()))
        asyncio.create_task(_warm_up_voice_and_search())

        # Laptop microphone in place of a board's own, while data/laptop_mic.on exists (core/services/relay_mic.py)
        from .services.relay_mic import laptop_mic

        laptop_mic.start_watching()

        # Initialize security
        logger.info("Initializing security systems...")
        secret_key = (
            config.SECRET_KEY
            if CONFIG_AVAILABLE and config and hasattr(config, "SECRET_KEY")
            else "default-secret-key"
        )
        initialize_id_obfuscator(secret_key)

        # Initialize encryption if enabled
        if CONFIG_AVAILABLE and config:
            encryption_setup = setup_encryption_from_config(config)
            if encryption_setup:
                logger.info("Encryption enabled and configured")
            else:
                logger.info("Encryption disabled or not configured")
        else:
            logger.info("No config available, encryption disabled")

        logger.info("Security systems initialized successfully")

        # Initialize multi-tenancy
        logger.info("Initializing multi-tenancy...")
        db_path = (
            config.DATABASE_PATH
            if CONFIG_AVAILABLE and config and hasattr(config, "DATABASE_PATH")
            else "data/rag_database.db"
        )
        tenant_repo = TenantRepository(db_path)
        initialize_tenant_resolver(tenant_repo)
        logger.info("Multi-tenancy initialized successfully")

        # Initialize metrics service
        logger.info("Initializing metrics service...")
        init_metrics_service()
        logger.info("Metrics service initialized successfully")

        # Initialize async processing service
        logger.info("Initializing async document processing...")
        await initialize_async_processor(max_workers=4)
        await register_document_processors()
        logger.info("Async document processing initialized successfully")

        # Initialize progress tracking service
        if PROGRESS_TRACKING_AVAILABLE:
            logger.info("Initializing progress tracking service...")
            await initialize_progress_tracker(
                persistence_file="data/progress_operations.json"
            )
            logger.info("Progress tracking service initialized successfully")
        else:
            logger.info("Progress tracking service not available")

        # Initialize cache service (Redis)
        if CACHE_SERVICE_AVAILABLE:
            logger.info("Initializing cache service...")
            redis_url = (
                config.REDIS_URL
                if CONFIG_AVAILABLE and config and hasattr(config, "REDIS_URL")
                else "redis://localhost:6379"
            )
            redis_db = (
                config.REDIS_DB
                if CONFIG_AVAILABLE and config and hasattr(config, "REDIS_DB")
                else 0
            )
            await initialize_cache_service(
                redis_url=redis_url, redis_db=redis_db, enable_compression=True
            )
            logger.info("Cache service initialization completed")
        else:
            logger.info("Cache service not available")

    except Exception as e:
        logger.error(f"Startup failed: {e}")
        raise

    yield

    # Shutdown
    logger.info("Shutting down modular RAG API server...")
    try:
        # Shutdown services in reverse order
        if CACHE_SERVICE_AVAILABLE:
            await shutdown_cache_service()
        await shutdown_async_processor()
        await shutdown_services()
    except Exception as e:
        logger.error(f"Shutdown error: {e}")


# Create FastAPI app
app = FastAPI(
    title="RAG System API",
    description="Modular Retrieval-Augmented Generation System",
    version="1.0.0",
    lifespan=lifespan,
)

# CSRF Token Management
CSRF_SECRET_KEY = (
    getattr(config, "SECRET_KEY", "default-secret-key")
    if CONFIG_AVAILABLE and config
    else "default-secret-key"
)


def generate_csrf_token() -> str:
    """Generate a secure CSRF token"""
    token = secrets.token_urlsafe(32)
    timestamp = str(int(time.time()))
    message = f"{token}:{timestamp}"
    signature = hmac.new(
        CSRF_SECRET_KEY.encode(), message.encode(), hashlib.sha256
    ).hexdigest()
    return f"{token}:{timestamp}:{signature}"


def validate_csrf_token(token: str) -> bool:
    """Validate CSRF token"""
    try:
        parts = token.split(":")
        if len(parts) != 3:
            return False

        token_part, timestamp, signature = parts
        message = f"{token_part}:{timestamp}"
        expected_signature = hmac.new(
            CSRF_SECRET_KEY.encode(), message.encode(), hashlib.sha256
        ).hexdigest()

        # Check signature
        if not hmac.compare_digest(signature, expected_signature):
            return False

        # Check if token is not too old (24 hours)
        token_age = time.time() - int(timestamp)
        if token_age > 86400:  # 24 hours
            return False

        return True
    except (ValueError, TypeError):
        return False


# Security Headers Middleware
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Add security headers to all responses"""
    response = await call_next(request)

    # Content Security Policy
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https:; "
        "media-src 'self' data: blob:; "
        "font-src 'self'; "
        "connect-src 'self'; "
        "frame-ancestors 'self';"
    )

    # Security headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    # SAMEORIGIN (not DENY) - the document-management PDF preview embeds
    # /api/v1/documents/{id}/download in an <iframe> from the same origin;
    # DENY blocks that too, not just cross-site framing.
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(self), camera=()"

    # HSTS (only add if HTTPS)
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )

    # Remove server information
    if "server" in response.headers:
        del response.headers["server"]

    return response


# CSRF Middleware
@app.middleware("http")
async def csrf_middleware(request: Request, call_next):
    """CSRF protection middleware"""
    # Skip CSRF for GET, HEAD, OPTIONS requests
    if request.method in ["GET", "HEAD", "OPTIONS"]:
        response = await call_next(request)
        return response

    # Skip CSRF for health checks and system endpoints
    if request.url.path in ["/health", "/api/v1/health", "/api/v1/status"]:
        response = await call_next(request)
        return response

    # A registered hardware device (see core/routers/device_auth.py)
    # authenticates via a per-device API key instead of a browser
    # cookie/CSRF token - a different trust model that doesn't need CSRF's
    # protection. A present-but-invalid key is rejected outright (401)
    # rather than falling through to the CSRF check, since a garbage key on
    # a request is almost certainly a misconfigured device, not a browser.
    # An absent header leaves this entire block a no-op - browser requests
    # behave exactly as before.
    device_key = request.headers.get("X-Device-Key")
    if device_key:
        from .repositories.factory import RepositoryFactory

        device = await RepositoryFactory.create_production_repository().devices.get_by_api_key(
            device_key
        )
        if not device:
            return JSONResponse(
                status_code=401, content={"detail": "Invalid or revoked device key"}
            )
        response = await call_next(request)
        return response

    # For state-changing requests, check CSRF token
    csrf_token = request.headers.get("X-CSRF-Token")
    if not csrf_token:
        # Also check in form data for HTML forms
        if request.headers.get("content-type", "").startswith(
            "application/x-www-form-urlencoded"
        ):
            try:
                form = await request.form()
                csrf_token = form.get("csrf_token")
            except Exception as e:
                logger.debug(f"Failed to parse form data for CSRF token: {e}")
                csrf_token = None

    if not csrf_token or not validate_csrf_token(csrf_token):
        return JSONResponse(
            status_code=403, content={"detail": "CSRF token missing or invalid"}
        )

    response = await call_next(request)
    return response


# Add security middleware
app.add_middleware(SessionMiddleware, secret_key=CSRF_SECRET_KEY)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["*"]
)  # Configure for production

# Add tenant middleware
app.middleware("http")(tenant_middleware)

# Add metrics middleware
app.add_middleware(MetricsMiddleware, collect_detailed_metrics=True)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure properly for production
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-CSRF-Token"],
)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Include routers
app.include_router(documents.router)
app.include_router(query.router)
app.include_router(system.router)
app.include_router(llm.router)
app.include_router(admin.router)
app.include_router(document_manager.router)
app.include_router(metrics.router)
app.include_router(async_processing.router)
app.include_router(voice.router)
app.include_router(studio.router)
app.include_router(lessons.router)
app.include_router(experiments.router)
app.include_router(device_pack.router)
if PROGRESS_ROUTER_AVAILABLE:
    app.include_router(progress.router)
if CACHE_ROUTER_AVAILABLE:
    app.include_router(cache.router)

app.include_router(tenants.router)


# Root endpoint - redirect to UI
@app.get("/", response_class=HTMLResponse)
async def root():
    """Redirect root to the web interface"""
    return HTMLResponse(
        """
    <script>window.location.href = '/ui'</script>
    <p>Redirecting to <a href="/ui">web interface</a>...</p>
    """
    )


# API info endpoint
@app.get("/api")
async def api_info():
    """API information endpoint"""
    return {
        "message": "RAG System API",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs",
        "health": "/health",
        "ui": "/ui",
    }


# CSRF token endpoint
@app.get("/api/v1/csrf-token")
async def get_csrf_token():
    """Get CSRF token for form submissions"""
    return {"csrf_token": generate_csrf_token(), "expires_in": 86400}  # 24 hours


# Modern frontend
@app.get("/ui", response_class=HTMLResponse)
async def get_ui():
    """Modern web interface"""
    try:
        static_path = Path("static/index.html")
        if static_path.exists():
            with open(static_path, "r", encoding="utf-8") as f:
                return f.read()
        else:
            # Fallback to simple interface
            return HTMLResponse(
                """
            <!DOCTYPE html>
            <html>
            <head>
                <title>RAG System</title>
                <style>body { font-family: Arial, sans-serif; margin: 40px; }</style>
            </head>
            <body>
                <h1>RAG System</h1>
                <p>Frontend file not found. Please ensure static/index.html exists.</p>
                <ul>
                    <li><a href="/docs">API Documentation</a></li>
                    <li><a href="/health">Health Check</a></li>
                    <li><a href="/api">API Info</a></li>
                </ul>
            </body>
            </html>
            """
            )
    except Exception as e:
        return HTMLResponse(
            f"""
        <h1>Error loading frontend</h1>
        <p>Error: {str(e)}</p>
        <p><a href="/docs">Go to API Documentation</a></p>
        """
        )


def main():
    """Run the application with uvicorn"""
    import uvicorn

    # Get configuration
    host = config.API_HOST if CONFIG_AVAILABLE and config else "127.0.0.1"
    port = config.API_PORT if CONFIG_AVAILABLE and config else 8001

    # Run the application
    uvicorn.run(
        app,
        host=host,
        port=port,
        reload=False,  # Disable reload to avoid import issues
        log_level="info",
    )


if __name__ == "__main__":
    main()
