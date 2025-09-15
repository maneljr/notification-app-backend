from fastapi import FastAPI, Depends, HTTPException, Query, BackgroundTasks
from sqlalchemy import select, update, func
from sqlalchemy.orm import Session
import uuid
import threading
import time
from typing import Optional

from database import Base, engine, get_db, SessionLocal
from models import User, Notification, UserNotification, Campaign
from schemas import (
    UserIn,
    UserOut,
    NotificationIn,
    NotificationItem,
    ListResponse,
    CampaignIn,
    CampaignOut,
)

# cria tabelas (MVP sem Alembic)
Base.metadata.create_all(bind=engine)

tags_metadata = [
    {"name": "users", "description": "Usuários para testes (seed rápido)"},
    {
        "name": "notifications",
        "description": "Criação, listagem e leitura de notificações",
    },
]

app = FastAPI(
    title="Liderhub Notifications API (MVP local)",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_tags=tags_metadata
    + [{"name": "campaigns", "description": "Campanhas agendadas"}],
)

# ====== CORS ======
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ====== Campaigns: dispatcher helpers ======


def _dispatch_campaign(db: Session, campaign: Campaign) -> int:
    payload = campaign.payload or {}
    notif = Notification(
        kind="campaign",
        type=payload.get("type", "campaign"),
        title=payload.get("title", campaign.name),
        body=payload.get("body", ""),
        data=payload.get("data", {}),
    )
    db.add(notif)
    db.flush()

    target_ids = db.execute(select(User.id)).scalars().all()
    for uid in target_ids:
        db.add(UserNotification(notification_id=notif.id, user_id=uid))

    db.execute(update(Campaign).where(Campaign.id == campaign.id).values(status="sent"))
    db.commit()
    return len(target_ids)


def _campaigns_worker(stop_event: threading.Event, interval_seconds: int = 30):
    # loop simples para checar campanhas scheduled
    while not stop_event.is_set():
        try:
            db = SessionLocal()
            due = (
                db.execute(
                    select(Campaign).where(
                        Campaign.status == "scheduled",
                        Campaign.schedule_at <= func.now(),
                    )
                )
                .scalars()
                .all()
            )
            for camp in due:
                _dispatch_campaign(db, camp)
        except Exception as e:
            # log simples; em real, usar logger
            print("[campaigns_worker] erro:", e)
        finally:
            try:
                db.close()
            except Exception:
                pass
        stop_event.wait(interval_seconds)


_worker_stop = threading.Event()
_worker_thread: Optional[threading.Thread] = None


@app.on_event("startup")
def _on_startup():
    global _worker_thread
    _worker_thread = threading.Thread(
        target=_campaigns_worker, args=(_worker_stop,), daemon=True
    )
    _worker_thread.start()


@app.on_event("shutdown")
def _on_shutdown():
    _worker_stop.set()
    if _worker_thread and _worker_thread.is_alive():
        _worker_thread.join(timeout=2)


# ====== Users endpoints ======
@app.post(
    "/users",
    tags=["users"],
    response_model=UserOut,
    summary="Criar usuário (seed rápido)",
)
def create_user(payload: UserIn, db: Session = Depends(get_db)):
    """Cria um novo usuário para testes (seed rápido).

    Corpo (JSON):
    - **email**: E-mail do usuário
    - **name**: Nome do usuário (opcional)

    Exemplo de body:
    ```json
    {
      "email": "ana@liderhub.com",
      "name": "Ana"
    }
    ```

    Retorno (200):
    ```json
    {
      "id": "<uuid>",
      "email": "ana@liderhub.com",
      "name": "Ana"
    }
    ```
    """
    exists = db.execute(
        select(User).where(User.email == payload.email)
    ).scalar_one_or_none()
    if exists:
        return UserOut(id=str(exists.id), email=exists.email, name=exists.name)
    user = User(email=payload.email, name=payload.name)
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserOut(id=str(user.id), email=user.email, name=user.name)


@app.get(
    "/users", tags=["users"], response_model=list[UserOut], summary="Listar usuários"
)
def list_users(db: Session = Depends(get_db)):
    """Lista usuários cadastrados (ordem: **criados mais recentes primeiro**).

    Retorno (200):
    ```json
    [
      { "id": "<uuid>", "email": "ana@liderhub.com", "name": "Ana" }
    ]
    ```
    """
    rows = db.execute(select(User).order_by(User.created_at.desc())).scalars().all()
    return [UserOut(id=str(u.id), email=u.email, name=u.name) for u in rows]


