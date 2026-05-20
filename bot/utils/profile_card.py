from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


@dataclass(frozen=True, slots=True)
class ProfileCardPayload:
    username: str
    description: str
    level: int
    xp: int
    voice_time: str
    account_age: str
    accent_color: tuple[int, int, int]


class ProfileCardRenderer:
    WIDTH = 900
    HEIGHT = 390

    async def render(self, *, payload: ProfileCardPayload, avatar_bytes: bytes) -> BytesIO:
        background = Image.new("RGBA", (self.WIDTH, self.HEIGHT), "#23265F")
        draw = ImageDraw.Draw(background)

        panel_x, panel_y = 38, 28
        panel_w, panel_h = 824, 276
        draw.rounded_rectangle(
            (panel_x, panel_y, panel_x + panel_w, panel_y + panel_h),
            radius=20,
            fill=(49, 53, 117, 255),
            outline=(88, 92, 181, 255),
            width=2,
        )
        draw.rounded_rectangle(
            (panel_x + 10, panel_y + 14, panel_x + 18, panel_y + panel_h - 14),
            radius=4,
            fill=payload.accent_color,
        )

        avatar = Image.open(BytesIO(avatar_bytes)).convert("RGBA").resize((96, 96))
        avatar_mask = Image.new("L", avatar.size, 0)
        ImageDraw.Draw(avatar_mask).ellipse((0, 0, avatar.width, avatar.height), fill=255)
        avatar = ImageOps.fit(avatar, avatar.size)
        avatar.putalpha(avatar_mask)
        background.alpha_composite(avatar, (64, 52))

        preview_x, preview_y = panel_x + panel_w - 188, 54
        draw.rounded_rectangle(
            (preview_x, preview_y, preview_x + 118, preview_y + 118),
            radius=16,
            fill=(84, 78, 76, 255),
        )

        title_font = self._load_font(39, bold=True)
        body_font = self._load_font(24)
        stat_label_font = self._load_font(22, bold=True)
        stat_value_font = self._load_font(22)
        button_font = self._load_font(24, bold=True)

        text_start_x = 178
        draw.text(
            (text_start_x, 48),
            f"Perfil de {payload.username}",
            font=title_font,
            fill=(245, 247, 255, 255),
        )
        draw.text(
            (text_start_x, 102),
            payload.description,
            font=body_font,
            fill=(227, 231, 255, 255),
        )

        stats_y = 158
        self._draw_stat(
            draw=draw,
            x=text_start_x,
            y=stats_y,
            icon="level",
            label="Nivel",
            value=f"{payload.level} ({payload.xp} XP)",
            label_font=stat_label_font,
            value_font=stat_value_font,
        )
        self._draw_stat(
            draw=draw,
            x=text_start_x + 230,
            y=stats_y,
            icon="voice",
            label="Tempo em voz",
            value=payload.voice_time,
            label_font=stat_label_font,
            value_font=stat_value_font,
        )
        self._draw_stat(
            draw=draw,
            x=text_start_x,
            y=stats_y + 88,
            icon="account",
            label="Conta criada ha",
            value=payload.account_age,
            label_font=stat_label_font,
            value_font=stat_value_font,
        )

        button_x, button_y = 40, 326
        button_w, button_h = 340, 48
        draw.rounded_rectangle(
            (button_x, button_y, button_x + button_w, button_y + button_h),
            radius=18,
            fill=(98, 108, 255, 255),
        )
        draw.text(
            (button_x + 50, button_y + 10),
            "Editar descricao",
            font=button_font,
            fill=(255, 255, 255, 255),
        )
        draw.text(
            (button_x + 18, button_y + 8),
            "✏",
            font=button_font,
            fill=(255, 183, 109, 255),
        )

        output = BytesIO()
        background.save(output, format="PNG")
        output.seek(0)
        return output

    @staticmethod
    def _draw_stat(
        *,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        icon: str,
        label: str,
        value: str,
        label_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
        value_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    ) -> None:
        icon_color = {
            "level": (255, 138, 164, 255),
            "voice": (201, 208, 255, 255),
            "account": (255, 99, 99, 255),
        }.get(icon, (201, 208, 255, 255))

        draw.rounded_rectangle((x, y + 6, x + 16, y + 22), radius=8, fill=icon_color)
        draw.text((x + 28, y), label, font=label_font, fill=(243, 246, 255, 255))
        draw.text((x, y + 32), value, font=value_font, fill=(230, 233, 255, 255))

    @staticmethod
    def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        candidates: list[Path] = []
        if bold:
            candidates.extend(
                [
                    Path("C:/Windows/Fonts/seguisb.ttf"),
                    Path("C:/Windows/Fonts/segoeuib.ttf"),
                    Path("C:/Windows/Fonts/arialbd.ttf"),
                ]
            )
        else:
            candidates.extend(
                [
                    Path("C:/Windows/Fonts/segoeui.ttf"),
                    Path("C:/Windows/Fonts/arial.ttf"),
                ]
            )

        for candidate in candidates:
            if candidate.exists():
                return ImageFont.truetype(str(candidate), size=size)
        return ImageFont.load_default()
