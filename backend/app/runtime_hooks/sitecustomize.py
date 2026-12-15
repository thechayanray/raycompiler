"""Runtime hook to style and capture Matplotlib, Seaborn, Turtle, Plotly, and Pillow/OpenCV visual output."""

import atexit
import builtins
import math
import os
from pathlib import Path
import sys
import types

_IMAGE_DIR_RAW = os.environ.get("RAY_IMAGE_DIR", "").strip()
_RAY_THEME = os.environ.get("RAY_THEME", "dark").strip().lower()
_IMAGE_COUNTER = 0
_STYLED_MPL = False
_TURTLE_HOOKED = False
_TURTLE_SCREENS: list = []


def _next_image_path(prefix: str = "figure") -> Path:
    global _IMAGE_COUNTER
    _IMAGE_COUNTER += 1
    out_dir = Path(_IMAGE_DIR_RAW)
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / f"{_IMAGE_COUNTER:03d}_{prefix}.png"


def _apply_matplotlib_defaults(plt) -> None:
    """Apply crisp publication-grade defaults matching the active Ray Compiler theme."""
    global _STYLED_MPL
    if _STYLED_MPL:
        return
    mpl = sys.modules.get("matplotlib")
    if mpl is None or not hasattr(mpl, "rcParams"):
        return
    _STYLED_MPL = True
    try:
        from matplotlib import cycler

        is_dark = _RAY_THEME != "light"
        fig_bg = "#0b1222" if is_dark else "#ffffff"
        ax_bg = "#0f172a" if is_dark else "#f8fafc"
        fg = "#e2e8f0" if is_dark else "#0f172a"
        muted = "#94a3b8" if is_dark else "#475569"
        edge = "#334155" if is_dark else "#cbd5e1"
        grid = "#1e293b" if is_dark else "#e2e8f0"

        palette = [
            "#22d3ee",
            "#a78bfa",
            "#34d399",
            "#f472b6",
            "#fbbf24",
            "#60a5fa",
            "#fb7185",
            "#2dd4bf",
        ]

        mpl.rcParams.update(
            {
                "figure.dpi": 180,
                "savefig.dpi": 220,
                "figure.figsize": (7.2, 4.6),
                "figure.facecolor": fig_bg,
                "figure.edgecolor": fig_bg,
                "savefig.facecolor": fig_bg,
                "savefig.edgecolor": fig_bg,
                "savefig.bbox": "tight",
                "savefig.pad_inches": 0.24,
                "axes.facecolor": ax_bg,
                "axes.edgecolor": edge,
                "axes.linewidth": 0.9,
                "axes.labelcolor": fg,
                "axes.titlecolor": fg,
                "axes.titleweight": "bold",
                "axes.titlesize": 12.5,
                "axes.titlepad": 12,
                "axes.labelsize": 10.5,
                "axes.labelpad": 8,
                "axes.spines.top": False,
                "axes.spines.right": False,
                "axes.grid": True,
                "axes.axisbelow": True,
                "axes.prop_cycle": cycler(color=palette),
                "grid.color": grid,
                "grid.linestyle": "--",
                "grid.linewidth": 0.75,
                "grid.alpha": 0.85 if is_dark else 0.9,
                "xtick.color": muted,
                "ytick.color": muted,
                "xtick.labelsize": 9.5,
                "ytick.labelsize": 9.5,
                "text.color": fg,
                "legend.facecolor": ax_bg,
                "legend.edgecolor": edge,
                "legend.framealpha": 0.92,
                "legend.fontsize": 9.5,
                "lines.linewidth": 2.2,
                "lines.markersize": 6.0,
                "font.size": 10,
            }
        )
        _ = plt
    except Exception:
        pass


