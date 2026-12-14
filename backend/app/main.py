"""FastAPI entrypoint for Ray Compiler."""

from contextlib import asynccontextmanager
import mimetypes
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import settings
from .db_sync import flush_snapshot_sync
from .database import (
    VALID_PUBLIC_ACCESS,
    VALID_VISIBILITY,
    add_group_members,
    admin_get_chat_messages,
    admin_get_user_full_data,
    admin_list_users_overview,
    can_delete_project,
    can_edit_project,
    can_view_project,
    cancel_friend_request,
    change_admin_password,
    change_profile_password,
    clear_chat_messages,
    create_admin_session,
    create_group_chat,
    create_profile,
    create_project,
    create_session,
    delete_admin_session,
    delete_chat_room,
    delete_profile,
    delete_project,
    delete_session,
    edit_chat_message,
    forward_chat_message,
    get_active_profile,
    get_chat_messages,
    get_friend_profile_and_projects,
    get_or_create_direct_chat,
    get_profile,
    get_profile_by_session,
    get_project,
    get_user_notifications_summary,
    get_user_workspace_state,
    init_db,
    is_valid_admin_session,
    leave_group_chat,
    list_chat_rooms,
    list_friend_state,
    list_projects,
    login_profile,
    remove_group_member,
    reset_passkey_with_recovery,
    reset_password_by_email,
    respond_friend_request,
    search_users_by_username,
    send_chat_message,
    send_friend_request,
    set_active_profile,
    toggle_pin_chat_message,
    toggle_pin_chat_room,
    unfriend,
    unsend_chat_message,
    update_profile,
    update_project,
    upsert_user_workspace_state,
    verify_admin_password,
    verify_profile_password,
)
from .debugger import ai_debug_code, analyze_bugs
from .languages import LANGUAGES, is_locally_available
from .mailer import send_password_email
from .packages import install_all_packages, install_package, list_packages, resolve_html_vendor_file
from .runner import execute_code, execute_interactive_ws


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure SQLite tables exist on startup and flush cloud snapshot on shutdown."""
    init_db()
    yield
    flush_snapshot_sync(settings.database_path)


app = FastAPI(
    title="Ray Compiler API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://.*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class DataFileItem(BaseModel):
    """Auxiliary data file or image available in the execution working directory."""

    name: str = Field(..., min_length=1, max_length=160)
    content: str = Field(default="", max_length=4_500_000)


class ExecuteRequest(BaseModel):
    """Payload for executing source code."""

    language: str = Field(..., min_length=1, max_length=32)
    code: str = Field(..., max_length=200_000)
    stdin: str = Field(default="", max_length=50_000)
    theme: str = Field(default="dark", max_length=16)
    timeout_seconds: Optional[int] = Field(default=None, ge=5, le=240)
    auto_install: bool = False
    args: list[str] = Field(default_factory=list, max_length=32)
    data_files: list[DataFileItem] = Field(default_factory=list, max_length=25)


class ExecuteResponse(BaseModel):
    """Public execution result (intentionally hides backend routing details)."""

    status: str
    stdout: str
    stderr: str
    compile_output: str
    exit_code: Optional[int]
    duration_ms: int
    missing_library: Optional[str] = None
    missing_package: Optional[str] = None
    missing_data_file: Optional[str] = None
    images: list[str] = Field(default_factory=list)
    html_preview: Optional[str] = None
    auto_installed_packages: list[str] = Field(default_factory=list)


class PackageInstallRequest(BaseModel):
    """Payload to download and load a missing library."""

    language: str = Field(..., min_length=1, max_length=32)
    package: str = Field(..., min_length=1, max_length=100)


class PackageInstallAllRequest(BaseModel):
    """Payload to load all unloaded catalog libraries for a language."""

    language: str = Field(..., min_length=1, max_length=32)


class DebugRequest(BaseModel):
    """Payload for AI Bug Finder and AI Auto-Debugger."""

    language: str = Field(..., min_length=1, max_length=32)
    code: str = Field(..., max_length=200_000)
    last_output: str = Field(default="", max_length=100_000)
    mode: str = Field(default="deep", max_length=16)
    instruction: str = Field(default="", max_length=1_000)
    bug_ids: Optional[list[str]] = None


class ProjectCreate(BaseModel):
    """Payload to create a saved project."""

    title: str = Field(..., min_length=1, max_length=120)
    language: str = Field(..., min_length=1, max_length=32)
    code: str = Field(..., max_length=200_000)
    stdin: str = Field(default="", max_length=50_000)
    last_output: str = Field(default="", max_length=100_000)
    last_status: str = Field(default="idle", max_length=32)
    visibility: str = Field(default="private", max_length=16)
    public_access: str = Field(default="view", max_length=16)
    data_files: list[DataFileItem] = Field(default_factory=list, max_length=25)


class ProjectUpdate(BaseModel):
    """Payload to update an existing saved project."""

    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    language: Optional[str] = Field(default=None, min_length=1, max_length=32)
    code: Optional[str] = Field(default=None, max_length=200_000)
    stdin: Optional[str] = Field(default=None, max_length=50_000)
    last_output: Optional[str] = Field(default=None, max_length=100_000)
    last_status: Optional[str] = Field(default=None, max_length=32)
    visibility: Optional[str] = Field(default=None, max_length=16)
    public_access: Optional[str] = Field(default=None, max_length=16)
    data_files: Optional[list[DataFileItem]] = Field(default=None, max_length=25)


class ProfileCreate(BaseModel):
    """Payload to create a user profile with unique username and passkey."""

    name: str = Field(..., min_length=1, max_length=80)
    username: str = Field(..., min_length=2, max_length=40)
    passkey: str = Field(..., min_length=4, max_length=100)
    email: str = Field(default="", max_length=120)
    bio: str = Field(default="", max_length=240)
    preferred_language: str = Field(default="python", max_length=32)
    avatar_color: str = Field(default="#22d3ee", max_length=24)
    avatar_image: str = Field(default="", max_length=2_500_000)


class ProfileLogin(BaseModel):
    """Payload to sign in with username and passkey."""

    username: str = Field(..., min_length=1, max_length=40)
    passkey: str = Field(..., min_length=1, max_length=100)


class ProfileSwitchRequest(BaseModel):
    """Payload to switch active account using an issued session token."""

    session_token: str = Field(..., min_length=1, max_length=256)


class ProfileRecover(BaseModel):
    """Payload to reset a forgotten passkey using the recovery code."""

    username: str = Field(..., min_length=1, max_length=40)
    recovery_code: str = Field(..., min_length=4, max_length=64)
    new_passkey: str = Field(..., min_length=4, max_length=100)


class ForgotPasswordRequest(BaseModel):
    """Payload to send a password reset email to a user's registered email."""

    email: str = Field(..., min_length=3, max_length=120)


