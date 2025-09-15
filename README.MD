# Notification API (Backend)

FastAPI + SQLAlchemy que provê endpoints para criar, listar e marcar notificações, além de campanhas agendadas.

## Visão geral

- Framework: FastAPI
- ORM: SQLAlchemy
- DB: PostgreSQL (recomendado) ou SQLite (fallback local)
- Migrações: não usadas (MVP) — tabelas criadas em runtime
- CORS liberado para `http://127.0.0.1:5173` e `http://localhost:5173`

## Requisitos

- Python 3.9+
- Pip

## Instalação

1. Crie e ative um virtualenv (opcional, mas recomendado).
2. Instale as dependências:

```bash
pip install -r requirements.txt
```

## Configuração (.env)

Crie um arquivo `.env` na raiz com as variáveis do banco. Exemplos:

SQLite (dev local, zero-config):

```
DATABASE_URL=sqlite:///./notifications.db
```

PostgreSQL (Supabase, Azure, etc.):

```
DATABASE_URL=postgresql+psycopg2://USER:PASSWORD@HOST:5432/DBNAME
```

> Dica: no Supabase, copie a connection string (host, user, password, db) e ajuste o driver para `+psycopg2`.

### PostgreSQL: criar esquema (opcional)

Este projeto cria as tabelas em runtime (MVP). Porém, se preferir provisionar o schema explicitamente no Postgres (com índices e JSONB), rode:

1. Habilite a extensão (para `gen_random_uuid()`):

```sql
CREATE EXTENSION IF NOT EXISTS pgcrypto;
```

2. Execute o DDL das tabelas (veja a seção [Esquema SQL (PostgreSQL)](#esquema-sql-postgresql)) no seu banco. Exemplos usando `psql`:

```bash
# habilitar extensão
psql "postgresql://USER:PASSWORD@HOST:5432/DBNAME" -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"

# abrir o psql interativo e colar o DDL da seção Esquema SQL (PostgreSQL)
psql "postgresql://USER:PASSWORD@HOST:5432/DBNAME"
```

## Rodando localmente

```bash
uvicorn app:app --reload
```

A API sobe em `http://127.0.0.1:8000`.

Swagger: `http://127.0.0.1:8000/docs`

## Modelagem (MVP)

- `users` (uuid, email, name, created_at)
- `notifications` (uuid, kind, type, title, body, data, created_at)
- `user_notifications` (bigserial, notification_id, user_id, sent_at, read_at)
- `campaigns` (uuid, name, payload, schedule_at, status, created_at)

Observações:

- `kind`: 'transactional' | 'campaign'
- `type`: nome do evento (ex.: 'mention', 'ticket_opened', 'plan_expiry', 'campaign')
- `read_at` nulo significa não lida.

## Endpoints principais

Criar usuário (seed rápido)

```http
POST /users
{
	"email": "ana@liderhub.com",
	"name": "Ana"
}
```

Listar usuários

```http
GET /users
```

Criar notificação (transacional ou broadcast)

```http
POST /notifications
{
	"type": "mention",
	"title": "Você foi mencionado",
	"body": "@ana citou você no comentário #123",
	"data": { "comment_id": 123 },
	"user_id": "<uuid>",         // quando transacional
	"broadcast": false             // true para enviar a todos
}
```

Listar notificações por usuário (paginado)

```http
GET /notifications?user_id=<uuid>&limit=10&offset=0
```

Marcar entrega como lida

```http
POST /notifications/{user_notification_id}/read
```

Contagem de não lidas (badge)

```http
GET /notifications/unread_count?user_id=<uuid>
```

Campanhas

```http
GET /campaigns?status=scheduled|draft|sent

POST /campaigns
{
	"name": "Push 11h",
	"payload": {
		"type": "campaign",
		"title": "Campanha de Setembro",
		"body": "Descontos especiais até sexta",
		"data": { "coupon": "SET25" }
	},
	"schedule_at": "2025-09-14T11:00:00-03:00" // horário do Brasil (offset)
}

POST /campaigns/{campaign_id}/run_now
```

## Exemplos curl

Criar usuário

```bash
curl -X POST http://127.0.0.1:8000/users \
	-H "Content-Type: application/json" \
	-d '{"email":"ana@liderhub.com","name":"Ana"}'
```

Criar notificação transacional

```bash
curl -X POST http://127.0.0.1:8000/notifications \
	-H "Content-Type: application/json" \
	-d '{
		"type": "mention",
		"title": "Você foi mencionado",
		"body": "@ana citou você no comentário #123",
		"data": {"comment_id": 123},
		"user_id": "<UUID>",
		"broadcast": false
	}'
```

Campanha com horário Brasil (offset -03:00)

```bash
curl -X POST http://127.0.0.1:8000/campaigns \
	-H "Content-Type: application/json" \
	-d '{
		"name": "Push 11h",
		"payload": {
			"type": "campaign",
			"title": "Campanha de Setembro",
			"body": "Descontos especiais até sexta",
			"data": {"coupon":"SET25"}
		},
		"schedule_at": "2025-09-14T11:00:00-03:00"
	}'
```

## Timezone (importante)

`schedule_at` aceita:

- UTC com sufixo `Z` (ex.: `2025-09-14T14:00:00Z`) — equivalente a 11:00 no Brasil.
- Horário local com offset (ex.: `2025-09-14T11:00:00-03:00`).

Ambos são válidos e parseados pelo Pydantic. Armazenamento/execução podem ser normalizados para UTC.

## Troubleshooting

- Erro `user_id inválido; informe UUID` no POST /notifications

  - Verifique se o `user_id` é um UUID válido e se o usuário existe (use `GET /users`).

- Broadcast sem destinatários

  - Se não houver usuários, o endpoint retorna 400.

- Conexão com Postgres (Supabase)

  - Confirme `DATABASE_URL`. Em Supabase, use driver `+psycopg2`. Valide host/porta/credenciais.

- Ambiente local
  - Se quiser simplicidade, use SQLite (`DATABASE_URL=sqlite:///./notifications.db`).

## Esquema SQL (PostgreSQL)

Se preferir criar as tabelas manualmente no PostgreSQL, use o DDL abaixo. Observação: a função `gen_random_uuid()` requer a extensão `pgcrypto` habilitada no banco:

```sql
-- opcional (requerido para gen_random_uuid)
CREATE EXTENSION IF NOT EXISTS pgcrypto;
```

DDL completo:

```sql
-- Usuários
create table users (
	id uuid primary key default gen_random_uuid(),
	email text unique not null,
	name text,
	created_at timestamptz default now()
);

-- Notificação base
create table notifications (
	id uuid primary key default gen_random_uuid(),
	kind text not null,         -- transactional | campaign
	type text not null,         -- ex: mention, ticket_opened
	title text not null,
	body text not null,
	data jsonb not null default '{}'::jsonb,
	created_at timestamptz default now()
);

-- Entregas (1 linha por usuário)
create table user_notifications (
	id bigserial primary key,
	notification_id uuid references notifications(id) on delete cascade,
	user_id uuid references users(id) on delete cascade,
	sent_at timestamptz default now(),
	read_at timestamptz,
	unique(notification_id, user_id)
);

-- Campanhas agendadas
create table campaigns (
	id uuid primary key default gen_random_uuid(),
	name text not null,
	payload jsonb not null,
	schedule_at timestamptz,
	status text default 'scheduled',
	created_at timestamptz default now()
);

-- Índices úteis
create index user_notif_user_idx on user_notifications (user_id, sent_at desc);
create index user_notif_unread_idx on user_notifications (user_id) where read_at is null;
```
