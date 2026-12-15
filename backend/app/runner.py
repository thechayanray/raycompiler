"""Multi-language execution engine supporting local sandboxing and hidden Colab proxy."""

import asyncio
import base64
import codecs
from contextlib import suppress
from dataclasses import dataclass, field
import fcntl
import os
from pathlib import Path
import pty
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time
from typing import Any, Optional

import httpx

from .config import Settings, settings
from .languages import LANGUAGES, LanguageSpec, get_augmented_path, is_locally_available
from .packages import (
    CPP_INCLUDE_DIR,
    GO_LIBS_DIR,
    GO_WORKSPACE_DIR,
    JAVA_LIBS_DIR,
    MPL_CONFIG_DIR,
    NODE_LIBS_DIR,
    NLTK_DATA_DIR,
    PHP_LIBS_DIR,
    PYTHON_LIBS_DIR,
    RUBY_LIBS_DIR,
    RUNTIMES_DIR,
    SYSTEM_NLTK_DIR,
    USER_LIBS_DIR,
    detect_missing_data_file,
    detect_missing_library,
    ensure_cpp_bits_header,
    install_package,
)

RUNTIME_HOOKS_DIR = Path(__file__).resolve().parent / "runtime_hooks"
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_OUTPUT_IMAGES = 8

try:
    import certifi as _certifi_mod

    _CERTIFI_CA_PATH: Optional[str] = _certifi_mod.where() or None
except Exception:
    _CERTIFI_CA_PATH = None

_MPL_DIR_CREATED = False


@dataclass
class ExecutionResult:
    """Normalized execution output returned to API callers."""

    status: str  # "success" | "compile_error" | "runtime_error" | "timeout" | "unavailable"
    stdout: str
    stderr: str
    compile_output: str
    exit_code: Optional[int]
    duration_ms: int
    missing_library: Optional[str] = None
    missing_package: Optional[str] = None
    missing_data_file: Optional[str] = None
    images: list[str] = field(default_factory=list)
    html_preview: Optional[str] = None
    auto_installed_packages: list[str] = field(default_factory=list)


def _truncate(text: str, limit: int) -> str:
    """Truncate runaway stdout/stderr safely."""
    if len(text) <= limit:
        return text
    return text[:limit] + "\n... [output truncated]"