class ProfileUpdate(BaseModel):
    """Payload to update an existing user profile."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    username: Optional[str] = Field(default=None, min_length=2, max_length=40)
    email: Optional[str] = Field(default=None, max_length=120)
    bio: Optional[str] = Field(default=None, max_length=240)
    preferred_language: Optional[str] = Field(default=None, max_length=32)
    avatar_color: Optional[str] = Field(default=None, max_length=24)
    avatar_image: Optional[str] = Field(default=None, max_length=2_500_000)
    new_passkey: Optional[str] = Field(default=None, min_length=4, max_length=100)
    current_passkey: Optional[str] = Field(default=None, max_length=100)


class ProfilePasswordVerify(BaseModel):
    """Payload to verify the signed-in user's old password before entering a new one."""

    old_password: str = Field(..., min_length=1, max_length=100)


class ProfilePasswordChange(BaseModel):
    """Payload to change a signed-in user's password after verifying old password."""

    old_password: str = Field(..., min_length=1, max_length=100)
    new_password: str = Field(..., min_length=4, max_length=100)


def _validate_avatar_image(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return ""
    if not cleaned.startswith("data:image/"):
        raise HTTPException(
            status_code=400,
            detail="Uploaded profile image must be a valid image file.",
        )
    if len(cleaned) > 2_500_000:
        raise HTTPException(
            status_code=400,
            detail="Profile image is too large (max ~2 MB after compression).",
        )
    return cleaned


class FriendRequestCreate(BaseModel):
    """Payload to send a friend request by unique username."""

    username: str = Field(..., min_length=1, max_length=40)


class DirectChatRequest(BaseModel):
    """Payload to open or create a 1-on-1 chat with a friend."""

    friend_id: str = Field(..., min_length=1, max_length=80)


class GroupChatCreate(BaseModel):
    """Payload to create a group chat with selected friends."""

    name: str = Field(..., min_length=1, max_length=80)
    member_ids: list[str] = Field(..., min_length=1, max_length=50)


class GroupMembersAddRequest(BaseModel):
    """Payload allowing any group member to add users by ID or @username."""

    user_ids: list[str] = Field(default_factory=list, max_length=50)
    username: Optional[str] = Field(default=None, max_length=64)


class ChatMessageCreate(BaseModel):
    """Payload to send a text, image, or voice message in a chat room."""

    content: str = Field(default="", max_length=4000)
    message_type: str = Field(default="text", max_length=16)
    media_url: str = Field(default="", max_length=5_000_000)
    reply_to_id: str = Field(default="", max_length=80)


class ChatMessageUpdate(BaseModel):
    """Payload to edit an existing chat message."""

    content: str = Field(..., max_length=4000)


class ChatMessageForwardRequest(BaseModel):
    """Payload to forward any chat message (text, voice, or image) to rooms/friends."""

    target_room_ids: list[str] = Field(default_factory=list, max_length=25)
    target_friend_ids: list[str] = Field(default_factory=list, max_length=25)


class ChatPinToggleRequest(BaseModel):
    """Optional explicit boolean for pinning or unpinning a chat or message."""

    pinned: Optional[bool] = None


class WorkspaceStateUpdate(BaseModel):
    """Payload to sync a user's live workspace progress & preferences to their account."""

    last_view: Optional[str] = Field(default=None, max_length=32)
    active_project_id: Optional[str] = Field(default=None, max_length=80)
    clear_active_project: bool = False
    draft_title: Optional[str] = Field(default=None, max_length=120)
    draft_language: Optional[str] = Field(default=None, max_length=32)
    draft_code: Optional[str] = Field(default=None, max_length=200_000)
    draft_stdin: Optional[str] = Field(default=None, max_length=50_000)
    draft_output: Optional[str] = Field(default=None, max_length=100_000)
    draft_status: Optional[str] = Field(default=None, max_length=32)
    theme: Optional[str] = Field(default=None, max_length=16)


class AdminLoginRequest(BaseModel):
    """Payload to unlock the secret Admin Portal."""

    password: str = Field(..., min_length=1, max_length=120)


class AdminPasswordChange(BaseModel):
    """Payload to update the Admin Portal password."""

    current_password: str = Field(..., min_length=1, max_length=120)
    new_password: str = Field(..., min_length=4, max_length=120)


SESSION_COOKIE = "ray_session"
ADMIN_COOKIE = "ray_admin_session"


def _extract_session_token(request: Request) -> Optional[str]:
    cookie_token = request.cookies.get(SESSION_COOKIE)
    if cookie_token:
        return cookie_token.strip()
    header_token = request.headers.get("X-Ray-Session")
    if header_token:
        return header_token.strip()
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


def _extract_admin_token(request: Request) -> Optional[str]:
    cookie_token = request.cookies.get(ADMIN_COOKIE)
    if cookie_token:
        return cookie_token.strip()
    header_token = request.headers.get("X-Ray-Admin")
    if header_token:
        return header_token.strip()
    return None


def _is_admin(request: Request) -> bool:
    token = _extract_admin_token(request)
    return bool(token and is_valid_admin_session(token))


def _require_admin(request: Request) -> None:
    if not _is_admin(request):
        raise HTTPException(status_code=401, detail="Admin portal authentication required.")


def _current_active_profile(request: Request) -> Optional[dict]:
    token = _extract_session_token(request)
    if token:
        return get_profile_by_session(token)
    return None


def _cookie_security(request: Optional[Request] = None) -> dict:
    """Use SameSite=None; Secure on HTTPS requests so GitHub Pages -> Render cookies work."""
    is_https = False
    if request is not None:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
        is_https = proto.startswith("https")
    return {
        "httponly": True,
        "samesite": "none" if is_https else "lax",
        "secure": is_https,
        "path": "/",
    }


def _issue_session_cookie(
    response: Response, profile_id: str, request: Optional[Request] = None
) -> str:
    token = create_session(profile_id)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=30 * 86400,
        **_cookie_security(request),
    )
    return token


