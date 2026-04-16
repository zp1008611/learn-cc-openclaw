import json
import re
from pathlib import Path

from services.db import SessionLocal
from services import history as history_service
from services.image_gen import render_image, RenderError
from services.email_sender import send_email, EmailError


# ── Skill Registry ────────────────────────────────────────────────────────────

def _load_skill_registry(project_root: Path) -> dict[str, dict]:
    skills_dir = project_root / "skills"
    registry = {}
    if not skills_dir.exists():
        return registry
    for skill_md in sorted(skills_dir.rglob("SKILL.md")):
        text = skill_md.read_text(encoding="utf-8")
        match = re.match(r"^---\n(.*?)\n---\n(.*)", text, re.DOTALL)
        if not match:
            continue
        meta = {}
        for line in match.group(1).strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        name = meta.get("name", skill_md.parent.name)
        registry[name] = {"meta": meta, "body": match.group(2).strip(), "path": skill_md}
    return registry


# ── Sandbox path check ────────────────────────────────────────────────────────

def _safe_path(path_str: str, project_root: Path) -> Path:
    resolved = (project_root / path_str).resolve()
    if not resolved.is_relative_to(project_root.resolve()):
        raise ValueError(f"路径越出沙箱: {path_str}")
    return resolved


# ── Tool handlers ─────────────────────────────────────────────────────────────

def _handle_load_skill(args: dict, project_root: Path) -> str:
    name = args["name"]
    registry = _load_skill_registry(project_root)
    if name not in registry:
        known = ", ".join(sorted(registry)) or "(无)"
        return f"Error: 未知 skill '{name}'。已知：{known}"
    doc = registry[name]
    return f'<skill name="{name}">\n{doc["body"]}\n</skill>'


def _handle_read_file(args: dict, project_root: Path) -> str:
    try:
        path = _safe_path(args["path"], project_root)
        text = path.read_text(encoding="utf-8")
        limit = args.get("limit")
        if limit:
            lines = text.splitlines(keepends=True)[:limit]
            text = "".join(lines)
        return text[:50000]
    except Exception as e:
        return f"Error: {e}"


def _handle_write_file(args: dict, project_root: Path) -> str:
    try:
        path = _safe_path(args["path"], project_root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(args["content"], encoding="utf-8")
        return f"Wrote {len(args['content'])} bytes to {args['path']}"
    except Exception as e:
        return f"Error: {e}"


def _handle_render_image(args: dict, project_root: Path) -> str:
    try:
        user_id = args.get("user_id", "default")
        if not re.match(r"^[a-zA-Z0-9_-]+$", user_id):
            return "Error: invalid user_id"
        output_dir = project_root / "generated" / user_id
        images = render_image(
            content=args["content"],
            theme=args.get("theme", "sketch"),
            output_dir=output_dir,
        )
        # 返回相对路径
        rel_paths = [str(p.relative_to(project_root)) for p in images]
        return json.dumps(rel_paths, ensure_ascii=False)
    except RenderError as e:
        return f"Error: {e}"


def _handle_send_email(args: dict, project_root: Path) -> str:
    try:
        attachments = [_safe_path(p, project_root) for p in args.get("attachments", [])]
        msg_id = send_email(
            to=args["to"],
            from_addr=args["from_addr"],
            subject=args["subject"],
            body=args["body"],
            attachments=attachments,
        )
        return f"OK: message_id={msg_id}"
    except EmailError as e:
        return f"Error: {e}"


def _handle_read_memory_history(args: dict, _project_root: Path) -> str:
    user_id = args.get("user_id")
    if not user_id:
        return "Error: missing user_id"
    db = SessionLocal()
    try:
        records = history_service.read_history(db, user_id, n=args.get("n", 10))
        return json.dumps(records, ensure_ascii=False, indent=2)
    finally:
        db.close()


def _handle_append_memory_history(args: dict, _project_root: Path) -> str:
    user_id = args.get("user_id")
    record = args.get("record")
    if not user_id or not record:
        return "Error: missing user_id or record"
    db = SessionLocal()
    try:
        history_service.append_history(
            db, user_id,
            topic=record.get("topic"),
            title=record.get("title"),
            angle=record.get("angle"),
            summary=record.get("summary"),
            tags=record.get("tags"),
            image_paths=record.get("image_paths"),
            status=record.get("status", "success"),
            error_msg=record.get("error_msg"),
        )
        return "OK: history record appended"
    finally:
        db.close()


_HANDLERS = {
    "load_skill": _handle_load_skill,
    "read_file": _handle_read_file,
    "write_file": _handle_write_file,
    "render_image": _handle_render_image,
    "send_email": _handle_send_email,
    "read_memory_history": _handle_read_memory_history,
    "append_memory_history": _handle_append_memory_history,
}


def handle_tool(name: str, args: dict, project_root: Path) -> str:
    handler = _HANDLERS.get(name)
    if not handler:
        return f"Error: 未知工具 '{name}'"
    try:
        return handler(args, project_root)
    except Exception as e:
        return f"Error: {e}"


# ── Anthropic tool schemas ─────────────────────────────────────────────────────

TOOL_SCHEMAS = [
    {
        "name": "load_skill",
        "description": "加载 skills/ 目录下指定 SKILL.md 的完整内容到上下文。",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "skill 名称"}},
            "required": ["name"],
        },
    },
    {
        "name": "read_file",
        "description": "读取项目内文件内容（沙箱限制，不能越出项目目录）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "limit": {"type": "integer", "description": "最多读取行数"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "写入内容到项目内文件（沙箱限制）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "render_image",
        "description": "根据 Markdown 内容渲染小红书图片，返回生成图片路径列表（JSON 数组）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "完整 Markdown 内容，页间用 --- 分隔"},
                "theme": {
                    "type": "string",
                    "enum": ["default", "playful-geometric", "neo-brutalism",
                             "botanical", "professional", "retro", "terminal", "sketch"],
                    "description": "渲染主题",
                },
                "user_id": {"type": "string"},
            },
            "required": ["content", "user_id"],
        },
    },
    {
        "name": "send_email",
        "description": "通过 Resend 发送邮件，支持附件（图片路径列表）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "to": {"type": "string"},
                "from_addr": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string", "description": "HTML 格式邮件正文"},
                "attachments": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "图片文件绝对路径列表",
                },
            },
            "required": ["to", "from_addr", "subject", "body"],
        },
    },
    {
        "name": "read_memory_history",
        "description": "读取指定用户最近 N 条历史生成记录（JSON 数组）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string"},
                "n": {"type": "integer", "default": 10},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "append_memory_history",
        "description": "追加一条历史生成记录到数据库。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string"},
                "record": {
                    "type": "object",
                    "properties": {
                        "topic": {"type": "string"},
                        "title": {"type": "string"},
                        "angle": {"type": "string"},
                        "summary": {"type": "string"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                        "image_paths": {"type": "array", "items": {"type": "string"}},
                        "status": {"type": "string", "enum": ["success", "failed"]},
                        "error_msg": {"type": "string"},
                    },
                    "required": ["status"],
                },
            },
            "required": ["user_id", "record"],
        },
    },
]