def _save_open_matplotlib_figures() -> None:
    if not _IMAGE_DIR_RAW:
        return
    plt = sys.modules.get("matplotlib.pyplot")
    if plt is None or not hasattr(plt, "get_fignums"):
        return
    try:
        fig_nums = list(plt.get_fignums())
    except Exception:
        return
    for num in fig_nums:
        try:
            fig = plt.figure(num)
            has_content = bool(
                getattr(fig, "axes", None)
                or getattr(fig, "texts", None)
                or getattr(fig, "images", None)
                or getattr(fig, "lines", None)
                or getattr(fig, "patches", None)
            )
            if has_content:
                fig.savefig(
                    _next_image_path("plot"),
                    dpi=220,
                    bbox_inches="tight",
                    pad_inches=0.24,
                    facecolor=fig.get_facecolor(),
                )
            plt.close(fig)
        except Exception:
            pass


def _ray_plt_show(*_args, **_kwargs) -> None:
    """Capture all open matplotlib figures and close them cleanly."""
    _save_open_matplotlib_figures()


def _install_headless_turtle_module() -> types.ModuleType:
    """Provide a self-contained headless Turtle graphics module that renders to PNG visuals."""
    mod = types.ModuleType("turtle")

    class _HeadlessScreen:
        _instance = None

        def __init__(self) -> None:
            self._bgcolor = "#0b1222" if _RAY_THEME != "light" else "#ffffff"
            self._title = "Turtle Graphics"
            self._segments: list[tuple[float, float, float, float, str, float]] = []
            self._polygons: list[tuple[list[tuple[float, float]], str]] = []
            self._dots: list[tuple[float, float, float, str]] = []
            self._texts: list[tuple[float, float, str, str, str, int]] = []
            self._colormode = 1.0
            self._rendered = False
            if self not in _TURTLE_SCREENS:
                _TURTLE_SCREENS.append(self)

        def bgcolor(self, *args):
            if not args:
                return self._bgcolor
            self._bgcolor = self._parse_color(args[0] if len(args) == 1 else args)
            self._rendered = False

        def title(self, titlestring: str = "") -> None:
            self._title = str(titlestring)

        def setup(self, **_kwargs) -> None:
            pass

        def tracer(self, *_args, **_kwargs) -> None:
            pass

        def update(self) -> None:
            pass

        def clear(self) -> None:
            self._segments.clear()
            self._polygons.clear()
            self._dots.clear()
            self._texts.clear()
            self._rendered = False

        clearscreen = clear

        def colormode(self, cmode=None):
            if cmode is None:
                return self._colormode
            self._colormode = float(cmode)

        def _parse_color(self, c) -> str:
            if isinstance(c, tuple) and len(c) >= 3:
                r, g, b = c[0], c[1], c[2]
                if self._colormode == 255 or any(v > 1.0 for v in (r, g, b)):
                    return f"#{int(max(0, min(255, r))):02x}{int(max(0, min(255, g))):02x}{int(max(0, min(255, b))):02x}"
                return f"#{int(max(0, min(1, r))*255):02x}{int(max(0, min(1, g))*255):02x}{int(max(0, min(1, b))*255):02x}"
            return str(c or ("#22d3ee" if _RAY_THEME != "light" else "#0284c7"))

        def render_to_png(self) -> None:
            if self._rendered or not _IMAGE_DIR_RAW:
                return
            if not (self._segments or self._polygons or self._dots or self._texts):
                return
            self._rendered = True
            try:
                import matplotlib
                matplotlib.use("Agg", force=True)
                import matplotlib.pyplot as plt
                from matplotlib.collections import LineCollection
                from matplotlib.patches import Polygon as MplPolygon

                fig, ax = plt.subplots(figsize=(6.8, 5.4), dpi=180)
                fig.patch.set_facecolor(self._bgcolor)
                ax.set_facecolor(self._bgcolor)

                for pts, fill_col in self._polygons:
                    if len(pts) >= 3:
                        ax.add_patch(MplPolygon(pts, closed=True, facecolor=fill_col, edgecolor="none"))

                if self._segments:
                    segs = [[(x1, y1), (x2, y2)] for x1, y1, x2, y2, _, _ in self._segments]
                    cols = [col for _, _, _, _, col, _ in self._segments]
                    widths = [max(0.8, w) for _, _, _, _, _, w in self._segments]
                    lc = LineCollection(segs, colors=cols, linewidths=widths, capstyle="round", joinstyle="round")
                    ax.add_collection(lc)

                for dx, dy, dsize, dcol in self._dots:
                    ax.scatter([dx], [dy], s=max(8.0, dsize ** 1.4), color=dcol, zorder=5)

                for tx, ty, txt, tcol, align, fsize in self._texts:
                    ha = "center" if align == "center" else "right" if align == "right" else "left"
                    ax.text(tx, ty, txt, color=tcol, ha=ha, va="bottom", fontsize=max(8, fsize))

                ax.autoscale_view()
                ax.set_aspect("equal", adjustable="datalim")
                ax.margins(0.12)
                ax.axis("off")
                if self._title and self._title != "Turtle Graphics":
                    fg = "#f8fafc" if self._bgcolor.startswith(("#0", "#1", "#2", "black")) else "#0f172a"
                    ax.set_title(self._title, color=fg, pad=10)
                fig.savefig(_next_image_path("turtle"), dpi=200, bbox_inches="tight", pad_inches=0.2, facecolor=self._bgcolor)
                plt.close(fig)
            except Exception:
                pass

        def exitonclick(self) -> None:
            self.render_to_png()

        def mainloop(self) -> None:
            self.render_to_png()

        def bye(self) -> None:
            self.render_to_png()

        def listen(self, *_args) -> None:
            pass

        def onkey(self, *_args) -> None:
            pass

    def Screen():
        if _HeadlessScreen._instance is None:
            _HeadlessScreen._instance = _HeadlessScreen()
        return _HeadlessScreen._instance

    class Turtle:
        def __init__(self, shape: str = "classic") -> None:
            self._screen = Screen()
            self._x = 0.0
            self._y = 0.0
            self._angle = 0.0
            self._pen_down = True
            self._pencolor = "#22d3ee" if _RAY_THEME != "light" else "#0f172a"
            self._fillcolor = "#a78bfa"
            self._pensize = 2.0
            self._filling = False
            self._fill_pts: list[tuple[float, float]] = []
            self._shape = shape

        def speed(self, *_args) -> None:
            pass

        def hideturtle(self) -> None:
            pass

        ht = hideturtle

        def showturtle(self) -> None:
            pass

        st = showturtle

        def shape(self, name=None):
            if name is None:
                return self._shape
            self._shape = str(name)

        def penup(self) -> None:
            self._pen_down = False

        pu = up = penup

        def pendown(self) -> None:
            self._pen_down = True

        pd = down = pendown

        def pensize(self, width=None):
            if width is None:
                return self._pensize
            self._pensize = float(width)

        width = pensize

        def pencolor(self, *args):
            if not args:
                return self._pencolor
            self._pencolor = self._screen._parse_color(args[0] if len(args) == 1 else args)

        def fillcolor(self, *args):
            if not args:
                return self._fillcolor
            self._fillcolor = self._screen._parse_color(args[0] if len(args) == 1 else args)

        def color(self, *args):
            if not args:
                return self._pencolor, self._fillcolor
            if len(args) == 1:
                col = self._screen._parse_color(args[0])
                self._pencolor = col
                self._fillcolor = col
            elif len(args) == 2:
                self._pencolor = self._screen._parse_color(args[0])
                self._fillcolor = self._screen._parse_color(args[1])
            elif len(args) == 3:
                col = self._screen._parse_color(args)
                self._pencolor = col
                self._fillcolor = col

        def begin_fill(self) -> None:
            self._filling = True
            self._fill_pts = [(self._x, self._y)]

        def end_fill(self) -> None:
            if self._filling and len(self._fill_pts) >= 3:
                self._screen._polygons.append((list(self._fill_pts), self._fillcolor))
            self._filling = False
            self._fill_pts = []

        def goto(self, x, y=None) -> None:
            nx, ny = (float(x[0]), float(x[1])) if isinstance(x, (tuple, list)) else (float(x), float(y))
            if self._pen_down:
                self._screen._segments.append((self._x, self._y, nx, ny, self._pencolor, self._pensize))
            self._x, self._y = nx, ny
            if self._filling:
                self._fill_pts.append((self._x, self._y))

        setpos = setposition = goto

        def setx(self, x: float) -> None:
            self.goto(float(x), self._y)

        def sety(self, y: float) -> None:
            self.goto(self._x, float(y))

        def xcor(self) -> float:
            return self._x

        def ycor(self) -> float:
            return self._y

        def pos(self) -> tuple[float, float]:
            return (self._x, self._y)

        position = pos

        def heading(self) -> float:
            return self._angle % 360.0

        def setheading(self, to_angle: float) -> None:
            self._angle = float(to_angle)

        seth = setheading

        def home(self) -> None:
            self.goto(0.0, 0.0)
            self._angle = 0.0

        def forward(self, distance: float) -> None:
            rad = math.radians(self._angle)
            self.goto(self._x + distance * math.cos(rad), self._y + distance * math.sin(rad))

        fd = forward

        def backward(self, distance: float) -> None:
            self.forward(-distance)

        bk = back = backward

        def right(self, angle: float) -> None:
            self._angle -= float(angle)

        rt = right

        def left(self, angle: float) -> None:
            self._angle += float(angle)

        lt = left

        def circle(self, radius: float, extent: float = 360.0, steps: int | None = None) -> None:
            frac = abs(extent) / 360.0
            n_steps = int(steps) if steps else max(16, int(round(max(24, abs(radius) * 0.7) * frac)))
            n_steps = max(4, min(n_steps, 180))
            step_angle = extent / n_steps
            chord = 2.0 * abs(radius) * math.sin(math.radians(abs(step_angle) / 2.0))
            sign = 1.0 if radius >= 0 else -1.0
            half = sign * (step_angle / 2.0)
            for _ in range(n_steps):
                self._angle += half
                self.forward(chord)
                self._angle += half

        def dot(self, size=None, *color) -> None:
            sz = float(size) if size is not None else max(self._pensize + 4, 2 * self._pensize)
            col = self._screen._parse_color(color[0] if len(color) == 1 else color) if color else self._pencolor
            self._screen._dots.append((self._x, self._y, sz, col))

        def write(self, arg, move: bool = False, align: str = "left", font=("Arial", 10, "normal")) -> None:
            fsize = int(font[1]) if isinstance(font, (tuple, list)) and len(font) > 1 else 10
            self._screen._texts.append((self._x, self._y, str(arg), self._pencolor, align, fsize))

        def clear(self) -> None:
            self._screen.clear()

        def getscreen(self):
            return self._screen

    Pen = Turtle
    RawTurtle = Turtle
    _default_turtle: list[Turtle] = []

    def _get_default() -> Turtle:
        if not _default_turtle:
            _default_turtle.append(Turtle())
        return _default_turtle[0]

    for _fn_name in (
        "forward", "fd", "backward", "bk", "back", "right", "rt", "left", "lt",
        "goto", "setpos", "setposition", "setx", "sety", "setheading", "seth",
        "home", "circle", "dot", "penup", "pu", "up", "pendown", "pd", "down",
        "pensize", "width", "pencolor", "fillcolor", "color", "begin_fill", "end_fill",
        "speed", "hideturtle", "ht", "showturtle", "st", "shape", "write", "clear",
        "pos", "position", "xcor", "ycor", "heading",
    ):
        def _make_top_fn(name: str):
            def _wrapper(*args, **kwargs):
                return getattr(_get_default(), name)(*args, **kwargs)
            _wrapper.__name__ = name
            return _wrapper
        setattr(mod, _fn_name, _make_top_fn(_fn_name))

    def done() -> None:
        Screen().render_to_png()

    def bgcolor(*args):
        return Screen().bgcolor(*args)

    def title(t: str) -> None:
        Screen().title(t)

    def colormode(cm=None):
        return Screen().colormode(cm)

    def setup(**kwargs) -> None:
        Screen().setup(**kwargs)

    def tracer(*args, **kwargs) -> None:
        Screen().tracer(*args, **kwargs)

    def update() -> None:
        Screen().update()

    def exitonclick() -> None:
        Screen().render_to_png()

    def mainloop() -> None:
        Screen().render_to_png()

    def bye() -> None:
        Screen().render_to_png()

    mod.Screen = Screen  # type: ignore[attr-defined]
    mod.Turtle = Turtle  # type: ignore[attr-defined]
    mod.Pen = Pen  # type: ignore[attr-defined]
    mod.RawTurtle = RawTurtle  # type: ignore[attr-defined]
    mod.done = done  # type: ignore[attr-defined]
    mod.mainloop = mainloop  # type: ignore[attr-defined]
    mod.exitonclick = exitonclick  # type: ignore[attr-defined]
    mod.bye = bye  # type: ignore[attr-defined]
    mod.bgcolor = bgcolor  # type: ignore[attr-defined]
    mod.title = title  # type: ignore[attr-defined]
    mod.colormode = colormode  # type: ignore[attr-defined]
    mod.setup = setup  # type: ignore[attr-defined]
    mod.tracer = tracer  # type: ignore[attr-defined]
    mod.update = update  # type: ignore[attr-defined]
    return mod


