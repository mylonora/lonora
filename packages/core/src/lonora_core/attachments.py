import hashlib
import os
import tempfile
from pathlib import Path, PurePath

from .user_error import LonoraError

MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
MAX_OBSERVATION_BYTES = 5 * 1024 * 1024


def safe_filename(name: str) -> str:
    clean = PurePath(name.replace("\\", "/")).name
    if not clean or clean in {".", ".."} or "\x00" in clean:
        raise LonoraError("invalid_filename")
    return clean[:160]


def check_size(size: int) -> None:
    if size > MAX_ATTACHMENT_BYTES:
        raise LonoraError("attachment_too_large", 413)


def write_artifact_file(path: Path, content: bytes, digest: str) -> None:
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".partial", delete=False) as temporary:
        temporary.write(content)
        temporary_path = Path(temporary.name)
    try:
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)
