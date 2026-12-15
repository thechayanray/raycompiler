"""Language registry, starter templates, and command definitions."""

import os
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Optional

from .packages import NODE_LIBS_DIR, RUNTIMES_DIR


@dataclass(frozen=True)
class LanguageSpec:
    """Specification for a supported programming language."""

    id: str
    name: str
    monaco_id: str
    filename: str
    extension: str
    version_hint: str
    compile_cmd: Optional[list[str]]
    run_cmd: list[str]
    required_bins: list[str]
    starter_code: str


LANGUAGES: dict[str, LanguageSpec] = {
    "python": LanguageSpec(
        id="python",
        name="Python",
        monaco_id="python",
        filename="main.py",
        extension=".py",
        version_hint="Python 3",
        compile_cmd=None,
        run_cmd=["python3", "{file}"],
        required_bins=["python3"],
        starter_code=(
            '# Ray Compiler — Python\n'
            'def greet(name: str) -> str:\n'
            '    return f"Hello, {name}! Welcome to Ray Compiler."\n\n'
            'if __name__ == "__main__":\n'
            '    print(greet("Developer"))\n'
            '    squares = [n * n for n in range(1, 6)]\n'
            '    print("Squares:", squares)\n'
        ),
    ),
    "cpp": LanguageSpec(
        id="cpp",
        name="C++",
        monaco_id="cpp",
        filename="main.cpp",
        extension=".cpp",
        version_hint="C++20 (g++)",
        compile_cmd=["g++", "-std=c++20", "-O0", "-pipe", "-pthread", "{file}", "-o", "{out}"],
        run_cmd=["{out}"],
        required_bins=["g++"],
        starter_code=(
            "// Ray Compiler — C++17\n"
            "#include <iostream>\n"
            "#include <vector>\n\n"
            "int main() {\n"
            '    std::cout << "Hello from C++17 on Ray Compiler!" << std::endl;\n'
            "    std::vector<int> nums = {1, 2, 3, 4, 5};\n"
            "    int sum = 0;\n"
            "    for (int n : nums) sum += n;\n"
            '    std::cout << "Sum: " << sum << std::endl;\n'
            "    return 0;\n"
            "}\n"
        ),
    ),
    "c": LanguageSpec(
        id="c",
        name="C",
        monaco_id="c",
        filename="main.c",
        extension=".c",
        version_hint="C11 (gcc)",
        compile_cmd=["gcc", "-std=c11", "-O1", "-pipe", "{file}", "-o", "{out}"],
        run_cmd=["{out}"],
        required_bins=["gcc"],
        starter_code=(
            "// Ray Compiler — C11\n"
            "#include <stdio.h>\n\n"
            "int main(void) {\n"
            '    printf("Hello from C on Ray Compiler!\\n");\n'
            "    for (int i = 1; i <= 5; i++) {\n"
            '        printf("%d ", i * i);\n'
            "    }\n"
            '    printf("\\n");\n'
            "    return 0;\n"
            "}\n"
        ),
    ),
    "java": LanguageSpec(
        id="java",
        name="Java",
        monaco_id="java",
        filename="Main.java",
        extension=".java",
        version_hint="Java (JDK)",
        compile_cmd=["javac", "{file}"],
        run_cmd=["java", "-cp", "{workdir}", "{classname}"],
        required_bins=["javac", "java"],
        starter_code=(
            "// Ray Compiler — Java\n"
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            '        System.out.println("Hello from Java on Ray Compiler!");\n'
            "        int total = 0;\n"
            "        for (int i = 1; i <= 5; i++) total += i;\n"
            '        System.out.println("Total: " + total);\n'
            "    }\n"
            "}\n"
        ),
    ),
    "javascript": LanguageSpec(
        id="javascript",
        name="JavaScript",
        monaco_id="javascript",
        filename="main.js",
        extension=".js",
        version_hint="Node.js",
        compile_cmd=None,
        run_cmd=["node", "{file}"],
        required_bins=["node"],
        starter_code=(
            "// Ray Compiler — JavaScript (Node.js)\n"
            'console.log("Hello from JavaScript on Ray Compiler!");\n'
            "const nums = [1, 2, 3, 4, 5];\n"
            'console.log("Doubled:", nums.map((n) => n * 2));\n'
        ),
    ),
    "typescript": LanguageSpec(
        id="typescript",
        name="TypeScript",
        monaco_id="typescript",
        filename="main.ts",
        extension=".ts",
        version_hint="TypeScript",
        compile_cmd=None,
        run_cmd=["node", "{file}"],
        required_bins=["node"],
        starter_code=(
            "// Ray Compiler — TypeScript\n"
            "interface ProjectInfo {\n"
            "    name: string;\n"
            "    languages: number;\n"
            "}\n\n"
            "const info: ProjectInfo = { name: 'Ray Compiler', languages: 7 };\n"
            "console.log(`Running ${info.name} with ${info.languages}+ languages!`);\n"
        ),
    ),
    "bash": LanguageSpec(
        id="bash",
        name="Bash",
        monaco_id="shell",
        filename="main.sh",
        extension=".sh",
        version_hint="GNU Bash",
        compile_cmd=None,
        run_cmd=["bash", "{file}"],
        required_bins=["bash"],
        starter_code=(
            "#!/usr/bin/env bash\n"
            'echo "Hello from Bash on Ray Compiler!"\n'
            "for i in 1 2 3 4 5; do\n"
            '  echo "Step $i"\n'
            "done\n"
        ),
    ),
    "go": LanguageSpec(
        id="go",
        name="Go",
        monaco_id="go",
        filename="main.go",
        extension=".go",
        version_hint="Go",
        compile_cmd=["go", "build", "-ldflags=-s -w", "-o", "{out}", "{file}"],
        run_cmd=["{out}"],
        required_bins=["go"],
        starter_code=(
            "// Ray Compiler — Go\n"
            "package main\n\n"
            'import "fmt"\n\n'
            "func main() {\n"
            '    fmt.Println("Hello from Go on Ray Compiler!")\n'
            "}\n"
        ),
    ),
    "rust": LanguageSpec(
        id="rust",
        name="Rust",
        monaco_id="rust",
        filename="main.rs",
        extension=".rs",
        version_hint="Rust (rustc)",
        compile_cmd=["rustc", "{file}", "-o", "{out}"],
        run_cmd=["{out}"],
        required_bins=["rustc"],
        starter_code=(
            "// Ray Compiler — Rust\n"
            "fn main() {\n"
            '    println!("Hello from Rust on Ray Compiler!");\n'
            "}\n"
        ),
    ),
    "ruby": LanguageSpec(
        id="ruby",
        name="Ruby",
        monaco_id="ruby",
        filename="main.rb",
        extension=".rb",
        version_hint="Ruby",
        compile_cmd=None,
        run_cmd=["ruby", "{file}"],
        required_bins=["ruby"],
        starter_code=(
            "# Ray Compiler — Ruby\n"
            'puts "Hello from Ruby on Ray Compiler!"\n'
            "puts (1..5).map { |n| n * n }.inspect\n"
        ),
    ),
    "php": LanguageSpec(
        id="php",
        name="PHP",
        monaco_id="php",
        filename="main.php",
        extension=".php",
        version_hint="PHP",
        compile_cmd=None,
        run_cmd=["php", "{file}"],
        required_bins=["php"],
        starter_code=(
            "<?php\n"
            "// Ray Compiler — PHP\n"
            'echo "Hello from PHP on Ray Compiler!\\n";\n'
        ),
    ),
    "html": LanguageSpec(
        id="html",
        name="HTML",
        monaco_id="html",
        filename="index.html",
        extension=".html",
        version_hint="HTML5",
        compile_cmd=None,
        run_cmd=["python3", "-c", "print('HTML5 preview rendered.')"],
        required_bins=[],
        starter_code=(
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="UTF-8" />\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
            "  <title>Ray Compiler — HTML5</title>\n"
            "  <style>\n"
            "    body {\n"
            "      margin: 0;\n"
            "      min-height: 100vh;\n"
            "      display: grid;\n"
            "      place-items: center;\n"
            "      font-family: Inter, system-ui, sans-serif;\n"
            "      background: linear-gradient(135deg, #0f172a, #1e293b);\n"
            "      color: #f8fafc;\n"
            "    }\n"
            "    .card {\n"
            "      padding: 28px 34px;\n"
            "      border-radius: 16px;\n"
            "      background: rgba(15, 23, 42, 0.85);\n"
            "      border: 1px solid rgba(56, 189, 248, 0.4);\n"
            "      text-align: center;\n"
            "      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.4);\n"
            "    }\n"
            "    button {\n"
            "      margin-top: 12px;\n"
            "      padding: 9px 18px;\n"
            "      border-radius: 10px;\n"
            "      border: none;\n"
            "      background: linear-gradient(135deg, #f97316, #fb923c);\n"
            "      color: #ffffff;\n"
            "      font-weight: 700;\n"
            "      cursor: pointer;\n"
            "    }\n"
            "  </style>\n"
            "</head>\n"
            "<body>\n"
            '  <div class="card">\n'
            "    <h1>Hello from HTML5 on Ray Compiler!</h1>\n"
            '    <p id="status">Interactive preview ready.</p>\n'
            '    <button type="button" onclick="incrementClicks()">Click Me</button>\n'
            "  </div>\n"
            "  <script>\n"
            "    let count = 0;\n"
            "    console.log('HTML5 page loaded on Ray Compiler!');\n"
            "    function incrementClicks() {\n"
            "      count += 1;\n"
            "      document.getElementById('status').textContent = 'Clicked ' + count + ' time(s)!';\n"
            "      console.log('Button clicked:', count);\n"
            "    }\n"
            "  </script>\n"
            "</body>\n"
            "</html>\n"
        ),
    ),
}