def _require_active_profile(request: Request) -> dict:
    active = _current_active_profile(request)
    if active is None:
        raise HTTPException(status_code=401, detail="Please sign in to your profile first.")
    return active


@app.get("/api/health")
async def health() -> dict:
    """Return service readiness without leaking private execution endpoints."""
    return {
        "status": "ok",
        "service": "ray-compiler",
        "engine_ready": True,
    }


@app.get("/api/languages")
async def get_languages() -> dict:
    """Return all registered programming languages and starter templates."""
    remote_configured = bool(settings.colab_bridge_url)
    items = []
    for spec in LANGUAGES.values():
        items.append(
            {
                "id": spec.id,
                "name": spec.name,
                "monaco_id": spec.monaco_id,
                "filename": spec.filename,
                "extension": spec.extension,
                "version_hint": spec.version_hint,
                "available": is_locally_available(spec) or remote_configured,
                "starter_code": spec.starter_code,
            }
        )
    return {"languages": items}


@app.post("/api/execute", response_model=ExecuteResponse)
async def run_code(payload: ExecuteRequest) -> ExecuteResponse:
    """Compile and execute code through the configured backend engine."""
    if payload.language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {payload.language}")

    result = await execute_code(
        payload.language,
        payload.code,
        payload.stdin,
        theme=payload.theme,
        timeout_seconds=payload.timeout_seconds,
        auto_install=payload.auto_install,
        args=payload.args,
        data_files=[f.model_dump() for f in payload.data_files],
    )
    return ExecuteResponse(
        status=result.status,
        stdout=result.stdout,
        stderr=result.stderr,
        compile_output=result.compile_output,
        exit_code=result.exit_code,
        duration_ms=result.duration_ms,
        missing_library=result.missing_library,
        missing_package=result.missing_package,
        missing_data_file=result.missing_data_file,
        images=result.images,
        html_preview=result.html_preview,
        auto_installed_packages=result.auto_installed_packages,
    )


@app.websocket("/api/ws/execute")
async def stream_run_code(websocket: WebSocket) -> None:
    """Execute code with live bidirectional terminal output and interactive stdin streaming."""
    await websocket.accept()
    try:
        init_msg = await websocket.receive_json()
        language = str(init_msg.get("language", ""))
        code = str(init_msg.get("code", ""))
        stdin = str(init_msg.get("stdin", ""))
        theme = str(init_msg.get("theme", "dark"))
        raw_timeout = init_msg.get("timeout_seconds")
        req_timeout = int(raw_timeout) if isinstance(raw_timeout, (int, float)) else None
        auto_install = bool(init_msg.get("auto_install", False))
        raw_args = init_msg.get("args")
        req_args = [str(a) for a in raw_args][:32] if isinstance(raw_args, list) else None
        raw_files = init_msg.get("data_files")
        req_files = raw_files[:25] if isinstance(raw_files, list) else None
        await execute_interactive_ws(
            websocket,
            language,
            code,
            stdin,
            theme=theme,
            timeout_seconds=req_timeout,
            auto_install=auto_install,
            args=req_args,
            data_files=req_files,
        )
    except WebSocketDisconnect:
        return
    except Exception as exc:
        try:
            await websocket.send_json({
                "type": "done",
                "result": {
                    "status": "runtime_error",
                    "stdout": "",
                    "stderr": str(exc),
                    "compile_output": "",
                    "exit_code": 1,
                    "duration_ms": 0,
                    "missing_library": None,
                    "missing_package": None,
                    "images": [],
                },
            })
        except Exception:
            pass


@app.get("/api/packages")
async def get_packages(language: str = Query(default="python")) -> dict:
    """Return all curated & loaded libraries for a programming language."""
    if language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {language}")
    return list_packages(language)


@app.post("/api/packages/install")
async def load_package(payload: PackageInstallRequest) -> dict:
    """Download and install a requested library into the runtime."""
    if payload.language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {payload.language}")
    ok, message = await install_package(payload.language, payload.package)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {
        "installed": True,
        "package": payload.package.strip(),
        "message": message,
        **list_packages(payload.language),
    }


@app.post("/api/packages/install-all")
async def load_all_packages(payload: PackageInstallAllRequest) -> dict:
    """Download and load every catalog library/module for a language."""
    if payload.language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {payload.language}")
    ok, message = await install_all_packages(payload.language)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {
        "installed": True,
        "message": message,
        **list_packages(payload.language),
    }


