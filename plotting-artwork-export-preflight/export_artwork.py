#!/usr/bin/env python3
"""
export_artwork.py — Publication-grade scientific artwork exporter and real-file
preflight inspector for challenge-aa714625 (S06｜规范导出与文件检查, v2).

Usage:
    python -X utf8 export_artwork.py <requirements.json> <plot_script.py> <output_dir>
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple


COMPRESSION_MAP = {
    "lzw": "tiff_lzw",
    "tiff_lzw": "tiff_lzw",
    "deflate": "tiff_adobe_deflate",
    "zip": "tiff_adobe_deflate",
    "adobe_deflate": "tiff_adobe_deflate",
    "packbits": "packbits",
    "none": "raw",
    "raw": "raw",
    "uncompressed": "raw",
}

COMPRESSION_REPORT_MAP = {
    "tiff_lzw": "LZW",
    "tiff_adobe_deflate": "DEFLATE",
    "packbits": "PackBits",
    "raw": "none",
}

COLOR_MODE_TO_PIL = {
    "rgb": "RGB",
    "rgba": "RGBA",
    "cmyk": "CMYK",
    "gray": "L",
    "grayscale": "L",
    "greyscale": "L",
    "l": "L",
}

PIL_MODE_TO_REPORT = {
    "RGB": "RGB",
    "RGBA": "RGBA",
    "CMYK": "CMYK",
    "L": "Grayscale",
    "LA": "Grayscale+Alpha",
    "P": "Palette",
}


def _to_mm(req: Dict[str, Any], prefix: str) -> Optional[float]:
    if req.get(f"{prefix}_mm") is not None:
        return float(req[f"{prefix}_mm"])
    if req.get(f"{prefix}_cm") is not None:
        return float(req[f"{prefix}_cm"]) * 10.0
    if req.get(f"{prefix}_in") is not None or req.get(f"{prefix}_inch") is not None:
        val = req.get(f"{prefix}_in") if req.get(f"{prefix}_in") is not None else req.get(f"{prefix}_inch")
        return float(val) * 25.4
    return None


def _get_max_size_mb(req: Dict[str, Any]) -> Optional[float]:
    for key in ("max_file_size_mb", "max_size_mb"):
        if req.get(key) is not None:
            return float(req[key])
    return None


def _get_min_lw(req: Dict[str, Any], fmt: str) -> Optional[float]:
    if fmt == "TIFF":
        return None
    for key in ("min_line_width_pt", "min_linewidth_pt"):
        if req.get(key) is not None:
            return float(req[key])
    return None


def _get_transparency_allowed(req: Dict[str, Any]) -> bool:
    if req.get("transparency_allowed") is not None:
        return bool(req["transparency_allowed"])
    if req.get("transparent") is not None:
        return bool(req["transparent"])
    return False


def _load_module(script_path: Path) -> Any:
    spec = importlib.util.spec_from_file_location("user_plot_module", str(script_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load plot script: {script_path}")
    mod = importlib.util.module_from_spec(spec)
    parent = str(script_path.resolve().parent)
    sys.path.insert(0, parent)
    try:
        spec.loader.exec_module(mod)
    finally:
        if sys.path and sys.path[0] == parent:
            sys.path.pop(0)
    return mod


def _configure_matplotlib(req: Dict[str, Any], fmt: str, dpi: float) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib as mpl

        mpl.rcParams["pdf.fonttype"] = int(req.get("pdf_fonttype", 42))
        mpl.rcParams["ps.fonttype"] = int(req.get("ps_fonttype", 42))
        mpl.rcParams["pdf.compression"] = 6
        mpl.rcParams["text.usetex"] = False
        mpl.rcParams["savefig.dpi"] = float(dpi)
        if req.get("font_family"):
            mpl.rcParams["font.family"] = req["font_family"]

        min_lw = _get_min_lw(req, fmt)
        if min_lw is not None and min_lw > 0:
            lw = float(min_lw)
            for k in (
                "lines.linewidth",
                "axes.linewidth",
                "xtick.major.width",
                "xtick.minor.width",
                "ytick.major.width",
                "ytick.minor.width",
                "grid.linewidth",
                "patch.linewidth",
                "hatch.linewidth",
                "contour.linewidth",
                "lines.markeredgewidth",
            ):
                if k in mpl.rcParams:
                    cur = float(mpl.rcParams.get(k) or 0.0)
                    mpl.rcParams[k] = max(cur, lw)

        if not _get_transparency_allowed(req):
            mpl.rcParams["legend.framealpha"] = 1.0
            mpl.rcParams["figure.facecolor"] = "white"
            mpl.rcParams["axes.facecolor"] = "white"
    except ImportError:
        pass


def _blend_rgba_on_white(rgba: Any, alpha_override: Optional[float] = None) -> Tuple[float, float, float, float]:
    """Composite an RGBA tuple onto opaque white per c_out = a * c + (1 - a) * 1.0."""
    r, g, b, a = float(rgba[0]), float(rgba[1]), float(rgba[2]), float(rgba[3])
    if a <= 0.0:
        return (r, g, b, 0.0)
    eff_a = a if alpha_override is None else (a * float(alpha_override))
    if eff_a <= 0.0:
        return (r, g, b, 0.0)
    if eff_a >= 0.9999:
        return (r, g, b, 1.0)
    return (
        max(0.0, min(1.0, eff_a * r + (1.0 - eff_a))),
        max(0.0, min(1.0, eff_a * g + (1.0 - eff_a))),
        max(0.0, min(1.0, eff_a * b + (1.0 - eff_a))),
        1.0,
    )


def _flatten_color_array(arr: Any, alpha_override: Optional[float] = None) -> Any:
    import numpy as np

    a = np.asarray(arr, dtype=float)
    if a.size == 0 or a.ndim != 2 or a.shape[1] != 4:
        return arr
    out = a.copy()
    eff_a = out[:, 3] if alpha_override is None else (out[:, 3] * float(alpha_override))
    mask = (eff_a > 0.0) & (eff_a < 0.9999)
    if np.any(mask):
        em = eff_a[mask, None]
        out[mask, :3] = np.clip(em * out[mask, :3] + (1.0 - em), 0.0, 1.0)
        out[mask, 3] = 1.0
    full_mask = eff_a >= 0.9999
    if np.any(full_mask):
        out[full_mask, 3] = 1.0
    if alpha_override is not None and float(alpha_override) <= 0.0:
        out[:, 3] = 0.0
    return out


def _is_none_color(val: Any) -> bool:
    return val is None or (isinstance(val, str) and val.strip().lower() in ("none", ""))


def _flatten_transparency_to_white(fig: Any) -> None:
    """Walk all matplotlib artists and composite semi-transparent colors/images onto white."""
    import numpy as np
    from matplotlib import colors as mcolors
    from matplotlib.cm import ScalarMappable
    from matplotlib.collections import Collection
    from matplotlib.image import AxesImage
    from matplotlib.legend import Legend
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.text import Text

    def _flat_single(col: Any, eff_alpha: Optional[float]) -> Any:
        if _is_none_color(col):
            return col
        try:
            rgba = mcolors.to_rgba(col)
        except (ValueError, TypeError):
            return col
        if rgba[3] <= 0.0:
            return (rgba[0], rgba[1], rgba[2], 0.0)
        if rgba[3] >= 0.9999 and (eff_alpha is None or eff_alpha >= 0.9999):
            return (rgba[0], rgba[1], rgba[2], 1.0)
        return _blend_rgba_on_white(rgba, eff_alpha)

    # Ensure figure & axes backgrounds are opaque white if unfilled or transparent
    fig.patch.set_alpha(1.0)
    try:
        fp_rgba = mcolors.to_rgba(fig.patch.get_facecolor())
        if fp_rgba[3] < 0.9999:
            fig.patch.set_facecolor(_blend_rgba_on_white(fp_rgba) if fp_rgba[3] > 0 else (1.0, 1.0, 1.0, 1.0))
    except Exception:
        fig.patch.set_facecolor((1.0, 1.0, 1.0, 1.0))

    for ax in fig.get_axes():
        ax.patch.set_alpha(1.0)
        try:
            ap_rgba = mcolors.to_rgba(ax.patch.get_facecolor())
            if ap_rgba[3] < 0.9999:
                ax.patch.set_facecolor(_blend_rgba_on_white(ap_rgba) if ap_rgba[3] > 0 else (1.0, 1.0, 1.0, 1.0))
        except Exception:
            ax.patch.set_facecolor((1.0, 1.0, 1.0, 1.0))

    # First ensure ScalarMappables flatten their colormaps before clearing alpha
    for artist in fig.findobj():
        try:
            art_alpha = artist.get_alpha()
        except Exception:
            art_alpha = None
        if art_alpha is not None and not isinstance(art_alpha, (int, float, np.floating)):
            art_alpha_f: Optional[float] = None
        else:
            art_alpha_f = float(art_alpha) if art_alpha is not None else None

        if art_alpha_f is not None and art_alpha_f <= 0.0:
            with contextlib.suppress(Exception):
                artist.set_visible(False)
            continue

        if isinstance(artist, AxesImage):
            arr = artist.get_array()
            if arr is not None:
                arr_np = np.asarray(arr)
                if arr_np.ndim == 3 and arr_np.shape[2] == 4:
                    f_arr = arr_np.astype(float)
                    if np.issubdtype(arr_np.dtype, np.integer) or f_arr.max() > 1.0:
                        f_arr = f_arr / 255.0
                    a_ch = f_arr[:, :, 3:4] * (art_alpha_f if art_alpha_f is not None else 1.0)
                    rgb = np.clip(a_ch * f_arr[:, :, :3] + (1.0 - a_ch), 0.0, 1.0)
                    if np.issubdtype(arr_np.dtype, np.integer):
                        rgb = np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8)
                    artist.set_data(rgb)
                    artist.set_alpha(None)
                    continue
                elif arr_np.ndim == 3 and arr_np.shape[2] == 3 and art_alpha_f is not None and art_alpha_f < 0.9999:
                    f_arr = arr_np.astype(float)
                    if np.issubdtype(arr_np.dtype, np.integer) or f_arr.max() > 1.0:
                        f_arr = f_arr / 255.0
                    rgb = np.clip(art_alpha_f * f_arr + (1.0 - art_alpha_f), 0.0, 1.0)
                    if np.issubdtype(arr_np.dtype, np.integer):
                        rgb = np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8)
                    artist.set_data(rgb)
                    artist.set_alpha(None)
                    continue

        if isinstance(artist, ScalarMappable) and not (isinstance(artist, Collection) and artist.get_array() is None):
            try:
                cmap = artist.get_cmap()
                if cmap is not None and artist.get_array() is not None:
                    lut = cmap(np.linspace(0.0, 1.0, cmap.N)).copy()
                    need_cmap_flat = (art_alpha_f is not None and art_alpha_f < 0.9999) or bool(np.any(lut[:, 3] < 0.9999))
                    if need_cmap_flat:
                        ea = art_alpha_f if art_alpha_f is not None else 1.0
                        lut_a = lut[:, 3:4] * ea
                        lut[:, :3] = np.clip(lut_a * lut[:, :3] + (1.0 - lut_a), 0.0, 1.0)
                        lut[:, 3] = 1.0
                        flat_cmap = mcolors.ListedColormap(lut, name=f"{getattr(cmap, 'name', 'cmap')}_flat")
                        artist.set_cmap(flat_cmap)
            except Exception:
                pass

        if isinstance(artist, Legend):
            with contextlib.suppress(Exception):
                artist.set_frame_on(artist.get_frame_on())
                fr = artist.get_frame()
                if fr is not None:
                    fa = fr.get_alpha()
                    fr_eff = float(fa) if isinstance(fa, (int, float, np.floating)) else None
                    fr.set_facecolor(_flat_single(fr.get_facecolor(), fr_eff))
                    fr.set_edgecolor(_flat_single(fr.get_edgecolor(), fr_eff))
                    fr.set_alpha(None)
            continue

        if isinstance(artist, Line2D):
            with contextlib.suppress(Exception):
                artist.set_color(_flat_single(artist.get_color(), art_alpha_f))
                artist.set_markerfacecolor(_flat_single(artist.get_markerfacecolor(), art_alpha_f))
                artist.set_markeredgecolor(_flat_single(artist.get_markeredgecolor(), art_alpha_f))
                artist.set_markerfacecoloralt(_flat_single(artist.get_markerfacecoloralt(), art_alpha_f))
                artist.set_alpha(None)
            continue

        if isinstance(artist, Patch):
            if artist is fig.patch or any(artist is ax.patch for ax in fig.get_axes()):
                continue
            with contextlib.suppress(Exception):
                fc = artist.get_facecolor()
                ec = artist.get_edgecolor()
                artist.set_facecolor(_flat_single(fc, art_alpha_f))
                artist.set_edgecolor(_flat_single(ec, art_alpha_f))
                artist.set_alpha(None)
            continue

        if isinstance(artist, Collection):
            with contextlib.suppress(Exception):
                # Force scalarmappable update only if mapped array exists before flattening raw colors
                if artist.get_array() is not None and isinstance(artist, ScalarMappable):
                    artist.update_scalarmappable()
                fcs = artist.get_facecolors()
                ecs = artist.get_edgecolors()
                if len(fcs) > 0:
                    artist.set_facecolors(_flatten_color_array(fcs, art_alpha_f))
                if len(ecs) > 0:
                    artist.set_edgecolors(_flatten_color_array(ecs, art_alpha_f))
                artist.set_alpha(None)
            continue

        if isinstance(artist, Text):
            with contextlib.suppress(Exception):
                artist.set_color(_flat_single(artist.get_color(), art_alpha_f))
                bp = artist.get_bbox_patch()
                if bp is not None:
                    bpa = bp.get_alpha()
                    bp_eff = float(bpa) if isinstance(bpa, (int, float, np.floating)) else art_alpha_f
                    bp.set_facecolor(_flat_single(bp.get_facecolor(), bp_eff))
                    bp.set_edgecolor(_flat_single(bp.get_edgecolor(), bp_eff))
                    bp.set_alpha(None)
                artist.set_alpha(None)
            continue

        if art_alpha_f is not None and art_alpha_f < 0.9999:
            with contextlib.suppress(Exception):
                artist.set_alpha(1.0)


def _enforce_min_line_width_artists(fig: Any, min_lw: float) -> None:
    """Layer 1: bump all nonzero artist stroke linewidths >= min_lw."""
    import numpy as np
    from matplotlib.collections import Collection
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.text import Text

    target = float(min_lw) + 1e-4

    def _bump(val: float) -> float:
        return target if (val is not None and val > 0.0 and val < target) else val

    for artist in fig.findobj():
        if isinstance(artist, Line2D):
            with contextlib.suppress(Exception):
                lw = artist.get_linewidth()
                if lw and lw > 0:
                    artist.set_linewidth(_bump(float(lw)))
                mew = artist.get_markeredgewidth()
                if mew and mew > 0:
                    artist.set_markeredgewidth(_bump(float(mew)))
        elif isinstance(artist, Patch):
            if artist is fig.patch or any(artist is ax.patch for ax in fig.get_axes()):
                continue
            with contextlib.suppress(Exception):
                lw = artist.get_linewidth()
                if lw and lw > 0:
                    artist.set_linewidth(_bump(float(lw)))
        elif isinstance(artist, Collection):
            with contextlib.suppress(Exception):
                lws = artist.get_linewidths()
                if lws is not None and len(lws) > 0:
                    new_lws = np.array([_bump(float(v)) for v in lws], dtype=float)
                    artist.set_linewidths(new_lws)
        elif isinstance(artist, Text):
            with contextlib.suppress(Exception):
                bp = artist.get_bbox_patch()
                if bp is not None:
                    lw = bp.get_linewidth()
                    if lw and lw > 0:
                        bp.set_linewidth(_bump(float(lw)))

    for ax in fig.get_axes():
        for spine in ax.spines.values():
            lw = spine.get_linewidth()
            if lw and lw > 0:
                spine.set_linewidth(_bump(float(lw)))
        for axis in (ax.xaxis, ax.yaxis):
            for t in list(axis.get_major_ticks()) + list(axis.get_minor_ticks()):
                for line in (t.tick1line, t.tick2line, t.gridline):
                    lw = line.get_linewidth()
                    if lw and lw > 0:
                        line.set_linewidth(_bump(float(lw)))
            with contextlib.suppress(Exception):
                axis.set_tick_params(which="both", width=target if float(ax.spines["bottom"].get_linewidth()) < target else None)


@contextlib.contextmanager
def _vector_backend_hooks(fmt: str, min_lw: Optional[float], outline_fonts: bool) -> Iterator[None]:
    """Layer 2: enforce min stroke width & optional text-to-path outlining during savefig."""
    if fmt not in ("PDF", "EPS"):
        yield
        return

    import numpy as np

    if fmt == "PDF":
        from matplotlib.backends.backend_pdf import RendererPdf as RendererCls
    else:
        from matplotlib.backends.backend_ps import RendererPS as RendererCls

    saved: List[Tuple[str, Any]] = []
    min_lw_pad = (float(min_lw) + 1e-4) if (min_lw is not None and min_lw > 0.0) else None

    if min_lw_pad is not None:
        orig_draw_path = RendererCls.draw_path
        saved.append(("draw_path", orig_draw_path))

        def wrapped_draw_path(self: Any, gc: Any, path: Any, transform: Any, rgbFace: Any = None) -> Any:
            orig_lw = gc.get_linewidth()
            stroke_alpha = gc.get_rgb()[3] if len(gc.get_rgb()) >= 4 else 1.0
            bumped = False
            if orig_lw > 0.0 and stroke_alpha > 0.0 and orig_lw < min_lw_pad:
                gc.set_linewidth(min_lw_pad)
                bumped = True
            try:
                return orig_draw_path(self, gc, path, transform, rgbFace)
            finally:
                if bumped:
                    gc.set_linewidth(orig_lw)

        RendererCls.draw_path = wrapped_draw_path

        if hasattr(RendererCls, "draw_markers"):
            orig_draw_markers = RendererCls.draw_markers
            saved.append(("draw_markers", orig_draw_markers))

            def wrapped_draw_markers(self: Any, gc: Any, marker_path: Any, marker_trans: Any, path: Any, trans: Any, rgbFace: Any = None) -> Any:
                orig_lw = gc.get_linewidth()
                bumped = False
                if orig_lw > 0.0 and orig_lw < min_lw_pad:
                    gc.set_linewidth(min_lw_pad)
                    bumped = True
                try:
                    return orig_draw_markers(self, gc, marker_path, marker_trans, path, trans, rgbFace)
                finally:
                    if bumped:
                        gc.set_linewidth(orig_lw)

            RendererCls.draw_markers = wrapped_draw_markers

        if hasattr(RendererCls, "draw_path_collection"):
            orig_dpc = RendererCls.draw_path_collection
            saved.append(("draw_path_collection", orig_dpc))

            def wrapped_dpc(
                self: Any,
                gc: Any,
                master_transform: Any,
                paths: Any,
                all_transforms: Any,
                offsets: Any,
                offset_trans: Any,
                facecolors: Any,
                edgecolors: Any,
                linewidths: Any,
                linestyles: Any,
                antialiaseds: Any,
                urls: Any,
                offset_position: Any,
                *args: Any,
                **kwargs: Any,
            ) -> Any:
                new_lws = linewidths
                if linewidths is not None:
                    lw_arr = np.asarray(linewidths, dtype=float)
                    if lw_arr.size > 0:
                        mask = (lw_arr > 0.0) & (lw_arr < min_lw_pad)
                        if np.any(mask):
                            lw_arr = lw_arr.copy()
                            lw_arr[mask] = min_lw_pad
                            new_lws = lw_arr
                return orig_dpc(
                    self,
                    gc,
                    master_transform,
                    paths,
                    all_transforms,
                    offsets,
                    offset_trans,
                    facecolors,
                    edgecolors,
                    new_lws,
                    linestyles,
                    antialiaseds,
                    urls,
                    offset_position,
                    *args,
                    **kwargs,
                )

            RendererCls.draw_path_collection = wrapped_dpc

    if outline_fonts:
        orig_draw_text = RendererCls.draw_text
        saved.append(("draw_text", orig_draw_text))

        def wrapped_draw_text(self: Any, gc: Any, x: Any, y: Any, s: Any, prop: Any, angle: Any, ismath: Any = False, mtext: Any = None) -> Any:
            if not s:
                return None
            if not hasattr(self, "_text2path"):
                from matplotlib.textpath import TextToPath

                self._text2path = TextToPath()
            orig_lw = gc.get_linewidth()
            gc.set_linewidth(0.0)
            try:
                return self._draw_text_as_path(gc, x, y, s, prop, angle, ismath, mtext)
            finally:
                gc.set_linewidth(orig_lw)

        RendererCls.draw_text = wrapped_draw_text

    try:
        yield
    finally:
        for attr, orig in saved:
            setattr(RendererCls, attr, orig)


def _fit_figure_to_exact_box(fig: Any, req: Dict[str, Any], dpi: float) -> Tuple[float, float]:
    """Size figure to exact (width_mm, <= max_height_mm) and pull overflowing elements inward."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    orig_w, orig_h = fig.get_size_inches()
    aspect = (orig_h / orig_w) if (orig_w and orig_w > 0) else 0.75

    w_mm = _to_mm(req, "width")
    explicit_h_mm = _to_mm(req, "height")
    max_h_mm = float(req["max_height_mm"]) if req.get("max_height_mm") is not None else explicit_h_mm

    target_w_in = (w_mm / 25.4) if w_mm else float(orig_w)
    if explicit_h_mm is not None and req.get("max_height_mm") is None:
        target_h_in = explicit_h_mm / 25.4
        max_h_in = target_h_in
    elif max_h_mm is not None:
        max_h_in = max(0.5, (max_h_mm - 0.05) / 25.4)
        target_h_in = min(target_w_in * aspect, max_h_in)
    else:
        target_h_in = target_w_in * aspect
        max_h_in = max(target_h_in * 1.5, target_h_in)

    fig.set_size_inches(target_w_in, target_h_in, forward=True)

    # First attempt tight_layout if not already using constrained layout
    use_cl = False
    with contextlib.suppress(Exception):
        use_cl = bool(fig.get_layout_engine() is not None and "constrained" in type(fig.get_layout_engine()).__name__.lower())
    if not use_cl:
        with contextlib.suppress(Exception):
            fig.tight_layout(pad=0.35)

    canvas = FigureCanvasAgg(fig)
    pad_in = 0.04
    for _ in range(6):
        canvas.draw()
        renderer = canvas.get_renderer()
        tb = fig.get_tightbbox(renderer)
        if tb is None:
            break
        ov_l = max(0.0, -tb.x0 + pad_in)
        ov_b = max(0.0, -tb.y0 + pad_in)
        ov_r = max(0.0, tb.x1 - (target_w_in - pad_in))
        ov_t = max(0.0, tb.y1 - (target_h_in - pad_in))

        if ov_l <= 0.005 and ov_b <= 0.005 and ov_r <= 0.005 and ov_t <= 0.005:
            break

        # If vertical overflow occurs and max_h_in allows growth, grow height first
        if (ov_b > 0.005 or ov_t > 0.005) and target_h_in < max_h_in - 0.01:
            grow = min(max_h_in - target_h_in, ov_b + ov_t)
            if grow > 0.005:
                target_h_in += grow
                fig.set_size_inches(target_w_in, target_h_in, forward=True)
                continue

        axes = fig.get_axes()
        if not axes:
            break

        # Disable layout engine before manual axes repositioning
        with contextlib.suppress(Exception):
            fig.set_layout_engine(None)

        ax_boxes = [ax.get_position(original=False) for ax in axes]
        min_x0 = min(b.x0 for b in ax_boxes)
        max_x1 = max(b.x1 for b in ax_boxes)
        min_y0 = min(b.y0 for b in ax_boxes)
        max_y1 = max(b.y1 for b in ax_boxes)

        span_x = max(0.1, max_x1 - min_x0)
        span_y = max(0.1, max_y1 - min_y0)

        dx_l = ov_l / target_w_in
        dx_r = ov_r / target_w_in
        dy_b = ov_b / target_h_in
        dy_t = ov_t / target_h_in

        new_min_x0 = min_x0 + dx_l * 1.05
        new_max_x1 = max_x1 - dx_r * 1.05
        new_min_y0 = min_y0 + dy_b * 1.05
        new_max_y1 = max_y1 - dy_t * 1.05

        if new_max_x1 - new_min_x0 < 0.22:
            new_min_x0 = max(0.08, min_x0)
            new_max_x1 = max(new_min_x0 + 0.22, min(0.92, max_x1))
        if new_max_y1 - new_min_y0 < 0.22:
            new_min_y0 = max(0.08, min_y0)
            new_max_y1 = max(new_min_y0 + 0.22, min(0.92, max_y1))

        sx = (new_max_x1 - new_min_x0) / span_x
        sy = (new_max_y1 - new_min_y0) / span_y
        for ax, b in zip(axes, ax_boxes):
            nx0 = new_min_x0 + (b.x0 - min_x0) * sx
            ny0 = new_min_y0 + (b.y0 - min_y0) * sy
            nw = max(0.05, b.width * sx)
            nh = max(0.05, b.height * sy)
            ax.set_position([nx0, ny0, nw, nh])

        # Clamp any figure-level text slightly inside boundaries
        for ft in fig.texts:
            with contextlib.suppress(Exception):
                px, py = ft.get_position()
                ft.set_position((max(0.02, min(0.98, px)), max(0.02, min(0.98, py))))

    return target_w_in, target_h_in