def _flush_turtle_screens() -> None:
    for scr in list(_TURTLE_SCREENS):
        try:
            scr.render_to_png()
        except Exception:
            pass


def _attach_visual_hooks() -> None:
    if not _IMAGE_DIR_RAW:
        return

    plt = sys.modules.get("matplotlib.pyplot")
    if plt is not None:
        _apply_matplotlib_defaults(plt)
        current_show = getattr(plt, "show", None)
        if callable(current_show) and current_show is not _ray_plt_show:
            plt.show = _ray_plt_show

    pil_image = sys.modules.get("PIL.Image")
    if pil_image is not None:
        image_cls = getattr(pil_image, "Image", None)
        current_img_show = getattr(image_cls, "show", None)
        if callable(current_img_show) and not getattr(current_img_show, "_is_ray_hook", False):

            def _ray_pil_show(self, *_args, **_kwargs) -> None:
                try:
                    self.save(_next_image_path("image"), format="PNG")
                except Exception:
                    pass

            _ray_pil_show._is_ray_hook = True  # type: ignore[attr-defined]
            image_cls.show = _ray_pil_show

    cv2 = sys.modules.get("cv2")
    if cv2 is not None:
        current_imshow = getattr(cv2, "imshow", None)
        if not getattr(current_imshow, "_is_ray_hook", False):

            def _ray_cv2_imshow(winname, mat) -> None:
                try:
                    if hasattr(cv2, "imwrite"):
                        safe = "".join(c if c.isalnum() else "_" for c in str(winname or "frame"))[:24] or "frame"
                        cv2.imwrite(str(_next_image_path(f"cv2_{safe}")), mat)
                except Exception:
                    pass

            _ray_cv2_imshow._is_ray_hook = True  # type: ignore[attr-defined]
            cv2.imshow = _ray_cv2_imshow
            if not getattr(getattr(cv2, "waitKey", None), "_is_ray_hook", False):
                def _ray_wait_key(_delay=0):
                    return -1
                _ray_wait_key._is_ray_hook = True  # type: ignore[attr-defined]
                cv2.waitKey = _ray_wait_key
            if not getattr(getattr(cv2, "destroyAllWindows", None), "_is_ray_hook", False):
                def _ray_destroy_windows():
                    return None
                _ray_destroy_windows._is_ray_hook = True  # type: ignore[attr-defined]
                cv2.destroyAllWindows = _ray_destroy_windows

    plotly_fig_mod = sys.modules.get("plotly.basedatatypes")
    if plotly_fig_mod is not None:
        base_fig = getattr(plotly_fig_mod, "BaseFigure", None)
        cur_fig_show = getattr(base_fig, "show", None) if base_fig else None
        if base_fig and callable(cur_fig_show) and not getattr(cur_fig_show, "_is_ray_hook", False):
            def _ray_plotly_show(self, *_args, **_kwargs) -> None:
                try:
                    self.write_image(str(_next_image_path("plotly")), scale=2)
                    return
                except Exception:
                    pass
                try:
                    import matplotlib
                    matplotlib.use("Agg", force=True)
                    import matplotlib.pyplot as plt
                    fig, ax = plt.subplots()
                    for tr in getattr(self, "data", []):
                        x_val = getattr(tr, "x", None)
                        y_val = getattr(tr, "y", None)
                        t_type = getattr(tr, "type", "scatter")
                        name = getattr(tr, "name", None)
                        if y_val is not None:
                            if t_type == "bar":
                                ax.bar(x_val if x_val is not None else range(len(y_val)), y_val, label=name)
                            else:
                                ax.plot(x_val if x_val is not None else range(len(y_val)), y_val, label=name)
                    title_text = getattr(getattr(getattr(self, "layout", None), "title", None), "text", None)
                    if title_text:
                        ax.set_title(str(title_text))
                    if any(getattr(tr, "name", None) for tr in getattr(self, "data", [])):
                        ax.legend()
                    fig.savefig(_next_image_path("plotly"), dpi=200, bbox_inches="tight")
                    plt.close(fig)
                except Exception:
                    pass

            _ray_plotly_show._is_ray_hook = True  # type: ignore[attr-defined]
            base_fig.show = _ray_plotly_show


