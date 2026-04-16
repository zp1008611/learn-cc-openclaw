import pytest
from unittest.mock import patch, MagicMock
from pathlib import Path
from services.image_gen import render_image, RenderError


def test_invalid_theme():
    with pytest.raises(RenderError, match="无效主题"):
        render_image(content="# test", theme="evil_theme", output_dir=Path("/tmp"))


def test_output_dir_outside_project():
    with pytest.raises(RenderError, match="output_dir 必须在项目目录内"):
        render_image(content="# test", theme="sketch", output_dir=Path("/etc"))


def test_render_calls_subprocess(tmp_path):
    """render_image 调用 render_xhs.py 并返回生成的图片路径列表"""
    fake_images = [tmp_path / "page_001.png", tmp_path / "page_002.png"]
    for p in fake_images:
        p.write_bytes(b"PNG")

    with patch("services.image_gen.PROJECT_ROOT", tmp_path):
        with patch("services.image_gen.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            with patch("services.image_gen._find_generated_images", return_value=fake_images):
                result = render_image(content="# hello\n---\n# world", theme="sketch", output_dir=tmp_path)

    assert len(result) == 2
    assert all(p.exists() for p in result)


def test_render_subprocess_failure(tmp_path):
    with patch("services.image_gen.PROJECT_ROOT", tmp_path):
        with patch("services.image_gen.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=1, stderr="render failed")
            with pytest.raises(RenderError, match="render_xhs.py 失败"):
                render_image(content="# test", theme="sketch", output_dir=tmp_path)


def test_render_no_images_found(tmp_path):
    with patch("services.image_gen.PROJECT_ROOT", tmp_path):
        with patch("services.image_gen.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            with patch("services.image_gen._find_generated_images", return_value=[]):
                with pytest.raises(RenderError, match="渲染完成但未找到输出图片"):
                    render_image(content="# test", theme="sketch", output_dir=tmp_path)
