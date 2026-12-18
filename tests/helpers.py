"""Генерация тестовых документов во временном каталоге."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path

import pymupdf
from PIL import Image

Color = tuple[int, int, int]
PageSpec = tuple[float, float, Color]


def create_image(
    path: Path,
    color: Color = (200, 30, 30),
    size: tuple[int, int] = (80, 60),
) -> Path:
    """Создаёт PNG/JPG-изображение по расширению пути."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image_format = "JPEG" if path.suffix.lower() in {".jpg", ".jpeg"} else "PNG"
    Image.new("RGB", size, color).save(path, format=image_format)
    return path


def create_multipage_tiff(path: Path, colors: Sequence[Color]) -> Path:
    """Создаёт многостраничный TIFF с разными цветами кадров."""
    frames = [Image.new("RGB", (32, 32), color) for color in colors]
    path.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(path, format="TIFF", save_all=True, append_images=frames[1:])
    return path


def create_pdf(path: Path, pages: Sequence[PageSpec]) -> Path:
    """Создаёт PDF с заданными размерами и цветом заливки страниц."""
    document = pymupdf.open()
    try:
        for width, height, color in pages:
            page = document.new_page(width=width, height=height)
            fill = (color[0] / 255, color[1] / 255, color[2] / 255)
            page.draw_rect(page.rect, color=None, fill=fill)
        path.parent.mkdir(parents=True, exist_ok=True)
        document.save(path)
    finally:
        document.close()
    return path


def create_encrypted_pdf(path: Path) -> Path:
    """Создаёт PDF, защищённый паролем пользователя."""
    document = pymupdf.open()
    try:
        document.new_page(width=72, height=72)
        document.save(
            path,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner-secret",
            user_pw="user-secret",
        )
    finally:
        document.close()
    return path


def file_sha256(path: Path) -> str:
    """Возвращает SHA-256 файла."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pixel_at(path: Path, point: tuple[int, int] = (0, 0)) -> Color:
    """Возвращает RGB-цвет рабочего изображения в указанной точке."""
    with Image.open(path) as image:
        rgb = image.convert("RGB")
        red, green, blue = rgb.getpixel(point)
    return (int(red), int(green), int(blue))
