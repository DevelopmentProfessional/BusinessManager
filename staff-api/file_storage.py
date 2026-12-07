"""Shared local upload paths and legacy path resolution."""

import os


UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "routers", "..", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


def resolve_upload_path(file_path: str, upload_dir: str = UPLOAD_DIR) -> str:
    """Resolve a stored upload path or locate its legacy basename in upload storage."""
    if not file_path:
        return ""
    if os.path.isabs(file_path) and os.path.exists(file_path):
        return file_path
    fallback = os.path.join(upload_dir, os.path.basename(file_path))
    if os.path.exists(fallback):
        return fallback
    return file_path
