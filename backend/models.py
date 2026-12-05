from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any

class ChatRequest(BaseModel):
    conversation_id: Optional[str] = None
    message: str = Field(..., min_length=1)
    attachment_ids: List[str] = Field(default_factory=list)
    project_id: Optional[str] = "default"
    model: Optional[str] = None

class ConversationCreate(BaseModel):
    title: str = "New Conversation"
    project_id: Optional[str] = "default"

class MemoryCreate(BaseModel):
    kind: str = Field(..., description="preference, decision, fact, contact, or workflow")
    value: str
    scope: str = "global"

class MemoryUpdate(BaseModel):
    value: Optional[str] = None
    kind: Optional[str] = None
    scope: Optional[str] = None

class TaskCreate(BaseModel):
    title: str
    goal: str
    scope: str = "general"
    action_type: Optional[str] = "manual"
    action_payload: Optional[Dict[str, Any]] = None

class ProjectCreate(BaseModel):
    name: str
    description: Optional[str] = ""

class HandoffCreate(BaseModel):
    goal: str
    target_url: Optional[str] = None
    preset: Optional[str] = "custom"  # 'shopping', 'research', 'travel', 'reservation', 'custom'
    conversation_id: Optional[str] = None
    title: Optional[str] = None

class SearchRequest(BaseModel):
    query: str


class HandoffApprovalRequest(BaseModel):
    approved: bool = True
    feedback: Optional[str] = None
