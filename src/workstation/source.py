import io
import json
import re
import tomllib
import zipfile
from collections import Counter, defaultdict
from pathlib import PurePosixPath

from packaging.requirements import InvalidRequirement, Requirement
from pygments import lex
from pygments.lexers import get_lexer_for_filename
from pygments.token import Comment
from pygments.util import ClassNotFound

from .cache import atomic_write

LANGUAGES = {
    ".py": "Python",
    ".jl": "Julia",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".hxx": "C++",
    ".c": "C",
    ".h": "C/C++ headers",
    ".cu": "CUDA",
    ".rs": "Rust",
    ".go": "Go",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".swift": "Swift",
    ".java": "Java",
    ".cs": "C#",
    ".sh": "Shell",
    ".bash": "Shell",
    ".r": "R",
    ".f90": "Fortran",
    ".f": "Fortran",
    ".metal": "Metal",
    ".cmake": "CMake",
    ".sql": "SQL",
    ".rb": "Ruby",
    ".lua": "Lua",
    ".astro": "Astro",
    ".html": "HTML",
    ".css": "CSS",
    ".svelte": "Svelte",
    ".m": "Objective-C / MATLAB",
}
EXCLUDED = {
    ".git",
    ".github",
    "node_modules",
    "vendor",
    "vendors",
    "vendored",
    "third_party",
    "third-party",
    "external",
    "build",
    "_build",
    "dist",
    "target",
    ".venv",
    "venv",
    "generated",
    "data",
    "datasets",
    "assets",
    "coverage",
    "fixtures",
    "__pycache__",
    "_deps",
}
MANIFESTS = {
    "project.toml",
    "pyproject.toml",
    "cargo.toml",
    "package.json",
    "cmakelists.txt",
    "requirements.txt",
    ".gitmodules",
}
REPO_URL = re.compile(r"github\.com[:/]([\w.-]+)/([\w.-]+)", re.I)
IMPORT = re.compile(
    r"^\s*(?:from|import|using|use)\s+([A-Za-z_]\w*)|^\s*#\s*include\s*[<\"]([\w.-]+)[/>\" ]",
    re.M,
)


def canonical(name):
    return re.sub(r"[-_.]+", "-", name.casefold())


def direct_references(text):
    return {
        f"{owner}/{name.removesuffix('.git')}".casefold() for owner, name in REPO_URL.findall(text)
    }


def manifest_dependencies(name, raw):
    try:
        if name == "package.json":
            data = json.loads(raw)
            return {
                key
                for field in (
                    "dependencies",
                    "devDependencies",
                    "peerDependencies",
                    "optionalDependencies",
                )
                for key in data.get(field, {})
            }
        if name == "requirements.txt":
            candidates = [line.split(" #", 1)[0].strip() for line in raw.splitlines()]
        elif name == "pyproject.toml":
            data = tomllib.loads(raw)
            project = data.get("project", {})
            candidates = list(project.get("dependencies", []))
            for group in project.get("optional-dependencies", {}).values():
                candidates.extend(group)
            return requirement_names(candidates) | set(
                data.get("tool", {}).get("poetry", {}).get("dependencies", {})
            ) - {"python"}
        elif name in {"project.toml", "cargo.toml"}:
            data = tomllib.loads(raw)
            return {
                spec.get("package", key) if isinstance(spec, dict) else key
                for field in (
                    "deps",
                    "weakdeps",
                    "dependencies",
                    "dev-dependencies",
                    "build-dependencies",
                )
                for key, spec in data.get(field, {}).items()
            }
        elif name == "cmakelists.txt":
            return set(re.findall(r"\bfind_package\s*\(\s*([\w.+-]+)", raw, re.I))
        else:
            return set()
        return requirement_names(candidates)
    except (ValueError, TypeError, AttributeError):
        return set()


def requirement_names(candidates):
    names = set()
    for candidate in candidates:
        try:
            names.add(Requirement(candidate).name)
        except InvalidRequirement:
            continue
    return names


def count_lines(name, text):
    lines = text.splitlines()
    kinds = ["blank" if not line.strip() else "code" for line in lines]
    try:
        lexer = get_lexer_for_filename(name, stripnl=False, ensurenl=False)
    except ClassNotFound:
        return Counter(kinds)
    content = defaultdict(set)
    number = 0
    for kind, token in lex(text, lexer):
        for index, segment in enumerate(token.split("\n")):
            if index:
                number += 1
            if segment.strip():
                is_comment = kind in Comment and kind not in Comment.Preproc
                content[number].add("comment" if is_comment else "code")
    for number, markers in content.items():
        if number < len(kinds) and markers == {"comment"}:
            kinds[number] = "comment"
    return Counter(kinds)


