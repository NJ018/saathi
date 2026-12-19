"""Group Chats request and response bodies (docs/GROUP_CHATS.md).

Requests carry only what the user decides: names, members, settings and their own messages. Owners,
companions' words, sequence numbers and timestamps all come from the server.
"""
import re
import unicodedata
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

IDENTIFIER = r"^[A-Za-z0-9_-]{8,64}$"
CompanionKey = Annotated[str, Field(pattern=r"^[a-z]{2,32}$")]
Identifier = Annotated[str, Field(pattern=IDENTIFIER)]


def plain_text(value: str, *, single_line: bool) -> str:
    """Text without control characters; names and descriptions also lose line breaks and repeated spaces."""
    value = unicodedata.normalize("NFC", value)
    if any(unicodedata.category(char) == "Cc" and char not in "\n\t" for char in value):
        raise ValueError("contains control characters")
    return " ".join(value.split()) if single_line else value.strip()


def _line(least: int, most: int):
    def check(value: str) -> str:
        value = plain_text(value, single_line=True)
        if not least <= len(value) <= most:
            raise ValueError(f"must be {least} to {most} characters" if least else f"must be at most {most} characters")
        return value
    return AfterValidator(check)


Name = Annotated[str, Field(max_length=200), _line(1, 48)]
Description = Annotated[str, Field(max_length=600), _line(0, 160)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GroupSettings(Strict):
    accents: bool = True            # colour each companion's messages
    use_history: bool = True        # earlier messages go to the model as context
    remember_details: bool = False  # save details the user states, for this group only


class SettingsPatch(Strict):
    accents: bool | None = None
    use_history: bool | None = None
    remember_details: bool | None = None


class GroupCreate(Strict):
    name: Name
    description: Description = ""
    members: list[CompanionKey] = Field(max_length=12)
    request_id: Identifier


class GroupUpdate(Strict):
    revision: int = Field(ge=1)
    name: Name | None = None
    description: Description | None = None
    settings: SettingsPatch | None = None


class MembersUpdate(Strict):
    revision: int = Field(ge=1)
    members: list[CompanionKey] = Field(max_length=12)     # the new list, in order
    # Companions being added who may read the conversation from before they joined.
    share_history: list[CompanionKey] = Field(default_factory=list, max_length=12)


class MessageIn(Strict):
    text: str = Field(min_length=1, max_length=16_000)
    turn_id: Identifier
    epoch: int = Field(ge=1)            # the conversation the user was looking at
    base_seq: int = Field(ge=0)         # the newest message they had seen

    @model_validator(mode="after")
    def not_blank(self):
        self.text = plain_text(self.text, single_line=False)
        if not self.text:
            raise ValueError("text must not be blank")
        return self


class ReadIn(Strict):
    seq: int = Field(ge=0)


class ClearIn(Strict):
    conversation: bool = False
    memories: bool = False

    @model_validator(mode="after")
    def something(self):
        if not (self.conversation or self.memories):
            raise ValueError("choose the conversation, the saved details or both")
        return self


class ImageOut(BaseModel):
    digest: str
    width: int
    height: int


class MemberOut(BaseModel):
    companion: str
    position: int
    available: bool                 # the account may talk to this companion now
    sees_from_seq: int              # 0: the whole conversation
    joined_at: datetime


class MessageOut(BaseModel):
    id: str
    seq: int
    sender: Literal["user", "companion", "safety"]
    companion: str | None = None
    text: str
    mentions: list[str] = Field(default_factory=list)
    not_asked: list[str] = Field(default_factory=list)  # mentioned, but over the reply limit
    turn_id: str | None = None
    reply_to: str | None = None
    status: Literal["pending", "answered", "failed"] | None = None
    failure: str | None = None
    crisis: bool = False
    created_at: datetime


class LastMessage(BaseModel):
    sender: str
    companion: str | None = None
    text: str
    crisis: bool = False
    created_at: datetime


class GroupOut(BaseModel):
    id: str
    template: str | None
    name: str
    description: str
    icon: str
    tone: str
    image: ImageOut | None = None
    members: list[MemberOut]
    settings: GroupSettings
    revision: int
    epoch: int
    last_seq: int
    read_seq: int
    unread: int
    generating: bool
    can_send: bool
    last_message: LastMessage | None = None
    last_message_at: datetime | None = None
    history_limit: int
    created_at: datetime
    updated_at: datetime
    replayed: bool = False


class MessagePage(BaseModel):
    items: list[MessageOut]         # oldest first
    next_cursor: str | None = None  # for older messages
    epoch: int


class TurnOut(BaseModel):
    group: GroupOut
    messages: list[MessageOut]      # the user's message, then the replies in order
    not_asked: list[str] = Field(default_factory=list)
    replayed: bool = False


class MemoryOut(BaseModel):
    id: str
    kind: str
    content: str
    source_seq: int
    created_at: datetime
    expires_at: datetime