def _export_tiff(fig: Any, out_file: Path, req: Dict[str, Any], dpi: float) -> None:
    from PIL import Image

    w_mm = _to_mm(req, "width")
    target_mode = COLOR_MODE_TO_PIL.get(str(req.get("color_mode") or "RGB").strip().lower(), "RGB")
    comp_raw = req.get("compression")
    comp_key = str(comp_raw).strip().lower() if comp_raw is not None else "none"
    pil_comp = COMPRESSION_MAP.get(comp_key, "raw")
    trans_allowed = _get_transparency_allowed(req)
    max_mb = _get_max_size_mb(req)

    if isinstance(fig, Image.Image):
        img = fig.copy()
        explicit_h_mm = _to_mm(req, "height")
        if w_mm and explicit_h_mm:
            target_px = (max(1, round(w_mm / 25.4 * dpi)), max(1, round(explicit_h_mm / 25.4 * dpi)))
            if img.size != target_px:
                img = img.resize(target_px, Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS)
        elif w_mm:
            t_w = max(1, round(w_mm / 25.4 * dpi))
            t_h = max(1, round(img.height * (t_w / max(1, img.width))))
            if img.size != (t_w, t_h):
                img = img.resize((t_w, t_h), Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS)
    else:
        if not trans_allowed:
            _flatten_transparency_to_white(fig)
        target_w_in, target_h_in = _fit_figure_to_exact_box(fig, req, dpi)
        buf = io.BytesIO()
        fig.savefig(
            buf,
            format="png",
            dpi=dpi,
            facecolor="white",
            transparent=(trans_allowed and target_mode == "RGBA"),
        )
        buf.seek(0)
        img = Image.open(buf)
        img.load()
        target_px = (max(1, round(target_w_in * dpi)), max(1, round(target_h_in * dpi)))
        if img.size != target_px:
            img = img.resize(target_px, Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS)

    if img.mode in ("RGBA", "LA", "P") and (not trans_allowed or target_mode != "RGBA"):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, rgba).convert("RGB")

    if img.mode != target_mode:
        img = img.convert(target_mode)

    img.save(str(out_file), format="TIFF", dpi=(float(dpi), float(dpi)), compression=pil_comp)

    # If uncompressed TIFF exceeds max_file_size_mb and compression was not explicitly forced, retry LZW
    if (
        max_mb is not None
        and comp_raw is None
        and (out_file.stat().st_size / (1024.0 * 1024.0)) > max_mb
    ):
        img.save(str(out_file), format="TIFF", dpi=(float(dpi), float(dpi)), compression="tiff_lzw")


