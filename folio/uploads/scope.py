"""Who may see which points. One rule for passage search, book routing and fetches.

`owner` as Retriever.retrieve receives it:
  None            -> shared library only (evals, MCP, a browser with no session)
  "<key>"         -> shared library plus that owner's uploads  (AskRequest.scope "all")
  "mine:<key>"    -> that owner's uploads only                 (scope "mine"; scope "library" is just None)
The contract has one `owner` parameter, so "mine only" travels as a prefix; keys are hex, so no collision."""
from __future__ import annotations

from typing import Literal

MINE = "mine:"
NOBODY = "mine:-"      # "my uploads only" with no session: matches nothing


def resolve(scope: Literal["all", "library", "mine"], key: str | None) -> str | None:
    if scope == "library":
        return None
    if scope == "mine":
        return MINE + key if key else NOBODY
    return key


def visible(point_owner: str | None, owner: str | None) -> bool:
    if owner is not None and owner.startswith(MINE):
        return point_owner is not None and point_owner == owner[len(MINE):]
    return point_owner is None or point_owner == owner


def owner_filter(owner: str | None, extra: list | None = None):
    """A qdrant Filter for the rule above, AND-ed with `extra` conditions."""
    from qdrant_client import models as m
    no_owner = m.IsEmptyCondition(is_empty=m.PayloadField(key="owner"))
    must = list(extra or [])
    if owner is None:
        must.append(no_owner)
    elif owner.startswith(MINE):
        must.append(m.FieldCondition(key="owner", match=m.MatchValue(value=owner[len(MINE):])))
    else:
        must.append(m.Filter(should=[no_owner, m.FieldCondition(key="owner", match=m.MatchValue(value=owner))]))
    return m.Filter(must=must)
