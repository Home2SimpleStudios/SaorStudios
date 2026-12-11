"""On-disk layout of the workspace directory.

    <root>/settings.json                      {"lastProjectId": "..."}
    <root>/projects/<projectId>/project.json  the project document
    <root>/projects/<projectId>/media/        uploaded / recorded / copied originals
    <root>/projects/<projectId>/cache/        thumbnails, filmstrips, waveforms
    <root>/proxies/                           browser-playable copies, shared by all projects (made lazily)
    <root>/exports/                           default export output folder
"""

import json
import os
import re
import secrets
import shutil
from pathlib import Path

from .errors import CommandError
from .model import fill_defaults, validate_project

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def write_json_atomic(path, data):
    """Write via a temp file + rename so a crash never leaves half a project.json."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


class Workspace:
    def __init__(self, root):
        self.root = Path(root)
        self.projects_dir = self.root / "projects"
        self.exports_dir = self.root / "exports"
        self.proxies_dir = self.root / "proxies"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)

    def project_dir(self, project_id):
        if not _SAFE_ID.match(project_id):
            raise CommandError("invalid_params", f"'{project_id}' is not a valid project id")
        return self.projects_dir / project_id

    def media_dir(self, project_id):
        return self.project_dir(project_id) / "media"

    def cache_dir(self, project_id):
        return self.project_dir(project_id) / "cache"

    def exists(self, project_id):
        return (self.project_dir(project_id) / "project.json").is_file()

    def save(self, project):
        folder = self.project_dir(project["id"])
        (folder / "media").mkdir(parents=True, exist_ok=True)
        (folder / "cache").mkdir(parents=True, exist_ok=True)
        write_json_atomic(folder / "project.json", project)

    def load(self, project_id):
        path = self.project_dir(project_id) / "project.json"
        if not path.is_file():
            ids = ", ".join(p["id"] for p in self.list()) or "none"
            raise CommandError("not_found", f"No project with id '{project_id}'. Existing projects: {ids}.")
        project = fill_defaults(json.loads(path.read_text(encoding="utf-8")))
        validate_project(project)
        return project

    def list(self):
        """Summaries of all saved projects, most recently updated first."""
        rows = []
        for path in self.projects_dir.glob("*/project.json"):
            try:
                p = json.loads(path.read_text(encoding="utf-8"))
                mtime = path.stat().st_mtime   # breaks ties: updatedAt has 1-second resolution
            except (OSError, ValueError):
                continue  # skip unreadable folders rather than failing the whole listing
            summary = {k: p.get(k) for k in ("id", "name", "width", "height", "fps", "createdAt", "updatedAt")}
            rows.append(((summary["updatedAt"] or "", mtime), summary))
        return [summary for _, summary in sorted(rows, key=lambda row: row[0], reverse=True)]

    def delete(self, project_id):
        shutil.rmtree(self.trash(project_id), ignore_errors=True)

    def trash(self, project_id):
        """Atomically move a project folder out of `projects/` and return its new path.

        A rename either fully happens or fails cleanly (e.g. a file inside is open
        on Windows), so a project is never left half-deleted; the caller removes
        the returned folder afterwards (slow, best effort).
        """
        folder = self.project_dir(project_id)
        target = self.root / "trash" / f"{project_id}-{secrets.token_hex(4)}"
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(folder, target)
        except OSError as err:
            raise CommandError("invalid_state", f"Project '{project_id}' could not be deleted because its folder "
                                                f"is in use ({err.strerror or err}); close programs using its "
                                                "files and try again.") from err
        return target

    def last_project_id(self):
        try:
            return json.loads((self.root / "settings.json").read_text(encoding="utf-8")).get("lastProjectId")
        except (OSError, ValueError):
            return None

    def set_last_project_id(self, project_id):
        write_json_atomic(self.root / "settings.json", {"lastProjectId": project_id})
