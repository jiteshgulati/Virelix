"""Build the reviewed Virelix source ZIP from an explicit list of files."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path("scripts/release-files.txt")
SOURCE_DIRECTORIES = {".github", "analysis", "backend", "corpus", "docs", "evaluation", "frontend", "scripts", "tests"}
ROOT_FILES = {".env.example", ".gitattributes", ".gitignore", "CONTRIBUTING.md", "README.md", "THIRD_PARTY_NOTICES.md",
              "requirements.txt", "requirements-auth.txt", "run.py"}
EXCLUDED = {".git", ".auth", ".cache", ".pytest_cache", ".ruff_cache", ".venv", "__pycache__",
            "data", "design-reference", "dist", "node_modules", "playwright-report", "blob-report"}
EXCLUDED_PREFIXES = {("analysis", "output"), ("tests", "e2e", "results")}
EXCLUDED_SUFFIXES = {".bak", ".key", ".log", ".mov", ".mp4", ".p12", ".pem", ".pfx", ".pyc", ".pyo",
                     ".swp", ".tmp", ".webm", ".zip"}


def source_files(root):
    """Validate release paths and reject missing files, symlinks, and case collisions."""
    files = []
    seen = set()
    for name in (root / MANIFEST).read_text(encoding="utf-8").splitlines():
        if not name or name.startswith("#"):
            continue
        parts = name.split("/")
        folded = tuple(part.casefold() for part in parts)
        portable_name = all(character.isprintable() and character not in '\\:*?"<>|' for character in name)
        in_scope = (name in ROOT_FILES if len(parts) == 1 else parts[0] in SOURCE_DIRECTORIES)
        blocked_prefix = any(folded[:len(prefix)] == prefix for prefix in EXCLUDED_PREFIXES)
        blocked_part = any(
            part in EXCLUDED or (part.startswith(".env") and name != ".env.example") for part in folded
        )
        if (not in_scope or not portable_name or any(not part or part.endswith((" ", ".")) for part in parts)
                or blocked_prefix or blocked_part or Path(name).suffix.lower() in EXCLUDED_SUFFIXES):
            raise ValueError(f"Invalid release path: {name!r}")
        if folded in seen:
            raise ValueError(f"Duplicate release path: {name!r}")
        seen.add(folded)
        path = root
        for part in parts:
            path /= part
            if path.is_symlink():
                raise ValueError(f"Symlink in release path: {name!r}")
        if not path.is_file():
            raise ValueError(f"Missing release file: {name!r}")
        files.append((name, path))
    if not files:
        raise ValueError("The release manifest has no files")
    return sorted(files)


def package_source(root, output):
    if output.suffix.lower() != ".zip":
        raise ValueError("The archive destination must end in .zip")
    files = source_files(root)
    if output.resolve() in {path.resolve() for _, path in files}:
        raise ValueError("The archive destination is a source file")
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, prefix=".virelix-source-", suffix=".tmp", delete=False) as temporary:
        staging = Path(temporary.name)
    try:
        with ZipFile(staging, "w") as archive:
            for name, path in files:
                entry = ZipInfo(f"Virelix/{name}", date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, path.read_bytes(), compress_type=ZIP_DEFLATED)
        staging.replace(output)
    finally:
        staging.unlink(missing_ok=True)
    return len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "virelix-source.zip")
    args = parser.parse_args()
    count = package_source(ROOT, args.output)
    print(f"Wrote {count} files to {args.output}")


if __name__ == "__main__":
    main()