@app.get("/api/html/vendor/{asset_path:path}")
async def serve_html_vendor_asset(asset_path: str) -> Response:
    """Serve locally downloaded web libraries/modules for the HTML sandbox preview."""
    file_path = resolve_html_vendor_file(asset_path)
    if not file_path:
        raise HTTPException(status_code=404, detail="HTML module asset not found.")
    media_type, _ = mimetypes.guess_type(str(file_path))
    if file_path.suffix == ".mjs":
        media_type = "application/javascript"
    return FileResponse(
        path=str(file_path),
        media_type=media_type or "application/octet-stream",
        headers={"Access-Control-Allow-Origin": "*"},
    )


@app.post("/api/debug/analyze")
async def debug_analyze(payload: DebugRequest) -> dict:
    """Scan code for syntax, static, compiler, logic, security, and runtime bugs."""
    if payload.language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {payload.language}")
    mode = "standard" if payload.mode == "standard" else "deep"
    return await analyze_bugs(payload.language, payload.code, payload.last_output, mode=mode)


@app.post("/api/debug/fix")
async def debug_fix(payload: DebugRequest) -> dict:
    """Repair detected bugs in the user's code using AI Debugger."""
    if payload.language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {payload.language}")
    mode = "standard" if payload.mode == "standard" else "deep"
    return await ai_debug_code(
        payload.language,
        payload.code,
        payload.last_output,
        mode=mode,
        instruction=payload.instruction,
        bug_ids=payload.bug_ids,
    )


@app.get("/api/projects")
async def get_projects(
    request: Request,
    language: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
) -> dict:
    """List saved projects owned by the active user (or unowned projects when signed out)."""
    active = _current_active_profile(request)
    owner_id = active["id"] if active else None
    return {"projects": list_projects(language=language, query=q, owner_id=owner_id)}


@app.post("/api/projects", status_code=201)
async def create_new_project(payload: ProjectCreate, request: Request) -> dict:
    """Save a new coding project."""
    if payload.language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {payload.language}")
    if payload.visibility not in VALID_VISIBILITY:
        raise HTTPException(status_code=400, detail="Visibility must be 'private' or 'public'")
    if payload.public_access not in VALID_PUBLIC_ACCESS:
        raise HTTPException(status_code=400, detail="Public access must be 'view' or 'edit'")

    active = _current_active_profile(request)
    project = create_project(
        title=payload.title.strip(),
        language=payload.language,
        code=payload.code,
        stdin=payload.stdin,
        last_output=payload.last_output,
        last_status=payload.last_status,
        owner_id=active["id"] if active else None,
        visibility=payload.visibility,
        public_access=payload.public_access,
        data_files=[f.model_dump() for f in payload.data_files],
    )
    return {"project": project}


@app.get("/api/projects/{project_id}")
async def get_single_project(project_id: str, request: Request) -> dict:
    """Retrieve a single project by ID if authorized."""
    raw = get_project(project_id)
    if raw is None:
        raise HTTPException(status_code=404, detail="Project not found")
    admin_ok = _is_admin(request)
    active = _current_active_profile(request)
    viewer_id = active["id"] if active else None
    if not admin_ok and not can_view_project(raw, viewer_id):
        raise HTTPException(status_code=403, detail="You do not have permission to view this project")
    is_owner = admin_ok or raw.get("owner_id") is None or raw.get("owner_id") == viewer_id
    access_mode = "edit" if is_owner else raw.get("public_access", "view")
    return {"project": {**raw, "is_owner": is_owner, "access_mode": access_mode}}


