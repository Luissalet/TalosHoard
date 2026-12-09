"""Send firm meeting commitments using the family exchange format."""
from __future__ import annotations

from urllib.parse import quote

from funes_hoard.hoard_link import family


IMPORT_BATCH_SIZE = 500


def transfer_commitments(requirements, session_id, *, min_confidence=0.0, language="auto"):
    meeting = requirements.importable_commitments(session_id, lang=language, min_confidence=min_confidence)
    commitments = meeting["commitments"]
    receipt = {"state": "empty", "imported": 0, "queued": 0, "duplicates": 0, "rejected": 0, "links": []}
    for offset in range(0, len(commitments), IMPORT_BATCH_SIZE):
        response = family.call("people", "commitments_import_talos", {
            "commitments": commitments[offset:offset + IMPORT_BATCH_SIZE],
            "meeting": meeting["meeting"],
        }, timeout=20)
        result = response.get("result")
        if not response.get("ok") or not isinstance(result, dict) or result.get("status") != "imported":
            # The receiver deduplicates source references, including acknowledged batches.
            receipt["state"] = "partial" if offset else "unavailable"
            return receipt
        receipt["state"] = "sent"
        for field in ("imported", "queued", "duplicates"):
            receipt[field] += result.get(field, 0)
        receipt["rejected"] += len(result.get("rejected", []))
        receipt["links"].extend("hoard://people/commitment/" + quote(str(item_id), safe="")
                                for item_id in result.get("commitments", []))
    return receipt