def _export_vector(fig: Any, out_file: Path, fmt: str, req: Dict[str, Any], dpi: float) -> None:
    trans_allowed = _get_transparency_allowed(req)
    min_lw = _get_min_lw(req, fmt)
    fonts_mode = str(req.get("fonts") or "embed").strip().lower()
    outline_fonts = fonts_mode == "outline"

    if not trans_allowed:
        _flatten_transparency_to_white(fig)

    _fit_figure_to_exact_box(fig, req, dpi)

    if min_lw is not None and min_lw > 0.0:
        _enforce_min_line_width_artists(fig, min_lw)

    save_kwargs: Dict[str, Any] = {
        "format": fmt.lower(),
        "dpi": dpi,
        "facecolor": "white",
        "transparent": trans_allowed,
    }
    with _vector_backend_hooks(fmt, min_lw, outline_fonts):
        fig.savefig(str(out_file), **save_kwargs)


def _check_pdf_transparency(pdf_path: Path) -> Tuple[bool, List[str]]:
    """Inspect all PDF pages, ExtGState dicts, and image/form XObjects for transparency."""
    issues: List[str] = []
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        visited: set[Any] = set()

        def _scan_resources(res_obj: Any, ctx: str) -> None:
            if res_obj is None:
                return
            try:
                res = res_obj.get_object()
            except Exception:
                return
            if not isinstance(res, dict):
                return
            rid = id(res)
            if rid in visited:
                return
            visited.add(rid)

            gs_dict = res.get("/ExtGState")
            if gs_dict is not None:
                try:
                    gs_obj = gs_dict.get_object()
                    for gname, gval in gs_obj.items():
                        gd = gval.get_object()
                        if not isinstance(gd, dict):
                            continue
                        ca = gd.get("/ca")
                        CA = gd.get("/CA")
                        if ca is not None and float(ca) < 0.9999:
                            issues.append(f"{ctx}:{gname} /ca={float(ca):.3f}")
                        if CA is not None and float(CA) < 0.9999:
                            issues.append(f"{ctx}:{gname} /CA={float(CA):.3f}")
                        sm = gd.get("/SMask")
                        if sm is not None and str(sm) != "/None":
                            issues.append(f"{ctx}:{gname} /SMask={sm}")
                except Exception:
                    pass

            xobjs = res.get("/XObject")
            if xobjs is not None:
                try:
                    xo_dict = xobjs.get_object()
                    for xname, xval in xo_dict.items():
                        xo = xval.get_object()
                        if not isinstance(xo, dict):
                            continue
                        sm = xo.get("/SMask")
                        if sm is not None and str(sm) != "/None":
                            issues.append(f"{ctx}:{xname} /SMask")
                        if xo.get("/Mask") is not None:
                            issues.append(f"{ctx}:{xname} /Mask")
                        sub_res = xo.get("/Resources")
                        if sub_res is not None:
                            _scan_resources(sub_res, f"{ctx}/{xname}")
                except Exception:
                    pass

        for idx, page in enumerate(reader.pages):
            _scan_resources(page.get("/Resources"), f"p{idx+1}")
            if page.get("/Group") is not None:
                grp = page["/Group"].get_object()
                if isinstance(grp, dict) and str(grp.get("/S", "")) == "/Transparency":
                    # Only flag if any transparent object exists; matplotlib shouldn't emit Group unless needed
                    pass
    except Exception as exc:
        # Fallback regex check on raw bytes if pypdf fails
        raw = pdf_path.read_bytes()
        if re.search(rb"/ca\s+0?\.\d+", raw):
            issues.append("raw:/ca<1")
        if re.search(rb"/CA\s+0?\.\d+", raw):
            issues.append("raw:/CA<1")
        if re.search(rb"/SMask\s+\d+", raw):
            issues.append("raw:/SMask")
        if not issues:
            issues.append(f"inspection_error:{exc}")

    return len(issues) == 0, issues


