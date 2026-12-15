#!/usr/bin/env python3
"""Chroma persistence/query smoke test with Windows-safe cleanup."""
from __future__ import annotations

import gc
import shutil
import tempfile
from pathlib import Path
from typing import Any


def _close_chroma_client(client: Any) -> None:
    """Stop the Chroma system so Windows can release SQLite/HNSW file handles.

    Chroma's PersistentClient does not expose a stable public close() method in
    all supported versions. Prefer its shared-system cache cleanup API, then
    fall back to stopping the underlying system when necessary.
    """
    if client is None:
        return

    try:
        from chromadb.api.shared_system_client import SharedSystemClient

        SharedSystemClient.clear_system_cache()
        return
    except Exception:
        # Compatibility fallback for Chroma versions with a changed internal API.
        pass

    system = getattr(client, "_system", None)
    if system is not None:
        try:
            system.stop()
        except Exception:
            # Cleanup must not hide the result of the actual smoke test.
            pass


def main() -> int:
    try:
        import chromadb
    except ImportError as exc:
        raise SystemExit(
            "chromadb is not installed. Run: "
            "pip install -r requirements-vectorstore.txt"
        ) from exc

    temp_dir = Path(tempfile.mkdtemp(prefix="first_aid_chroma_smoke_"))
    client = None
    collection = None
    test_error: Exception | None = None

    try:
        db_dir = temp_dir / "db"
        client = chromadb.PersistentClient(path=str(db_dir))
        collection = client.get_or_create_collection(
            name="smoke_test",
            metadata={"hnsw:space": "cosine", "purpose": "temporary smoke test"},
            embedding_function=None,
        )
        collection.upsert(
            ids=["smoke-1", "smoke-2"],
            embeddings=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            documents=["기도폐쇄 응급처치", "화상 응급처치"],
            metadatas=[
                {"doc_id": "EXT-02", "situation__choking": True},
                {"doc_id": "EXT-03", "situation__burn": True},
            ],
        )
        result = collection.query(
            query_embeddings=[[1.0, 0.0, 0.0]],
            n_results=1,
            where={"situation__choking": True},
            include=["documents", "metadatas", "distances"],
        )
        found_id = (
            result["ids"][0][0]
            if result.get("ids") and result["ids"][0]
            else None
        )
        if found_id != "smoke-1":
            raise RuntimeError(
                f"Chroma smoke test returned unexpected id: {found_id!r}"
            )
        print("Chroma PersistentClient: OK")
        print("Upsert + metadata filter + cosine query: OK")
    except Exception as exc:
        test_error = exc
    finally:
        # Drop collection references before stopping Chroma and deleting files.
        collection = None
        _close_chroma_client(client)
        client = None
        gc.collect()

        try:
            shutil.rmtree(temp_dir)
            print("Temporary DB cleanup: OK")
        except PermissionError as exc:
            # Some Windows/Chroma combinations release handles asynchronously.
            # The test passed; leave the temp folder rather than failing cleanup.
            print(
                "WARNING: Chroma operations passed, but Windows still holds a "
                f"temporary DB file open. It was left at: {temp_dir} ({exc})"
            )
        except OSError as exc:
            print(
                "WARNING: Chroma operations passed, but temporary DB cleanup "
                f"was incomplete: {temp_dir} ({exc})"
            )

    if test_error is not None:
        raise SystemExit(f"Chroma smoke test FAILED: {test_error}") from test_error

    print("Chroma smoke test: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