_RAY_DATA_DIR_RAW = os.environ.get("RAY_DATA_DIR", "").strip()
if _RAY_DATA_DIR_RAW:
    _ORIG_OPEN = builtins.open
    _ORIG_PATH_EXISTS = os.path.exists
    _ORIG_PATH_ISFILE = os.path.isfile

    def _remap_uploaded_data_path(path_arg):
        if not isinstance(path_arg, (str, os.PathLike)):
            return path_arg
        raw = os.fspath(path_arg)
        if not isinstance(raw, str) or not raw or _ORIG_PATH_EXISTS(raw):
            return path_arg
        norm = raw.replace("\\", "/").rstrip("/")
        base = norm.split("/")[-1]
        if not base or base in {".", ".."}:
            return path_arg
        candidate = Path(_RAY_DATA_DIR_RAW) / base
        if _ORIG_PATH_ISFILE(candidate):
            return str(candidate) if isinstance(path_arg, str) else candidate
        return path_arg

    def _ray_open(file, mode="r", *args, **kwargs):
        is_read = isinstance(mode, str) and not any(ch in mode for ch in ("w", "a", "x", "+"))
        target = _remap_uploaded_data_path(file) if is_read else file
        return _ORIG_OPEN(target, mode, *args, **kwargs)

    def _ray_exists(path):
        return _ORIG_PATH_EXISTS(_remap_uploaded_data_path(path))

    def _ray_isfile(path):
        return _ORIG_PATH_ISFILE(_remap_uploaded_data_path(path))

    builtins.open = _ray_open
    os.path.exists = _ray_exists
    os.path.isfile = _ray_isfile

    def _wrap_first_path_arg(mod, attr_name: str) -> None:
        orig_fn = getattr(mod, attr_name, None)
        if not callable(orig_fn) or getattr(orig_fn, "_ray_path_wrapped", False):
            return

        def _wrapped(first_arg, *args, **kwargs):
            return orig_fn(_remap_uploaded_data_path(first_arg), *args, **kwargs)

        _wrapped._ray_path_wrapped = True  # type: ignore[attr-defined]
        setattr(mod, attr_name, _wrapped)


