# Changelog

## [0.1.0.0] - 2026-04-16

### Added
- Multi-user authentication system with bcrypt password hashing and HTTP-only session cookies
- User, session, conversation, config, and generation history ORM models with PostgreSQL
- Alembic database migrations for multi-user schema
- Auth router with registration, login, and logout endpoints
- Chat router with SSE streaming, per-user message persistence, cursor pagination, and clear history
- Config router with db-backed per-user settings, cron scheduling, and timezone support
- Scheduler service with APScheduler, SQLAlchemyJobStore, PostgreSQL advisory locks, and per-user cron jobs
- Agent core with blocking and streaming modes, per-user conversation context from database
- Context compaction layer with micro/macro strategies to prevent context overflow
- Tool handlers for skill loading, file I/O, image rendering, email sending, and memory history
- History service for reading and appending generation records
- Frontend pages: login, chat (with SSE), config panel, and logs viewer
- Skill definition for xiaohongshu_writer content generation
- Comprehensive test suite covering auth, chat, config, scheduler, history, email, image gen, and context compact
