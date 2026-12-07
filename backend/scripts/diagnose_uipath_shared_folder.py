"""
Read-only diagnostic to inspect UiPath Orchestrator folders and retrieve the
actual UUID Key of the "Shared" folder.

Usage (from repository root, after configuring UIPATH_* in .env):
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\diagnose_uipath_shared_folder.py

Security notes:
- Read-only: sends only GET /odata/Folders?$select=Id,Key,DisplayName.
- Does not create/modify folders or start any jobs.
- Never prints access tokens, client IDs, or client secrets.
"""

import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.models.schemas import UiPathFolderOut
from app.services.integrations.uipath_provider import UiPathOrchestratorProvider


def find_shared_folder(folders: list[UiPathFolderOut]) -> UiPathFolderOut | None:
    """Return the folder whose DisplayName is exactly 'Shared', if present."""
    for folder in folders:
        if folder.display_name == "Shared":
            return folder
    return None


def format_folder_report(folders: list[UiPathFolderOut]) -> str:
    """Format folders and the exact 'Shared' folder match without any secrets."""
    lines: list[str] = []
    if not folders:
        lines.append("No folders returned by Orchestrator.")
        return "\n".join(lines)

    lines.append("Discovered Orchestrator Folders:")
    for folder in folders:
        lines.append(
            f"  - DisplayName: {folder.display_name} | Id: {folder.id} | Key: {folder.key}"
        )

    shared = find_shared_folder(folders)
    lines.append("")
    if shared:
        lines.append("Matched Shared Folder:")
        lines.append(f"DisplayName: {shared.display_name}")
        lines.append(f"Id: {shared.id}")
        lines.append(f"Key: {shared.key}")
    else:
        lines.append('No folder with DisplayName == "Shared" was found.')

    return "\n".join(lines)


async def run_diagnostic() -> int:
    settings = get_settings()
    provider = UiPathOrchestratorProvider(settings=settings)

    try:
        folders = await provider.list_folders()
    except ExternalServiceError as exc:
        print(f"Diagnostic failed ({exc.code}): {exc.message}", file=sys.stderr)
        return 1

    print(format_folder_report(folders))
    return 0 if find_shared_folder(folders) is not None else 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_diagnostic()))
