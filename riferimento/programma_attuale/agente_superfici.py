from __future__ import annotations

import array
import csv
import io
import math
import os
import shutil
import subprocess
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import pypdfium2 as pdfium
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageTk
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill


APP_TITLE = "Agente superfici planimetriche"
RENDER_DPI = 180
DEFAULT_TESSERACT = r"C:\Program Files\NAPS2\lib\_win64\tesseract.exe"
DEFAULT_TESSDATA = Path(__file__).with_name("tessdata")
ROOM_COLORS = ["#ff6b6b", "#4dabf7", "#51cf66", "#ffd43b", "#cc5de8", "#20c997"]


class PlanimetryApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1180x850")
        self.minsize(900, 620)

        self.pdf: pdfium.PdfDocument | None = None
        self.pdf_path: Path | None = None
        self.page_images: dict[int, Image.Image] = {}
        self.page_data: dict[int, dict] = {}
        self.page_index = 0
        self.zoom = 1.0
        self.photo: ImageTk.PhotoImage | None = None
        self.mode = ""
        self.pending_points: list[tuple[int, int]] = []
        self.edit_mode_id: int | None = None
        self.drag_vertex: int | None = None
        self.calibration_length = tk.StringVar(value="10")
        self.tesseract_path = os.environ.get("TESSERACT_CMD", DEFAULT_TESSERACT)
        default_data = str(DEFAULT_TESSDATA) if (DEFAULT_TESSDATA / "ita.traineddata").is_file() else ""
        self.tessdata_path = os.environ.get("TESSDATA_PREFIX", default_data)
        self._build_ui()
        self.canvas.bind("<Button-1>", self._canvas_click)
        self.canvas.bind("<Button-3>", self._close_manual_polygon)
        self.canvas.bind("<B1-Motion>", self._drag_vertex_motion)
        self.canvas.bind("<ButtonRelease-1>", self._drag_vertex_end)
        self.canvas.bind("<MouseWheel>", self._wheel_zoom)
        self.canvas.bind("<ButtonPress-2>", self._pan_start)
        self.canvas.bind("<B2-Motion>", self._pan_move)
        self.canvas.bind("<Configure>", lambda _event: self._draw_page())
        self.tree.bind("<Double-1>", self._edit_destination)
        self.protocol("WM_DELETE_WINDOW", self._close)

    def _build_ui(self) -> None:
        bar = ttk.Frame(self, padding=(8, 8, 8, 4))
        bar.pack(fill="x")
        ttk.Button(bar, text="Apri PDF", command=self.open_pdf).pack(side="left")
        ttk.Button(bar, text="◀ Pagina", command=lambda: self.change_page(-1)).pack(side="left", padx=(8, 2))
        ttk.Button(bar, text="Pagina ▶", command=lambda: self.change_page(1)).pack(side="left", padx=2)
        self.page_label = ttk.Label(bar, text="Nessun PDF")
        self.page_label.pack(side="left", padx=10)
        ttk.Button(bar, text="Adatta", command=self.fit_page).pack(side="right", padx=2)
        ttk.Button(bar, text="−", width=3, command=lambda: self.set_zoom(self.zoom / 1.2)).pack(side="right", padx=2)
        ttk.Button(bar, text="+", width=3, command=lambda: self.set_zoom(self.zoom * 1.2)).pack(side="right", padx=2)

        tools = ttk.Frame(self, padding=(8, 4))
        tools.pack(fill="x")
        ttk.Label(tools, text="Riferimento noto (m):").pack(side="left")
        ttk.Entry(tools, textvariable=self.calibration_length, width=6).pack(side="left", padx=(4, 8))
        ttk.Button(tools, text="Calibra 10 m", command=self.start_calibration).pack(side="left", padx=2)
        ttk.Button(tools, text="Vano da punto", command=self.start_seed_room).pack(side="left", padx=2)
        ttk.Button(tools, text="Traccia vano", command=self.start_manual_room).pack(side="left", padx=2)
        ttk.Button(tools, text="OCR pagina", command=self.run_ocr).pack(side="left", padx=(10, 2))
        ttk.Button(tools, text="Configura OCR", command=self.configure_ocr).pack(side="left", padx=2)
        ttk.Button(tools, text="Esporta XLSX + CSV", command=self.export_results).pack(side="right", padx=2)

        content = ttk.Panedwindow(self, orient="horizontal")
        content.pack(fill="both", expand=True, padx=8, pady=4)
        view = ttk.Frame(content)
        self.canvas = tk.Canvas(view, background="#30343b", highlightthickness=0)
        yscroll = ttk.Scrollbar(view, orient="vertical", command=self.canvas.yview)
        xscroll = ttk.Scrollbar(view, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        view.rowconfigure(0, weight=1)
        view.columnconfigure(0, weight=1)
        content.add(view, weight=4)

        side = ttk.Frame(content, padding=(8, 4))
        content.add(side, weight=2)
        ttk.Label(side, text="Vani rilevati", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 6))
        cols = ("id", "dest", "conf", "area", "stato")
        self.tree = ttk.Treeview(side, columns=cols, show="headings", height=20, selectmode="browse")
        for col, label, width in [("id", "ID", 42), ("dest", "Destinazione OCR", 135), ("conf", "OCR %", 54), ("area", "m²", 65), ("stato", "Stato", 100)]:
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, anchor="w" if col in ("dest", "stato") else "center")
        self.tree.pack(fill="both", expand=True)
        ttk.Label(side, text="Doppio clic sulla destinazione per correggerla.", wraplength=320).pack(anchor="w", pady=(6, 8))
        actions = ttk.Frame(side)
        actions.pack(fill="x")
        ttk.Button(actions, text="Modifica vertici", command=self.start_vertex_edit).pack(fill="x", pady=2)
        ttk.Button(actions, text="Fine modifica", command=self.finish_vertex_edit).pack(fill="x", pady=2)
        ttk.Button(actions, text="Conferma selezionato", command=self.confirm_selected).pack(fill="x", pady=2)
        ttk.Button(actions, text="Elimina selezionato", command=self.delete_selected).pack(fill="x", pady=2)
        self.status = tk.StringVar(value="Apri una planimetria PDF per iniziare.")
        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w", padding=(8, 4)).pack(fill="x", side="bottom")

    def open_pdf(self) -> None:
        name = filedialog.askopenfilename(title="Apri planimetria", filetypes=[("PDF", "*.pdf")])
        if not name:
            return
        try:
            if self.pdf:
                self.pdf.close()
            self.pdf = pdfium.PdfDocument(name)
            self.pdf_path = Path(name)
            self.page_images.clear()
            self.page_data = {i: {"calib": None, "ref_m": 10.0, "cal_points": [], "rooms": [], "texts": [], "free": None, "measure_free": None, "next_id": 1}
                              for i in range(len(self.pdf))}
            self.page_index = 0
            self._get_page_image()
            self.after(80, self.fit_page)
            self._refresh_table()
            self.page_label.configure(text=f"{self.pdf_path.name} · pagina 1/{len(self.pdf)}")
            self.status.set("PDF caricato. Calibra la scala cliccando gli estremi di un riferimento noto.")
        except Exception as exc:
            messagebox.showerror("PDF non leggibile", str(exc))

    def _get_page_image(self) -> Image.Image:
        assert self.pdf is not None
        if self.page_index not in self.page_images:
            page = self.pdf[self.page_index]
            self.page_images[self.page_index] = page.render(scale=RENDER_DPI / 72).to_pil().convert("RGB")
        return self.page_images[self.page_index]

    def _data(self) -> dict:
        return self.page_data[self.page_index]

    def change_page(self, delta: int) -> None:
        if self.pdf is None:
            return
        new_index = max(0, min(len(self.pdf) - 1, self.page_index + delta))
        if new_index == self.page_index:
            return
        self._cancel_mode()
        self.page_index = new_index
        self._get_page_image()
        self.page_label.configure(text=f"{self.pdf_path.name} · pagina {new_index + 1}/{len(self.pdf)}")
        self._refresh_table()
        self.fit_page()

    def fit_page(self) -> None:
        if self.pdf is None:
            return
        self.update_idletasks()
        image = self._get_page_image()
        cw = max(300, self.canvas.winfo_width() - 24)
        ch = max(300, self.canvas.winfo_height() - 24)
        self.zoom = min(cw / image.width, ch / image.height)
        self._draw_page()

    def set_zoom(self, value: float) -> None:
        if self.pdf is None:
            return
        self.zoom = max(0.12, min(3.0, value))
        self._draw_page()

    def _wheel_zoom(self, event) -> None:
        if self.pdf is None:
            return
        old_zoom = self.zoom
        raw_x = self.canvas.canvasx(event.x) / old_zoom
        raw_y = self.canvas.canvasy(event.y) / old_zoom
        factor = 1.15 ** (event.delta / 120)
        self.set_zoom(old_zoom * factor)
        self.update_idletasks()
        image = self._get_page_image()
        target_x = raw_x * self.zoom - event.x
        target_y = raw_y * self.zoom - event.y
        self.canvas.xview_moveto(max(0, target_x) / max(1, image.width * self.zoom))
        self.canvas.yview_moveto(max(0, target_y) / max(1, image.height * self.zoom))

    def _pan_start(self, event) -> None:
        self.canvas.scan_mark(event.x, event.y)

    def _pan_move(self, event) -> None:
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _display_base(self) -> Image.Image:
        image = self._get_page_image().convert("RGBA")
        for room in self._data()["rooms"]:
            if room.get("kind") != "region":
                continue
            x0, y0 = room["bbox"]
            mask: Image.Image = room["mask"]
            color = room["color"]
            alpha = mask.point(lambda p: 65 if p else 0)
            rgb = tuple(bytes.fromhex(color.lstrip("#")))
            overlay = Image.new("RGBA", mask.size, rgb + (0,))
            overlay.putalpha(alpha)
            image.alpha_composite(overlay, (x0, y0))
        return image.convert("RGB")

    def _draw_page(self) -> None:
        if self.pdf is None or not self.canvas.winfo_exists():
            return
        base = self._display_base()
        width = max(1, int(base.width * self.zoom))
        height = max(1, int(base.height * self.zoom))
        scaled = base.resize((width, height), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(scaled)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw", tags="page")
        self.canvas.configure(scrollregion=(0, 0, width, height))
        for i, room in enumerate(self._data()["rooms"]):
            color = room["color"]
            if room["kind"] == "manual":
                pts = [(round(x * self.zoom), round(y * self.zoom)) for x, y in room["points"]]
                if len(pts) >= 3:
                    flat = [c for p in pts for c in p]
                    self.canvas.create_polygon(*flat, fill=color, stipple="gray25", outline=color, width=2, tags="overlay")
                    cx = sum(p[0] for p in pts) // len(pts)
                    cy = sum(p[1] for p in pts) // len(pts)
                    self.canvas.create_text(cx, cy, text=f"{room['id']}", fill="#111", font=("Segoe UI", 10, "bold"), tags="overlay")
                    if self.edit_mode_id == room["id"]:
                        for vx, vy in pts:
                            self.canvas.create_oval(vx - 5, vy - 5, vx + 5, vy + 5, fill="white", outline=color, width=2, tags="vertex")
            else:
                x0, y0 = room["bbox"]
                mask = room["mask"]
                cx = (x0 + mask.width // 2) * self.zoom
                cy = (y0 + mask.height // 2) * self.zoom
                self.canvas.create_text(cx, cy, text=f"{room['id']}", fill="#111", font=("Segoe UI", 10, "bold"), tags="overlay")
        for point in self._data()["cal_points"]:
            x, y = point
            x *= self.zoom
            y *= self.zoom
            self.canvas.create_oval(x - 5, y - 5, x + 5, y + 5, outline="#00aaff", width=2, tags="overlay")
        for x, y in self.pending_points:
            x *= self.zoom
            y *= self.zoom
            self.canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill="#fff", outline="#f00", width=2, tags="overlay")
        self._refresh_table()

    def _canvas_xy(self, event) -> tuple[int, int] | None:
        if self.pdf is None:
            return None
        x = self.canvas.canvasx(event.x) / self.zoom
        y = self.canvas.canvasy(event.y) / self.zoom
        image = self._get_page_image()
        if x < 0 or y < 0 or x >= image.width or y >= image.height:
            return None
        return int(x), int(y)

    def _canvas_click(self, event) -> None:
        if not self.mode:
            return
        point = self._canvas_xy(event)
        if point is None:
            return
        if self.mode == "edit":
            self._edit_vertex_click(point)
            return
        if self.mode == "calibrate":
            self.pending_points.append(point)
            self._draw_page()
            if len(self.pending_points) == 2:
                distance_px = math.dist(self.pending_points[0], self.pending_points[1])
                try:
                    metres = float(self.calibration_length.get().replace(",", "."))
                    if metres <= 0:
                        raise ValueError
                except ValueError:
                    messagebox.showerror("Riferimento non valido", "Inserisci una distanza positiva in metri.")
                    self._cancel_mode()
                    return
                self._data()["calib"] = distance_px / metres
                self._data()["ref_m"] = metres
                self._data()["cal_points"] = list(self.pending_points)
                self._cancel_mode()
                self.status.set(f"Scala calibrata: {self._data()['calib']:.2f} pixel/m usando {metres:g} m.")
                self._draw_page()
        elif self.mode == "seed":
            self._detect_room(point)
        elif self.mode == "manual":
            self.pending_points.append(point)
            self.status.set(f"Vertice {len(self.pending_points)} aggiunto. Tasto destro per chiudere il vano.")
            self._draw_page()

    def start_calibration(self) -> None:
        if self.pdf is None:
            return
        self.pending_points = []
        self.mode = "calibrate"
        self.status.set("Clicca i due estremi del riferimento noto (inizialmente 10 m).")

    def start_seed_room(self) -> None:
        if self.pdf is None:
            return
        if self._data()["calib"] is None:
            messagebox.showwarning("Scala non calibrata", "Calibra prima la scala della pagina.")
            return
        self._cancel_mode()
        self.mode = "seed"
        self.status.set("Clicca dentro un vano chiuso. Le linee di parete vengono usate come confine della proposta.")

    def start_manual_room(self) -> None:
        if self.pdf is None:
            return
        if self._data()["calib"] is None:
            messagebox.showwarning("Scala non calibrata", "Calibra prima la scala della pagina.")
            return
        self._cancel_mode()
        self.pending_points = []
        self.mode = "manual"
        self.status.set("Clicca i vertici del vano; tasto destro per chiudere il contorno.")

    def _cancel_mode(self) -> None:
        self.mode = ""
        self.pending_points = []
        self.edit_mode_id = None
        self.drag_vertex = None
        if self.pdf:
            self._draw_page()

    def _get_free_pixels(self) -> bytes:
        data = self._data()
        if data["free"] is not None:
            return data["free"]
        image = self._get_page_image().convert("L")
        # Preserve the original free pixels for final area. The thicker mask below is only for
        # connectivity, so small breaks in scanned walls do not leak the flood fill outdoors.
        wall = image.point(lambda p: 255 if p < 150 else 0)
        # Clear OCR word boxes from the barrier mask so room labels do not split a small room.
        if data["texts"]:
            draw = ImageDraw.Draw(wall)
            for word in data["texts"]:
                x0 = max(0, int(word["left"]) - 2)
                y0 = max(0, int(word["top"]) - 2)
                x1 = min(image.width - 1, int(word["left"] + word["width"]) + 2)
                y1 = min(image.height - 1, int(word["top"] + word["height"]) + 2)
                draw.rectangle((x0, y0, x1, y1), fill=0)
        data["measure_free"] = ImageOps.invert(wall).tobytes()
        connectivity_wall = wall.filter(ImageFilter.MaxFilter(15))
        data["free"] = ImageOps.invert(connectivity_wall).tobytes()
        return data["free"]

    def _detect_room(self, seed: tuple[int, int]) -> None:
        image = self._get_page_image()
        width, height = image.size
        sx, sy = seed
        free = self._get_free_pixels()
        start = sy * width + sx
        if free[start] < 128:
            messagebox.showinfo("Punto sul contorno", "Il punto scelto cade su una linea. Clicca all'interno del vano.")
            return
        seen = bytearray(width * height)
        seen[start] = 1
        queue = [start]
        component = array.array("I")
        min_x = max_x = sx
        min_y = max_y = sy
        cap = int(width * height * 0.38)
        head = 0
        while head < len(queue):
            idx = queue[head]
            head += 1
            component.append(idx)
            y, x = divmod(idx, width)
            if x < min_x: min_x = x
            if x > max_x: max_x = x
            if y < min_y: min_y = y
            if y > max_y: max_y = y
            if len(component) > cap:
                self._cancel_mode()
                messagebox.showwarning("Vano non isolato", "La regione scelta è troppo ampia. Le linee potrebbero essere interrotte; usa Traccia vano per disegnare il contorno.")
                return
            if x > 0:
                n = idx - 1
                if not seen[n] and free[n] >= 128:
                    seen[n] = 1; queue.append(n)
            if x + 1 < width:
                n = idx + 1
                if not seen[n] and free[n] >= 128:
                    seen[n] = 1; queue.append(n)
            if y > 0:
                n = idx - width
                if not seen[n] and free[n] >= 128:
                    seen[n] = 1; queue.append(n)
            if y + 1 < height:
                n = idx + width
                if not seen[n] and free[n] >= 128:
                    seen[n] = 1; queue.append(n)
        if len(component) < 120:
            self._cancel_mode()
            messagebox.showinfo("Regione troppo piccola", "Il punto non individua un vano misurabile.")
            return
        selected = Image.new("L", (width, height), 0)
        selected_pixels = selected.load()
        for idx in component:
            y, x = divmod(idx, width)
            selected_pixels[x, y] = 255
        # Expand only the seed region back to the original inner wall edge, then clip to
        # original non-wall pixels. This keeps the connectivity repair out of the measured area.
        expanded = selected.filter(ImageFilter.MaxFilter(15))
        original_free = Image.frombytes("L", (width, height), self._data()["measure_free"])
        measured = ImageChops.multiply(expanded, original_free)
        bbox = measured.getbbox()
        if not bbox:
            self._cancel_mode()
            messagebox.showwarning("Vano vuoto", "Non è stato possibile ricostruire il perimetro del vano.")
            return
        x0, y0, x1, y1 = bbox
        mask = measured.crop(bbox)
        area_px2 = sum(mask.histogram()[128:])
        room_id = self._data()["next_id"]
        self._data()["next_id"] += 1
        room = {"id": room_id, "kind": "region", "bbox": (x0, y0), "mask": mask,
                "area_px2": area_px2, "dest": "", "ocr": "", "status": "Da verificare",
                "color": ROOM_COLORS[(room_id - 1) % len(ROOM_COLORS)]}
        self._data()["rooms"].append(room)
        self._assign_ocr_to_rooms()
        self._cancel_mode()
        self.status.set(f"Vano {room_id}: proposta di {self._area(room):.2f} m². Verifica e conferma la misura.")

    def _close_manual_polygon(self, _event) -> None:
        if self.mode == "edit":
            self._delete_nearest_vertex(_event)
            return
        if self.mode != "manual":
            return
        if len(self.pending_points) < 3:
            messagebox.showinfo("Contorno incompleto", "Servono almeno tre vertici.")
            return
        points = list(self.pending_points)
        area = abs(sum(points[i][0] * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * points[i][1]
                       for i in range(len(points))) / 2)
        room_id = self._data()["next_id"]
        self._data()["next_id"] += 1
        room = {"id": room_id, "kind": "manual", "points": points, "area_px2": area,
                "dest": "", "ocr": "", "status": "Da verificare",
                "color": ROOM_COLORS[(room_id - 1) % len(ROOM_COLORS)]}
        self._data()["rooms"].append(room)
        self._assign_ocr_to_rooms()
        self._cancel_mode()
        self.status.set(f"Vano {room_id} tracciato: {self._area(room):.2f} m². Verifica e conferma la misura.")

    def _mask_to_polygon(self, room: dict) -> list[tuple[int, int]]:
        mask: Image.Image = room["mask"]
        x0, y0 = room["bbox"]
        w, h = mask.size
        px = mask.load()
        edges: list[tuple[tuple[int, int], tuple[int, int]]] = []
        for y in range(h):
            for x in range(w):
                if px[x, y] == 0:
                    continue
                if y == 0 or px[x, y - 1] == 0: edges.append(((x, y), (x + 1, y)))
                if x == w - 1 or px[x + 1, y] == 0: edges.append(((x + 1, y), (x + 1, y + 1)))
                if y == h - 1 or px[x, y + 1] == 0: edges.append(((x + 1, y + 1), (x, y + 1)))
                if x == 0 or px[x - 1, y] == 0: edges.append(((x, y + 1), (x, y)))
        outgoing: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for a, b in edges:
            outgoing.setdefault(a, []).append(b)
        remaining = set(edges)
        loops = []
        while remaining:
            first = next(iter(remaining))
            start, nxt = first
            loop = [start]
            edge = first
            for _ in range(len(edges) + 1):
                if edge not in remaining:
                    break
                remaining.remove(edge)
                current = edge[1]
                if current == start:
                    break
                loop.append(current)
                candidates = [b for b in outgoing.get(current, ()) if (current, b) in remaining]
                if not candidates:
                    break
                edge = (current, candidates[0])
            if len(loop) >= 3 and edge[1] == start:
                loops.append(loop)
        if not loops:
            return []
        polygon = max(loops, key=lambda p: abs(self._polygon_area(p)))
        polygon = self._simplify_closed_polygon(polygon, 2.5)
        return [(x + x0, y + y0) for x, y in polygon]

    @staticmethod
    def _polygon_area(points: list[tuple[float, float]]) -> float:
        return sum(points[i][0] * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * points[i][1]
                   for i in range(len(points))) / 2

    def _simplify_closed_polygon(self, points: list[tuple[int, int]], epsilon: float) -> list[tuple[int, int]]:
        if len(points) < 4:
            return points
        p0 = points[0]
        p1_i = max(range(1, len(points)), key=lambda i: (points[i][0] - p0[0]) ** 2 + (points[i][1] - p0[1]) ** 2)

        def simplify(path):
            if len(path) <= 2:
                return path
            keep = {0, len(path) - 1}
            stack = [(0, len(path) - 1)]
            while stack:
                a_i, b_i = stack.pop()
                ax, ay = path[a_i]; bx, by = path[b_i]
                dx, dy = bx - ax, by - ay
                denom = math.hypot(dx, dy) or 1
                best_d, best_i = -1, None
                for i in range(a_i + 1, b_i):
                    x, y = path[i]
                    d = abs(dy * x - dx * y + bx * ay - by * ax) / denom
                    if d > best_d:
                        best_d, best_i = d, i
                if best_i is not None and best_d > epsilon:
                    keep.add(best_i)
                    stack.extend([(a_i, best_i), (best_i, b_i)])
            return [path[i] for i in sorted(keep)]

        path_a = simplify(points[:p1_i + 1])
        path_b = simplify(points[p1_i:] + [points[0]])
        result = path_a[:-1] + path_b[:-1]
        return result if len(result) >= 3 else points

    def start_vertex_edit(self) -> None:
        room = self._selected_room()
        if not room:
            messagebox.showinfo("Seleziona un vano", "Seleziona prima un vano nella tabella.")
            return
        self._cancel_mode()
        if room["kind"] == "region":
            points = self._mask_to_polygon(room)
            if len(points) < 3:
                messagebox.showwarning("Contorno non disponibile", "Non riesco a ricavare il contorno modificabile da questa regione.")
                return
            room["kind"] = "manual"
            room["points"] = points
            room.pop("mask", None)
            room.pop("bbox", None)
            room["area_px2"] = abs(self._polygon_area(points))
        self.edit_mode_id = room["id"]
        self.mode = "edit"
        self.status.set("Trascina un vertice per spostarlo; clicca un lato per aggiungerne uno; tasto destro su un vertice per eliminarlo.")
        self._draw_page()

    def finish_vertex_edit(self) -> None:
        if self.mode != "edit":
            return
        self.mode = ""
        self.edit_mode_id = None
        self.drag_vertex = None
        self._draw_page()
        self.status.set("Modifica vertici terminata. Controlla la superficie e conferma il vano.")

    def _edit_vertex_click(self, point: tuple[int, int]) -> None:
        room = next((r for r in self._data()["rooms"] if r["id"] == self.edit_mode_id), None)
        if not room:
            return
        points = room["points"]
        x, y = point
        tolerance = 12 / self.zoom
        distances = [math.dist((x, y), p) for p in points]
        nearest = min(range(len(points)), key=distances.__getitem__)
        if distances[nearest] <= tolerance:
            self.drag_vertex = nearest
            return
        edge, projected, distance = self._nearest_edge_point((x, y), points)
        if distance <= tolerance:
            points.insert(edge + 1, (round(projected[0]), round(projected[1])))
            self.drag_vertex = edge + 1
            self._update_polygon_area(room)
            self._draw_page()

    @staticmethod
    def _nearest_edge_point(point, points):
        px, py = point
        best = (0, (points[0][0], points[0][1]), float("inf"))
        for i, a in enumerate(points):
            b = points[(i + 1) % len(points)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            denom = dx * dx + dy * dy or 1
            t = max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / denom))
            q = (a[0] + t * dx, a[1] + t * dy)
            d = math.dist((px, py), q)
            if d < best[2]:
                best = (i, q, d)
        return best

    def _drag_vertex_motion(self, event) -> None:
        if self.mode != "edit" or self.drag_vertex is None:
            return
        room = next((r for r in self._data()["rooms"] if r["id"] == self.edit_mode_id), None)
        point = self._canvas_xy(event)
        if room and point:
            room["points"][self.drag_vertex] = point
            self._update_polygon_area(room)
            self._draw_page()

    def _drag_vertex_end(self, _event) -> None:
        if self.mode == "edit":
            self.drag_vertex = None

    def _delete_nearest_vertex(self, event) -> None:
        room = next((r for r in self._data()["rooms"] if r["id"] == self.edit_mode_id), None)
        point = self._canvas_xy(event)
        if not room or not point or len(room["points"]) <= 3:
            return
        distances = [math.dist(point, p) for p in room["points"]]
        nearest = min(range(len(distances)), key=distances.__getitem__)
        if distances[nearest] <= 12 / self.zoom:
            room["points"].pop(nearest)
            self._update_polygon_area(room)
            self._draw_page()

    def _update_polygon_area(self, room: dict) -> None:
        room["area_px2"] = abs(self._polygon_area(room["points"]))
        room["status"] = "Da verificare"
        self._refresh_table()

    def _point_in_polygon(self, x: float, y: float, points: list[tuple[int, int]]) -> bool:
        inside = False
        j = len(points) - 1
        for i, (xi, yi) in enumerate(points):
            xj, yj = points[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
                inside = not inside
            j = i
        return inside

    def _contains(self, room: dict, x: float, y: float) -> bool:
        if room["kind"] == "manual":
            return self._point_in_polygon(x, y, room["points"])
        x0, y0 = room["bbox"]
        mask: Image.Image = room["mask"]
        mx, my = int(x - x0), int(y - y0)
        return 0 <= mx < mask.width and 0 <= my < mask.height and mask.getpixel((mx, my)) > 0

    def _assign_ocr_to_rooms(self) -> None:
        for room in self._data()["rooms"]:
            matches = [t for t in self._data()["texts"] if self._contains(room, t["cx"], t["cy"])]
            matches.sort(key=lambda t: (t["top"], t["left"]))
            room["ocr"] = " ".join(t["text"] for t in matches).strip()
            room["ocr_conf"] = round(sum(t["conf"] for t in matches) / len(matches), 1) if matches else None
            if room["ocr"] and not room["dest"]:
                room["dest"] = room["ocr"]

    def _find_tesseract(self) -> str | None:
        candidates = [self.tesseract_path, shutil.which("tesseract"), DEFAULT_TESSERACT]
        return next((p for p in candidates if p and Path(p).is_file()), None)

    def configure_ocr(self) -> None:
        exe = filedialog.askopenfilename(title="Seleziona tesseract.exe", filetypes=[("Tesseract", "tesseract.exe"), ("Eseguibili", "*.exe")])
        if exe:
            self.tesseract_path = exe
        data = filedialog.askdirectory(title="Seleziona la cartella tessdata con ita.traineddata")
        if data:
            self.tessdata_path = data
        self.status.set("Configurazione OCR aggiornata. Premi OCR pagina per verificare le lingue.")

    def run_ocr(self) -> None:
        if self.pdf is None:
            return
        exe = self._find_tesseract()
        if not exe:
            messagebox.showwarning("OCR non configurato", "Installa Tesseract o seleziona il suo eseguibile con Configura OCR.")
            return
        image = self._get_page_image().convert("RGB")
        temp_root = Path(__file__).with_name("tmp")
        temp_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="ocr_", dir=temp_root) as td:
            image_path = Path(td) / "pagina.png"
            image.save(image_path)
            cmd = [exe, str(image_path), "stdout", "-l", "ita", "--psm", "11", "-c", "tessedit_create_tsv=1"]
            if self.tessdata_path:
                cmd.extend(["--tessdata-dir", self.tessdata_path])
            try:
                result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
            except Exception as exc:
                messagebox.showerror("OCR non avviato", str(exc))
                return
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            messagebox.showwarning("Dati lingua mancanti", "Tesseract è presente, ma non riesce a caricare ita. Configura la cartella tessdata con il file ita.traineddata.\n\n" + detail[:1000])
            return
        texts = []
        for row in csv.DictReader(io.StringIO(result.stdout), delimiter="\t"):
            text = (row.get("text") or "").strip()
            try:
                conf = float(row.get("conf", "-1"))
                left, top = int(row["left"]), int(row["top"])
                width, height = int(row["width"]), int(row["height"])
            except (ValueError, KeyError):
                continue
            if text and conf >= 0:
                texts.append({"text": text, "conf": conf, "left": left, "top": top,
                              "cx": left + width / 2, "cy": top + height / 2,
                              "width": width, "height": height})
        self._data()["texts"] = texts
        self._data()["free"] = None
        self._data()["measure_free"] = None
        self._assign_ocr_to_rooms()
        self._draw_page()
        self.status.set(f"OCR completato: {len(texts)} parole leggibili nella pagina {self.page_index + 1}.")
        if not texts:
            messagebox.showinfo("OCR senza risultati", "Non sono state riconosciute etichette con affidabilità sufficiente.")

    def _area(self, room: dict) -> float | None:
        scale = self._data()["calib"]
        if not scale:
            return None
        return room["area_px2"] / (scale * scale)

    def _refresh_table(self) -> None:
        if not hasattr(self, "tree"):
            return
        selected = self.tree.selection()
        selected_id = selected[0] if selected else None
        for item in self.tree.get_children():
            self.tree.delete(item)
        for room in self._data()["rooms"]:
            area = self._area(room)
            area_text = f"{area:.2f}" if area is not None else "—"
            conf_text = f"{room['ocr_conf']:.0f}" if room.get("ocr_conf") is not None else "—"
            item_id = str(room["id"])
            self.tree.insert("", "end", iid=item_id, values=(item_id, room["dest"] or room["ocr"] or "(da leggere)", conf_text, area_text, room["status"]))
        if selected_id and self.tree.exists(selected_id):
            self.tree.selection_set(selected_id)

    def _edit_destination(self, event) -> None:
        item = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if not item or col != "#2":
            return
        room = next((r for r in self._data()["rooms"] if str(r["id"]) == item), None)
        if not room:
            return
        value = simpledialog.askstring("Destinazione del vano", "Correggi il testo/destinazione:", initialvalue=room["dest"] or room["ocr"], parent=self)
        if value is not None:
            room["dest"] = value.strip()
            room["status"] = "Da verificare"
            self._refresh_table()

    def _selected_room(self) -> dict | None:
        selection = self.tree.selection()
        if not selection:
            return None
        return next((r for r in self._data()["rooms"] if str(r["id"]) == selection[0]), None)

    def confirm_selected(self) -> None:
        room = self._selected_room()
        if room:
            room["status"] = "Confermato"
            self._refresh_table()
            self.status.set(f"Vano {room['id']} confermato.")

    def delete_selected(self) -> None:
        room = self._selected_room()
        if room and messagebox.askyesno("Elimina vano", f"Eliminare il vano {room['id']}?"):
            self._data()["rooms"].remove(room)
            self._draw_page()

    def export_results(self) -> None:
        if self.pdf is None:
            return
        rows = []
        for page_no, data in self.page_data.items():
            for room in data["rooms"]:
                area = self._area_for_data(room, data)
                rows.append({"pagina": page_no + 1, "vano": room["id"], "destinazione": room["dest"] or room["ocr"],
                             "testo_ocr": room["ocr"], "affidabilita_ocr_pct": room.get("ocr_conf"), "superficie_mq": area,
                             "scala_px_per_m": data["calib"], "riferimento_m": data["ref_m"],
                             "metodo": "selezione da punto" if room["kind"] == "region" else "contorno manuale",
                             "stato": room["status"]})
        if not rows:
            messagebox.showinfo("Nessun vano", "Rileva o traccia almeno un vano prima di esportare.")
            return
        target = filedialog.asksaveasfilename(title="Esporta risultati", initialfile=f"{self.pdf_path.stem}_superfici.xlsx",
                                              defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")])
        if not target:
            return
        base = Path(target).with_suffix("")
        xlsx_path, csv_path = base.with_suffix(".xlsx"), base.with_suffix(".csv")
        try:
            wb = Workbook()
            ws = wb.active
            ws.title = "Superfici"
            headers = list(rows[0].keys())
            ws.append(headers)
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="375A7F")
            for row in rows:
                ws.append([row[k] for k in headers])
            for col in ws.columns:
                letter = col[0].column_letter
                ws.column_dimensions[letter].width = min(36, max(12, max(len(str(c.value or "")) for c in col) + 2))
            wb.save(xlsx_path)
            with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow(headers)
                for row in rows:
                    vals = []
                    for key in headers:
                        val = row[key]
                        if isinstance(val, float):
                            val = f"{val:.4f}".rstrip("0").rstrip(".").replace(".", ",")
                        vals.append(val if val is not None else "")
                    writer.writerow(vals)
        except Exception as exc:
            messagebox.showerror("Esportazione non riuscita", str(exc))
            return
        messagebox.showinfo("Esportazione completata", f"Creati i file:\n{xlsx_path}\n{csv_path}")
        self.status.set(f"Esportati {len(rows)} vani in Excel e CSV.")

    @staticmethod
    def _area_for_data(room: dict, data: dict) -> float | None:
        scale = data["calib"]
        return room["area_px2"] / (scale * scale) if scale else None

    def _close(self) -> None:
        if self.pdf:
            self.pdf.close()
        self.destroy()


if __name__ == "__main__":
    PlanimetryApp().mainloop()
