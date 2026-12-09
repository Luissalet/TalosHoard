"""Search family memory from an explicitly submitted Recall query."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .hoard_link import fam_know


class FamilyMemoryArgs(BaseModel):
    query: str
    sphere: Literal["personal", "work", "freelance"] = "personal"
    project: str = ""
    limit: int = 10


def search_family_memory(args: FamilyMemoryArgs) -> dict:
    query = args.query.strip()
    if not query:
        return {"state": "ready", "items": []}
    scope = {"sphere": args.sphere}
    if project := args.project.strip():
        scope["project"] = project
    answer = fam_know.recall(query, scope=scope, limit=args.limit, match="all", timeout_s=6)
    result = answer.get("result")
    if not answer.get("ok") or not isinstance(result, dict):
        return {"state": "unavailable", "items": []}
    items = [
        {"uri": hit["uri"], "title": hit.get("title"), "excerpt": hit.get("snippet") or hit.get("excerpt"),
         "app": hit.get("by_app") or hit.get("origin_app"), "kind": hit.get("kind")}
        for hit in result.get("hits", []) if hit.get("uri")
    ]
    return {"state": "cached" if answer.get("cached") else "ready", "items": items}