def get_augmented_path() -> str:
    """Return PATH augmented with isolated language runtimes, Homebrew bins, and user node binaries."""
    extra_dirs = [
        str(NODE_LIBS_DIR / "node_modules" / ".bin"),
        str(RUNTIMES_DIR / "go" / "bin"),
        "/usr/local/go/bin",
        str(RUNTIMES_DIR / "jdk" / "Contents" / "Home" / "bin"),
        str(RUNTIMES_DIR / "cargo" / "bin"),
        str(RUNTIMES_DIR / "php"),
        "/opt/homebrew/opt/openjdk/bin",
        "/usr/local/opt/openjdk/bin",
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    existing = os.environ.get("PATH", "")
    parts = [d for d in extra_dirs if Path(d).exists()]
    if existing:
        parts.append(existing)
    return os.pathsep.join(parts)


def is_locally_available(spec: LanguageSpec) -> bool:
    """Return True if all required runtime binaries exist and work locally."""
    search_path = get_augmented_path()
    if not all(shutil.which(binary, path=search_path) is not None for binary in spec.required_bins):
        return False
    # On macOS, /usr/bin/java and /usr/bin/javac exist as stubs even without a JDK.
    if sys.platform == "darwin" and ("java" in spec.required_bins or "javac" in spec.required_bins):
        if (
            (RUNTIMES_DIR / "jdk" / "Contents" / "Home" / "bin" / "javac").exists()
            or Path("/opt/homebrew/opt/openjdk/bin/javac").exists()
        ):
            return True
        res = subprocess.run(
            ["/usr/libexec/java_home"],
            capture_output=True,
            text=True,
            check=False,
        )
        return res.returncode == 0
    return True