@app.put(
    "/users/{user_id}",
    tags=["users"],
    response_model=UserOut,
    summary="Atualizar usuário",
)
def update_user(user_id: str, payload: UserIn, db: Session = Depends(get_db)):
    """Atualiza completamente um usuário (PUT).

    Path param:
    - **user_id**: UUID do usuário

    Corpo (JSON):
    - **email**: Novo e-mail (deve ser único)
    - **name**: Novo nome (opcional)

    Possíveis erros:
    - 400: user_id inválido
    - 404: usuário não encontrado
    - 409: e-mail já em uso

    Retorno (200): usuário atualizado.
    """
    try:
        uid = uuid.UUID(user_id)
    except Exception:
        raise HTTPException(400, "user_id inválido (UUID)")

    user = db.execute(select(User).where(User.id == uid)).scalar_one_or_none()
    if not user:
        raise HTTPException(404, "Usuário não encontrado")

    if payload.email != user.email:
        exists = db.execute(
            select(User).where(User.email == payload.email, User.id != uid)
        ).scalar_one_or_none()
        if exists:
            raise HTTPException(status_code=409, detail="E-mail já em uso")

    user.email = payload.email
    user.name = payload.name
    db.commit()
    db.refresh(user)
    return UserOut(id=str(user.id), email=user.email, name=user.name)


@app.delete(
    "/users/{user_id}", tags=["users"], response_model=dict, summary="Deletar usuário"
)
def delete_user(user_id: str, db: Session = Depends(get_db)):
    """Remove um usuário.

    Path param:
    - **user_id**: UUID do usuário

    Observação:
    - Entregas vinculadas em `user_notifications` são removidas via **ON DELETE CASCADE** no banco.

    Retorno (200):
    ```json
    { "status": "deleted", "id": "<uuid>" }
    ```
    """
    try:
        uid = uuid.UUID(user_id)
    except Exception:
        raise HTTPException(400, "user_id inválido (UUID)")

    user = db.execute(select(User).where(User.id == uid)).scalar_one_or_none()
    if not user:
        raise HTTPException(404, "Usuário não encontrado")

    db.delete(user)
    db.commit()
    return {"status": "deleted", "id": str(uid)}


# ====== Notifications endpoints ======
@app.post(
    "/notifications",
    tags=["notifications"],
    response_model=dict,
    summary="Criar notificação (transacional ou broadcast)",
)
def create_notification(payload: NotificationIn, db: Session = Depends(get_db)):
    """Cria uma notificação e realiza o **fan-out** para destinatários.

    Campos do corpo:
    - **type**: Tipo do evento (ex.: "mention", "ticket_opened", "plan_expiry")
    - **title**: Título
    - **body**: Corpo
    - **data**: Metadados livres (JSON)
    - **user_id**: UUID do usuário (transacional, se informado)
    - **broadcast**: Se `true`, envia para **todos** os usuários

    Exemplos:
    1) Transacional (um usuário)
    ```json
    {
      "type": "mention",
      "title": "Você foi mencionado",
      "body": "@ana citou você no comentário #123",
      "data": {"comment_id": 123},
      "user_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
      "broadcast": false
    }
    ```

    2) Broadcast (todos)
    ```json
    {
      "type": "ticket_opened",
      "title": "Novo ticket aberto",
      "body": "Ticket 456 foi criado",
      "data": {"ticket_id": 456},
      "broadcast": true
    }
    ```

    3) Aviso de plano
    ```json
    {
      "type": "plan_expiry",
      "title": "Seu plano vence em 3 dias",
      "body": "Renove para não perder acesso",
      "data": {"days_left": 3},
      "user_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
      "broadcast": false
    }
    ```

    Retorno (200):
    ```json
    { "notification_id": "<uuid>", "targets": 42 }
    ```
    """
    notif = Notification(
        kind="campaign" if payload.broadcast else "transactional",
        type=payload.type,
        title=payload.title,
        body=payload.body,
        data=payload.data,
    )
    db.add(notif)
    db.flush()  # obtém notif.id sem commitar

    # targets
    if payload.broadcast:
        target_ids = db.execute(select(User.id)).scalars().all()
        if not target_ids:
            db.rollback()
            raise HTTPException(400, "Não há usuários para broadcast")
    else:
        if not payload.user_id:
            db.rollback()
            raise HTTPException(400, "Informe user_id ou use broadcast=true")
        # normaliza para UUID (Pydantic já entrega UUID; ainda assim, lidamos com string)
        try:
            uid = payload.user_id
            if isinstance(uid, uuid.UUID):
                target_ids = [uid]
            else:
                target_ids = [uuid.UUID(str(uid))]
        except Exception:
            db.rollback()
            raise HTTPException(400, "user_id inválido; informe UUID")

        # valida existência do usuário alvo (evita falha em FK ao commitar)
        exists = db.execute(
            select(User.id).where(User.id == target_ids[0])
        ).scalar_one_or_none()
        if not exists:
            db.rollback()
            raise HTTPException(404, "Usuário não encontrado para user_id informado")

    # fan-out simples
    notif_uuid = (
        notif.id if isinstance(notif.id, uuid.UUID) else uuid.UUID(str(notif.id))
    )
    for uid in target_ids:
        uid_uuid = uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))
        db.add(UserNotification(notification_id=notif_uuid, user_id=uid_uuid))

    db.commit()
    # mantém conversão para string se já aplicada anteriormente
    return {"notification_id": str(notif_uuid), "targets": len(target_ids)}


