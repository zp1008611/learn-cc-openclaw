import os
import subprocess
import sys
import tempfile
from pathlib import Path

RENDER_SCRIPT = Path(
    os.getenv(
        "RENDER_XHS_SCRIPT",
        "/HOME/clawroot/local-workspace/Auto-Redbook-Skills/scripts/render_xhs.py",
    )
)

PROJECT_ROOT = Path(__file__).parent.parent

ALLOWED_THEMES = {
    "default", "playful-geometric", "neo-brutalism",
    "botanical", "professional", "retro", "terminal", "sketch",
}


class RenderError(Exception):
    pass


def _find_generated_images(output_dir: Path) -> list[Path]:
    return sorted(output_dir.glob("page_*.png"))


def render_image(content: str, theme: str, output_dir: Path) -> list[Path]:
    if theme not in ALLOWED_THEMES:
        raise RenderError(f"无效主题: {theme}，可选：{', '.join(sorted(ALLOWED_THEMES))}")

    try:
        output_dir.resolve().relative_to(PROJECT_ROOT.resolve())
    except ValueError:
        raise RenderError("output_dir 必须在项目目录内")

    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", encoding="utf-8", delete=False
    ) as tmp:
        tmp.write(content)
        tmp.flush()
        tmp_path = Path(tmp.name)

    try:
        result = subprocess.run(
            [
                sys.executable,
                str(RENDER_SCRIPT),
                str(tmp_path),
                "--theme", theme,
                "--output-dir", str(output_dir),
                "--mode", "separator",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            raise RenderError(f"render_xhs.py 失败: {result.stderr[:500]}")
    finally:
        tmp_path.unlink(missing_ok=True)

    images = _find_generated_images(output_dir)
    if not images:
        raise RenderError("渲染完成但未找到输出图片")
    return images
