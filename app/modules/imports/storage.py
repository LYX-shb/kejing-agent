import hashlib
import os
import re
import tempfile
from pathlib import Path

MAX_FILE_BYTES = 8 * 1024 * 1024


def source_path(root: Path, digest: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("Invalid internal source digest")
    return root / "sources" / digest[:2] / digest


def save_source(root: Path, data: bytes) -> str:
    """Persist immutable bytes before a database transaction can reference them."""
    digest = hashlib.sha256(data).hexdigest()
    target = source_path(root, digest)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # Publish a fully written file atomically without replacing an existing immutable source.
        try:
            os.link(temporary, target)
        except FileExistsError:
            pass
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return digest
