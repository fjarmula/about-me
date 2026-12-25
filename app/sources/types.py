from typing import Literal

from pydantic import BaseModel

RetrievalMode = Literal["focused", "broad"]
SourceKind = Literal["documents", "github"]


class SourceEvent(BaseModel):
    type: Literal["source"] = "source"
    kind: SourceKind
    state: Literal["reading", "done"]