def _detect_java_classname(code: str) -> str:
    """Extract the entry class containing main(), public class, or first class name for Java source."""
    public_match = re.search(r"\bpublic\s+class\s+([A-Za-z_][A-Za-z0-9_]*)", code)
    if public_match:
        return public_match.group(1)
    class_matches = list(re.finditer(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", code))
    main_match = re.search(r"\bpublic\s+static\s+void\s+main\s*\(", code)
    if main_match and len(class_matches) > 1:
        main_pos = main_match.start()
        preceding = [m for m in class_matches if m.start() < main_pos]
        if preceding:
            return preceding[-1].group(1)
    if class_matches:
        return class_matches[0].group(1)
    return "Main"


def _detect_java_package(code: str) -> str:
    """Extract optional package declaration from Java source."""
    for line in code.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
            continue
        m = re.match(r"^package\s+([A-Za-z_][A-Za-z0-9_.]*)\s*;", stripped)
        if m:
            return m.group(1)
        break
    return ""


def _uses_js_esm(code: str) -> bool:
    """Return True when JavaScript source uses ES Module syntax or top-level await."""
    if re.search(r"\b(?:module\.exports|require\s*\()", code):
        return False
    return bool(re.search(r"(?:^|\n)\s*(?:import|export)\s+[^\n]*from\s+['\"]|(?:^|\n)\s*export\s+(?:default|const|let|var|function|async|class)\b|(?:^|\n)\s*await\s+", code))


def _detect_c_cpp_link_flags(code: str) -> list[str]:
    """Infer system library linker flags from C/C++ #include headers."""
    flags: list[str] = []
    if re.search(r"#\s*include\s*[<\"](?:sqlite3\.h)[>\"]", code):
        flags.append("-lsqlite3")
    if re.search(r"#\s*include\s*[<\"](?:openssl/)", code):
        flags.extend(["-lssl", "-lcrypto"])
    if re.search(r"#\s*include\s*[<\"](?:curl/)", code):
        flags.append("-lcurl")
    if re.search(r"#\s*include\s*[<\"](?:zlib\.h)[>\"]", code):
        flags.append("-lz")
    return flags


def _resolve_effective_timeout(
    language: str,
    code: str,
    base_timeout: int,
    requested_timeout: Optional[int] = None,
) -> int:
    """Compute execution timeout with automatic boost for heavy compiles/ML workloads."""
    if requested_timeout is not None:
        return max(5, min(int(requested_timeout), 240))
    if language == "python" and re.search(
        r"\b(?:torch|tensorflow|sklearn|cv2|scipy|pandas|matplotlib|seaborn|wordcloud|statsmodels|nltk|pyarrow)\b",
        code,
    ):
        return max(base_timeout, 120)
    if language in {"cpp", "c", "java", "go", "rust"} and (
        len(code) > 800
        or re.search(r"#\s*include\s*[<\"](?:nlohmann|Eigen|httplib|doctest|curl|openssl|sqlite3)", code)
        or (language in {"java", "go"} and "import " in code)
    ):
        return max(base_timeout, 120)
    return base_timeout


def _resolve_commands(
    spec: LanguageSpec,
    workdir: Path,
    code: str,
    exec_path: Optional[str] = None,
    args: Optional[list[str]] = None,
) -> tuple[Path, Optional[list[str]], list[str]]:
    """Resolve source file path, compile command, and run command inside workdir."""
    java_pkg = ""
    if spec.id == "java":
        classname = _detect_java_classname(code)
        java_pkg = _detect_java_package(code)
        src_path = workdir / f"{classname}.java"
        out_path = workdir / classname
    elif spec.id == "javascript":
        ext = ".mjs" if _uses_js_esm(code) else ".js"
        src_path = workdir / f"main{ext}"
        out_path = workdir / "program.out"
        classname = "Main"
    elif spec.id == "typescript":
        src_path = workdir / spec.filename
        out_path = workdir / "main.js"
        cli_args = [str(a) for a in (args or [])][:32]
        tsx_bin = shutil.which("tsx", path=exec_path)
        if tsx_bin:
            return src_path, None, [tsx_bin, str(src_path), *cli_args]
        tsc_bin = shutil.which("tsc", path=exec_path)
        if tsc_bin:
            return (
                src_path,
                [tsc_bin, "--target", "ES2022", "--module", "commonjs", "--outDir", str(workdir), str(src_path)],
                ["node", str(out_path), *cli_args],
            )
        return src_path, None, ["node", str(src_path), *cli_args]
    else:
        src_path = workdir / spec.filename
        out_path = workdir / "program.out"
        classname = "Main"

    replacements = {
        "{file}": str(src_path),
        "{out}": str(out_path),
        "{workdir}": str(workdir),
        "{classname}": f"{java_pkg}.{classname}" if (spec.id == "java" and java_pkg) else (classname if spec.id == "java" else "Main"),
    }

    def _expand(parts: list[str]) -> list[str]:
        return [replacements.get(part, part) for part in parts]

    extra_link_flags = _detect_c_cpp_link_flags(code) if spec.id in {"cpp", "c"} else []
    compile_cmd = _expand(spec.compile_cmd) if spec.compile_cmd else None
    if spec.id == "cpp" and compile_cmd:
        cpp_inc = ensure_cpp_bits_header()
        compile_cmd = [compile_cmd[0], f"-I{cpp_inc}", *compile_cmd[1:], *extra_link_flags]
    if spec.id == "c" and compile_cmd:
        extra_c_flags = [f"-I{CPP_INCLUDE_DIR}"] if CPP_INCLUDE_DIR.exists() else []
        compile_cmd = [compile_cmd[0], *extra_c_flags, *compile_cmd[1:], "-lm", "-pthread", *extra_link_flags]
    if spec.id == "java":
        java_cp_entries = [str(workdir)]
        if JAVA_LIBS_DIR.exists() and any(JAVA_LIBS_DIR.glob("*.jar")):
            java_cp_entries.append(f"{JAVA_LIBS_DIR}/*")
        java_cp = os.pathsep.join(java_cp_entries)
        if compile_cmd:
            compile_cmd = [
                compile_cmd[0],
                "-J-Xmx192m",
                "-J-XX:ActiveProcessorCount=1",
                "-J-XX:TieredStopAtLevel=1",
                "-J-Xshare:auto",
                "-cp",
                java_cp,
                "-d",
                str(workdir),
                *compile_cmd[1:],
            ]

    run_cmd = _expand(spec.run_cmd)
    if spec.id == "python":
        run_cmd = [sys.executable, str(src_path)]
    elif spec.id == "java":
        java_cp_entries = [str(workdir)]
        if JAVA_LIBS_DIR.exists() and any(JAVA_LIBS_DIR.glob("*.jar")):
            java_cp_entries.append(f"{JAVA_LIBS_DIR}/*")
        run_cmd = [
            run_cmd[0],
            "-Xmx192m",
            "-XX:ActiveProcessorCount=1",
            "-XX:TieredStopAtLevel=1",
            "-Xshare:auto",
            "-cp",
            os.pathsep.join(java_cp_entries),
            replacements["{classname}"],
        ]
    elif spec.id == "php":
        autoload = PHP_LIBS_DIR / "vendor" / "autoload.php"
        if autoload.exists():
            run_cmd = [run_cmd[0], "-d", f"auto_prepend_file={autoload}", str(src_path)]

    if args:
        run_cmd.extend(str(a) for a in args[:32])

    search_path = exec_path or get_augmented_path()
    if compile_cmd and not Path(compile_cmd[0]).is_absolute():
        resolved = shutil.which(compile_cmd[0], path=search_path)
        if resolved:
            compile_cmd = [resolved, *compile_cmd[1:]]
    if run_cmd and not Path(run_cmd[0]).is_absolute():
        resolved = shutil.which(run_cmd[0], path=search_path)
        if resolved:
            run_cmd = [resolved, *run_cmd[1:]]
    return src_path, compile_cmd, run_cmd


def _build_exec_env(
    language: str,
    images_dir: Optional[Path] = None,
    theme: str = "dark",
) -> dict[str, str]:
    """Attach runtime hooks and isolated library paths to subprocess env."""
    env = os.environ.copy()
    env["PATH"] = get_augmented_path()
    py_paths: list[str] = []
    if language == "python":
        if RUNTIME_HOOKS_DIR.exists():
            py_paths.append(str(RUNTIME_HOOKS_DIR))
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["MPLBACKEND"] = "Agg"
        env["RAY_THEME"] = "light" if theme == "light" else "dark"
        global _MPL_DIR_CREATED
        if not _MPL_DIR_CREATED:
            MPL_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            _MPL_DIR_CREATED = True
        env["MPLCONFIGDIR"] = str(MPL_CONFIG_DIR)
        nltk_dirs = [str(p) for p in (NLTK_DATA_DIR, SYSTEM_NLTK_DIR) if p.exists()]
        existing_nltk = env.get("NLTK_DATA", "").strip()
        if existing_nltk and existing_nltk not in nltk_dirs:
            nltk_dirs.append(existing_nltk)
        if nltk_dirs:
            env["RAY_NLTK_DATA_DIRS"] = os.pathsep.join(nltk_dirs)
            if "NLTK_DATA" not in env:
                env["NLTK_DATA"] = nltk_dirs[0]
        if _CERTIFI_CA_PATH:
            env["SSL_CERT_FILE"] = _CERTIFI_CA_PATH
            env["REQUESTS_CA_BUNDLE"] = _CERTIFI_CA_PATH
        if images_dir is not None:
            env["RAY_IMAGE_DIR"] = str(images_dir)

    if PYTHON_LIBS_DIR.exists():
        py_paths.append(str(PYTHON_LIBS_DIR))
    if py_paths:
        existing_py = env.get("PYTHONPATH", "")
        if existing_py:
            py_paths.append(existing_py)
        env["PYTHONPATH"] = os.pathsep.join(py_paths)

    node_modules = NODE_LIBS_DIR / "node_modules"
    if node_modules.exists():
        existing_node = env.get("NODE_PATH", "")
        env["NODE_PATH"] = (
            f"{node_modules}{os.pathsep}{existing_node}" if existing_node else str(node_modules)
        )
    if language == "ruby" and RUBY_LIBS_DIR.exists():
        env["GEM_HOME"] = str(RUBY_LIBS_DIR)
        existing_gem = env.get("GEM_PATH", "")
        env["GEM_PATH"] = (
            f"{RUBY_LIBS_DIR}{os.pathsep}{existing_gem}" if existing_gem else str(RUBY_LIBS_DIR)
        )
    if language == "go":
        GO_LIBS_DIR.mkdir(parents=True, exist_ok=True)
        go_cache = GO_LIBS_DIR / "cache"
        go_cache.mkdir(parents=True, exist_ok=True)
        env["GOPATH"] = str(GO_LIBS_DIR)
        env["GOMODCACHE"] = str(GO_LIBS_DIR / "pkg" / "mod")
        env["GOCACHE"] = str(go_cache)
        env["GOTOOLCHAIN"] = "local"
        env["GOMAXPROCS"] = "1"
        env["CGO_ENABLED"] = "0"
        if (RUNTIMES_DIR / "go").exists():
            env["GOROOT"] = str(RUNTIMES_DIR / "go")
    if language == "java" and (RUNTIMES_DIR / "jdk" / "Contents" / "Home").exists():
        env["JAVA_HOME"] = str(RUNTIMES_DIR / "jdk" / "Contents" / "Home")
    if language == "rust":
        if (RUNTIMES_DIR / "rustup").exists():
            env["RUSTUP_HOME"] = str(RUNTIMES_DIR / "rustup")
        if (RUNTIMES_DIR / "cargo").exists():
            env["CARGO_HOME"] = str(RUNTIMES_DIR / "cargo")
    return env


def _collect_output_images(images_dir: Path) -> list[str]:
    """Encode captured plot/image PNG files into data URLs."""
    if not images_dir.exists():
        return []
    urls: list[str] = []
    for path in sorted(images_dir.glob("*.png"))[:MAX_OUTPUT_IMAGES]:
        try:
            raw = path.read_bytes()
            if 0 < len(raw) <= MAX_IMAGE_BYTES:
                b64 = base64.b64encode(raw).decode("ascii")
                urls.append(f"data:image/png;base64,{b64}")
        except OSError:
            continue
    return urls


def _prepare_workdir_links(language: str, workdir: Path, code: str = "") -> None:
    """Link or copy isolated language dependency manifests into temporary execution workdir."""
    if language in {"javascript", "typescript"}:
        node_modules = NODE_LIBS_DIR / "node_modules"
        if node_modules.exists():
            with suppress(OSError):
                (workdir / "node_modules").symlink_to(node_modules, target_is_directory=True)
    elif language == "go":
        needs_third_party = bool(re.search(r'"[A-Za-z0-9.-]+\.[A-Za-z]{2,}/', code))
        go_mod = GO_WORKSPACE_DIR / "go.mod"
        if needs_third_party and go_mod.exists():
            with suppress(OSError):
                shutil.copy2(go_mod, workdir / "go.mod")
            go_sum = GO_WORKSPACE_DIR / "go.sum"
            if go_sum.exists():
                with suppress(OSError):
                    shutil.copy2(go_sum, workdir / "go.sum")
    elif language == "php":
        vendor_dir = PHP_LIBS_DIR / "vendor"
        if vendor_dir.exists():
            with suppress(OSError):
                (workdir / "vendor").symlink_to(vendor_dir, target_is_directory=True)


def _write_data_files(
    workdir: Path,
    data_files: Optional[list[dict[str, str]]],
    reserved_names: Optional[set[str]] = None,
) -> None:
    """Write uploaded or workspace-created data files safely into temporary execution workdir."""
    if not data_files:
        return
    reserved = reserved_names or set()
    root = workdir.resolve()
    total_bytes = 0
    max_total_bytes = 8 * 1024 * 1024
    for entry in data_files[:25]:
        if not isinstance(entry, dict):
            continue
        raw_name = str(entry.get("name", "")).strip().replace("\\", "/").lstrip("/")
        if not raw_name:
            continue
        rel = Path(raw_name)
        if rel.is_absolute() or ".." in rel.parts or raw_name in reserved:
            continue
        dest = (root / rel).resolve()
        if root not in dest.parents:
            continue
        content = str(entry.get("content", ""))
        payload_bytes: bytes
        b64_match = re.match(r"^data:[^;]+;base64,(.+)$", content, flags=re.S)
        if b64_match:
            try:
                payload_bytes = base64.b64decode(b64_match.group(1), validate=True)
            except Exception:
                payload_bytes = content.encode("utf-8", errors="replace")
        else:
            payload_bytes = content.encode("utf-8")
        if total_bytes + len(payload_bytes) > max_total_bytes:
            break
        total_bytes += len(payload_bytes)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(payload_bytes)


def _run_subprocess_in_group(
    cmd: list[str],
    cwd: Path,
    env: dict[str, str],
    stdin_data: Optional[str],
    timeout_seconds: int,
) -> tuple[int, str, str, bool]:
    """Run subprocess in its own process group so timeouts reap child compilers cleanly."""
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(input=stdin_data, timeout=timeout_seconds)
        return proc.returncode, out or "", err or "", False
    except subprocess.TimeoutExpired as exc:
        _kill_process_group(proc)
        partial_out = exc.stdout if isinstance(exc.stdout, str) else ""
        partial_err = exc.stderr if isinstance(exc.stderr, str) else ""
        with suppress(Exception):
            rem_out, rem_err = proc.communicate(timeout=2)
            partial_out = partial_out or rem_out or ""
            partial_err = partial_err or rem_err or ""
        return 1, partial_out, partial_err, True


def execute_local(
    language: str,
    code: str,
    stdin: str = "",
    cfg: Settings = settings,
    theme: str = "dark",
    timeout_seconds: Optional[int] = None,
    args: Optional[list[str]] = None,
    data_files: Optional[list[dict[str, str]]] = None,
) -> ExecutionResult:
    """Compile (if needed) and execute code in an isolated temporary directory."""
    spec = LANGUAGES.get(language)
    if spec is None:
        return ExecutionResult(
            status="unavailable",
            stdout="",
            stderr=f"Unsupported language: {language}",
            compile_output="",
            exit_code=None,
            duration_ms=0,
        )

    if not is_locally_available(spec):
        missing = [b for b in spec.required_bins if shutil.which(b, path=get_augmented_path()) is None]
        return ExecutionResult(
            status="unavailable",
            stdout="",
            stderr=f"Runtime not available on this host for {spec.name} (missing: {', '.join(missing)}).",
            compile_output="",
            exit_code=None,
            duration_ms=0,
        )

    if not code.strip():
        return ExecutionResult(
            status="runtime_error",
            stdout="",
            stderr="No code detected in the editor. Write some code before running.",
            compile_output="",
            exit_code=1,
            duration_ms=0,
        )

    if language == "html":
        return ExecutionResult(
            status="success",
            stdout="HTML5 document rendered cleanly in live preview.",
            stderr="",
            compile_output="",
            exit_code=0,
            duration_ms=1,
            html_preview=code,
        )

    started = time.perf_counter()
    effective_timeout = _resolve_effective_timeout(
        language, code, cfg.execution_timeout_seconds, timeout_seconds
    )
    with tempfile.TemporaryDirectory(prefix="ray_exec_") as tmp_dir:
        workdir = Path(tmp_dir)
        images_dir = workdir / ".ray_images"
        exec_env = _build_exec_env(
            language,
            images_dir if language == "python" else None,
            theme=theme,
        )
        exec_env["RAY_DATA_DIR"] = str(workdir)

        _prepare_workdir_links(language, workdir, code)

        src_path, compile_cmd, run_cmd = _resolve_commands(
            spec, workdir, code, exec_env.get("PATH"), args=args
        )
        _write_data_files(workdir, data_files, {src_path.name})
        src_path.write_text(code, encoding="utf-8")

        if compile_cmd:
            comp_rc, comp_out, comp_err, comp_timed_out = _run_subprocess_in_group(
                compile_cmd,
                workdir,
                exec_env,
                None,
                effective_timeout,
            )
            if comp_timed_out:
                elapsed = int((time.perf_counter() - started) * 1000)
                return ExecutionResult(
                    status="timeout",
                    stdout="",
                    stderr=f"Compilation timed out after {effective_timeout}s.",
                    compile_output="",
                    exit_code=None,
                    duration_ms=elapsed,
                )

            if comp_rc != 0:
                elapsed = int((time.perf_counter() - started) * 1000)
                compile_msg = _truncate((comp_err or comp_out).strip(), cfg.max_output_chars)
                missing_lib, missing_pkg = detect_missing_library(language, "", compile_msg)
                return ExecutionResult(
                    status="compile_error",
                    stdout="",
                    stderr="",
                    compile_output=compile_msg,
                    exit_code=comp_rc,
                    duration_ms=elapsed,
                    missing_library=missing_lib,
                    missing_package=missing_pkg,
                )

        run_rc, run_out, run_err, run_timed_out = _run_subprocess_in_group(
            run_cmd,
            workdir,
            exec_env,
            stdin,
            effective_timeout,
        )
        if run_timed_out:
            elapsed = int((time.perf_counter() - started) * 1000)
            return ExecutionResult(
                status="timeout",
                stdout=_truncate(run_out, cfg.max_output_chars),
                stderr=f"Execution timed out after {effective_timeout}s.",
                compile_output="",
                exit_code=None,
                duration_ms=elapsed,
            )

        elapsed = int((time.perf_counter() - started) * 1000)
        stdout = _truncate(run_out, cfg.max_output_chars)
        stderr = _truncate(run_err, cfg.max_output_chars)
        images = _collect_output_images(images_dir) if language == "python" else []
        status = "success" if run_rc == 0 else "runtime_error"
        missing_lib, missing_pkg = (
            detect_missing_library(language, stderr, "") if run_rc != 0 else (None, None)
        )
        missing_data = (
            detect_missing_data_file(language, stderr, "")
            if (run_rc != 0 and not missing_pkg)
            else None
        )
        return ExecutionResult(
            status=status,
            stdout=stdout,
            stderr=stderr,
            compile_output="",
            exit_code=run_rc,
            duration_ms=elapsed,
            missing_library=missing_lib,
            missing_package=missing_pkg,
            missing_data_file=missing_data,
            images=images,
        )


async def execute_via_colab(
    language: str,
    code: str,
    stdin: str = "",
    cfg: Settings = settings,
) -> Optional[ExecutionResult]:
    """Forward execution transparently to the private Colab bridge if configured.

    Returns None when the bridge is unreachable or misconfigured so hybrid mode
    can fall back gracefully without revealing internal infrastructure details.
    """
    if not cfg.colab_bridge_url:
        return None

    headers = {"Content-Type": "application/json"}
    if cfg.colab_bridge_secret:
        headers["Authorization"] = f"Bearer {cfg.colab_bridge_secret}"

    timeout = httpx.Timeout(cfg.execution_timeout_seconds + 10.0, connect=5.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                f"{cfg.colab_bridge_url}/run",
                json={"language": language, "code": code, "stdin": stdin},
                headers=headers,
            )
        if resp.status_code != 200:
            return None
        data = resp.json()
        stdout = _truncate(str(data.get("stdout", "")), cfg.max_output_chars)
        stderr = _truncate(str(data.get("stderr", "")), cfg.max_output_chars)
        compile_out = _truncate(str(data.get("compile_output", "")), cfg.max_output_chars)
        missing_lib, missing_pkg = detect_missing_library(language, stderr, compile_out)
        raw_images = data.get("images")
        images = (
            [str(item) for item in raw_images if isinstance(item, str)][:MAX_OUTPUT_IMAGES]
            if isinstance(raw_images, list)
            else []
        )
        return ExecutionResult(
            status=str(data.get("status", "runtime_error")),
            stdout=stdout,
            stderr=stderr,
            compile_output=compile_out,
            exit_code=data.get("exit_code"),
            duration_ms=int(data.get("duration_ms", 0)),
            missing_library=data.get("missing_library") or missing_lib,
            missing_package=data.get("missing_package") or missing_pkg,
            missing_data_file=data.get("missing_data_file")
            or (detect_missing_data_file(language, stderr, compile_out) if not missing_pkg else None),
            images=images,
        )
    except (httpx.HTTPError, ValueError):
        return None


async def execute_code(
    language: str,
    code: str,
    stdin: str = "",
    cfg: Settings = settings,
    theme: str = "dark",
    timeout_seconds: Optional[int] = None,
    auto_install: bool = False,
    args: Optional[list[str]] = None,
    data_files: Optional[list[dict[str, str]]] = None,
) -> ExecutionResult:
    """Route execution according to server configuration without exposing backend details."""
    if language not in LANGUAGES:
        return ExecutionResult(
            status="unavailable",
            stdout="",
            stderr=f"Unsupported language: {language}",
            compile_output="",
            exit_code=None,
            duration_ms=0,
        )

    attempted_installs: set[str] = set()
    auto_installed: list[str] = []

    async def _run_once() -> ExecutionResult:
        if cfg.execution_mode in {"colab", "hybrid"} and cfg.colab_bridge_url:
            remote_result = await execute_via_colab(language, code, stdin, cfg)
            if remote_result is not None:
                return remote_result
            if cfg.execution_mode == "colab":
                return ExecutionResult(
                    status="unavailable",
                    stdout="",
                    stderr="Execution engine is temporarily unavailable. Please try again shortly.",
                    compile_output="",
                    exit_code=None,
                    duration_ms=0,
                )

        if cfg.execution_mode == "colab" and not cfg.colab_bridge_url:
            return ExecutionResult(
                status="unavailable",
                stdout="",
                stderr="Execution engine is not configured on the server.",
                compile_output="",
                exit_code=None,
                duration_ms=0,
            )

        return await asyncio.to_thread(
            execute_local,
            language,
            code,
            stdin,
            cfg,
            theme,
            timeout_seconds,
            args,
            data_files,
        )

    result = await _run_once()
    while (
        auto_install
        and len(auto_installed) < 3
        and result.status in {"compile_error", "runtime_error"}
        and result.missing_package
        and result.missing_package not in attempted_installs
    ):
        pkg = result.missing_package
        attempted_installs.add(pkg)
        ok, _msg = await install_package(language, pkg, cfg)
        if not ok:
            break
        auto_installed.append(pkg)
        result = await _run_once()

    if auto_installed:
        result.auto_installed_packages = auto_installed
    return result


def _configure_pty_slave(slave_fd: int) -> None:
    """Disable echo and CR-LF translation so prompts flush unbuffered cleanly."""
    try:
        attrs = termios.tcgetattr(slave_fd)
        attrs[1] = attrs[1] & ~termios.ONLCR  # oflag: keep \n as \n
        attrs[3] = attrs[3] & ~termios.ECHO   # lflag: client renders typed input itself
        termios.tcsetattr(slave_fd, termios.TCSANOW, attrs)
    except Exception:
        pass


def _kill_process_group(proc: subprocess.Popen[bytes]) -> None:
    with suppress(Exception):
        os.killpg(proc.pid, signal.SIGKILL)
    with suppress(Exception):
        proc.kill()


async def execute_interactive_ws(
    websocket: Any,
    language: str,
    code: str,
    initial_stdin: str = "",
    cfg: Settings = settings,
    theme: str = "dark",
    timeout_seconds: Optional[int] = None,
    auto_install: bool = False,
    args: Optional[list[str]] = None,
    data_files: Optional[list[dict[str, str]]] = None,
) -> None:
    """Stream stdout/stderr in real time over WebSocket with interactive PTY stdin support."""
    spec = LANGUAGES.get(language)
    if spec is None:
        await websocket.send_json({
            "type": "done",
            "result": {
                "status": "unavailable",
                "stdout": "",
                "stderr": f"Unsupported language: {language}",
                "compile_output": "",
                "exit_code": None,
                "duration_ms": 0,
                "missing_library": None,
                "missing_package": None,
                "images": [],
            },
        })
        return

    if not is_locally_available(spec):
        missing = [b for b in spec.required_bins if shutil.which(b, path=get_augmented_path()) is None]
        await websocket.send_json({
            "type": "done",
            "result": {
                "status": "unavailable",
                "stdout": "",
                "stderr": f"Runtime not available on this host for {spec.name} (missing: {', '.join(missing)}).",
                "compile_output": "",
                "exit_code": None,
                "duration_ms": 0,
                "missing_library": None,
                "missing_package": None,
                "images": [],
            },
        })
        return

    if not code.strip():
        await websocket.send_json({
            "type": "done",
            "result": {
                "status": "runtime_error",
                "stdout": "",
                "stderr": "No code detected in the editor. Write some code before running.",
                "compile_output": "",
                "exit_code": 1,
                "duration_ms": 0,
                "missing_library": None,
                "missing_package": None,
                "images": [],
            },
        })
        return

    if language == "html":
        await websocket.send_json({
            "type": "done",
            "result": {
                "status": "success",
                "stdout": "HTML5 document rendered cleanly in live preview.",
                "stderr": "",
                "compile_output": "",
                "exit_code": 0,
                "duration_ms": 1,
                "missing_library": None,
                "missing_package": None,
                "images": [],
                "html_preview": code,
            },
        })
        return

    started = time.perf_counter()
    effective_timeout = _resolve_effective_timeout(
        language, code, cfg.execution_timeout_seconds, timeout_seconds
    )
    auto_installed: list[str] = []
    attempted_installs: set[str] = set()
    with tempfile.TemporaryDirectory(prefix="ray_exec_ws_") as tmp_dir:
        workdir = Path(tmp_dir)
        images_dir = workdir / ".ray_images"
        exec_env = _build_exec_env(
            language,
            images_dir if language == "python" else None,
            theme=theme,
        )
        exec_env["RAY_DATA_DIR"] = str(workdir)
        _prepare_workdir_links(language, workdir, code)

        src_path, compile_cmd, run_cmd = _resolve_commands(
            spec, workdir, code, exec_env.get("PATH"), args=args
        )
        _write_data_files(workdir, data_files, {src_path.name})
        src_path.write_text(code, encoding="utf-8")

        if compile_cmd:
            await websocket.send_json({"type": "status", "phase": "compiling"})
            while True:
                comp_rc, comp_out, comp_err, comp_timed_out = await asyncio.to_thread(
                    _run_subprocess_in_group,
                    compile_cmd,
                    workdir,
                    exec_env,
                    None,
                    effective_timeout,
                )
                if comp_timed_out:
                    elapsed = int((time.perf_counter() - started) * 1000)
                    await websocket.send_json({
                        "type": "done",
                        "result": {
                            "status": "timeout",
                            "stdout": "",
                            "stderr": f"Compilation timed out after {effective_timeout}s.",
                            "compile_output": "",
                            "exit_code": None,
                            "duration_ms": elapsed,
                            "missing_library": None,
                            "missing_package": None,
                            "images": [],
                            "auto_installed_packages": auto_installed,
                        },
                    })
                    return

                if comp_rc != 0:
                    compile_msg = _truncate((comp_err or comp_out).strip(), cfg.max_output_chars)
                    missing_lib, missing_pkg = detect_missing_library(language, "", compile_msg)
                    if (
                        auto_install
                        and len(auto_installed) < 3
                        and missing_pkg
                        and missing_pkg not in attempted_installs
                    ):
                        attempted_installs.add(missing_pkg)
                        await websocket.send_json({"type": "status", "phase": "installing"})
                        ok, _ = await install_package(language, missing_pkg, cfg)
                        if ok:
                            auto_installed.append(missing_pkg)
                            src_path, compile_cmd, run_cmd = _resolve_commands(
                                spec, workdir, code, exec_env.get("PATH"), args=args
                            )
                            continue
                    elapsed = int((time.perf_counter() - started) * 1000)
                    await websocket.send_json({
                        "type": "done",
                        "result": {
                            "status": "compile_error",
                            "stdout": "",
                            "stderr": "",
                            "compile_output": compile_msg,
                            "exit_code": comp_rc,
                            "duration_ms": elapsed,
                            "missing_library": missing_lib,
                            "missing_package": missing_pkg,
                            "images": [],
                            "auto_installed_packages": auto_installed,
                        },
                    })
                    return
                break

        await websocket.send_json({"type": "status", "phase": "running"})
        master_fd, slave_fd = pty.openpty()
        _configure_pty_slave(slave_fd)

        try:
            proc = subprocess.Popen(
                run_cmd,
                cwd=workdir,
                env=exec_env,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                start_new_session=True,
                close_fds=True,
            )
        except Exception as exc:
            os.close(master_fd)
            os.close(slave_fd)
            await websocket.send_json({
                "type": "done",
                "result": {
                    "status": "runtime_error",
                    "stdout": "",
                    "stderr": str(exc),
                    "compile_output": "",
                    "exit_code": 1,
                    "duration_ms": int((time.perf_counter() - started) * 1000),
                    "missing_library": None,
                    "missing_package": None,
                    "images": [],
                },
            })
            return

        os.close(slave_fd)
        flags = fcntl.fcntl(master_fd, fcntl.F_GETFL)
        fcntl.fcntl(master_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)

        if initial_stdin:
            with suppress(OSError):
                os.write(master_fd, initial_stdin.encode("utf-8"))

        stdout_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        stdout_buf: list[str] = []
        total_out_chars = 0
        max_session_seconds = max(effective_timeout, 120)
        last_activity = time.perf_counter()
        user_stopped = False
        timed_out = False

        async def _recv_client_commands() -> None:
            nonlocal last_activity, user_stopped, total_out_chars
            try:
                while proc.poll() is None:
                    msg = await websocket.receive_json()
                    mtype = msg.get("type")
                    if mtype == "stdin":
                        data = str(msg.get("data", ""))
                        last_activity = time.perf_counter()
                        if data and total_out_chars < cfg.max_output_chars:
                            stdout_buf.append(data)
                            total_out_chars += len(data)
                        with suppress(OSError):
                            os.write(master_fd, data.encode("utf-8"))
                    elif mtype == "eof":
                        last_activity = time.perf_counter()
                        with suppress(OSError):
                            os.write(master_fd, b"\x04")
                    elif mtype == "stop":
                        user_stopped = True
                        _kill_process_group(proc)
                        return
            except Exception:
                _kill_process_group(proc)

        recv_task = asyncio.create_task(_recv_client_commands())

        def _drain_pty() -> list[dict[str, str]]:
            nonlocal total_out_chars, last_activity
            events: list[dict[str, str]] = []
            while True:
                try:
                    raw = os.read(master_fd, 4096)
                except BlockingIOError:
                    break
                except OSError:
                    break
                if not raw:
                    break
                text = stdout_decoder.decode(raw)
                if text:
                    last_activity = time.perf_counter()
                    if total_out_chars < cfg.max_output_chars:
                        chunk = text[: cfg.max_output_chars - total_out_chars]
                        total_out_chars += len(chunk)
                        stdout_buf.append(chunk)
                        events.append({"type": "chunk", "stream": "stdout", "text": chunk})
            return events

        loop = asyncio.get_running_loop()
        pty_wakeup = asyncio.Event()
        with suppress(Exception):
            loop.add_reader(master_fd, pty_wakeup.set)

        try:
            while True:
                for ev in _drain_pty():
                    await websocket.send_json(ev)

                if proc.poll() is not None:
                    for ev in _drain_pty():
                        await websocket.send_json(ev)
                    break

                if total_out_chars >= cfg.max_output_chars:
                    _kill_process_group(proc)
                    stdout_buf.append("\n... [output truncated]")
                    break

                if time.perf_counter() - last_activity > max_session_seconds:
                    timed_out = True
                    _kill_process_group(proc)
                    break

                pty_wakeup.clear()
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(pty_wakeup.wait(), timeout=0.05)
        finally:
            with suppress(Exception):
                loop.remove_reader(master_fd)
            recv_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await recv_task
            with suppress(OSError):
                os.close(master_fd)

        rc = proc.wait()
        elapsed = int((time.perf_counter() - started) * 1000)
        final_stdout = _truncate("".join(stdout_buf), cfg.max_output_chars)
        final_stderr = ""
        if timed_out:
            status = "timeout"
            final_stderr = f"Execution timed out after {max_session_seconds}s of inactivity."
        elif user_stopped:
            status = "runtime_error"
            final_stderr = "Execution stopped by user."
        else:
            status = "success" if rc == 0 else "runtime_error"

        images = _collect_output_images(images_dir) if language == "python" else []
        missing_lib, missing_pkg = (
            detect_missing_library(language, final_stdout, "") if rc != 0 and not user_stopped and not timed_out else (None, None)
        )
        missing_data = (
            detect_missing_data_file(language, final_stdout, "")
            if (rc != 0 and not user_stopped and not timed_out and not missing_pkg)
            else None
        )
        with suppress(Exception):
            await websocket.send_json({
                "type": "done",
                "result": {
                    "status": status,
                    "stdout": final_stdout,
                    "stderr": final_stderr,
                    "compile_output": "",
                    "exit_code": None if (timed_out or user_stopped) else rc,
                    "duration_ms": elapsed,
                    "missing_library": missing_lib,
                    "missing_package": missing_pkg,
                    "missing_data_file": missing_data,
                    "images": images,
                },
            })
