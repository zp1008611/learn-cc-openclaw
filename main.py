import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse

from routers import auth, chat, config, logs
from services.auth import get_current_user_or_redirect
from services.scheduler import init_scheduler, start_scheduler, stop_scheduler

PROJECT_ROOT = Path(__file__).parent


def _setup_logging() -> None:
    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.FileHandler(log_dir / "agent.log"),
            logging.StreamHandler(),
        ],
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    _setup_logging()
    init_scheduler(PROJECT_ROOT)
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(lifespan=lifespan)
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(config.router)
app.include_router(logs.router)

app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "static"), name="static")


@app.get("/")
async def root():
    return RedirectResponse(url="/login")


@app.get("/login")
async def login_page():
    return FileResponse(PROJECT_ROOT / "static" / "login.html")


@app.get("/chat")
async def chat_page(user=Depends(get_current_user_or_redirect)):
    return FileResponse(PROJECT_ROOT / "static" / "chat.html")
