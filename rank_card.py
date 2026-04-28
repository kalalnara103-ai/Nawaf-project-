import io
import os
from dataclasses import dataclass
from typing import Optional

import aiohttp
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .leveling import get_level_info

ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")
BACKGROUND_PATH = os.path.join(ASSETS_DIR, "background.jpeg")

_cached_background: Optional[Image.Image] = None


def _load_background() -> Optional[Image.Image]:
    global _cached_background
    if _cached_background is not None:
        return _cached_background
    if not os.path.exists(BACKGROUND_PATH):
        return None
    img = Image.open(BACKGROUND_PATH).convert("RGB")
    _cached_background = img
    return img


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/nix/store/*/share/fonts/truetype/DejaVuSans-Bold.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        "Arial.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


@dataclass
class RankCardInput:
    username: str
    avatar_url: str
    text_xp: int
    text_rank: int
    voice_xp: int
    voice_rank: int


async def _fetch_avatar(url: str) -> Optional[Image.Image]:
    if not url:
        return None
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    return None
                data = await resp.read()
        return Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        return None


def _rounded_mask(size: tuple, radius: int) -> Image.Image:
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size[0], size[1]), radius=radius, fill=255)
    return mask


def _circle_mask(size: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((0, 0, size, size), fill=255)
    return mask


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> tuple:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def _draw_progress_bar(
    img: Image.Image,
    x: int,
    y: int,
    w: int,
    h: int,
    pct: float,
    current: int,
    total: int,
) -> None:
    pct = max(0.0, min(1.0, pct))
    radius = h // 2

    track = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    track_draw = ImageDraw.Draw(track)
    track_draw.rounded_rectangle((0, 0, w, h), radius=radius, fill=(255, 255, 255, 46))
    img.paste(track, (x, y), track)

    fill_w = max(h, int(w * pct))
    fill = Image.new("RGBA", (fill_w, h), (0, 0, 0, 0))
    fill_draw = ImageDraw.Draw(fill)
    fill_draw.rounded_rectangle((0, 0, fill_w, h), radius=radius, fill=(255, 255, 255, 255))
    img.paste(fill, (x, y), fill)

    draw = ImageDraw.Draw(img)
    font = _load_font(20, bold=True)
    label = f"{current} / {total}"
    tw, th = _text_size(draw, label, font)
    draw.text((x + w // 2 - tw // 2, y + h // 2 - th // 2), label, fill=(15, 23, 42, 255), font=font)


def _draw_chat_icon(img: Image.Image, cx: int, cy: int, size: int) -> None:
    draw = ImageDraw.Draw(img)
    w = size
    h = int(size * 0.8)
    x = cx - w // 2
    y = cy - h // 2
    draw.rounded_rectangle((x, y, x + w, y + h), radius=8, fill=(255, 255, 255, 255))
    tail = [
        (x + int(w * 0.28), y + h),
        (x + int(w * 0.22), y + h + 10),
        (x + int(w * 0.40), y + h),
    ]
    draw.polygon(tail, fill=(255, 255, 255, 255))


def _draw_mic_icon(img: Image.Image, cx: int, cy: int, size: int) -> None:
    draw = ImageDraw.Draw(img)
    capsule_w = int(size * 0.45)
    capsule_h = int(size * 0.7)
    capsule_x = cx - capsule_w // 2
    capsule_y = cy - size // 2
    draw.rounded_rectangle(
        (capsule_x, capsule_y, capsule_x + capsule_w, capsule_y + capsule_h),
        radius=capsule_w // 2,
        fill=(255, 255, 255, 255),
    )
    arc_radius = int(size * 0.4)
    arc_box = (cx - arc_radius, cy + int(size * 0.05) - arc_radius,
               cx + arc_radius, cy + int(size * 0.05) + arc_radius)
    draw.arc(arc_box, start=20, end=160, fill=(255, 255, 255, 255), width=4)
    draw.line(
        (cx, cy + int(size * 0.05) + arc_radius, cx, cy + int(size * 0.5)),
        fill=(255, 255, 255, 255),
        width=4,
    )
    draw.line(
        (cx - int(size * 0.18), cy + int(size * 0.5),
         cx + int(size * 0.18), cy + int(size * 0.5)),
        fill=(255, 255, 255, 255),
        width=4,
    )


def _draw_section(
    img: Image.Image,
    x: int,
    y: int,
    icon: str,
    level: int,
    rank: int,
    total_xp: int,
    current_level_xp: int,
    needed_for_next: int,
) -> None:
    draw = ImageDraw.Draw(img)

    font_lvl_label = _load_font(22, bold=True)
    draw.text((x, y + 4), "LVL", fill=(255, 255, 255, 255), font=font_lvl_label)

    font_lvl_value = _load_font(40, bold=True)
    draw.text((x + 10, y + 26), str(level), fill=(255, 255, 255, 255), font=font_lvl_value)

    if icon == "chat":
        _draw_chat_icon(img, x + 110, y + 40, 40)
    else:
        _draw_mic_icon(img, x + 110, y + 40, 40)

    font_meta = _load_font(16, bold=True)
    draw.text((x + 150, y + 4), f"Rank: #{rank}", fill=(255, 255, 255, 217), font=font_meta)

    total_label = f"Total: {total_xp}"
    tw, _ = _text_size(draw, total_label, font_meta)
    draw.text((x + 580 - tw, y + 4), total_label, fill=(255, 255, 255, 217), font=font_meta)

    pct = current_level_xp / needed_for_next if needed_for_next > 0 else 0.0
    _draw_progress_bar(img, x + 150, y + 28, 430, 32, pct, current_level_xp, needed_for_next)


async def render_rank_card(input_: RankCardInput) -> bytes:
    W, H = 900, 360

    canvas = Image.new("RGBA", (W, H), (15, 23, 42, 255))
    bg = _load_background()
    if bg is not None:
        iw, ih = bg.size
        scale = max(W / iw, H / ih)
        dw, dh = int(iw * scale), int(ih * scale)
        scaled = bg.resize((dw, dh), Image.LANCZOS).convert("RGBA")
        dx = (W - dw) // 2
        dy = (H - dh) // 2
        canvas.paste(scaled, (dx, dy))
    else:
        for y in range(H):
            shade = int(15 + (y / H) * 25)
            ImageDraw.Draw(canvas).line((0, y, W, y), fill=(shade, shade + 8, shade + 30, 255))

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    for x in range(W):
        alpha = int(140 - (x / W) * 50)
        overlay_draw.line((x, 0, x, H), fill=(0, 0, 0, alpha))
    canvas.alpha_composite(overlay)

    rounded = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    mask = _rounded_mask((W, H), 28)
    rounded.paste(canvas, (0, 0), mask)
    canvas = rounded

    avatar_size = 180
    avatar_x = 50
    avatar_y = (H - avatar_size) // 2

    ring_size = avatar_size + 12
    ring = Image.new("RGBA", (ring_size, ring_size), (0, 0, 0, 0))
    ring_draw = ImageDraw.Draw(ring)
    ring_draw.ellipse((0, 0, ring_size, ring_size), fill=(255, 255, 255, 255))
    canvas.alpha_composite(ring, (avatar_x - 6, avatar_y - 6))

    avatar_img = await _fetch_avatar(input_.avatar_url)
    if avatar_img is None:
        avatar_img = Image.new("RGBA", (avatar_size, avatar_size), (49, 46, 129, 255))
    else:
        avatar_img = avatar_img.resize((avatar_size, avatar_size), Image.LANCZOS)

    circle = _circle_mask(avatar_size)
    canvas.paste(avatar_img, (avatar_x, avatar_y), circle)

    draw = ImageDraw.Draw(canvas)
    name_font = _load_font(34, bold=True)
    draw.text((260, 30), input_.username, fill=(255, 255, 255, 255), font=name_font)

    text_info = get_level_info(input_.text_xp)
    voice_info = get_level_info(input_.voice_xp)

    _draw_section(
        canvas, 260, 100, "chat",
        text_info.level, input_.text_rank, input_.text_xp,
        text_info.current_level_xp, text_info.needed_for_next,
    )
    _draw_section(
        canvas, 260, 220, "voice",
        voice_info.level, input_.voice_rank, input_.voice_xp,
        voice_info.current_level_xp, voice_info.needed_for_next,
    )

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG")
    return out.getvalue()
