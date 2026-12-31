# ==================================================================
#  PHASE 2 - FIRST WORKING TRACE (weeks 4-6)
# ==================================================================
"""Content-addressed file store: a file's name is the SHA-256 of its bytes."""
import hashlib
import re
import uuid
from pathlib import Path

_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def store(data: bytes, root) -> str:
    digest = hashlib.sha256(data).hexdigest()
    path = Path(root) / digest
    if path.exists():
        # Never silently "heal" a tampered file, and never claim bytes are
        # stored when the file at their address holds something else.
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"stored file was altered: {digest}")
        return digest
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{digest}.{uuid.uuid4().hex}.tmp"
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return digest


def load_verified(digest: str, root) -> bytes:
    if not isinstance(digest, str) or not _DIGEST.match(digest):
        raise ValueError(f"invalid stored-file digest: {digest!r}")
    try:
        data = (Path(root) / digest).read_bytes()
    except FileNotFoundError:
        raise FileNotFoundError(f"stored file missing: {digest}") from None
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"stored file was altered: {digest}")
    return data