@app.get(
    "/notifications",
    tags=["notifications"],
    response_model=ListResponse,
    summary="Listar notificações por usuário (pagina)",
)
def list_notifications(
    user_id: str = Query(..., description="ID do usuário (UUID)"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Retorna notificações do usuário com paginação.

    Query params:
    - **user_id**: UUID do usuário
    - **limit**: Máximo de itens (1–100)
    - **offset**: Posição inicial

    Exemplo de requisição:
    `GET /notifications?user_id=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee&limit=20&offset=0`

    Exemplo de resposta (200):
    ```json
    {
      "items": [
        {
          "id": 1,
          "title": "Você foi mencionado",
          "body": "@ana citou você no comentário #123",
          "type": "mention",
          "data": {"comment_id": 123},
          "sent_at": "2025-09-13T12:34:56Z",
          "read_at": null
        }
      ],
      "total": 1
    }
    ```
    """
    total = db.execute(
        select(func.count())
        .select_from(UserNotification)
        .where(UserNotification.user_id == user_id)
    ).scalar_one()

    rows = db.execute(
        select(UserNotification, Notification)
        .join(Notification, Notification.id == UserNotification.notification_id)
        .where(UserNotification.user_id == user_id)
        .order_by(UserNotification.sent_at.desc(), UserNotification.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        NotificationItem(
            id=un.id,
            title=n.title,
            body=n.body,
            type=n.type,
            data=n.data or {},
            sent_at=un.sent_at,
            read_at=un.read_at,
        )
        for (un, n) in rows
    ]

    return ListResponse(items=items, total=total)


@app.post(
    "/notifications/{user_notification_id}/read",
    tags=["notifications"],
    response_model=dict,
    summary="Marcar notificação como lida",
)
def mark_as_read(user_notification_id: int, db: Session = Depends(get_db)):
    """Marca uma entrega como **lida**.

    Path param:
    - **user_notification_id**: ID autoincrement da tabela `user_notifications`

    Retorno (200):
    ```json
    { "status": "read", "id": 123 }
    ```
    """
    res = db.execute(
        update(UserNotification)
        .where(
            UserNotification.id == user_notification_id,
            UserNotification.read_at.is_(None),
        )
        .values(read_at=func.now())
        .returning(UserNotification.id)
    ).first()
    db.commit()
    if not res:
        raise HTTPException(404, "Notificação não encontrada ou já lida")
    return {"status": "read", "id": res[0]}


@app.get(
    "/notifications/unread_count",
    tags=["notifications"],
    response_model=dict,
    summary="Contagem de não lidas (badge)",
)
def unread_count(user_id: str, db: Session = Depends(get_db)):
    """Retorna a **contagem** de notificações **não lidas** do usuário.

    Exemplo:
    `GET /notifications/unread_count?user_id=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee`

    Retorno (200):
    ```json
    { "user_id": "<uuid>", "unread": 3 }
    ```
    """
    count = db.execute(
        select(func.count())
        .select_from(UserNotification)
        .where(UserNotification.user_id == user_id, UserNotification.read_at.is_(None))
    ).scalar_one()
    return {"user_id": user_id, "unread": count}


# ====== Campaigns endpoints ======
@app.get(
    "/campaigns",
    tags=["campaigns"],
    summary="Listar campanhas",
    response_model=list[CampaignOut],
)
def list_campaigns(
    status: Optional[str] = Query(
        None, description="Filtrar por status (draft|scheduled|sent)"
    ),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Lista campanhas existentes com paginação.

    Query params:
    - **status**: Filtro opcional (`draft`, `scheduled`, `sent`)
    - **limit**: Máximo de itens (1–100)
    - **offset**: Posição inicial

    Exemplo de requisição:
    `GET /campaigns?status=scheduled&limit=20&offset=0`
    """
    stmt = select(Campaign).order_by(Campaign.created_at.desc())
    if status:
        stmt = stmt.where(Campaign.status == status)
    rows = db.execute(stmt.limit(limit).offset(offset)).scalars().all()
    return [
        CampaignOut(
            id=str(c.id),
            name=c.name,
            payload=c.payload or {},
            schedule_at=c.schedule_at,
            status=c.status,
            created_at=c.created_at,
        )
        for c in rows
    ]


@app.post(
    "/campaigns",
    tags=["campaigns"],
    response_model=CampaignOut,
    summary="Criar campanha",
)
def create_campaign(payload: CampaignIn, db: Session = Depends(get_db)):
    """Cria uma **campanha**.

    Corpo (JSON):
    - **name**: Nome descritivo da campanha
    - **payload.type**: Tipo do evento (ex.: `campaign`)
    - **payload.title**: Título da notificação
    - **payload.body**: Corpo da notificação
    - **payload.data**: Metadados livres (JSON)
        - **schedule_at**: Data/hora (ISO 8601). Pode ser UTC com 'Z' ou com offset do fuso.
            Ex.: "2025-09-14T14:00:00Z" (UTC) ou "2025-09-14T11:00:00-03:00" (Brasil).
            Se ausente, a campanha fica **draft**.

    Exemplo:
    ```json
    {
      "name": "Push 11h",
      "payload": {
        "type": "campaign",
        "title": "Campanha de Setembro",
        "body": "Descontos especiais até sexta",
        "data": { "coupon": "SET25" }
      },
            "schedule_at": "2025-09-14T11:00:00-03:00"
    }
    ```
    """
    status = "scheduled" if payload.schedule_at else "draft"
    camp = Campaign(
        name=payload.name,
        payload=(
            payload.payload.model_dump()
            if hasattr(payload.payload, "model_dump")
            else dict(payload.payload)
        ),
        schedule_at=payload.schedule_at,
        status=status,
    )
    db.add(camp)
    db.commit()
    db.refresh(camp)
    return CampaignOut(
        id=str(camp.id),
        name=camp.name,
        payload=camp.payload or {},
        schedule_at=camp.schedule_at,
        status=camp.status,
        created_at=camp.created_at,
    )


@app.post(
    "/campaigns/{campaign_id}/run_now",
    tags=["campaigns"],
    response_model=dict,
    summary="Disparar campanha agora",
)
def run_campaign_now(campaign_id: str, db: Session = Depends(get_db)):
    """Dispara **imediatamente** a campanha informada.

    Path param:
    - **campaign_id**: UUID da campanha

    Retorno (200):
    ```json
    { "status": "dispatched", "campaign_id": "<uuid>", "targets": 42 }
    ```
    """
    try:
        camp_uuid = uuid.UUID(campaign_id)
    except Exception:
        raise HTTPException(400, "campaign_id inválido (UUID)")

    camp = db.execute(
        select(Campaign).where(Campaign.id == camp_uuid)
    ).scalar_one_or_none()
    if not camp:
        raise HTTPException(404, "Campanha não encontrada")

    targets = _dispatch_campaign(db, camp)
    return {"status": "dispatched", "campaign_id": campaign_id, "targets": targets}
