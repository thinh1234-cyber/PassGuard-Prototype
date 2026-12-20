from pydantic import BaseModel, Field
from typing import List
import uuid

class Account(BaseModel):
    username: str = ""
    password: str = ""

class VaultGroup(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    icon_key: str = "folder"
    color: str = "#0F766E"


class Entry(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title: str
    url: str = ""
    notes: str = ""
    group_id: str = ""
    pinned: bool = False
    updated_at: str = ""
    deleted_at: str = ""
    accounts: List[Account] = Field(default_factory=list)


class Vault(BaseModel):
    entries: List[Entry] = []
    trash: List[Entry] = Field(default_factory=list)
    groups: List[VaultGroup] = Field(default_factory=list)