def scan_files(files):
    source = defaultdict(Counter)
    dependencies, references, imports = set(), set(), set()
    structure = Counter()
    readme = ""
    consumed = 0
    for name, load in files:
        path = PurePosixPath(name.lower())
        if any(part in EXCLUDED or part.startswith("cmake-build-") for part in path.parts[:-1]):
            continue
        language = "CMake" if path.name == "cmakelists.txt" else LANGUAGES.get(path.suffix)
        root_readme = len(path.parts) == 1 and path.name.startswith("readme")
        manifest = path.name in MANIFESTS
        if not (language or root_readme or manifest) or ".min." in path.name:
            continue
        if path.name.endswith((".designer.cs", ".pb.go", ".generated.ts", ".pb.h", ".pb.cc")):
            continue
        data = load()
        if data is None or b"\0" in data:
            continue
        consumed += len(data)
        if consumed > 24_000_000:
            raise ValueError("Source scan exceeds uncompressed text budget")
        try:
            text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeError:
            continue
        if root_readme:
            readme = text[:28_000]
        if manifest:
            # Search dependency declarations only. Project URLs and license comments are not edges.
            if path.name in {"project.toml", "pyproject.toml", "cargo.toml", "package.json"}:
                dependency_text = dependency_declarations(path.name, text)
            elif path.name == "cmakelists.txt":
                dependency_text = " ".join(
                    re.findall(
                        r"(?:FetchContent_Declare|ExternalProject_Add)\s*\([^)]*\)",
                        text,
                        re.I,
                    )
                )
            else:
                dependency_text = text
            references.update(direct_references(dependency_text))
            dependencies.update(map(canonical, manifest_dependencies(path.name, text)))
        if language and not re.search(
            r"(?im)^\s*(?://|#|/\*|\*)[^\n]{0,40}(?:do not edit|@generated|automatically generated)",
            text[:1400],
        ):
            if any(len(line) > 4000 for line in text.splitlines()):
                continue
            source[language].update(count_lines(name, text))
            source[language]["files"] += 1
            structure[f"{path.parts[0]}/" if len(path.parts) > 1 else "<root>"] += 1
            imports.update(canonical(left or right) for left, right in IMPORT.findall(text))
    return {
        "source": {key: dict(value) for key, value in sorted(source.items())},
        "dependencies": sorted(dependencies),
        "repository_dependencies": sorted(references),
        "imports": sorted(imports),
        "structure": sorted(structure),
        "readme": readme,
    }


def dependency_declarations(name, text):
    try:
        if name == "package.json":
            parsed = json.loads(text)
            keys = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
            return str([parsed.get(key) for key in keys])
        parsed = tomllib.loads(text)
        if name == "pyproject.toml":
            project = parsed.get("project", {})
            tool = parsed.get("tool", {})
            return str(
                [
                    project.get("dependencies"),
                    project.get("optional-dependencies"),
                    tool.get("uv", {}).get("sources"),
                    tool.get("poetry", {}).get("dependencies"),
                ]
            )
        return str(
            [
                parsed.get(key)
                for key in (
                    "deps",
                    "weakdeps",
                    "sources",
                    "dependencies",
                    "build-dependencies",
                    "dev-dependencies",
                )
            ]
        )
    except ValueError:
        return ""


def archive_scan(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = []
        for member in sorted(archive.infolist(), key=lambda item: item.filename):
            _, _, name = member.filename.partition("/")
            if name and not member.is_dir() and member.file_size <= 750_000:
                files.append((name, lambda item=member: archive.read(item)))
        return scan_files(files)


def scan_revision(http, owner, repo, sha, max_mb):
    path = http.root / "source-v1" / owner / repo / f"{sha}.json"
    if path.exists():
        return json.loads(path.read_text())
    data = http.fetch(
        f"https://api.github.com/repos/{owner}/{repo}/zipball/{sha}",
        limit=max_mb * 1_000_000,
        cache=False,
    )
    scan = archive_scan(data)
    atomic_write(path, json.dumps(scan, sort_keys=True).encode())
    return scan
