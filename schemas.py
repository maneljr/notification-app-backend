from pydantic import BaseModel, Field
from typing import Optional, Dict, List
from datetime import datetime
from uuid import UUID


# Users
class UserIn(BaseModel):
    email: str
    name: Optional[str] = None


class UserOut(BaseModel):
    id: str
    email: str
    name: Optional[str] = None


# Notifications
class NotificationIn(BaseModel):
    type: str = Field(
        ...,
        description="Tipo do evento",
        examples=["mention", "ticket_opened", "plan_expiry"],
    )
    title: str
    body: str
    data: Dict = Field(default_factory=dict)
    user_id: Optional[UUID] = Field(
        None, description="Se informado, cria transacional para 1 usuário (UUID)"
    )
    broadcast: bool = Field(
        False, description="Se true, fan-out para todos os usuários"
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "type": "mention",
                    "title": "Você foi mencionado",
                    "body": "@ana citou você no comentário #123",
                    "data": {"comment_id": 123},
                    "user_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                    "broadcast": False,
                }
            ]
        }
    }


class NotificationItem(BaseModel):
    id: int
    title: str
    body: str
    type: str
    data: Dict
    sent_at: datetime
    read_at: Optional[datetime] = None


class ListResponse(BaseModel):
    items: List[NotificationItem]
    total: int


# Campaigns
class CampaignPayload(BaseModel):
    type: str = Field(..., description="Tipo do evento da campanha")
    title: str
    body: str
    data: Dict = Field(default_factory=dict)

    model_config = {
        "json_schema_extra": {
            "example": {
                "type": "campaign",
                "title": "Atualização de produto",
                "body": "Confira as novidades da versão 2.0",
                "data": {"cta": "Ver changelog"},
            }
        }
    }


class CampaignIn(BaseModel):
    name: str
    payload: CampaignPayload = Field(
        ..., description="Conteúdo da notificação a ser disparada pela campanha"
    )
    schedule_at: Optional[datetime] = Field(
        None,
        description=(
            "Data/hora em ISO 8601 para agendar (UTC com 'Z' ou com offset de fuso). "
            "Exemplos válidos: '2025-09-14T14:00:00Z' (UTC) ou '2025-09-14T11:00:00-03:00' (Brasil). "
            "Se vazio, status 'draft'."
        ),
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "name": "Push 11h",
                "payload": {
                    "type": "campaign",
                    "title": "Campanha de Setembro",
                    "body": "Descontos especiais até sexta",
                    "data": {"coupon": "SET25"},
                },
                "schedule_at": "2025-09-14T11:00:00-03:00",
            }
        }
    }


class CampaignOut(BaseModel):
    id: str
    name: str
    payload: Dict
    schedule_at: Optional[datetime] = None
    status: str
    created_at: datetime