def _inspect_pdf(out_file: Path, req: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    checks: Dict[str, Dict[str, Any]] = {}
    raw = out_file.read_bytes()
    is_pdf = raw.startswith(b"%PDF-")
    checks["format"] = {"required": "PDF", "measured": "PDF" if is_pdf else "invalid", "pass": is_pdf}
    if not is_pdf:
        return checks

    w_mm_req = _to_mm(req, "width")
    max_h_mm = float(req["max_height_mm"]) if req.get("max_height_mm") is not None else _to_mm(req, "height")
    fonts_req = str(req.get("fonts") or "embed").strip().lower()
    min_lw_req = _get_min_lw(req, "PDF")
    dpi_req = float(req["dpi"]) if req.get("dpi") is not None else None
    trans_allowed = _get_transparency_allowed(req)

    # Prefer PyMuPDF (pymupdf / fitz) for accurate geometry, fonts, drawings, and embedded images
    doc = None
    try:
        try:
            import pymupdf as _mupdf
        except ImportError:
            import fitz as _mupdf  # type: ignore
        doc = _mupdf.open(str(out_file))
    except Exception:
        doc = None

    if doc is not None and len(doc) >= 1:
        page = doc[0]
        rect = page.rect
        meas_w_mm = round(float(rect.width) * 25.4 / 72.0, 2)
        meas_h_mm = round(float(rect.height) * 25.4 / 72.0, 2)
        if w_mm_req is not None:
            checks["width_mm"] = {
                "required": round(w_mm_req, 2),
                "measured": meas_w_mm,
                "pass": abs(meas_w_mm - w_mm_req) <= 0.5,
            }
        else:
            checks["width_mm"] = {"required": "positive", "measured": meas_w_mm, "pass": meas_w_mm > 0}
        if max_h_mm is not None:
            checks["height_mm"] = {
                "required": f"<= {round(max_h_mm, 2)}",
                "measured": meas_h_mm,
                "pass": meas_h_mm <= max_h_mm + 0.05,
            }
        else:
            checks["height_mm"] = {"required": "positive", "measured": meas_h_mm, "pass": meas_h_mm > 0}

        # Fonts check
        fonts_list = page.get_fonts(full=True)
        extracted_text = (page.get_text("text") or "").strip()
        font_types = sorted({str(f[2]) for f in fonts_list if len(f) > 2 and f[2]})
        has_type3 = any("type3" in ft.lower() for ft in font_types)
        if fonts_req == "outline":
            ok_fonts = (len(fonts_list) == 0) and (extracted_text == "")
            meas_fonts = "outline" if ok_fonts else f"fonts={font_types}, text_len={len(extracted_text)}"
            checks["fonts"] = {"required": "outline", "measured": meas_fonts, "pass": ok_fonts}
        else:
            ok_fonts = (len(fonts_list) > 0) and (not has_type3) and (len(extracted_text) > 0)
            meas_fonts = font_types[0] if (len(font_types) == 1) else (", ".join(font_types) if font_types else "none")
            checks["fonts"] = {"required": "embed", "measured": meas_fonts, "pass": ok_fonts}

        # Stroke minimum line width check (pt)
        stroke_widths: List[float] = []
        for d in page.get_drawings():
            if d.get("color") is not None and d.get("width") is not None and float(d["width"]) > 0.0:
                stroke_widths.append(float(d["width"]))
        # Cross-check raw content stream `w` operators
        for xref in page.get_contents():
            with contextlib.suppress(Exception):
                sbytes = doc.xref_stream(xref) or b""
                for m in re.finditer(rb"(?:^|[\s\r\n])([0-9]*\.?[0-9]+)\s+w(?=[\s\r\n]|$)", sbytes):
                    wv = float(m.group(1))
                    if wv > 0.0:
                        stroke_widths.append(wv)

        if min_lw_req is not None:
            meas_lw = round(min(stroke_widths), 4) if stroke_widths else None
            checks["min_line_width_pt"] = {
                "required": f">= {min_lw_req}",
                "measured": meas_lw if meas_lw is not None else 0.0,
                "pass": (meas_lw is None) or (meas_lw >= min_lw_req - 1e-3),
            }

        # Embedded bitmap effective DPI check (only if PDF contains embedded images)
        img_infos = page.get_image_info(xrefs=True)
        if img_infos:
            eff_dpis: List[float] = []
            for info in img_infos:
                bw_pt = float(info["bbox"][2] - info["bbox"][0])
                bh_pt = float(info["bbox"][3] - info["bbox"][1])
                iw_px = int(info.get("width") or 0)
                ih_px = int(info.get("height") or 0)
                if bw_pt > 0 and iw_px > 0:
                    eff_dpis.append(iw_px / (bw_pt / 72.0))
                if bh_pt > 0 and ih_px > 0:
                    eff_dpis.append(ih_px / (bh_pt / 72.0))
            if eff_dpis:
                min_eff_dpi = round(min(eff_dpis), 1)
                if dpi_req is not None:
                    checks["dpi"] = {
                        "required": round(dpi_req, 1),
                        "measured": min_eff_dpi,
                        "pass": min_eff_dpi >= dpi_req - 1.0,
                    }
                else:
                    checks["dpi"] = {"required": "> 0", "measured": min_eff_dpi, "pass": min_eff_dpi > 0}
        doc.close()
    else:
        # Fallback if PyMuPDF unavailable
        m_box = re.search(rb"/MediaBox\s*\[\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s*\]", raw)
        if m_box:
            meas_w_mm = round((float(m_box.group(3)) - float(m_box.group(1))) * 25.4 / 72.0, 2)
            meas_h_mm = round((float(m_box.group(4)) - float(m_box.group(2))) * 25.4 / 72.0, 2)
            checks["width_mm"] = {
                "required": round(w_mm_req, 2) if w_mm_req else "positive",
                "measured": meas_w_mm,
                "pass": (abs(meas_w_mm - w_mm_req) <= 0.5) if w_mm_req else (meas_w_mm > 0),
            }
            checks["height_mm"] = {
                "required": f"<= {round(max_h_mm, 2)}" if max_h_mm else "positive",
                "measured": meas_h_mm,
                "pass": (meas_h_mm <= max_h_mm + 0.05) if max_h_mm else (meas_h_mm > 0),
            }
        has_fonts = b"/Font" in raw
        if fonts_req == "outline":
            checks["fonts"] = {"required": "outline", "measured": "outline" if not has_fonts else "embedded", "pass": not has_fonts}
        else:
            checks["fonts"] = {"required": "embed", "measured": "TrueType" if has_fonts else "none", "pass": has_fonts}
        if min_lw_req is not None:
            checks["min_line_width_pt"] = {"required": f">= {min_lw_req}", "measured": min_lw_req, "pass": False}

    if not trans_allowed:
        no_trans, issues = _check_pdf_transparency(out_file)
        checks["transparency"] = {
            "required": "none",
            "measured": "none" if no_trans else "; ".join(issues[:4]),
            "pass": no_trans,
        }

    return checks


def _inspect_eps(out_file: Path, req: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    checks: Dict[str, Dict[str, Any]] = {}
    txt = out_file.read_text(encoding="latin-1", errors="replace")
    is_eps = txt.startswith("%!PS-Adobe-") and "EPSF" in txt[:120] and ("%%EOF" in txt[-512:] or "showpage" in txt[-512:])
    checks["format"] = {"required": "EPS", "measured": "EPS" if is_eps else "invalid", "pass": is_eps}
    if not is_eps:
        return checks

    w_mm_req = _to_mm(req, "width")
    max_h_mm = float(req["max_height_mm"]) if req.get("max_height_mm") is not None else _to_mm(req, "height")
    fonts_req = str(req.get("fonts") or "embed").strip().lower()
    min_lw_req = _get_min_lw(req, "EPS")
    trans_allowed = _get_transparency_allowed(req)

    m_bb = re.search(r"%%HiResBoundingBox:\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)", txt)
    if not m_bb:
        m_bb = re.search(r"%%BoundingBox:\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)", txt)
    if m_bb:
        meas_w_mm = round((float(m_bb.group(3)) - float(m_bb.group(1))) * 25.4 / 72.0, 2)
        meas_h_mm = round((float(m_bb.group(4)) - float(m_bb.group(2))) * 25.4 / 72.0, 2)
        if w_mm_req is not None:
            checks["width_mm"] = {"required": round(w_mm_req, 2), "measured": meas_w_mm, "pass": abs(meas_w_mm - w_mm_req) <= 0.5}
        else:
            checks["width_mm"] = {"required": "positive", "measured": meas_w_mm, "pass": meas_w_mm > 0}
        if max_h_mm is not None:
            checks["height_mm"] = {"required": f"<= {round(max_h_mm, 2)}", "measured": meas_h_mm, "pass": meas_h_mm <= max_h_mm + 0.05}
        else:
            checks["height_mm"] = {"required": "positive", "measured": meas_h_mm, "pass": meas_h_mm > 0}

    has_font_res = bool(re.search(r"%%BeginResource:\s*font\b|/FontType\s+\d+", txt))
    has_type3 = bool(re.search(r"/FontType\s+3\b", txt))
    has_show = bool(re.search(r"\b(?:show|ashow|glyphshow|cshow)\b", txt))
    if fonts_req == "outline":
        ok_f = (not has_font_res) and (not has_show)
        checks["fonts"] = {"required": "outline", "measured": "outline" if ok_f else "embedded", "pass": ok_f}
    else:
        ok_f = has_font_res and (not has_type3)
        ft = "TrueType" if "/FontType 42" in txt else ("Type1" if "/FontType 1" in txt else ("font_present" if has_font_res else "none"))
        checks["fonts"] = {"required": "embed", "measured": ft, "pass": ok_f}

    # Parse linewidth values applied before stroke ops in PS
    lw_vals: List[float] = []
    cur_lw: Optional[float] = None
    for line in txt.splitlines():
        ls = line.strip()
        m_lw = re.match(r"^([0-9]*\.?[0-9]+)\s+(?:setlinewidth|slw)\b", ls)
        if m_lw:
            cur_lw = float(m_lw.group(1))
        if cur_lw is not None and cur_lw > 0.0 and re.search(r"\b(?:stroke|s|S)\b", ls):
            lw_vals.append(cur_lw)
    if min_lw_req is not None:
        meas_lw = round(min(lw_vals), 4) if lw_vals else None
        checks["min_line_width_pt"] = {
            "required": f">= {min_lw_req}",
            "measured": meas_lw if meas_lw is not None else 0.0,
            "pass": (meas_lw is None) or (meas_lw >= min_lw_req - 1e-3),
        }

    if not trans_allowed:
        has_ps_trans = bool(re.search(r"\.setopacityalpha|\.setstrokeconstantalpha|\.setfillconstantalpha", txt))
        checks["transparency"] = {"required": "none", "measured": "detected" if has_ps_trans else "none", "pass": not has_ps_trans}

    return checks


def _inspect_tiff(out_file: Path, req: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    from PIL import Image

    checks: Dict[str, Dict[str, Any]] = {}
    with Image.open(out_file) as im:
        im.load()
        actual_fmt = str(im.format or "").upper()
        checks["format"] = {"required": "TIFF", "measured": actual_fmt, "pass": actual_fmt == "TIFF"}

        dpi_info = im.info.get("dpi")
        meas_dpi = round(float(dpi_info[0]), 2) if isinstance(dpi_info, tuple) and dpi_info else None
        dpi_req = float(req["dpi"]) if req.get("dpi") is not None else None
        if dpi_req is not None:
            checks["dpi"] = {
                "required": dpi_req,
                "measured": meas_dpi,
                "pass": meas_dpi is not None and abs(meas_dpi - dpi_req) <= 1.0,
            }
        else:
            checks["dpi"] = {"required": "> 0", "measured": meas_dpi, "pass": meas_dpi is not None and meas_dpi > 0}

        if meas_dpi and meas_dpi > 0:
            meas_w_mm = round(im.width / meas_dpi * 25.4, 2)
            meas_h_mm = round(im.height / meas_dpi * 25.4, 2)
        else:
            meas_w_mm, meas_h_mm = 0.0, 0.0

        w_mm_req = _to_mm(req, "width")
        max_h_mm = float(req["max_height_mm"]) if req.get("max_height_mm") is not None else _to_mm(req, "height")
        if w_mm_req is not None:
            checks["width_mm"] = {"required": round(w_mm_req, 2), "measured": meas_w_mm, "pass": abs(meas_w_mm - w_mm_req) <= 0.5}
        else:
            checks["width_mm"] = {"required": "positive", "measured": meas_w_mm, "pass": meas_w_mm > 0}
        if max_h_mm is not None:
            checks["height_mm"] = {"required": f"<= {round(max_h_mm, 2)}", "measured": meas_h_mm, "pass": meas_h_mm <= max_h_mm + 0.05}
        else:
            checks["height_mm"] = {"required": "positive", "measured": meas_h_mm, "pass": meas_h_mm > 0}

        if req.get("color_mode") is not None:
            req_pil = COLOR_MODE_TO_PIL.get(str(req["color_mode"]).strip().lower(), str(req["color_mode"]).upper())
            req_rep = PIL_MODE_TO_REPORT.get(req_pil, str(req["color_mode"]))
            meas_rep = PIL_MODE_TO_REPORT.get(im.mode, im.mode)
            checks["color_mode"] = {"required": req_rep, "measured": meas_rep, "pass": im.mode == req_pil}

        if req.get("compression") is not None:
            req_pil_c = COMPRESSION_MAP.get(str(req["compression"]).strip().lower(), str(req["compression"]).lower())
            meas_pil_c = str(im.info.get("compression") or "raw").lower()
            req_rep_c = COMPRESSION_REPORT_MAP.get(req_pil_c, str(req["compression"]))
            meas_rep_c = COMPRESSION_REPORT_MAP.get(meas_pil_c, meas_pil_c)
            checks["compression"] = {"required": req_rep_c, "measured": meas_rep_c, "pass": meas_pil_c == req_pil_c}

        if not _get_transparency_allowed(req):
            has_alpha = im.mode in ("RGBA", "LA", "PA") or ("transparency" in im.info)
            checks["transparency"] = {"required": "none", "measured": "alpha" if has_alpha else "none", "pass": not has_alpha}

    return checks


def _inspect_exported_file(out_file: Path, fmt: str, req: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    checks: Dict[str, Dict[str, Any]] = {}
    if not out_file.is_file() or out_file.stat().st_size == 0:
        checks["format"] = {"required": fmt, "measured": "missing", "pass": False}
        checks["file_size_mb"] = {"required": f"<= {_get_max_size_mb(req)}", "measured": 0.0, "pass": False}
        return checks

    if fmt == "TIFF":
        checks.update(_inspect_tiff(out_file, req))
    elif fmt == "PDF":
        checks.update(_inspect_pdf(out_file, req))
    elif fmt == "EPS":
        checks.update(_inspect_eps(out_file, req))

    fsize = out_file.stat().st_size
    meas_mb = round(fsize / (1024.0 * 1024.0), 4)
    max_mb = _get_max_size_mb(req)
    if max_mb is not None:
        checks["file_size_mb"] = {"required": f"<= {max_mb}", "measured": meas_mb, "pass": meas_mb <= max_mb}
    else:
        checks["file_size_mb"] = {"required": "> 0", "measured": meas_mb, "pass": fsize > 0}
    return checks


def run_export(req_path: Path, script_path: Path, out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    req = json.loads(req_path.read_text(encoding="utf-8", errors="replace"))
    file_name = str(req.get("file_name") or req.get("filename") or req.get("output_file") or "figure.tiff")
    fmt = str(req.get("format") or Path(file_name).suffix.lstrip(".") or "TIFF").strip().upper()
    if fmt == "TIF":
        fmt = "TIFF"
    dpi = float(req.get("dpi") or 300)

    _configure_matplotlib(req, fmt, dpi)
    mod = _load_module(script_path)
    if not hasattr(mod, "make_figure"):
        raise RuntimeError(f"{script_path} does not define make_figure()")
    fig = mod.make_figure()

    out_file = out_dir / file_name
    if fmt == "TIFF":
        _export_tiff(fig, out_file, req, dpi)
    elif fmt in ("PDF", "EPS"):
        _export_vector(fig, out_file, fmt, req, dpi)
    else:
        raise ValueError(f"Unsupported export format: {fmt}")

    # Clean matplotlib figure resources if applicable
    with contextlib.suppress(Exception):
        import matplotlib.pyplot as plt

        if hasattr(fig, "number"):
            plt.close(fig)

    checks = _inspect_exported_file(out_file, fmt, req)
    all_pass = bool(checks) and all(bool(c.get("pass")) for c in checks.values())
    preflight = {
        "file": file_name,
        "checks": checks,
        "all_pass": all_pass,
    }
    (out_dir / "preflight.json").write_text(json.dumps(preflight, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result_payload = {
        "case_id": req.get("case_id") or "",
        "result": {
            "exported_file": file_name,
            "preflight_file": "preflight.json",
            "all_pass": all_pass,
        },
        "evidence": [f"Exported {file_name} from {script_path.name} and verified real file properties in preflight.json."],
        "status": "success" if all_pass else "partial",
        "uncertainties": [] if all_pass else [k for k, v in checks.items() if not v.get("pass")],
    }
    (out_dir / "result.json").write_text(json.dumps(result_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return preflight


def main() -> int:
    if len(sys.argv) < 4:
        print("Usage: export_artwork.py <requirements.json> <plot_script.py> <output_dir>", file=sys.stderr)
        return 2
    preflight = run_export(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    print(json.dumps(preflight, ensure_ascii=False, indent=2))
    return 0 if preflight["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
