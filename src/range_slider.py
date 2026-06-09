import tkinter as tk
from typing import Callable, Optional, Tuple


class RangeSlider(tk.Frame):
    """双滑块范围选择器（单条时间轴，左起点右终点）。"""

    def __init__(
        self,
        parent,
        duration: float = 100.0,
        min_gap: float = 1.0,
        command: Optional[Callable[[float, float, str], None]] = None,
        height: int = 40,
    ):
        super().__init__(parent)
        self.duration = max(0.1, float(duration))
        self.start_val = 0.0
        self.end_val = self.duration
        self.min_gap = max(0.1, float(min_gap))
        self.command = command
        self._dragging: Optional[str] = None
        self._pad = 12
        self._handle_r = 8

        self.canvas = tk.Canvas(self, height=height, bg="#ececec", highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill=tk.X, expand=True)
        self.canvas.bind("<Configure>", lambda _e: self._redraw())
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

        self._redraw()

    def set_duration(self, duration: float):
        self.duration = max(0.1, float(duration))
        self.start_val = max(0.0, min(self.start_val, self.duration))
        self.end_val = max(self.start_val + self.min_gap, min(self.end_val, self.duration))
        self._redraw()

    def set_values(self, start: float, end: float, notify: bool = False):
        start = max(0.0, float(start))
        end = min(self.duration, float(end))
        if end - start < self.min_gap:
            end = min(self.duration, start + self.min_gap)
        self.start_val = start
        self.end_val = end
        self._redraw()
        if notify and self.command:
            self.command(self.start_val, self.end_val, "start")

    def get_values(self) -> Tuple[float, float]:
        return self.start_val, self.end_val

    def _time_to_x(self, t: float) -> float:
        width = max(1, self.canvas.winfo_width() - 2 * self._pad)
        ratio = max(0.0, min(1.0, t / self.duration))
        return self._pad + ratio * width

    def _x_to_time(self, x: float) -> float:
        width = max(1, self.canvas.winfo_width() - 2 * self._pad)
        ratio = (x - self._pad) / width
        return max(0.0, min(self.duration, ratio * self.duration))

    def _redraw(self):
        c = self.canvas
        c.delete("all")
        w = c.winfo_width()
        h = c.winfo_height()
        if w <= 1:
            return

        y = h // 2
        x1 = self._time_to_x(self.start_val)
        x2 = self._time_to_x(self.end_val)

        c.create_line(self._pad, y, w - self._pad, y, fill="#bdbdbd", width=4, capstyle=tk.ROUND)
        c.create_line(x1, y, x2, y, fill="#1e88e5", width=6, capstyle=tk.ROUND)

        for handle, x, color in (("start", x1, "#1565c0"), ("end", x2, "#1565c0")):
            c.create_oval(
                x - self._handle_r, y - self._handle_r,
                x + self._handle_r, y + self._handle_r,
                fill=color, outline="#ffffff", width=2,
                tags=(handle, "handle"),
            )

    def _pick_handle(self, x: float) -> str:
        xs = self._time_to_x(self.start_val)
        xe = self._time_to_x(self.end_val)
        if abs(x - xs) <= abs(x - xe):
            return "start"
        return "end"

    def _on_press(self, event):
        self._dragging = self._pick_handle(event.x)

    def _on_drag(self, event):
        if not self._dragging:
            return

        t = self._x_to_time(event.x)
        if self._dragging == "start":
            self.start_val = max(0.0, min(t, self.end_val - self.min_gap))
        else:
            self.end_val = min(self.duration, max(t, self.start_val + self.min_gap))

        self._redraw()
        if self.command:
            self.command(self.start_val, self.end_val, self._dragging)

    def _on_release(self, _event):
        self._dragging = None