if _IMAGE_DIR_RAW or _RAY_DATA_DIR_RAW:
    _ORIG_BUILTIN_IMPORT = builtins.__import__
    _WATCHED_IMPORT_ROOTS = frozenset(
        {"turtle", "matplotlib", "PIL", "cv2", "plotly", "nltk", "pandas", "imageio"}
    )
    _NLTK_CONFIGURED = False

    def _apply_data_path_hooks(top: str) -> None:
        if not _RAY_DATA_DIR_RAW:
            return
        if top == "pandas":
            pd_mod = sys.modules.get("pandas")
            if pd_mod is not None and not getattr(pd_mod, "_ray_data_hooked", False):
                pd_mod._ray_data_hooked = True  # type: ignore[attr-defined]
                for fn_name in ("read_csv", "read_excel", "read_json", "read_table", "read_parquet"):
                    _wrap_first_path_arg(pd_mod, fn_name)
        elif top == "cv2":
            cv2_mod = sys.modules.get("cv2")
            if cv2_mod is not None:
                _wrap_first_path_arg(cv2_mod, "imread")
        elif top == "PIL":
            pil_img = sys.modules.get("PIL.Image")
            if pil_img is not None:
                _wrap_first_path_arg(pil_img, "open")
        elif top == "matplotlib":
            mpl_img = sys.modules.get("matplotlib.image")
            if mpl_img is not None:
                _wrap_first_path_arg(mpl_img, "imread")
            mpl_plt = sys.modules.get("matplotlib.pyplot")
            if mpl_plt is not None:
                _wrap_first_path_arg(mpl_plt, "imread")
        elif top == "imageio":
            for mod_key in ("imageio", "imageio.v3"):
                iio = sys.modules.get(mod_key)
                if iio is not None:
                    _wrap_first_path_arg(iio, "imread")

    def _ray_unified_import(name, globals=None, locals=None, fromlist=(), level=0):
        if _IMAGE_DIR_RAW and name == "turtle" and level == 0:
            if "turtle" not in sys.modules or not getattr(sys.modules["turtle"], "_is_ray_turtle", False):
                headless_mod = _install_headless_turtle_module()
                headless_mod._is_ray_turtle = True  # type: ignore[attr-defined]
                sys.modules["turtle"] = headless_mod
            return sys.modules["turtle"]
        mod = _ORIG_BUILTIN_IMPORT(name, globals, locals, fromlist, level)
        top = name.partition(".")[0]
        if top not in _WATCHED_IMPORT_ROOTS:
            return mod
        if _IMAGE_DIR_RAW:
            if top in {"matplotlib", "PIL", "cv2", "plotly"}:
                _attach_visual_hooks()
            elif top == "nltk":
                global _NLTK_CONFIGURED
                if not _NLTK_CONFIGURED:
                    nltk_mod = sys.modules.get("nltk")
                    data_mod = getattr(nltk_mod, "data", None)
                    if data_mod is not None and hasattr(data_mod, "path"):
                        _NLTK_CONFIGURED = True
                        for raw_dir in os.environ.get("RAY_NLTK_DATA_DIRS", "").split(os.pathsep):
                            clean_dir = raw_dir.strip()
                            if clean_dir and clean_dir not in data_mod.path:
                                data_mod.path.insert(0, clean_dir)
        _apply_data_path_hooks(top)
        return mod

    builtins.__import__ = _ray_unified_import
    if _IMAGE_DIR_RAW:
        atexit.register(_save_open_matplotlib_figures)
        atexit.register(_flush_turtle_screens)

try:
    if sys.getrecursionlimit() < 4000:
        sys.setrecursionlimit(4000)
except Exception:
    pass
