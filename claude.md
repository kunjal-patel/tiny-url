
## Security

* JWT authentication
* Validate socket tokens
* Internal gRPC via private networking/mTLS
* Rate limiting
* Payload validation

---

## Tech Stack

| Layer                  | Technology            |
| ---------------------- | --------------------- |
| Framework              | FastAPI               |
| Real-Time              | Socket.IO / WebSocket |
| Internal Communication | gRPC                  |
| Relational DB          | PostgreSQL            |
| Document DB            | MongoDB               |
| Cache                  | Redis                 |
| ORM                    | SQLAlchemy Async      |
| Mongo Driver           | Motor                 |
| Containerization       | Docker                |
| Orchestration          | Kubernetes            |

---
## Architectural Rules

1. Follow defined folder structure strictly
2. Do not merge responsibilities between files
3. Keep routes thin
4. Business logic belongs in services layer only
5. CRUD layer handles DB operations only
6. Socket handlers must not contain business logic
7. Internal service communication must use gRPC only
8. Follow DRY principles
9. Follow PEP 8 standards
10. Reuse shared utilities and dependencies


## Project Structure

This is the **actual** layout of the URL-shortener backend. It follows the layered
convention below; Mongo/gRPC/Socket.IO layers are intentionally absent because this
service does not use them (add them under `db/mongo/` etc. only when a feature needs them).

```
├── app/
│   ├── main.py                          # App entry — registers exception handlers + lifespan, mounts api router + redirect catch-all (last)
│   ├── core/
│   │   ├── config.py                    # Single source of truth for ALL settings (Pydantic BaseSettings + lru_cache)
│   │   ├── dependencies.py              # Shared FastAPI Depends() — get_postgres_db, optional_user, current_user, get_limiter, client_ip
│   │   ├── security.py                  # JWT encode/decode, argon2/bcrypt hash/verify
│   │   └── exceptions.py                # Custom exception classes + register_exception_handlers(app)
│   ├── db/
│   │   ├── postgres/
│   │   │   └── session.py               # Async engine, SessionLocal, Base, get_postgres_db()
│   │   └── redis/
│   │       ├── client.py                # redis.asyncio client singleton, get_redis()
│   │       └── cache.py                 # Redirect cache get/set/invalidate over Redis
│   ├── utils/                           # Stateless helpers (no DB/business logic)
│   │   ├── codes.py                     # Base62 short-code generation + reserved words
│   │   ├── urlnorm.py                   # URL validation & normalization
│   │   ├── safety.py                    # SafetyScreener Protocol + DenyListScreener
│   │   └── ratelimit.py                 # RateLimiter (Redis fixed-window) + parse_rule
│   ├── models/                          # SQLAlchemy ORM models (one class per file; __init__ re-exports)
│   │   ├── user.py
│   │   └── link.py                      # Link + LinkStatus
│   ├── schemas/                         # Pydantic request/response models
│   │   ├── base.py                      # TokenPair, RefreshRequest
│   │   ├── user.py                      # RegisterRequest, LoginRequest, UserOut
│   │   └── link.py                      # ShortenRequest, LinkOut, LinkListOut
│   ├── crud/                            # DB operations only — no business logic
│   │   ├── base.py                      # CRUDBase[Model] — generic get/add/delete written once
│   │   ├── user.py                      # CRUDUser + get_by_email(); exports singleton user_crud
│   │   └── link.py                      # CRUDLink (dedup lookup, by-code, owner list); exports link_crud
│   ├── services/                        # Business logic — orchestrates CRUD + cache; routes stay thin
│   │   ├── auth_service.py              # register/authenticate/token issue + refresh revocation
│   │   ├── link_service.py              # create/dedup/alias/list/deactivate/reactivate/delete
│   │   └── click_service.py             # record_click, flush_clicks, flush_clicks_safe
│   └── api/
│       ├── router.py                    # Top-level: mounts versioned routers
│       └── v1/
│           ├── router.py                # Aggregates v1 endpoint routers
│           └── endpoints/               # Thin route handlers — delegate to services
│               ├── shorten.py           # POST /api/shorten
│               ├── redirect.py          # GET /{code}  (mounted last in main.py)
│               ├── auth.py              # /api/auth/register|login|logout|refresh
│               └── links.py             # /api/links list + {id} deactivate/reactivate/delete
├── tests/
│   ├── conftest.py                      # Fixtures: function-scoped async engine, ASGI client, fakeredis override
│   └── test_*.py
├── migrations/                          # Alembic (env.py honors ALEMBIC_DATABASE_URL; imports Base from db/postgres/session)
│   └── versions/
├── alembic.ini
├── pyproject.toml                       # All dependencies + [tool.setuptools] packages=["app"]
└── .env                                 # Never read directly — loaded once via core/config.py
```

### DB connection map

| Database   | Driver          | Session / client              | FastAPI Depends                 | Use for                          |
|------------|-----------------|-------------------------------|---------------------------------|----------------------------------|
| PostgreSQL | asyncpg         | `AsyncSession` (SQLAlchemy)   | `get_postgres_db()`             | Relational data, transactions    |
| Redis      | redis-py async  | `redis.asyncio.Redis`         | `get_redis()`                   | Cache, refresh revocation, rate-limiting |


## Rules
Follow PEP 8 coding standards for all Python code
Use shared coding standards from @.claude/skills/coding.md
1. Must follow DRY principle
2. Must strictly follow the defined folder structure.
3. Do not merge responsibilities between files.

## Anti-Patterns Summary
| Principle | Anti-Pattern | Fix |
|-----------|-------------|-----|
| Think Before Coding | Silently assumes file format, fields, scope | List assumptions explicitly, ask for clarification |
| Simplicity First | Strategy pattern for single discount calculation | One function until complexity is actually needed |
| Surgical Changes | Reformats quotes, adds type hints while fixing bug | Only change lines that fix the reported issue |
| Goal-Driven | "I'll review and improve the code" | "Write test for bug X → make it pass → verify no regressions" |