@app.put("/api/projects/{project_id}")
async def update_existing_project(project_id: str, payload: ProjectUpdate, request: Request) -> dict:
    """Update a saved project while enforcing owner and friend view/edit permissions."""
    if payload.language is not None and payload.language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {payload.language}")
    if payload.visibility is not None and payload.visibility not in VALID_VISIBILITY:
        raise HTTPException(status_code=400, detail="Visibility must be 'private' or 'public'")
    if payload.public_access is not None and payload.public_access not in VALID_PUBLIC_ACCESS:
        raise HTTPException(status_code=400, detail="Public access must be 'view' or 'edit'")

    existing = get_project(project_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Project not found")

    admin_ok = _is_admin(request)
    active = _current_active_profile(request)
    editor_id = active["id"] if active else None
    if not admin_ok and not can_edit_project(existing, editor_id):
        raise HTTPException(status_code=403, detail="This project is view-only or private")

    # Only the owner (or authenticated admin) can change visibility / sharing access settings.
    changing_sharing = payload.visibility is not None or payload.public_access is not None
    if changing_sharing and not admin_ok and not can_delete_project(existing, editor_id):
        raise HTTPException(status_code=403, detail="Only the project owner can change visibility")

    project = update_project(
        project_id,
        title=payload.title.strip() if payload.title is not None else None,
        language=payload.language,
        code=payload.code,
        stdin=payload.stdin,
        last_output=payload.last_output,
        last_status=payload.last_status,
        visibility=payload.visibility,
        public_access=payload.public_access,
        data_files=[f.model_dump() for f in payload.data_files] if payload.data_files is not None else None,
        viewer_id=existing.get("owner_id") if admin_ok else editor_id,
    )
    return {"project": project}


@app.delete("/api/projects/{project_id}")
async def remove_project(project_id: str, request: Request) -> dict:
    """Delete a saved project (owner or authenticated admin)."""
    existing = get_project(project_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Project not found")
    admin_ok = _is_admin(request)
    active = _current_active_profile(request)
    user_id = active["id"] if active else None
    if not admin_ok and not can_delete_project(existing, user_id):
        raise HTTPException(status_code=403, detail="Only the project owner can delete this project")
    delete_project(project_id)
    return {"deleted": True, "id": project_id}


# ---------------------------------------------------------------------------
# User Profiles, Unique Username & Passkey Auth
# ---------------------------------------------------------------------------

@app.get("/api/profile")
async def read_profile_state(request: Request) -> dict:
    """Return the signed-in profile for this device session."""
    token = _extract_session_token(request)
    profile = get_profile_by_session(token) if token else None
    result: dict = {"active_profile": profile}
    if profile and token:
        result["session_token"] = token
    return result


@app.post("/api/profile", status_code=201)
async def create_user_profile(
    payload: ProfileCreate, request: Request, response: Response
) -> dict:
    """Create a profile with a unique username and passkey."""
    lang = payload.preferred_language if payload.preferred_language in LANGUAGES else "python"
    clean_handle = payload.username.strip().lstrip("@")
    if not clean_handle or " " in clean_handle:
        raise HTTPException(status_code=400, detail="Username must be a single word without spaces")
    clean_image = _validate_avatar_image(payload.avatar_image) or ""
    try:
        profile, recovery_code = create_profile(
            name=payload.name.strip(),
            username=clean_handle,
            passkey=payload.passkey,
            email=payload.email.strip(),
            bio=payload.bio.strip(),
            preferred_language=lang,
            avatar_color=payload.avatar_color.strip() or "#22d3ee",
            avatar_image=clean_image,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    token = _issue_session_cookie(response, profile["id"], request)
    flush_snapshot_sync(settings.database_path, timeout_seconds=5.0)
    return {
        "active_profile": profile,
        "recovery_code": recovery_code,
        "session_token": token,
    }


@app.post("/api/profile/login")
async def sign_in_profile(
    payload: ProfileLogin, request: Request, response: Response
) -> dict:
    """Sign in using unique username and passkey."""
    profile = login_profile(payload.username, payload.passkey)
    if profile is None:
        raise HTTPException(status_code=401, detail="Invalid username or passkey.")
    token = _issue_session_cookie(response, profile["id"], request)
    flush_snapshot_sync(settings.database_path, timeout_seconds=5.0)
    return {"active_profile": profile, "session_token": token}


@app.post("/api/profile/switch")
async def switch_profile_session(
    payload: ProfileSwitchRequest, request: Request, response: Response
) -> dict:
    """Switch active account by verifying a previously issued session token."""
    token = payload.session_token.strip()
    profile = get_profile_by_session(token)
    if profile is None:
        raise HTTPException(
            status_code=401,
            detail="Saved session expired or signed out. Please log in again.",
        )
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=30 * 86400,
        **_cookie_security(request),
    )
    set_active_profile(profile["id"])
    return {"active_profile": profile, "session_token": token}


@app.post("/api/profile/recover")
async def recover_profile_passkey(
    payload: ProfileRecover, request: Request, response: Response
) -> dict:
    """Reset a forgotten passkey using the user's recovery code."""
    result = reset_passkey_with_recovery(
        payload.username,
        payload.recovery_code,
        payload.new_passkey,
    )
    if result is None:
        raise HTTPException(status_code=401, detail="Invalid username or recovery code.")
    profile, new_recovery_code = result
    token = _issue_session_cookie(response, profile["id"], request)
    flush_snapshot_sync(settings.database_path, timeout_seconds=5.0)
    return {
        "active_profile": profile,
        "recovery_code": new_recovery_code,
        "session_token": token,
    }


@app.post("/api/profile/forgot-password")
async def forgot_password_email(payload: ForgotPasswordRequest) -> dict:
    """Generate a new password for the registered email and send it via email."""
    clean_email = payload.email.strip()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid registered email address.")

    result = reset_password_by_email(clean_email)
    if result is None:
        raise HTTPException(status_code=404, detail="No account found with that registered email.")

    profile, issued_password = result
    try:
        delivery, preview_password = send_password_email(
            to_email=profile["email"],
            username=profile["username"],
            name=profile["name"],
            password=issued_password,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not deliver password email: {exc}",
        ) from exc

    message = (
        f"Your password has been sent to {profile['email']}."
        if delivery == "smtp"
        else (
            f"Password generated for {profile['email']}. "
            "Configure SMTP_HOST / SMTP_USER / SMTP_PASSWORD in backend/.env for live inbox delivery."
        )
    )
    return {
        "sent": True,
        "email": profile["email"],
        "username": profile["username"],
        "delivery": delivery,
        "message": message,
        "preview_password": preview_password,
    }


@app.post("/api/profile/logout")
@app.post("/api/profile/deactivate")
async def logout_user_profile(request: Request, response: Response) -> dict:
    """Sign out of only the current device session."""
    token = _extract_session_token(request)
    if token:
        delete_session(token)
    sec = _cookie_security(request)
    response.delete_cookie(SESSION_COOKIE, path="/", samesite=sec["samesite"], secure=sec["secure"])
    set_active_profile(None)
    return {"active_profile": None}


@app.put("/api/profile/{profile_id}")
async def update_user_profile(profile_id: str, payload: ProfileUpdate, request: Request) -> dict:
    """Update the active user's profile."""
    active = _require_active_profile(request)
    if active["id"] != profile_id:
        raise HTTPException(status_code=403, detail="You can only edit your own profile.")

    lang = (
        payload.preferred_language
        if payload.preferred_language is None or payload.preferred_language in LANGUAGES
        else "python"
    )
    clean_handle = payload.username.strip().lstrip("@") if payload.username is not None else None
    if clean_handle is not None and (not clean_handle or " " in clean_handle):
        raise HTTPException(status_code=400, detail="Username must be a single word without spaces")

    clean_image = _validate_avatar_image(payload.avatar_image)
    try:
        updated = update_profile(
            profile_id,
            name=payload.name.strip() if payload.name is not None else None,
            username=clean_handle,
            email=payload.email.strip() if payload.email is not None else None,
            bio=payload.bio.strip() if payload.bio is not None else None,
            preferred_language=lang,
            avatar_color=payload.avatar_color.strip() if payload.avatar_color is not None else None,
            avatar_image=clean_image,
            new_passkey=payload.new_passkey,
            current_passkey=payload.current_passkey,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"active_profile": updated}


@app.post("/api/profile/verify-password")
async def verify_user_profile_password(
    payload: ProfilePasswordVerify,
    request: Request,
) -> dict:
    """Verify the active user's old password before advancing to the new-password step."""
    active = _require_active_profile(request)
    verified = verify_profile_password(active["id"], payload.old_password)
    if verified is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    if not verified:
        raise HTTPException(status_code=400, detail="Old password is incorrect.")
    return {"verified": True}


@app.post("/api/profile/change-password")
async def change_user_profile_password(
    payload: ProfilePasswordChange,
    request: Request,
) -> dict:
    """Change the active user's password after verifying their old password."""
    active = _require_active_profile(request)
    try:
        updated = change_profile_password(
            active["id"],
            payload.old_password,
            payload.new_password,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    flush_snapshot_sync(settings.database_path, timeout_seconds=5.0)
    return {
        "changed": True,
        "message": "Password updated successfully.",
        "active_profile": updated,
    }


@app.delete("/api/profile/{profile_id}")
async def remove_user_profile(profile_id: str, request: Request, response: Response) -> dict:
    """Delete the active user's profile."""
    active = _require_active_profile(request)
    if active["id"] != profile_id:
        raise HTTPException(status_code=403, detail="You can only delete your own profile.")
    delete_profile(profile_id)
    sec = _cookie_security(request)
    response.delete_cookie(SESSION_COOKIE, path="/", samesite=sec["samesite"], secure=sec["secure"])
    return {"active_profile": None}


@app.get("/api/account/workspace")
async def read_account_workspace(request: Request) -> dict:
    """Load the signed-in user's saved cloud workspace progress."""
    active = _require_active_profile(request)
    return {"workspace": get_user_workspace_state(active["id"])}


@app.put("/api/account/workspace")
async def save_account_workspace(payload: WorkspaceStateUpdate, request: Request) -> dict:
    """Persist live coding progress, active project, and preferences to the user's account."""
    active = _require_active_profile(request)
    if payload.draft_language is not None and payload.draft_language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {payload.draft_language}")
    state = upsert_user_workspace_state(
        active["id"],
        last_view=payload.last_view,
        active_project_id=payload.active_project_id,
        clear_active_project=payload.clear_active_project,
        draft_title=payload.draft_title,
        draft_language=payload.draft_language,
        draft_code=payload.draft_code,
        draft_stdin=payload.draft_stdin,
        draft_output=payload.draft_output,
        draft_status=payload.draft_status,
        theme=payload.theme,
    )
    return {"workspace": state}


# ---------------------------------------------------------------------------
# Users Search & Friends Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/users/search")
async def search_users(request: Request, q: str = Query(default="")) -> dict:
    """Search users by unique username to add as friends."""
    active = _require_active_profile(request)
    return {"users": search_users_by_username(q, active["id"])}


@app.get("/api/friends")
async def get_friends_dashboard(request: Request) -> dict:
    """Return friends, incoming requests, and outgoing requested users."""
    active = _require_active_profile(request)
    return list_friend_state(active["id"])


@app.get("/api/notifications")
async def get_notifications_summary(request: Request) -> dict:
    """Return unread chat message and pending friend request counts for the signed-in user."""
    active = _current_active_profile(request)
    if active is None:
        return {
            "incoming_friend_requests": 0,
            "unread_messages": 0,
            "total": 0,
            "has_notifications": False,
        }
    return get_user_notifications_summary(active["id"])


@app.post("/api/friends/request")
async def send_friend_req(payload: FriendRequestCreate, request: Request) -> dict:
    """Send a friend request by target username."""
    active = _require_active_profile(request)
    try:
        status, message = send_friend_request(active["id"], payload.username)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "status": status,
        "message": message,
        **list_friend_state(active["id"]),
    }


@app.post("/api/friends/requests/{request_id}/accept")
async def accept_friend_req(request_id: str, request: Request) -> dict:
    """Accept an incoming friend request."""
    active = _require_active_profile(request)
    ok = respond_friend_request(active["id"], request_id, accept=True)
    if not ok:
        raise HTTPException(status_code=404, detail="Friend request not found")
    return list_friend_state(active["id"])


@app.post("/api/friends/requests/{request_id}/decline")
async def decline_friend_req(request_id: str, request: Request) -> dict:
    """Decline an incoming friend request."""
    active = _require_active_profile(request)
    ok = respond_friend_request(active["id"], request_id, accept=False)
    if not ok:
        raise HTTPException(status_code=404, detail="Friend request not found")
    return list_friend_state(active["id"])


@app.delete("/api/friends/requests/{request_id}")
async def remove_outgoing_request(request_id: str, request: Request) -> dict:
    """Cancel/remove an outgoing friend request."""
    active = _require_active_profile(request)
    ok = cancel_friend_request(active["id"], request_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Outgoing request not found")
    return list_friend_state(active["id"])


@app.delete("/api/friends/{friend_id}")
async def remove_friend(friend_id: str, request: Request) -> dict:
    """Unfriend an existing friend."""
    active = _require_active_profile(request)
    ok = unfriend(active["id"], friend_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Friendship not found")
    return list_friend_state(active["id"])


@app.get("/api/friends/{friend_id}")
async def get_friend_detail(friend_id: str, request: Request) -> dict:
    """View a friend's profile and their public projects."""
    active = _require_active_profile(request)
    data = get_friend_profile_and_projects(active["id"], friend_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Friend not found")
    return data


# ---------------------------------------------------------------------------
# Friends Direct Chat & Group Chats
# ---------------------------------------------------------------------------

@app.get("/api/chats")
async def get_chats(request: Request) -> dict:
    """List direct and group chats for the signed-in user."""
    active = _require_active_profile(request)
    return {"rooms": list_chat_rooms(active["id"])}


@app.post("/api/chats/direct")
async def open_direct_chat(payload: DirectChatRequest, request: Request) -> dict:
    """Open or create a 1-on-1 chat with an accepted friend."""
    active = _require_active_profile(request)
    try:
        room = get_or_create_direct_chat(active["id"], payload.friend_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {
        "room": room,
        "rooms": list_chat_rooms(active["id"]),
    }


@app.post("/api/chats/group", status_code=201)
async def create_new_group_chat(payload: GroupChatCreate, request: Request) -> dict:
    """Create a group chat with selected friends."""
    active = _require_active_profile(request)
    try:
        room = create_group_chat(active["id"], payload.name, payload.member_ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {
        "room": room,
        "rooms": list_chat_rooms(active["id"]),
    }


@app.post("/api/chats/{room_id}/members")
async def add_members_to_group_route(
    room_id: str,
    payload: GroupMembersAddRequest,
    request: Request,
) -> dict:
    """Allow any member of a group chat to add anyone (friend or registered user) to the group."""
    active = _require_active_profile(request)
    try:
        room = add_group_members(
            active["id"],
            room_id,
            user_ids=payload.user_ids,
            username=payload.username,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "room": room,
        "rooms": list_chat_rooms(active["id"]),
    }


@app.delete("/api/chats/{room_id}/members/{member_id}")
async def remove_member_from_group_route(
    room_id: str,
    member_id: str,
    request: Request,
) -> dict:
    """Allow the group admin to remove any member from the group chat."""
    active = _require_active_profile(request)
    try:
        room = remove_group_member(active["id"], room_id, member_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "room": room,
        "rooms": list_chat_rooms(active["id"]),
    }


@app.post("/api/chats/{room_id}/leave")
async def leave_group_chat_route(room_id: str, request: Request) -> dict:
    """Allow any participant to leave a group conversation."""
    active = _require_active_profile(request)
    try:
        outcome = leave_group_chat(active["id"], room_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        **outcome,
        "rooms": list_chat_rooms(active["id"]),
    }


@app.get("/api/chats/{room_id}/messages")
async def read_room_messages(room_id: str, request: Request) -> dict:
    """Fetch messages for a chat room if the active user is a member."""
    active = _require_active_profile(request)
    data = get_chat_messages(active["id"], room_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Chat room not found")
    return data


@app.post("/api/chats/{room_id}/messages", status_code=201)
async def post_room_message(room_id: str, payload: ChatMessageCreate, request: Request) -> dict:
    """Send a text, image, or voice message to a chat room."""
    active = _require_active_profile(request)
    kind = (payload.message_type or "text").strip().lower()
    media = (payload.media_url or "").strip()
    if kind == "image":
        if not media.startswith("data:image/"):
            raise HTTPException(status_code=400, detail="Chat image must be a valid image file.")
    elif kind == "voice":
        if not media.startswith(("data:audio/", "data:video/webm")):
            raise HTTPException(status_code=400, detail="Voice message must be a valid audio clip.")
    elif kind != "text":
        raise HTTPException(status_code=400, detail="Unsupported message type.")

    try:
        msg = send_chat_message(
            active["id"],
            room_id,
            payload.content,
            message_type=kind,
            media_url=media,
            reply_to_id=payload.reply_to_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if msg is None:
        raise HTTPException(status_code=404, detail="Chat room not found")
    return {"message": msg}


@app.patch("/api/chats/{room_id}/messages/{message_id}")
async def edit_room_message_route(
    room_id: str,
    message_id: str,
    payload: ChatMessageUpdate,
    request: Request,
) -> dict:
    """Edit the content/caption of a message sent by the signed-in user."""
    active = _require_active_profile(request)
    try:
        updated = edit_chat_message(active["id"], room_id, message_id, payload.content)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"message": updated}


@app.delete("/api/chats/{room_id}/messages/{message_id}")
async def unsend_room_message_route(
    room_id: str,
    message_id: str,
    request: Request,
) -> dict:
    """Unsend a message sent by the signed-in user for all chat participants."""
    active = _require_active_profile(request)
    try:
        unsend_chat_message(active["id"], room_id, message_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    room_data = get_chat_messages(active["id"], room_id) or {"room": None, "messages": []}
    return {
        "deleted_id": message_id,
        "room": room_data["room"],
        "messages": room_data["messages"],
        "rooms": list_chat_rooms(active["id"]),
    }


@app.post("/api/chats/messages/{message_id}/forward")
async def forward_message_route(
    message_id: str,
    payload: ChatMessageForwardRequest,
    request: Request,
) -> dict:
    """Forward a text, voice, or image message to one or more chats or friends."""
    active = _require_active_profile(request)
    try:
        forwarded = forward_chat_message(
            active["id"],
            message_id,
            target_room_ids=payload.target_room_ids,
            target_friend_ids=payload.target_friend_ids,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "forwarded": forwarded,
        "forwarded_count": len(forwarded),
        "rooms": list_chat_rooms(active["id"]),
    }


@app.delete("/api/chats/{room_id}/messages")
async def clear_chat_messages_route(room_id: str, request: Request) -> dict:
    """Clear all messages in a direct or group conversation while preserving members."""
    active = _require_active_profile(request)
    try:
        deleted_count = clear_chat_messages(active["id"], room_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    data = get_chat_messages(active["id"], room_id)
    return {
        "cleared_room_id": room_id,
        "deleted_count": deleted_count,
        "room": data["room"] if data else None,
        "messages": data["messages"] if data else [],
        "rooms": list_chat_rooms(active["id"]),
    }


@app.delete("/api/chats/{room_id}")
async def delete_whole_chat_route(room_id: str, request: Request) -> dict:
    """Allow any participant to delete an entire direct or group conversation."""
    active = _require_active_profile(request)
    try:
        delete_chat_room(active["id"], room_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "deleted_room_id": room_id,
        "rooms": list_chat_rooms(active["id"]),
    }


@app.post("/api/chats/{room_id}/pin")
async def pin_chat_room_route(
    room_id: str,
    request: Request,
    payload: Optional[ChatPinToggleRequest] = None,
) -> dict:
    """Pin or unpin a conversation in the active user's chat sidebar."""
    active = _require_active_profile(request)
    try:
        room = toggle_pin_chat_room(
            active["id"],
            room_id,
            pinned=payload.pinned if payload is not None else None,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "room": room,
        "is_pinned": room["is_pinned"],
        "rooms": list_chat_rooms(active["id"]),
    }


@app.post("/api/chats/{room_id}/messages/{message_id}/pin")
async def pin_chat_message_route(
    room_id: str,
    message_id: str,
    request: Request,
    payload: Optional[ChatPinToggleRequest] = None,
) -> dict:
    """Pin or unpin any text, voice, or image message inside a chat room."""
    active = _require_active_profile(request)
    try:
        updated = toggle_pin_chat_message(
            active["id"],
            room_id,
            message_id,
            pinned=payload.pinned if payload is not None else None,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    room_data = get_chat_messages(active["id"], room_id) or {"room": None, "messages": []}
    return {
        "message": updated,
        "room": room_data["room"],
        "messages": room_data["messages"],
    }


# ---------------------------------------------------------------------------
# Secret Developer / Mentor Admin Portal Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/admin/status")
async def admin_auth_status(request: Request) -> dict:
    """Check whether current browser holds an authenticated admin session."""
    return {"authenticated": _is_admin(request)}


@app.post("/api/admin/login")
async def admin_portal_login(
    payload: AdminLoginRequest, request: Request, response: Response
) -> dict:
    """Authenticate into the secret Admin Portal with the admin password."""
    if not verify_admin_password(payload.password):
        raise HTTPException(status_code=401, detail="Invalid admin password.")
    token = create_admin_session()
    response.set_cookie(
        key=ADMIN_COOKIE,
        value=token,
        max_age=12 * 3600,
        **_cookie_security(request),
    )
    return {"authenticated": True, "admin_token": token}


@app.post("/api/admin/logout")
async def admin_portal_logout(request: Request, response: Response) -> dict:
    """Lock the Admin Portal session."""
    token = _extract_admin_token(request)
    if token:
        delete_admin_session(token)
    sec = _cookie_security(request)
    response.delete_cookie(ADMIN_COOKIE, path="/", samesite=sec["samesite"], secure=sec["secure"])
    return {"authenticated": False}


@app.post("/api/admin/password")
async def admin_portal_change_password(
    payload: AdminPasswordChange,
    request: Request,
) -> dict:
    """Change the Admin Portal password from inside an authenticated session."""
    _require_admin(request)
    try:
        ok = change_admin_password(payload.current_password, payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=401, detail="Current admin password is incorrect.")
    return {"updated": True, "message": "Admin password updated successfully."}


@app.get("/api/admin/overview")
async def admin_portal_overview(request: Request) -> dict:
    """Return all user accounts, guest projects, and platform stats."""
    _require_admin(request)
    return admin_list_users_overview()


@app.get("/api/admin/users/{user_id}")
async def admin_portal_user_detail(user_id: str, request: Request) -> dict:
    """Return complete user data (projects, live workspace, friends, chats)."""
    _require_admin(request)
    data = admin_get_user_full_data(user_id)
    if data is None:
        raise HTTPException(status_code=404, detail="User not found")
    return data


@app.get("/api/admin/chats/{room_id}/messages")
async def admin_portal_read_chat(room_id: str, request: Request) -> dict:
    """Inspect messages inside any chat room as Admin."""
    _require_admin(request)
    data = admin_get_chat_messages(room_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Chat room not found")
    return data


@app.post("/api/admin/impersonate/{user_id}")
async def admin_impersonate_user(
    user_id: str,
    request: Request,
    response: Response,
) -> dict:
    """Switch current browser's active user session to target account while keeping admin session."""
    _require_admin(request)
    profile = get_profile(user_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="User not found")
    token = _issue_session_cookie(response, profile["id"], request)
    return {
        "active_profile": profile,
        "session_token": token,
    }


@app.delete("/api/admin/users/{user_id}")
async def admin_remove_user(user_id: str, request: Request) -> dict:
    """Delete any user account from the Admin Portal."""
    _require_admin(request)
    if not delete_profile(user_id):
        raise HTTPException(status_code=404, detail="User not found")
    return {"deleted": True, "id": user_id}


FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists() and not settings.public_frontend_url:
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_spa(full_path: str):
    """Redirect UI traffic to GitHub Pages when configured, else serve local SPA/API info."""
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    if settings.public_frontend_url:
        return RedirectResponse(url=settings.public_frontend_url, status_code=307)
    if FRONTEND_DIST.exists():
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST):
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
    return {"service": "ray-compiler-api", "status": "ok"}
