#!/usr/bin/env python3
"""Deterministic Aged Kodak FunSaver 800 Disposable 35mm Film Photo Engine (v1.7.0).

Offline only. Zero external network calls. Uses only Python stdlib, Pillow, and NumPy.
Calibrated directly to authentic 2024 Recraft V3 Hard Flash + slightly aged real Kodak FunSaver 800
disposable 35mm film prints (muted low-saturation C-41 dyes, neutral matte aging, ZERO yellowing, ZERO icy blue):
- True soft 30mm plastic meniscus lens optics (~555px lo-fi optical MTF, ZERO digital sharpening, corner field curvature)
- Analog YCbCr chroma softness + compact plastic-lens edge lateral chromatic aberration
- Adaptive de-yellowing & anti-cold-blue highlight neutralizer (clean aged matte off-white, never sepia yellow, never icy blue)
- Muted old disposable print dye response (lower overall saturation + selective hyper-chroma taming of vivid reds/blues/greens)
- Subtle neutral matte print aging (gentle low-contrast S-curve, softly lifted neutral-charcoal blacks, neutral silver-gray veil)
- Neutral uncoated-lens highlight bloom + subtle warm C-41 anti-halation + 30mm optical vignetting
- Emulsion-merged 7-segment orange-red quartz LED date imprint (100% typo-free, contrast-safe on snow)
- Organic Kodak ISO 800 silver-halide emulsion grain (finer on flash-lit skin, grittier in underexposed backgrounds)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re
import sys
import warnings

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps, UnidentifiedImageError

VERSION = "1.7.0"
DEFAULT_AUTO_DATE = "'27 01 01"
DATE_STAMP_RE = re.compile(r"^[0-9' ./:-]{1,16}$")
RESAMPLE = Image.Resampling
MAX_DIM = 8192

# Calibrated to authentic slightly-aged Kodak FunSaver 800 disposable prints:
# muted dusty C-41 dyes (low saturation, zero neon/vivid pop), neutral matte aging (zero yellowing, zero icy blue), soft 30mm plastic lens
PRESETS = {
    "portrait": {
        "lofi_short_px": 555,
        "pre_blur_px": 0.42,
        "chroma_blur_px": 2.35,
        "ca_px": 1.70,
        "contrast": 1.04,
        "shoulder": 0.914,
        "sat_scale": 0.79,
        "chroma_tame": 0.26,
        "toe_lift": 0.038,
        "shadow_tint": (-0.004, 0.003, 0.002),
        "veil_strength": 0.025,
        "bloom_strength": 0.22,
        "halation_strength": 0.19,
        "vignette": 0.29,
        "grain_strength": 0.044,
        "grain_pitch_px": 915.0,
        "seed": 271701,
    },
    "object": {
        "lofi_short_px": 565,
        "pre_blur_px": 0.40,
        "chroma_blur_px": 2.25,
        "ca_px": 1.70,
        "contrast": 1.05,
        "shoulder": 0.918,
        "sat_scale": 0.78,
        "chroma_tame": 0.27,
        "toe_lift": 0.036,
        "shadow_tint": (-0.004, 0.003, 0.003),
        "veil_strength": 0.024,
        "bloom_strength": 0.21,
        "halation_strength": 0.19,
        "vignette": 0.30,
        "grain_strength": 0.045,
        "grain_pitch_px": 920.0,
        "seed": 271702,
    },
    "landscape": {
        "lofi_short_px": 560,
        "pre_blur_px": 0.41,
        "chroma_blur_px": 2.30,
        "ca_px": 1.75,
        "contrast": 1.05,
        "shoulder": 0.916,
        "sat_scale": 0.78,
        "chroma_tame": 0.27,
        "toe_lift": 0.037,
        "shadow_tint": (-0.004, 0.003, 0.003),
        "veil_strength": 0.025,
        "bloom_strength": 0.22,
        "halation_strength": 0.20,
        "vignette": 0.30,
        "grain_strength": 0.045,
        "grain_pitch_px": 915.0,
        "seed": 271703,
    },
    "multi": {
        "lofi_short_px": 555,
        "pre_blur_px": 0.42,
        "chroma_blur_px": 2.35,
        "ca_px": 1.70,
        "contrast": 1.04,
        "shoulder": 0.914,
        "sat_scale": 0.79,
        "chroma_tame": 0.26,
        "toe_lift": 0.038,
        "shadow_tint": (-0.004, 0.003, 0.002),
        "veil_strength": 0.025,
        "bloom_strength": 0.22,
        "halation_strength": 0.19,
        "vignette": 0.29,
        "grain_strength": 0.044,
        "grain_pitch_px": 915.0,
        "seed": 271704,
    },
}

POLISH_MULT = {"light": 0.65, "normal": 1.00, "strong": 1.28}

SEGMENTS = {
    "0": (1, 1, 1, 1, 1, 1, 0),
    "1": (0, 1, 1, 0, 0, 0, 0),
    "2": (1, 1, 0, 1, 1, 0, 1),
    "3": (1, 1, 1, 1, 0, 0, 1),
    "4": (0, 1, 1, 0, 0, 1, 1),
    "5": (1, 0, 1, 1, 0, 1, 1),
    "6": (1, 0, 1, 1, 1, 1, 1),
    "7": (1, 1, 1, 0, 0, 0, 0),
    "8": (1, 1, 1, 1, 1, 1, 1),
    "9": (1, 1, 1, 1, 0, 1, 1),
}


class Invalid(Exception):
    def __init__(self, code: str, message: str, remedy: str) -> None:
        super().__init__(message)
        self.code = code
        self.remedy = remedy


def local_path(value: object) -> Path:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise Invalid("path", "缺少有效的相对路径。", "请填写当前工作区内的真实相对路径。")
    p = Path(value)
    win = PureWindowsPath(value)
    if p.is_absolute() or win.anchor or ".." in win.parts or ":" in value:
        raise Invalid("path", "路径必须位于当前工作区内。", "请仅使用相对工作区的路径。")
    target = p.resolve()
    if not target.is_relative_to(Path.cwd().resolve()):
        raise Invalid("path", "路径超出当前工作区。", "请使用当前工作区内的文件路径。")
    return p


def setup_out(out_arg: str) -> Path:
    folder = local_path(out_arg)
    resolved = folder.resolve()
    skill_root = Path(__file__).resolve().parent.parent
    if resolved.is_relative_to(skill_root) or resolved == Path.cwd().resolve():
        raise Invalid("output", "输出目录必须独立于技能包和工作区根目录。", "请为每张图指定独立输出子目录。")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def load_image(path: Path) -> Image.Image:
    if not path.is_file():
        raise Invalid("input", "未找到待处理图片。", "请确认第一阶段 Seedream 成图已投放并使用真实相对路径。")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as raw:
                im = ImageOps.exif_transpose(raw)
                if im.width < 64 or im.height < 64 or im.width > MAX_DIM or im.height > MAX_DIM:
                    raise Invalid("size", "输入图片分辨率超出合理范围。", "请传入 64–8192 像素范围内的有效图片。")
                if im.mode == "RGBA":
                    bg = Image.new("RGB", im.size, (18, 20, 22))
                    bg.paste(im, mask=im.getchannel("A"))
                    return bg
                return im.convert("RGB")
    except Invalid:
        raise
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise Invalid("decode", "输入图片无法正常解码。", "请确认输入文件为完整的 PNG、JPG 或 WEBP 图片。")


def smoothstep(x: np.ndarray, edge0: float, edge1: float) -> np.ndarray:
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def gaussian_blur_gray(arr: np.ndarray, radius: float) -> np.ndarray:
    if radius <= 0.05:
        return arr.copy()
    u8 = np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    im = Image.fromarray(u8, mode="L").filter(ImageFilter.GaussianBlur(radius=radius))
    return np.asarray(im, dtype=np.float32) / 255.0


def gaussian_blur_rgb(arr: np.ndarray, radius: float) -> np.ndarray:
    if radius <= 0.05:
        return arr.copy()
    u8 = np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    im = Image.fromarray(u8, mode="RGB").filter(ImageFilter.GaussianBlur(radius=radius))
    return np.asarray(im, dtype=np.float32) / 255.0


def apply_plastic_meniscus_optics(
    rgb: np.ndarray,
    lofi_short_px: int,
    pre_blur_px: float,
    chroma_blur_px: float,
    mult: float,
) -> np.ndarray:
    """Authentic Kodak FunSaver 30mm f/10 single-element plastic meniscus lens optics:
    1. Lo-fi optical MTF (~555px) with ZERO digital sharpening (organic soft analog print profile)
    2. Center-soft, corner-softer plastic lens field curvature
    3. Analog C-41 dye-cloud / print-scan YCbCr chroma softness
    """
    h, w, _ = rgb.shape
    short_edge = float(min(h, w))
    eff_short = max(390.0, min(short_edge * 0.85, float(lofi_short_px) / max(0.76, min(mult, 1.24))))
    scale = eff_short / max(short_edge, 1.0)
    sw = max(64, int(round(w * scale)))
    sh = max(64, int(round(h * scale)))

    u8 = np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
    im = Image.fromarray(u8, mode="RGB")

    low = im.resize((sw, sh), RESAMPLE.BILINEAR)
    r_low = pre_blur_px * min(mult, 1.22)
    if r_low > 0.08:
        low = low.filter(ImageFilter.GaussianBlur(radius=r_low))

    arr = np.asarray(low.resize((w, h), RESAMPLE.BICUBIC), dtype=np.float32) / 255.0

    outer_soft = gaussian_blur_rgb(arr, max(1.6, short_edge * 0.0021 * min(mult, 1.20)))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ny = (yy - (h - 1) * 0.5) / max(h * 0.5, 1.0)
    nx = (xx - (w - 1) * 0.5) / max(w * 0.5, 1.0)
    r = np.sqrt(nx * nx + ny * ny)
    corner_w = 0.52 * smoothstep(r, 0.43, 1.28)
    arr = arr * (1.0 - corner_w[..., None]) + outer_soft * corner_w[..., None]

    if chroma_blur_px > 0.1:
        y_im = Image.fromarray(np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8), mode="RGB").convert("YCbCr")
        y_ch, cb_ch, cr_ch = y_im.split()
        r_c = chroma_blur_px * (short_edge / 1776.0) * min(mult, 1.22)
        cb_soft = cb_ch.filter(ImageFilter.GaussianBlur(radius=max(0.8, r_c)))
        cr_soft = cr_ch.filter(ImageFilter.GaussianBlur(radius=max(0.8, r_c * 1.14)))
        merged = Image.merge("YCbCr", (y_ch, cb_soft, cr_soft)).convert("RGB")
        arr = np.asarray(merged, dtype=np.float32) / 255.0

    return np.clip(arr, 0.0, 1.0)


def apply_lateral_ca(rgb: np.ndarray, ca_px: float) -> np.ndarray:
    """Single-element plastic-lens radial lateral chromatic aberration toward frame corners."""
    if ca_px <= 0.05:
        return rgb
    h, w, _ = rgb.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cy, cx = (h - 1) * 0.5, (w - 1) * 0.5
    ny = (yy - cy) / max(cy, 1.0)
    nx = (xx - cx) / max(cx, 1.0)
    r2 = nx * nx + ny * ny
    edge_w = smoothstep(r2, 0.14, 1.75)
    scale_r = 1.0 - (ca_px / max(w, h)) * 1.52 * edge_w
    scale_b = 1.0 + (ca_px / max(w, h)) * 1.36 * edge_w

    def sample_channel(ch: np.ndarray, scale: np.ndarray) -> np.ndarray:
        sy = np.clip(cy + (yy - cy) * scale, 0.0, h - 1.001)
        sx = np.clip(cx + (xx - cx) * scale, 0.0, w - 1.001)
        y0 = np.floor(sy).astype(np.int32)
        x0 = np.floor(sx).astype(np.int32)
        fy = sy - y0
        fx = sx - x0
        y1 = np.minimum(y0 + 1, h - 1)
        x1 = np.minimum(x0 + 1, w - 1)
        return (
            ch[y0, x0] * (1.0 - fx) * (1.0 - fy)
            + ch[y0, x1] * fx * (1.0 - fy)
            + ch[y1, x0] * (1.0 - fx) * fy
            + ch[y1, x1] * fx * fy
        )

    out = rgb.copy()
    out[..., 0] = sample_channel(rgb[..., 0], scale_r)
    out[..., 2] = sample_channel(rgb[..., 2], scale_b)
    return out


def apply_aged_disposable_print_grade(
    rgb: np.ndarray,
    contrast: float,
    shoulder: float,
    sat_scale: float,
    chroma_tame: float,
    toe_lift: float,
    shadow_tint: tuple[float, float, float],
    veil_strength: float,
    mult: float,
) -> np.ndarray:
    """Slightly aged Kodak FunSaver 800 disposable 35mm print tone & dye curve:
    - Adaptive neutral highlight guard (removes yellowing AND prevents icy cold blue cast)
    - Gentle low-contrast aged matte paper S-curve & chalky highlight roll-off
    - Muted faded C-41 dye saturation + selective hyper-chroma taming (tames vivid digital reds/blues/greens)
    - Softly lifted neutral charcoal-film matte shadows + pure neutral silver-offwhite aging veil
    """
    x = np.clip(rgb, 0.0, 1.0)
    m_eff = min(mult, 1.22)

    # 1. Neutral highlight guard: strictly de-yellow AND prevent icy cold blue cast
    l0 = 0.299 * x[..., 0] + 0.587 * x[..., 1] + 0.114 * x[..., 2]
    hi_mask = l0 >= float(np.percentile(l0, 88))
    if np.any(hi_mask):
        hi_rgb = x[hi_mask].mean(axis=0)
        yellow_ex = max(0.0, float(hi_rgb[0] - hi_rgb[2]) - 0.010)
        b_lift = min(0.072, yellow_ex * 0.90 * m_eff)
        g_lift = min(0.025, max(0.0, float(hi_rgb[0] - hi_rgb[1]) - 0.005) * 0.46 * m_eff)
        blue_ex = max(0.0, float(hi_rgb[2] - hi_rgb[0]) - 0.012)
        r_lift = min(0.050, blue_ex * 0.72 * m_eff)
        wb_w = (0.35 + 0.65 * smoothstep(l0, 0.20, 0.85))[..., None]
        wb = np.array([1.0 + r_lift, 1.0 + g_lift, 1.0 + b_lift], dtype=np.float32)[None, None, :]
        x = np.clip(x * (1.0 + wb_w * (wb - 1.0)), 0.0, 1.0)

    # 2. Gentle aged matte-print S-curve + soft chalky highlight shoulder
    pivot = 0.42
    eff_c = 1.0 + (contrast - 1.0) * m_eff
    low = pivot * np.power(np.clip(x / pivot, 0.0, 1.0), eff_c)
    high = 1.0 - (1.0 - pivot) * np.power(np.clip((1.0 - x) / (1.0 - pivot), 0.0, 1.0), eff_c * 0.88)
    s = np.where(x < pivot, low, high)

    over = np.maximum(s - 0.68, 0.0) / 0.32
    rolled = 0.68 + (shoulder - 0.68) * (1.0 - np.exp(-over * 2.30)) / (1.0 - math.exp(-2.30))
    s = np.where(s > 0.68, rolled, s)

    # 3. Muted faded C-41 dye response + selective hyper-chroma taming (eliminates vivid digital look)
    l1 = 0.299 * s[..., 0] + 0.587 * s[..., 1] + 0.114 * s[..., 2]
    chroma = np.max(s, axis=-1) - np.min(s, axis=-1)
    # Gently adapt base desaturation so already-muted scenes stay tasteful while vivid scenes are cleanly tamed
    mean_chroma = float(np.mean(chroma))
    adapt_sat = float(np.clip(sat_scale + max(0.0, 0.095 - mean_chroma) * 0.55, 0.74, 0.88))
    base_sat = 1.0 + (adapt_sat - 1.0) * m_eff
    hi_fade = 1.0 - (0.18 * m_eff) * smoothstep(l1, 0.62, 0.94)
    sh_fade = 1.0 - (0.14 * m_eff) * (1.0 - smoothstep(l1, 0.04, 0.26))
    tame = 1.0 - (chroma_tame * m_eff) * smoothstep(chroma, 0.22, 0.72)
    eff_sat = np.clip(base_sat * hi_fade * sh_fade * tame, 0.42, 1.05)[..., None]
    s = np.clip(l1[..., None] + (s - l1[..., None]) * eff_sat, 0.0, 1.0)

    # 4. Softly lifted neutral-charcoal aged matte blacks (subtle C-41 dark emulsion base, NOT brown/yellow)
    l2 = 0.299 * s[..., 0] + 0.587 * s[..., 1] + 0.114 * s[..., 2]
    w_deep = np.power(1.0 - smoothstep(l2, 0.0, 0.38), 1.75)[..., None]
    s = s + (toe_lift * m_eff) * w_deep * (1.0 - s)
    st = np.array(shadow_tint, dtype=np.float32)[None, None, :] * m_eff
    s = np.clip(s + w_deep * st, 0.0, 1.0)

    # 5. Subtle neutral matte aged-print stray-light veil (pure neutral silver-offwhite, ZERO yellow stain!)
    if veil_strength > 1e-4:
        veil_color = np.array([0.89, 0.89, 0.88], dtype=np.float32)[None, None, :]
        v = veil_strength * m_eff
        s = 1.0 - (1.0 - s) * (1.0 - veil_color * v)

    return np.clip(s, 0.0, 1.0)


def apply_film_bloom_and_halation(
    rgb: np.ndarray,
    bloom_strength: float,
    halation_strength: float,
) -> np.ndarray:
    """Neutral uncoated plastic-lens soft highlight bloom + warm-biased 35mm C-41 red-orange halation."""
    h, w, _ = rgb.shape
    short_edge = float(min(h, w))
    out = rgb

    if bloom_strength > 1e-4:
        luma = 0.299 * out[..., 0] + 0.587 * out[..., 1] + 0.114 * out[..., 2]
        bmask = smoothstep(luma, 0.56, 0.91)[..., None]
        bright_only = out * bmask
        b_mid = gaussian_blur_rgb(bright_only, max(5.0, short_edge * 0.010))
        b_wide = gaussian_blur_rgb(bright_only, max(12.0, short_edge * 0.025))
        bloom_tint = np.array([1.000, 0.994, 0.985], dtype=np.float32)[None, None, :]
        bloom = (b_mid * 0.62 + b_wide * 0.38) * bloom_tint * bloom_strength
        out = np.clip(1.0 - (1.0 - out) * (1.0 - np.clip(bloom, 0.0, 0.46)), 0.0, 1.0)

    if halation_strength > 1e-4:
        warmth = smoothstep(out[..., 0] - out[..., 2], 0.04, 0.22)
        peak = np.max(out, axis=-1)
        hmask = (smoothstep(peak, 0.74, 0.96) ** 1.45) * (0.30 + 0.70 * warmth)
        b_tight = gaussian_blur_gray(hmask, max(2.2, short_edge * 0.0046))
        b_wide = gaussian_blur_gray(hmask, max(6.8, short_edge * 0.0160))
        tight_rgb = np.stack([b_tight * 1.00, b_tight * 0.44, b_tight * 0.16], axis=-1)
        wide_rgb = np.stack([b_wide * 0.96, b_wide * 0.17, b_wide * 0.05], axis=-1)
        halo = (tight_rgb * 0.56 + wide_rgb * 0.44) * halation_strength
        out = np.clip(1.0 - (1.0 - out) * (1.0 - np.clip(halo, 0.0, 0.56)), 0.0, 1.0)

    return out


def apply_flash_vignette(rgb: np.ndarray, strength: float) -> np.ndarray:
    """Kodak FunSaver 30mm plastic meniscus lens & compact flash natural corner falloff."""
    if strength <= 1e-4:
        return rgb
    h, w, _ = rgb.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ny = (yy - (h - 1) * 0.5) / max(h * 0.5, 1.0)
    nx = (xx - (w - 1) * 0.5) / max(w * 0.5, 1.0)
    r = np.sqrt(nx * nx + ny * ny)
    fall = smoothstep(r, 0.40, 1.34) ** 1.26
    gain = 1.0 - strength * fall
    return np.clip(rgb * gain[..., None], 0.0, 1.0)


def apply_kodak_800_grain_and_dust(rgb: np.ndarray, strength: float, pitch_px: float, seed: int) -> np.ndarray:
    """Authentic Kodak FunSaver ISO 800 C-41 silver-halide emulsion grain:
    finer on flash-lit skin, organically grittier in underexposed shadow backgrounds,
    plus subtle aged-print scan micro-dust specks strictly away from central face zone.
    """
    if strength <= 1e-4:
        return rgb
    h, w, _ = rgb.shape
    rng = np.random.default_rng(seed)

    short_edge = float(min(h, w))
    grid_scale = min(1.0, pitch_px / max(short_edge, 1.0))
    gh = max(int(round(h * grid_scale)), 64)
    gw = max(int(round(w * grid_scale)), 64)

    fine = rng.standard_normal((gh, gw), dtype=np.float32)
    fine_im = Image.fromarray(
        np.clip((fine * 0.22 + 0.5) * 255.0, 0, 255).astype(np.uint8), mode="L"
    ).filter(ImageFilter.GaussianBlur(radius=0.34))
    if (gw, gh) != (w, h):
        fine_im = fine_im.resize((w, h), RESAMPLE.BICUBIC)
    fine_f = (np.asarray(fine_im, dtype=np.float32) / 255.0 - 0.5) * 4.5

    ch, cw = max(gh // 2, 32), max(gw // 2, 32)
    clump = rng.standard_normal((ch, cw), dtype=np.float32)
    clump_im = Image.fromarray(
        np.clip((clump * 0.22 + 0.5) * 255.0, 0, 255).astype(np.uint8), mode="L"
    ).resize((w, h), RESAMPLE.BICUBIC)
    clump_f = (np.asarray(clump_im, dtype=np.float32) / 255.0 - 0.5) * 4.5

    mono = fine_f * 0.52 + clump_f * 0.48
    grain_rgb = np.stack([mono * 1.005, mono * 0.996, mono * 1.006], axis=-1)

    luma = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    weight = (1.16 - 0.24 * smoothstep(luma, 0.08, 0.35)) * (1.0 - 0.58 * smoothstep(luma, 0.55, 0.92))
    out = np.clip(rgb + grain_rgb * (strength * weight[..., None]), 0.0, 1.0)

    dust_mask = Image.new("L", (w, h), 0)
    ddraw = ImageDraw.Draw(dust_mask)
    for _ in range(14):
        dx = int(rng.integers(int(w * 0.04), int(w * 0.96)))
        dy = int(rng.integers(int(h * 0.04), int(h * 0.96)))
        if int(w * 0.28) < dx < int(w * 0.72) and int(h * 0.22) < dy < int(h * 0.62):
            continue
        dr = max(1, int(round(short_edge * float(rng.uniform(0.0007, 0.0014)))))
        val = int(rng.integers(110, 185))
        ddraw.ellipse([dx - dr, dy - dr, dx + dr, dy + dr], fill=val)
    dust_arr = np.asarray(dust_mask.filter(ImageFilter.GaussianBlur(radius=0.8)), dtype=np.float32) / 255.0
    dust_tint = np.array([0.92, 0.92, 0.91], dtype=np.float32)[None, None, :]
    out = np.clip(1.0 - (1.0 - out) * (1.0 - dust_arr[..., None] * dust_tint * 0.48), 0.0, 1.0)
    return out


def apply_quartz_date_stamp(rgb: np.ndarray, text: str) -> np.ndarray:
    """Authentic 35mm compact film camera orange-red 7-segment LED quartz date imprint.
    Applied before film grain so the ISO 800 emulsion naturally blends over the quartz imprint."""
    text = text.strip()
    if not text:
        return rgb
    h, w, _ = rgb.shape
    short_edge = min(h, w)
    digit_h = max(24, int(round(short_edge * 0.0255)))
    digit_w = max(14, int(round(digit_h * 0.56)))
    stroke = max(2, int(round(digit_h * 0.125)))
    gap = max(6, int(round(digit_w * 0.35)))

    def char_advance(ch: str) -> int:
        if ch in SEGMENTS:
            return digit_w + gap
        if ch == "'":
            return int(digit_w * 0.42) + gap // 2
        if ch in (".", ":"):
            return int(digit_w * 0.36) + gap // 2
        if ch in ("-", "/"):
            return int(digit_w * 0.68) + gap
        if ch == " ":
            return int(digit_w * 0.62)
        return int(digit_w * 0.50)

    total_w = sum(char_advance(ch) for ch in text)
    if text and text[-1] != " ":
        total_w = max(1, total_w - gap)

    margin_x = int(round(w * 0.052))
    margin_y = int(round(h * 0.044))
    x = max(margin_x, w - margin_x - total_w)
    y = max(margin_y, h - margin_y - digit_h)

    mask_im = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask_im)
    mid_y = y + digit_h // 2
    r = max(1, stroke // 2)
    pad = max(2, stroke // 2 + 1)

    def seg(x0: int, y0: int, x1: int, y1: int) -> None:
        draw.line([(x0, y0), (x1, y1)], fill=255, width=stroke)
        draw.ellipse([x0 - r, y0 - r, x0 + r, y0 + r], fill=255)
        draw.ellipse([x1 - r, y1 - r, x1 + r, y1 + r], fill=255)

    for ch in text:
        if ch in SEGMENTS:
            a, b, c, d, e, f, g = SEGMENTS[ch]
            x0, x1 = x + pad, x + digit_w - pad
            y0, y1, y2 = y + pad, mid_y, y + digit_h - pad
            if a:
                seg(x0 + pad, y0, x1 - pad, y0)
            if b:
                seg(x1, y0 + pad, x1, y1 - pad)
            if c:
                seg(x1, y1 + pad, x1, y2 - pad)
            if d:
                seg(x0 + pad, y2, x1 - pad, y2)
            if e:
                seg(x0, y1 + pad, x0, y2 - pad)
            if f:
                seg(x0, y0 + pad, x0, y1 - pad)
            if g:
                seg(x0 + pad, y1, x1 - pad, y1)
        elif ch == "'":
            qx = x + int(digit_w * 0.22)
            seg(qx, y + pad, qx - max(1, stroke // 2), y + int(digit_h * 0.30))
        elif ch == ".":
            dx = x + int(digit_w * 0.18)
            dy = y + digit_h - pad - r
            draw.ellipse([dx - r - 1, dy - r - 1, dx + r + 1, dy + r + 1], fill=255)
        elif ch == ":":
            dx = x + int(digit_w * 0.18)
            for dy in (y + int(digit_h * 0.32), y + int(digit_h * 0.72)):
                draw.ellipse([dx - r - 1, dy - r - 1, dx + r + 1, dy + r + 1], fill=255)
        elif ch == "-":
            seg(x + pad, mid_y, x + int(digit_w * 0.62) - pad, mid_y)
        elif ch == "/":
            seg(x + int(digit_w * 0.58), y + pad, x + pad, y + digit_h - pad)
        x += char_advance(ch)

    core = np.asarray(mask_im.filter(ImageFilter.GaussianBlur(radius=max(1.4, stroke * 0.62))), dtype=np.float32) / 255.0
    halo = np.asarray(mask_im.filter(ImageFilter.GaussianBlur(radius=max(3.6, stroke * 1.98))), dtype=np.float32) / 255.0
    wide = np.asarray(mask_im.filter(ImageFilter.GaussianBlur(radius=max(7.2, stroke * 3.70))), dtype=np.float32) / 255.0

    patch_luma = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    bright_bg = smoothstep(patch_luma, 0.54, 0.85)
    darken = 1.0 - 0.54 * bright_bg * np.clip(halo * 1.15, 0.0, 1.0)
    base = rgb * darken[..., None]

    stamp = (
        np.stack([core * 0.94, core * 0.45, core * 0.12], axis=-1) * 0.84
        + np.stack([halo * 0.96, halo * 0.22, halo * 0.05], axis=-1) * 0.66
        + np.stack([wide * 0.86, wide * 0.09, wide * 0.02], axis=-1) * 0.28
    )
    return np.clip(1.0 - (1.0 - base) * (1.0 - np.clip(stamp, 0.0, 0.94)), 0.0, 1.0)


def build_qa_compare(before: Image.Image, after: Image.Image, dest: Path) -> None:
    """Build private QA sheet: full Before/After + 1:1 aged plastic-lens crop + 1:1 bottom-right stamp crop."""
    tw = 540
    th = int(round(tw * before.height / before.width))
    b_small = before.resize((tw, th), RESAMPLE.LANCZOS)
    a_small = after.resize((tw, th), RESAMPLE.LANCZOS)

    crop_h = 260
    cw = min(tw, before.width)
    ch = min(crop_h, before.height)

    cx1 = max(0, (before.width - cw) // 2)
    cy1 = max(0, min(before.height - ch, int(before.height * 0.30)))
    b_c1 = before.crop((cx1, cy1, cx1 + cw, cy1 + ch)).resize((tw, crop_h), RESAMPLE.LANCZOS)
    a_c1 = after.crop((cx1, cy1, cx1 + cw, cy1 + ch)).resize((tw, crop_h), RESAMPLE.LANCZOS)

    cx2 = max(0, before.width - cw)
    cy2 = max(0, before.height - ch)
    b_c2 = before.crop((cx2, cy2, cx2 + cw, cy2 + ch)).resize((tw, crop_h), RESAMPLE.LANCZOS)
    a_c2 = after.crop((cx2, cy2, cx2 + cw, cy2 + ch)).resize((tw, crop_h), RESAMPLE.LANCZOS)

    pad = 12
    header = 28
    canvas_w = tw * 2 + pad * 3
    canvas_h = header + th + pad + crop_h + pad + crop_h + pad
    sheet = Image.new("RGB", (canvas_w, canvas_h), (18, 20, 24))
    draw = ImageDraw.Draw(sheet)
    draw.text((pad, 6), "BEFORE (Seedream 5.5 Raw 2K)", fill=(224, 228, 236))
    draw.text((tw + pad * 2, 6), "AFTER (Aged Kodak Disposable Print: Muted Dyes + Neutral Matte + ISO 800 Grain)", fill=(235, 228, 212))

    sheet.paste(b_small, (pad, header))
    sheet.paste(a_small, (tw + pad * 2, header))
    y1 = header + th + pad
    sheet.paste(b_c1, (pad, y1))
    sheet.paste(a_c1, (tw + pad * 2, y1))
    y2 = y1 + crop_h + pad
    sheet.paste(b_c2, (pad, y2))
    sheet.paste(a_c2, (tw + pad * 2, y2))

    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest, format="JPEG", quality=92)


def resolve_date_stamp(value: object) -> str:
    if value is None:
        return DEFAULT_AUTO_DATE
    if not isinstance(value, str):
        raise Invalid("date_stamp", "日期戳参数须为字符串。", "请传 \"auto\"、\"off\" 或简短 ASCII 日期如 \"'27 01 01\"。")
    raw = value.strip()
    low = raw.lower()
    if low in ("", "off", "none", "false"):
        return ""
    if low == "auto":
        return DEFAULT_AUTO_DATE
    if not DATE_STAMP_RE.match(raw):
        raise Invalid("date_stamp", "日期戳格式不支持。", "请仅使用 1–16 位数字、空格及 ' - . / : 符号，或传 \"auto\"/\"off\"。")
    return raw


def process_photo(out_dir: Path, conf: dict) -> dict:
    allowed = {"image", "preset", "polish", "date_stamp", "seed", "index"}
    if not isinstance(conf, dict) or set(conf) - allowed:
        raise Invalid("config", "配置字段有误。", "仅支持 image、preset、polish、date_stamp、seed、index。")

    src_path = local_path(conf.get("image"))
    preset = conf.get("preset", "portrait")
    if not isinstance(preset, str) or preset not in PRESETS:
        raise Invalid("preset", "无法识别题材档位。", "请选择 portrait、object、landscape 或 multi。")

    polish = conf.get("polish", "normal")
    if polish not in POLISH_MULT:
        raise Invalid("polish", "光学封装强度无效。", "请选择 light、normal 或 strong。")

    date_text = resolve_date_stamp(conf.get("date_stamp", "auto"))

    index = conf.get("index", 1)
    if type(index) is not int or index <= 0:
        raise Invalid("index", "序号须为正整数。", "请按原图顺序从 1 开始编号。")

    seed = conf.get("seed")
    if seed is None:
        digest = hashlib.sha256(f"{preset}:{index}:{src_path.name}".encode("utf-8")).digest()
        seed = int.from_bytes(digest[:4], "big") ^ PRESETS[preset]["seed"]
    elif type(seed) is not int or seed < 0:
        raise Invalid("seed", "随机种子须为非负整数。", "请传入非负整数或省略 seed。")

    before = load_image(src_path)
    arr = np.asarray(before, dtype=np.float32) / 255.0

    cfg = PRESETS[preset]
    mult = POLISH_MULT[polish]

    # Physical slightly-aged Kodak FunSaver 800 disposable 35mm print pipeline:
    # 30mm plastic meniscus lens optics -> Edge CA -> Neutral aged matte print & muted C-41 dyes -> Neutral bloom & warm halation -> 30mm flash vignette -> Quartz date imprint -> Organic ISO 800 grain & micro dust
    arr = apply_plastic_meniscus_optics(
        arr,
        cfg["lofi_short_px"],
        cfg["pre_blur_px"],
        cfg["chroma_blur_px"],
        mult,
    )
    arr = apply_lateral_ca(arr, cfg["ca_px"] * min(mult, 1.22))
    arr = apply_aged_disposable_print_grade(
        arr,
        cfg["contrast"],
        cfg["shoulder"],
        cfg["sat_scale"],
        cfg["chroma_tame"],
        cfg["toe_lift"],
        cfg["shadow_tint"],
        cfg["veil_strength"],
        mult,
    )
    arr = apply_film_bloom_and_halation(
        arr,
        cfg["bloom_strength"] * mult,
        cfg["halation_strength"] * mult,
    )
    arr = apply_flash_vignette(arr, cfg["vignette"] * mult)
    if date_text:
        arr = apply_quartz_date_stamp(arr, date_text)
    arr = apply_kodak_800_grain_and_dust(arr, cfg["grain_strength"] * mult, cfg["grain_pitch_px"], seed)

    after_u8 = np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    after = Image.fromarray(after_u8, mode="RGB")

    dest = out_dir / "photo.png"
    if dest.exists() or dest.is_symlink():
        raise Invalid("exists", "输出目录已存在成品文件。", "请为每次渲染使用全新的输出子目录。")
    with dest.open("xb") as f:
        after.save(f, format="PNG", compress_level=3)

    qa_path = out_dir / "work" / "qa_compare.jpg"
    build_qa_compare(before, after, qa_path)

    return {
        "status": "success",
        "version": VERSION,
        "index": index,
        "artifact": {
            "relative_path": dest.as_posix(),
            "format": "png",
            "width": after.width,
            "height": after.height,
        },
        "qa": {
            "compare_relative_path": qa_path.as_posix(),
        },
        "checks": {
            "external_network_urls": 0,
            "preset": preset,
            "polish": polish,
            "date_stamp_text": date_text,
            "aged_kodak_disposable_applied": True,
            "plastic_lens_optics_applied": True,
            "silver_grain_applied": True,
            "quartz_stamp_applied": bool(date_text),
        },
        "visual_review": "not_performed",
    }


class StrictParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise Invalid("arguments", "命令参数不完整。", "请按说明传入 --out 和 --config-json。")


def main() -> int:
    parser = StrictParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--config-json", required=True)
    try:
        args = parser.parse_args()
        out_dir = setup_out(args.out)
        result = process_photo(out_dir, json.loads(args.config_json))
    except Invalid as exc:
        result = {
            "status": "failed",
            "error": {"code": exc.code, "message": str(exc), "remedy": exc.remedy, "details": {}},
        }
    except (
        OSError,
        RuntimeError,
        ValueError,
        SyntaxError,
        KeyError,
        TypeError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        result = {
            "status": "failed",
            "error": {
                "code": "render_error",
                "message": f"处理失败：{type(exc).__name__}",
                "remedy": "请检查输入图片路径、JSON 格式和输出目录。",
                "details": {},
            },
        }
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
