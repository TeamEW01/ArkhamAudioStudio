"""Tk GUI: a guided wizard. Left = steps, centre = current step, bottom = progress + log."""
from __future__ import annotations
import json, os, queue, shutil, subprocess, sys, threading, time, traceback, webbrowser
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, __version__, audio, builder, akbank, importer, project as projmod, tools, wwise, i18n, pack, diagnostics, launcher, art
from . import common
from .common import GAMES, Cancelled, Ctx, data_root, safe_name
from .i18n import t as T

BG, PANEL, FG, MUTED, ACC, ACC_FG, OK, BAD = "#17181c", "#22242b", "#ececec", "#9aa0ab", "#f5c518", "#111111", "#4cd964", "#ff5c5c"
STEPS = ["start", "tools", "scan", "find", "import", "build", "cutscene", "mods", "help"]
ICONS = dict(start="①", tools="②", scan="③", find="④", **{"import": "⑤"}, build="⑥", cutscene="⑦", mods="▶", help="?")
GAME_TITLES = dict(origins="BATMAN: ARKHAM ORIGINS", city="BATMAN: ARKHAM CITY", knight="BATMAN: ARKHAM KNIGHT")


def open_path(p):
    p = str(p)
    try:
        if os.name == "nt":
            os.startfile(p)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", p])
        else:
            subprocess.Popen(["xdg-open", p])
    except Exception:
        pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        i18n.load_all()
        self.cfg_path = data_root() / "config.json"
        self.cfg = {}
        try:
            self.cfg = json.loads(self.cfg_path.read_text("utf-8"))
        except Exception:
            pass
        i18n.set_lang(self.cfg.get("lang") or i18n.detect_system())
        try:
            ip = art.icon_path()
            if ip and ip.suffix.lower() == ".png":
                self._icon_img = tk.PhotoImage(file=str(ip)); self.iconphoto(True, self._icon_img)
        except Exception:
            pass
        self.geometry("1120x800")
        self.minsize(960, 640)
        self.configure(bg=BG)
        self.proj: projmod.Project | None = None
        self.q: queue.Queue = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        self.log_lines: list[str] = []
        self.session_log = f"session_{time.strftime('%Y%m%d_%H%M%S')}.log"
        self._guard_t = 0.0
        self._guard_seen: set = set()
        self.report_callback_exception = self.on_tk_error
        self.page = "start"
        self.done: set[str] = set()
        self._style()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        g = self.cfg.get("game")
        if g in GAMES:
            self.set_game(g, quiet=True)
        self._size = (0, 0)
        self._repaint_job = None
        self.build_ui()
        self.bind("<Configure>", self.on_resize)
        self.after(100, self.pump)

    # ------------------------------------------------------------------ style / persistence
    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        f = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
        self.f_norm, self.f_big, self.f_h1 = (f, 10), (f, 12, "bold"), (f, 18, "bold")
        s.configure(".", background=BG, foreground=FG, font=self.f_norm, fieldbackground=PANEL, bordercolor="#33353d")
        s.configure("TFrame", background=BG)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Muted.TLabel", foreground=MUTED)
        s.configure("H1.TLabel", font=self.f_h1, foreground=ACC)
        s.configure("TButton", background="#32343c", foreground=FG, padding=(12, 6), borderwidth=0)
        s.map("TButton", background=[("active", "#44474f"), ("disabled", "#26272c")], foreground=[("disabled", "#666")])
        s.configure("Accent.TButton", background=ACC, foreground=ACC_FG, font=(f, 10, "bold"), padding=(16, 8))
        s.map("Accent.TButton", background=[("active", "#ffd84a"), ("disabled", "#6b5a14")])
        s.configure("Step.TButton", anchor="w", padding=(14, 10), background=PANEL)
        s.configure("StepOn.TButton", anchor="w", padding=(14, 10), background=ACC, foreground=ACC_FG, font=(f, 10, "bold"))
        s.map("StepOn.TButton", background=[("active", ACC)])
        for w in ("TCheckbutton", "TRadiobutton"):
            # clam draws the tick/dot with 'indicatorforeground'; left at its default it is invisible on a dark box
            s.configure(w, background=BG, foreground=FG, indicatorbackground=PANEL, indicatorforeground=PANEL,
                        upperbordercolor="#6b7183", lowerbordercolor="#6b7183", indicatormargin=(2, 2, 8, 2))
            s.map(w, indicatorforeground=[("selected", ACC), ("!selected", PANEL)], indicatorbackground=[("selected", "#2c2f3a"), ("!selected", PANEL)],
                  upperbordercolor=[("selected", ACC)], lowerbordercolor=[("selected", ACC)], background=[("active", BG)], foreground=[("active", FG)])
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24, borderwidth=0)
        s.configure("Treeview.Heading", background="#32343c", foreground=FG, relief="flat")
        s.map("Treeview", background=[("selected", "#3b4a8f")])
        s.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG)
        s.configure("TCombobox", fieldbackground=PANEL, background="#32343c", foreground=FG, arrowcolor=FG, selectbackground=PANEL, selectforeground=FG)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)], selectbackground=[("readonly", PANEL)], selectforeground=[("readonly", FG)])
        self.option_add("*TCombobox*Listbox.background", PANEL); self.option_add("*TCombobox*Listbox.foreground", FG)
        s.configure("Horizontal.TProgressbar", background=ACC, troughcolor=PANEL, borderwidth=0)

    def save_cfg(self):
        try:
            self.cfg_path.write_text(json.dumps(self.cfg, indent=1, ensure_ascii=False), "utf-8")
        except OSError:
            pass

    def set_game(self, g, quiet=False):
        self.proj = projmod.Project(g)
        self.cfg["game"] = g
        self.save_cfg()
        if self.proj.wems:
            self.done |= {"start", "scan"}

    # ------------------------------------------------------------------ layout
    def build_ui(self):
        for w in self.winfo_children():
            w.destroy()
        self.title(f"{APP_NAME} {__version__}")
        self.bgc = tk.Canvas(self, bg=BG, highlightthickness=0)          # shows through the gaps between panels
        self.bgc.place(x=0, y=0, relwidth=1, relheight=1)
        side = self.side = tk.Canvas(self, width=240, bg=PANEL, highlightthickness=0)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        brand = ttk.Frame(side, style="Panel.TFrame"); brand.pack(anchor="w", padx=8, pady=(16, 10), ipadx=6, ipady=4)
        em = art.emblem(44)
        if em:
            ttk.Label(brand, image=em, background=PANEL).pack(side="left", padx=(0, 8))
        ttk.Label(brand, text="ARKHAM\nAUDIO STUDIO", style="H1.TLabel", background=PANEL, justify="left", font=(self.f_h1[0], 12, "bold")).pack(side="left")
        self.step_btns = {}
        for s in STEPS:
            if s in ("start", "mods"):
                ttk.Label(side, text=T("group_create" if s == "start" else "group_play"), style="Muted.TLabel", background=PANEL,
                          font=(self.f_norm[0], 8, "bold")).pack(anchor="w", padx=16, pady=(8 if s == "start" else 14, 0))
            b = ttk.Button(side, command=lambda s=s: self.goto(s), style="Step.TButton")
            b.pack(fill="x", padx=8, pady=2)
            self.step_btns[s] = b
        bottom = ttk.Frame(self, padding=(10, 8))
        bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 10))
        row = ttk.Frame(bottom); row.pack(fill="x")
        self.pbar = ttk.Progressbar(row, maximum=100)
        self.pbar.pack(side="left", fill="x", expand=True)
        self.plabel = ttk.Label(row, text="", style="Muted.TLabel", width=34)
        self.plabel.pack(side="left", padx=8)
        self.cancel_btn = ttk.Button(row, text=T("cancel"), command=self.cancel.set, state="disabled")
        self.cancel_btn.pack(side="left")
        self.log = tk.Text(bottom, height=5, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 9))
        self.log.pack(fill="x", pady=(8, 0))
        self.log.tag_config("err", foreground=BAD); self.log.tag_config("ok", foreground=OK)
        self.banner = tk.Canvas(self, height=92, bg=BG, highlightthickness=0)
        self.banner.pack(side="top", fill="x")
        self.body = None
        self.goto(self.page)

    def on_resize(self, e):
        if e.widget is self and (e.width, e.height) != self._size:
            self._size = (e.width, e.height)
            if self._repaint_job:
                self.after_cancel(self._repaint_job)
            self._repaint_job = self.after(120, self.repaint)

    def paint_bg(self, canvas, dim=0.2):
        """Draw this canvas's slice of the window background, so all canvases line up as one picture."""
        canvas.delete("bg")
        im = art.background(max(self.winfo_width(), 960), max(self.winfo_height(), 640), dim)
        if im:
            canvas.create_image(self.winfo_rootx() - canvas.winfo_rootx(), self.winfo_rooty() - canvas.winfo_rooty(),
                                image=im, anchor="nw", tags="bg")
            canvas.tag_lower("bg")

    def repaint(self):
        self._repaint_job = None
        self.update_idletasks()
        self.paint_bg(self.bgc)
        self.paint_bg(self.side, 0.5)
        self.update_banner()
        if self.page == "start":
            self.draw_start()

    def update_banner(self):
        g = self.proj.game if self.proj else None
        c = self.banner
        c.delete("all")
        self.update_idletasks()
        self.paint_bg(c)
        x = 26
        im = art.cover(g, 68) if g else None
        if im:
            c.create_image(22, 12, image=im, anchor="nw")
            x = 108
        title = GAME_TITLES[g] if g else "ARKHAM AUDIO STUDIO"
        c.create_text(x, 34, text=title, anchor="w", fill=ACC, font=(self.f_h1[0], 21, "bold"))
        sub = T("step_" + self.page)
        if g:
            sub += "   •   Wwise " + GAMES[g]["wwise"]["ver"]
        c.create_text(x + 2, 66, text=sub, anchor="w", fill="#d8dbe2", font=(self.f_norm[0], 11))

    def goto(self, page):
        if page not in ("start", "help") and not self.proj:
            messagebox.showinfo(APP_NAME, T("pick_game_first"))
            page = "start"
        self.page = page
        if page in ("find", "import", "build"):
            self.check_guard()
        if self.body is not None:
            self.body.destroy()
        if page == "start":
            self.body = tk.Canvas(self, bg=BG, highlightthickness=0)
            self.body.pack(side="top", fill="both", expand=True, padx=(0, 0), pady=0)
        else:
            self.body = ttk.Frame(self, padding=(20, 12))
            self.body.pack(side="top", fill="both", expand=True, padx=14, pady=(0, 10))
        self.update_banner()
        for s, b in self.step_btns.items():
            mark = "✔ " if s in self.done and s != page else ""
            b.configure(text=f"{mark}{ICONS[s]}  {T('step_' + s)}", style="StepOn.TButton" if s == page else "Step.TButton")
        getattr(self, "page_" + page)(self.body)

    def head(self, parent, title, text):
        ttk.Label(parent, text=title, style="H1.TLabel").pack(anchor="w")
        ttk.Label(parent, text=text, wraplength=780, justify="left", style="Muted.TLabel").pack(anchor="w", pady=(4, 14))

    def nav(self, parent, nxt, done_key=None, text=None):
        f = ttk.Frame(parent); f.pack(side="bottom", fill="x", pady=(10, 0))
        def go():
            if done_key:
                self.done.add(done_key)
            self.goto(nxt)
        ttk.Button(f, text=text or T("next"), style="Accent.TButton", command=go).pack(side="right")
        return f

    # ------------------------------------------------------------------ job runner
    def log_line(self, text, tag=None):
        self.log.insert("end", text + "\n", tag)
        self.log.see("end")
        stamp = f"[{time.strftime('%H:%M:%S')}] {text}"
        self.log_lines.append(stamp)
        common.append_log(self.session_log, stamp)

    def on_tk_error(self, exc, val, tb):
        txt = "".join(traceback.format_exception(exc, val, tb))
        common.append_log("crash.log", f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n{txt}")
        try:
            self.log_line(T("error_generic", err=str(val)), "err")
            messagebox.showerror(APP_NAME, T("crash_msg", path=str(common.log_dir() / "crash.log")))
        except Exception:
            pass

    def check_guard(self, force=False):
        """Game-update guard: warn when the game's WAD files changed since they were scanned."""
        if not self.proj or not self.proj.wads or (not force and time.time() - self._guard_t < 20):
            return []
        self._guard_t = time.time()
        issues = projmod.check_wads(self.proj)
        for name, why in issues:
            if (name, why) not in self._guard_seen:
                self._guard_seen.add((name, why))
                self.log_line(T("log_guard", name=name, why=T("guard_why_" + why)), "err")
        return issues

    def run_job(self, fn, on_done=None, title=""):
        if self.busy:
            return
        self.busy = True
        self.cancel.clear()
        self.cancel_btn.configure(state="normal")
        ctx = Ctx(log=lambda k, **kw: self.q.put(("log", k, kw)),
                  progress=lambda d, t_, x="": self.q.put(("prog", d, t_, x)),
                  cancel=self.cancel, ask_manual=self.ask_manual_threadsafe)
        def work():
            try:
                res = fn(ctx)
                self.q.put(("done", res, None, on_done))
            except Cancelled:
                self.q.put(("cancelled", None, None, None))
            except Exception as ex:
                self.q.put(("error", ex, traceback.format_exc(), None))
        threading.Thread(target=work, daemon=True).start()

    def ask_manual_threadsafe(self, info):
        ev = threading.Event(); box = {}
        self.q.put(("manual", info, ev, box))
        ev.wait()
        return box.get("ok", False)

    def pump(self):
        try:
            while True:
                m = self.q.get_nowait()
                k = m[0]
                if k == "log":
                    self.log_line(T(m[1], **m[2]), "err" if "fail" in m[1] or "bad" in m[1] else None)
                elif k == "prog":
                    d, tot, x = m[1], m[2], m[3]
                    self.pbar["value"] = 100 * d / tot if tot else 0
                    self.plabel.configure(text=x[:40])
                elif k == "manual":
                    info, ev, box = m[1], m[2], m[3]
                    box["ok"] = self.manual_dialog(info)
                    ev.set()
                else:
                    self.busy = False
                    self.cancel_btn.configure(state="disabled")
                    self.pbar["value"] = 0; self.plabel.configure(text="")
                    if k == "cancelled":
                        self.log_line(T("cancelled"), "err")
                    elif k == "error":
                        self.log_line(T("error_generic", err=str(m[1])), "err")
                        self.log_line(m[2], "err")
                        common.append_log("crash.log", f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n{m[2]}")
                        if isinstance(m[1], PermissionError):
                            messagebox.showerror(APP_NAME, T("perm_help"))
                    else:
                        if m[3]:
                            m[3](m[1])
        except queue.Empty:
            pass
        self.after(100, self.pump)

    def manual_dialog(self, info):
        """Modal helper for manual Wwise mode. Returns the Wwise project folder (str) or '' if cancelled."""
        d = tk.Toplevel(self)
        d.title(APP_NAME); d.configure(bg=BG); d.transient(self); d.geometry("760x520"); d.grab_set()
        res = {"v": ""}
        ttk.Label(d, text=T("manual_title", count=info["count"]), style="H1.TLabel").pack(anchor="w", padx=18, pady=(14, 4))
        ttk.Label(d, text=T("manual_steps", **info), wraplength=720, justify="left").pack(anchor="w", padx=18)
        b = ttk.Frame(d); b.pack(anchor="w", padx=18, pady=8)
        ttk.Button(b, text=T("open_src"), command=lambda: open_path(info["src"])).pack(side="left")
        ttk.Label(d, text=T("manual_proj"), wraplength=720, justify="left").pack(anchor="w", padx=18, pady=(10, 2))
        var = tk.StringVar(value=self.cfg.get("wwise_proj", ""))
        f = ttk.Frame(d); f.pack(fill="x", padx=18)
        ttk.Entry(f, textvariable=var).pack(side="left", fill="x", expand=True)
        ttk.Button(f, text=T("browse"), command=lambda: var.set(filedialog.askdirectory() or var.get())).pack(side="left", padx=6)
        def ok():
            res["v"] = var.get().strip() or info["out"]
            self.cfg["wwise_proj"] = var.get().strip(); self.save_cfg(); d.destroy()
        bt = ttk.Frame(d); bt.pack(side="bottom", fill="x", padx=18, pady=14)
        ttk.Button(bt, text=T("manual_continue"), style="Accent.TButton", command=ok).pack(side="right")
        ttk.Button(bt, text=T("cancel"), command=d.destroy).pack(side="right", padx=8)
        self.wait_window(d)
        return res["v"]

    # ================================================================== pages
    def page_start(self, p):
        r = self.start_lang = ttk.Frame(p)
        ttk.Label(r, text=T("language") + ":").pack(side="left", padx=(6, 0))
        names = i18n.names()
        cb = ttk.Combobox(r, state="readonly", width=28, values=[n for _c, n in names])
        cb.set(dict(names).get(i18n.current(), "English"))
        cb.pack(side="left", padx=8, pady=3)
        def chg(_e):
            code = names[cb.current()][0]
            i18n.set_lang(code); self.cfg["lang"] = code; self.save_cfg(); self.build_ui(); self.repaint()
        cb.bind("<<ComboboxSelected>>", chg)
        df = self.start_data = ttk.Frame(p, padding=3)
        ttk.Button(df, text=T("change"), command=lambda: self.change_data(filedialog.askdirectory(title=T("data_folder")))).pack(side="left")
        ttk.Button(df, text=T("use_tool_folder"), command=lambda: self.change_data(str(common.tool_folder_data()))).pack(side="left", padx=4)
        ttk.Button(df, text=T("use_default"), command=lambda: self.change_data(str(common.default_data_root()))).pack(side="left")
        ttk.Button(df, text=T("open_workspace"), command=lambda: open_path(data_root())).pack(side="left", padx=4)
        def go():
            self.done.add("start"); self.goto("tools")
        self.start_next = ttk.Button(p, text=T("next"), style="Accent.TButton", command=go)
        p.bind("<Configure>", lambda _e: self.draw_start())
        self.draw_start()

    def draw_start(self):
        c = self.body
        if self.page != "start" or not isinstance(c, tk.Canvas) or not c.winfo_exists():
            return
        self.update_idletasks()
        c.delete("all")
        self.paint_bg(c)
        W_, H_ = max(c.winfo_width(), 700), max(c.winfo_height(), 360)
        fam = self.f_norm[0]
        def text(x, y, s, fill=FG, font=self.f_norm, **kw):
            c.create_text(x + 1, y + 1, text=s, fill="#000000", font=font, anchor="nw", **kw)      # shadow
            return c.bbox(c.create_text(x, y, text=s, fill=fill, font=font, anchor="nw", **kw))[3]
        y = text(22, 6, T("start_title"), ACC, self.f_h1)
        y = text(22, y + 2, T("start_text"), "#d8dbe2", (fam, 9), width=W_ - 44)
        c.create_window(16, y + 6, window=self.start_lang, anchor="nw")
        y = text(22, y + 6 + self.start_lang.winfo_reqheight() + 6, T("which_game"), FG, self.f_big)
        size = max(96, min(260, (W_ - 100) // 3, H_ - y - 130))
        top = y + 8
        for k, g in enumerate(("origins", "city", "knight")):
            x = 25 + k * (size + 18)
            sel = bool(self.proj and self.proj.game == g)
            tag = "card_" + g
            im = art.cover(g, size)
            if im:
                c.create_image(x, top, image=im, anchor="nw", tags=tag)
            else:
                c.create_rectangle(x, top, x + size, top + size, fill=PANEL, outline="", tags=tag)
                c.create_text(x + size / 2, top + size / 2, text=T("game_" + g), fill=FG, width=size - 10, tags=tag)
            frame = c.create_rectangle(x - 2, top - 2, x + size + 1, top + size + 1, width=3,
                                       outline=ACC if sel else "#4a5060", tags=tag)
            c.create_rectangle(x - 3, top + size + 3, x + size + 3, top + size + 23, fill=PANEL, outline="", tags=tag)
            c.create_text(x + size / 2, top + size + 13, text="Wwise " + GAMES[g]["wwise"]["ver"], fill=ACC, font=(fam, 9, "bold"), tags=tag)
            c.tag_bind(tag, "<Button-1>", lambda _e, g=g: self.after_idle(self.pick_game, g))
            c.tag_bind(tag, "<Enter>", lambda _e, f=frame: (c.itemconfigure(f, outline=ACC), c.configure(cursor="hand2")))
            c.tag_bind(tag, "<Leave>", lambda _e, f=frame, s=sel: (c.itemconfigure(f, outline=ACC if s else "#4a5060"), c.configure(cursor="")))
        y = text(22, top + size + 30, T("data_folder") + ":  " + str(data_root()), "#d8dbe2", (fam, 9))
        c.create_window(19, y + 4, window=self.start_data, anchor="nw")
        if self.proj:
            c.create_window(W_ - 20, H_ - 6, window=self.start_next, anchor="se")

    def change_data(self, new):
        if not new or self.busy:
            return
        old = data_root()
        if Path(new).resolve() == old.resolve():
            return
        bad = common.check_data_target(new, old)
        if bad:
            messagebox.showerror(APP_NAME, T("data_not_writable", path=new)); return
        copy = False
        if common.has_data(old):
            ans = messagebox.askyesnocancel(APP_NAME, T("data_move_ask", new=new))
            if ans is None:
                return
            copy = ans
        def apply(_r=None):
            common.set_data_root(new)
            self.cfg_path = data_root() / "config.json"
            self.save_cfg()
            g = self.cfg.get("game")
            self.proj = projmod.Project(g) if g in GAMES else None
            self.done = {"start", "scan"} if (self.proj and self.proj.wems) else set()
            self.build_ui()
            self.log_line(T("data_changed", path=new, old=str(old)), "ok")
        if copy:
            self.run_job(lambda ctx: common.copy_data(old, new, ctx), apply)
        else:
            apply()

    def pick_game(self, g):
        self.set_game(g)
        self.done.add("start")
        self.goto("tools")

    # ---------------------------------------------------------------- tools
    def need(self):
        return GAMES[self.proj.game]["wwise"]

    def wwise_path(self):
        """Per-game choice; an old shared setting is reused only when its version fits this game."""
        want = self.need()["ver"]
        own = self.cfg.get("wwise_" + self.proj.game, "")
        shared = self.cfg.get("wwise", "")
        if not own and shared and tools.wwise_matches(shared, want) is not False:
            own = shared
        return tools.find_wwise(own, want)

    def confirm_wwise(self, w) -> bool:
        need = self.need()["ver"]
        if not w or tools.wwise_matches(w, need) is not False:
            return True
        found = ".".join(str(x) for x in tools._wver(w))
        return messagebox.askyesno(APP_NAME, T("wwise_mismatch", need=need, found=found) + "\n\n" + T("continue_anyway"))

    def wwise_requirement(self, p):
        n = self.need()
        f = ttk.Frame(p); f.pack(fill="x", pady=(0, 8))
        top = ttk.Frame(f); top.pack(fill="x")
        ttk.Button(top, text=T("wwise_get", ver=n["ver"]), command=lambda: webbrowser.open(n["url"])).pack(side="right")
        ttk.Label(top, text=T("wwise_required", **n), font=self.f_big, foreground=ACC, wraplength=560, justify="left").pack(side="left")
        ttk.Label(f, text=T("wwise_mirror_note"), style="Muted.TLabel", wraplength=780, justify="left").pack(anchor="w")
        banks = sorted({x["bank"] for x in self.proj.wads if x.get("bank")})
        if banks:
            msg = T("bank_detected", bank=", ".join(map(str, banks)))
            differs = banks != [n["bank"]]
            if differs:
                msg += " " + T("bank_differs", bank=n["bank"])
            ttk.Label(f, text=msg, foreground=BAD if differs else OK, wraplength=780, justify="left").pack(anchor="w")
        w = self.wwise_path()
        if w and tools.wwise_matches(w, n["ver"]) is False:
            found = ".".join(str(x) for x in tools._wver(w))
            ttk.Label(f, text=T("wwise_mismatch", need=n["ver"], found=found), foreground=BAD, wraplength=780, justify="left").pack(anchor="w")

    def page_tools(self, p):
        self.head(p, T("tools_title"), T("tools_text"))
        st = self.proj.settings
        self.wwise_requirement(p)
        grid = ttk.Frame(p); grid.pack(fill="x")
        self.tool_rows = {}
        def row(i, key, label, finder, extra=None):
            ttk.Label(grid, text=label, font=self.f_big).grid(row=i, column=0, sticky="w", pady=7)
            s = ttk.Label(grid, text="", width=28); s.grid(row=i, column=1, sticky="w", padx=10)
            self.tool_rows[key] = (s, finder)
            col = 2
            for txt, cmd in (extra or []) + [(T("browse"), lambda k=key: self.browse_tool(k))]:
                ttk.Button(grid, text=txt, command=cmd).grid(row=i, column=col, padx=3); col += 1
        row(0, "vgm", T("tool_vgm"), lambda: tools.find_vgmstream(self.cfg.get("vgm", "")), [(T("install"), self.install_vgm)])
        row(1, "wwise", T("tool_wwise"), self.wwise_path, [(T("test_wwise"), self.test_wwise)])
        row(2, "ffmpeg", T("tool_ffmpeg"), lambda: tools.find_ffmpeg(self.cfg.get("ffmpeg", "")))
        ttk.Label(grid, text=T("wwise_mode"), font=self.f_big).grid(row=3, column=0, sticky="w", pady=7)
        self.mode_var = tk.StringVar(value=self.cfg.get("mode", "auto"))
        mf = ttk.Frame(grid); mf.grid(row=3, column=1, columnspan=3, sticky="w", padx=10)
        for v in ("auto", "manual"):
            ttk.Radiobutton(mf, text=T("mode_" + v), value=v, variable=self.mode_var, command=self.save_mode).pack(side="left", padx=(0, 12))
        wc = self.wwise_path()
        if wc and tools.is_legacy(wc):                      # Wwise < 2019.2: WwiseCLI.exe cannot create a project by itself
            ttk.Label(grid, text=T("tool_wwise_proj"), font=self.f_big).grid(row=4, column=0, sticky="w", pady=7)
            self.wproj_var = tk.StringVar(value=self.cfg.get("wwise_wproj_" + self.proj.game, ""))
            ttk.Entry(grid, textvariable=self.wproj_var, width=34).grid(row=4, column=1, sticky="w", padx=10)
            ttk.Button(grid, text=T("browse"), command=self.pick_wproj).grid(row=4, column=2, padx=3)
            ttk.Label(p, text=T("wwise_legacy_note"), style="Muted.TLabel", wraplength=780, justify="left").pack(anchor="w")
        ttk.Separator(p).pack(fill="x", pady=14)
        self.hash_var = tk.StringVar(value=st.get("hashlist", ""))
        self.game_var = tk.StringVar(value=st.get("game_dir", ""))
        for lbl, var, kind in ((T("hashlist"), self.hash_var, "file"), (T("game_folder"), self.game_var, "dir")):
            f = ttk.Frame(p); f.pack(fill="x", pady=4)
            ttk.Label(f, text=lbl, width=24, font=self.f_big).pack(side="left")
            ttk.Entry(f, textvariable=var).pack(side="left", fill="x", expand=True, padx=8)
            ttk.Button(f, text=T("browse"), command=lambda v=var, k=kind: self.pick(v, k)).pack(side="left")
            if kind == "dir":
                ttk.Button(f, text=T("autodetect"), command=self.autodetect).pack(side="left", padx=4)
        ttk.Label(p, text=T("hashlist_hint"), style="Muted.TLabel", wraplength=780, justify="left").pack(anchor="w", pady=(2, 0))
        self.refresh_tools()
        self.nav(p, "scan", "tools")

    def refresh_tools(self):
        for k, (lab, finder) in self.tool_rows.items():
            try:
                path = finder()
            except Exception:
                path = None
            lab.configure(text=("✔ …" + path[-30:] if len(path) > 31 else "✔ " + path) if path else ("✘ " + (T("optional") if k == "ffmpeg" else T("missing"))),
                          foreground=OK if path else (MUTED if k == "ffmpeg" else BAD))

    def pick_wproj(self):
        f = filedialog.askopenfilename(title=T("wwise_pick_project"), filetypes=[("Wwise project", "*.wproj"), ("*", "*.*")])
        if f:
            self.cfg["wwise_wproj_" + self.proj.game] = f; self.save_cfg(); self.wproj_var.set(f)

    def ensure_wproj(self, wc):
        """Older Wwise (WwiseCLI.exe) needs a project made in Wwise once. '' = not needed, None = user cancelled."""
        if not tools.is_legacy(wc):
            return ""
        cur = self.cfg.get("wwise_wproj_" + self.proj.game, "")
        if cur and os.path.isfile(cur):
            return cur
        messagebox.showinfo(APP_NAME, T("wwise_need_project"))
        f = filedialog.askopenfilename(title=T("wwise_pick_project"), filetypes=[("Wwise project", "*.wproj"), ("*", "*.*")])
        if not f:
            return None
        self.cfg["wwise_wproj_" + self.proj.game] = f; self.save_cfg()
        return f

    def save_mode(self):
        self.cfg["mode"] = self.mode_var.get(); self.save_cfg()

    def browse_tool(self, key):
        f = filedialog.askopenfilename(title=T("browse"))
        if f and key == "wwise":
            r = tools.resolve_wwise(f)
            if not r:
                messagebox.showwarning(APP_NAME, T("wwise_pick_console")); return
            f = r
        if f:
            self.cfg["wwise_" + self.proj.game if key == "wwise" else key] = f
            self.save_cfg(); self.goto("tools")

    def pick(self, var, kind):
        v = filedialog.askopenfilename() if kind == "file" else filedialog.askdirectory()
        if v:
            var.set(v)
            self.proj.settings["hashlist" if kind == "file" else "game_dir"] = v
            self.proj.save_settings()

    def autodetect(self):
        found = projmod.detect_game_dirs(self.proj.game)
        if found:
            self.game_var.set(found[0]); self.proj.settings["game_dir"] = found[0]; self.proj.save_settings()
            self.log_line(T("found_game", path=found[0]), "ok")
        else:
            messagebox.showinfo(APP_NAME, T("game_not_found"))

    def install_vgm(self):
        self.run_job(lambda ctx: tools.install_vgmstream(ctx), lambda r: (self.refresh_tools(), self.log_line(T("installed_ok") if r else T("install_fail"), "ok" if r else "err")))

    def test_wwise(self):
        w = self.wwise_path()
        if not w:
            messagebox.showwarning(APP_NAME, T("wwise_required", **self.need()) + "\n\n" + T("wwise_missing_help")); return
        if not self.confirm_wwise(w):
            return
        wproj = self.ensure_wproj(w)
        if wproj is None:
            return
        def done(r):
            self.log_line((T("wwise_test_ok") if r[0] else T("wwise_test_fail")) + " " + r[1], "ok" if r[0] else "err")
        self.run_job(lambda ctx: wwise.self_test(w, self.proj.work_dir, ctx, wproj or None), done)

    # ---------------------------------------------------------------- scan
    def page_scan(self, p):
        self.head(p, T("scan_title"), T("scan_text"))
        bar = ttk.Frame(p); bar.pack(fill="x")
        ttk.Button(bar, text=T("find_wads"), command=self.find_wads).pack(side="left")
        ttk.Button(bar, text=T("add_wads"), command=self.add_wads).pack(side="left", padx=6)
        self.wad_tree = ttk.Treeview(p, columns=("on", "name", "size", "path"), show="headings", height=11, selectmode="browse")
        for c, w, h in (("on", 40, ""), ("name", 200, T("col_name")), ("size", 90, T("col_size")), ("path", 520, T("col_path"))):
            self.wad_tree.heading(c, text=h); self.wad_tree.column(c, width=w, anchor="w")
        self.wad_tree.pack(fill="both", expand=True, pady=8)
        self.wad_tree.bind("<Button-1>", self.toggle_wad)
        for wp in self.proj.settings.get("wads", []):
            self.add_wad_row(wp, True)
        ttk.Label(p, text=T("index_status", n=len(self.proj.wems)), style="Muted.TLabel").pack(anchor="w")
        f = ttk.Frame(p); f.pack(fill="x", pady=8)
        ttk.Button(f, text=T("scan_btn"), style="Accent.TButton", command=self.do_scan).pack(side="left")
        if self.proj.wems:
            self.nav(p, "find", "scan")

    def add_wad_row(self, path, on):
        if any(self.wad_tree.set(i, "path") == path for i in self.wad_tree.get_children()):
            return
        try:
            sz = f"{os.path.getsize(path) / 1048576:.0f} MB"
        except OSError:
            sz = "?"
        self.wad_tree.insert("", "end", values=("☑" if on else "☐", Path(path).name, sz, path))

    def toggle_wad(self, e):
        if self.wad_tree.identify_column(e.x) == "#1":
            i = self.wad_tree.identify_row(e.y)
            if i:
                self.wad_tree.set(i, "on", "☐" if self.wad_tree.set(i, "on") == "☑" else "☑")

    def find_wads(self):
        d = self.game_var.get() if hasattr(self, "game_var") else self.proj.settings.get("game_dir", "")
        d = d or self.proj.settings.get("game_dir", "")
        if not d or not os.path.isdir(d):
            messagebox.showinfo(APP_NAME, T("need_game_folder")); self.goto("tools"); return
        def done(res):
            for w in res:
                self.add_wad_row(w, True)
            self.log_line(T("wads_found", n=len(res)), "ok")
        self.run_job(lambda ctx: projmod.find_wads(d), done)

    def add_wads(self):
        for f in filedialog.askopenfilenames(filetypes=[("WAD", "*.wad"), ("*", "*.*")]):
            self.add_wad_row(f, True)

    def do_scan(self):
        paths = [self.wad_tree.set(i, "path") for i in self.wad_tree.get_children() if self.wad_tree.set(i, "on") == "☑"]
        if not paths:
            messagebox.showinfo(APP_NAME, T("no_wads_selected")); return
        self.run_job(lambda ctx: projmod.build_index(self.proj, paths, ctx),
                     lambda n: (self.done.add("scan"), self.goto("find")))

    # ---------------------------------------------------------------- find / export
    def page_find(self, p):
        self.head(p, T("find_title"), T("find_text"))
        f = ttk.Frame(p); f.pack(fill="x")
        self.filter_var = tk.StringVar()
        e = ttk.Entry(f, textvariable=self.filter_var, font=self.f_big); e.pack(side="left", fill="x", expand=True)
        e.bind("<KeyRelease>", lambda _e: self.after(200, self.refresh_find))
        self.count_lbl = ttk.Label(f, text="", style="Muted.TLabel"); self.count_lbl.pack(side="left", padx=10)
        cols = (("name", 330, T("col_name")), ("wad", 110, "WAD"), ("dur", 70, T("col_dur")), ("fmt", 100, "Hz / ch"), ("kb", 80, "KB"))
        self.tree = ttk.Treeview(p, columns=[c[0] for c in cols], show="headings", selectmode="extended", height=12)
        for c, w, h in cols:
            self.tree.heading(c, text=h); self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, pady=8)
        b = ttk.Frame(p); b.pack(fill="x")
        ttk.Button(b, text=T("export_sel"), style="Accent.TButton", command=lambda: self.export(False)).pack(side="left")
        ttk.Button(b, text=T("export_all"), command=lambda: self.export(True)).pack(side="left", padx=6)
        ttk.Button(b, text=T("preview"), command=self.preview).pack(side="left")
        ttk.Button(b, text=T("revert_sel"), command=self.revert_selected).pack(side="left", padx=6)
        ttk.Button(b, text=T("open_edit"), command=lambda: open_path(self.proj.edit_dir)).pack(side="right")
        self.refresh_find()
        self.nav(p, "import", "find")

    def matches(self):
        return list(self.proj.search(self.filter_var.get()))

    def refresh_find(self):
        if not self.tree.winfo_exists():
            return
        res = self.matches()
        self.tree.delete(*self.tree.get_children())
        for w in res[:3000]:
            self.tree.insert("", "end", iid=w.name, values=(w.name, Path(self.proj.wads[w.wad]["path"]).name,
                             f"{w.dur:.1f}s" if w.dur else "", f"{w.rate}/{w.ch}", f"{w.size / 1024:.1f}"))
        self.count_lbl.configure(text=T("n_results", n=len(res)) + (T("showing_first", n=3000) if len(res) > 3000 else ""))

    def export(self, everything):
        names = [w.name for w in self.matches()] if everything else list(self.tree.selection())
        if not names:
            messagebox.showinfo(APP_NAME, T("select_first")); return
        if everything and len(names) > 500 and not messagebox.askyesno(APP_NAME, T("confirm_many", n=len(names))):
            return
        vgm = tools.find_vgmstream(self.cfg.get("vgm", ""))
        if not vgm:
            messagebox.showwarning(APP_NAME, T("vgm_missing_help")); self.goto("tools"); return
        self.run_job(lambda ctx: self._export(names, vgm, ctx), lambda n: (self.log_line(T("export_done", n=n, path=self.proj.edit_dir), "ok"), open_path(self.proj.edit_dir)))

    def _export(self, names, vgm, ctx):
        pr = self.proj
        man_p = pr.edit_dir / "_export_manifest.json"
        try:
            man = json.loads(man_p.read_text("utf-8"))
        except Exception:
            man = {}
        cache = pr.work_dir / "wem_cache"; cache.mkdir(exist_ok=True)
        (pr.edit_dir / "_README.txt").write_text(T("readme_edit"), "utf-8")
        done = [0]
        def one(n):
            ctx.check()
            w = pr.by_name[n]
            dst = pr.edit_dir / f"{n}.wav"
            if dst.exists() and man.get(n) and importer._fingerprint(dst) != man[n]:
                return 0                                # user already edited it: never overwrite
            wp = cache / f"{n}.wem"
            wp.write_bytes(pr.read_wem(w))
            tools.wem_to_wav(vgm, wp, dst)
            wp.unlink(missing_ok=True)
            man[n] = importer._fingerprint(dst)
            done[0] += 1
            ctx.progress(done[0], len(names), n)
            return 1
        with ThreadPoolExecutor(max_workers=min(6, os.cpu_count() or 2)) as ex:
            res = []
            for r in ex.map(lambda n: self._safe(one, n, ctx), names):
                res.append(r)
        man_p.write_text(json.dumps(man), "utf-8")
        return sum(res)

    def _safe(self, fn, n, ctx):
        try:
            return fn(n)
        except Cancelled:
            raise
        except Exception as ex:
            ctx.log("log_export_fail", name=n, err=str(ex)[:120])
            return 0

    def revert_selected(self):
        names = list(self.tree.selection())
        if not names:
            messagebox.showinfo(APP_NAME, T("select_first")); return
        if not messagebox.askyesno(APP_NAME, T("confirm_revert", n=len(names))):
            return
        self.run_job(lambda ctx: builder.revert(self.proj, names, ctx),
                     lambda r: self.log_line(T("revert_done", n=r[0], m=r[1]), "ok"))

    def preview(self):
        sel = self.tree.selection()
        vgm = tools.find_vgmstream(self.cfg.get("vgm", ""))
        if not sel or not vgm:
            messagebox.showinfo(APP_NAME, T("select_first") if not sel else T("vgm_missing_help")); return
        w = self.proj.by_name[sel[0]]
        tmp = self.proj.work_dir / "preview"; tmp.mkdir(exist_ok=True)
        (tmp / "p.wem").write_bytes(self.proj.read_wem(w))
        try:
            tools.wem_to_wav(vgm, tmp / "p.wem", tmp / "p.wav")
            if os.name == "nt":
                import winsound
                winsound.PlaySound(str(tmp / "p.wav"), winsound.SND_FILENAME | winsound.SND_ASYNC)
            else:
                open_path(tmp / "p.wav")
        except Exception as ex:
            self.log_line(str(ex), "err")

    # ---------------------------------------------------------------- import
    def page_import(self, p):
        self.head(p, T("import_title"), T("import_text"))
        b = ttk.Frame(p); b.pack(fill="x")
        ttk.Button(b, text=T("open_edit"), command=lambda: open_path(self.proj.edit_dir)).pack(side="left")
        ttk.Button(b, text=T("open_my"), command=lambda: open_path(self.proj.my_dir)).pack(side="left", padx=6)
        ttk.Button(b, text=T("refresh"), command=self.refresh_import).pack(side="left")
        self.trim_var = tk.BooleanVar(value=bool(self.cfg.get("trim", False)))
        ttk.Checkbutton(b, text=T("auto_trim"), variable=self.trim_var, command=lambda: (self.cfg.update(trim=self.trim_var.get()), self.save_cfg())).pack(side="right")
        self.loud_var = tk.BooleanVar(value=bool(self.cfg.get("loudness", True)))
        ttk.Checkbutton(b, text=T("match_loudness"), variable=self.loud_var, command=lambda: (self.cfg.update(loudness=self.loud_var.get()), self.save_cfg())).pack(side="right", padx=12)
        cols = (("file", 330, T("col_file")), ("status", 120, T("col_status")), ("info", 330, T("col_info")))
        self.itree = ttk.Treeview(p, columns=[c[0] for c in cols], show="headings", height=12)
        for c, w, h in cols:
            self.itree.heading(c, text=h); self.itree.column(c, width=w, anchor="w")
        self.itree.tag_configure("ok", foreground=OK); self.itree.tag_configure("bad", foreground=BAD); self.itree.tag_configure("unk", foreground="#ffb347")
        self.itree.pack(fill="both", expand=True, pady=8)
        row = ttk.Frame(p); row.pack(anchor="w")
        ttk.Button(row, text=T("start_import"), style="Accent.TButton", command=self.do_import).pack(side="left")
        ttk.Button(row, text=T("ab_btn"), command=self.ab_preview).pack(side="left", padx=8)
        self.refresh_import()
        self.nav(p, "build", "import")

    def ab_preview(self):
        """Play the ORIGINAL, then YOUR converted version (decoded from the real finished .wem)."""
        sel = self.itree.selection()
        name = sel[0] if sel else ""
        if name not in self.proj.by_name:
            messagebox.showinfo(APP_NAME, T("select_first")); return
        ready = self.proj.ready_dir / f"{name}.wem"
        vgm = tools.find_vgmstream(self.cfg.get("vgm", ""))
        if not ready.exists():
            messagebox.showinfo(APP_NAME, T("ab_need_ready")); return
        if not vgm:
            messagebox.showwarning(APP_NAME, T("vgm_missing_help")); return
        rec = self.proj.by_name[name]
        d = self.proj.work_dir / "ab"; d.mkdir(parents=True, exist_ok=True)
        def work():
            try:
                (d / "o.wem").write_bytes(self.proj.read_wem(rec))
                shutil.copy(ready, d / "m.wem")
                tools.wem_to_wav(vgm, d / "o.wem", d / "o.wav")
                tools.wem_to_wav(vgm, d / "m.wem", d / "m.wav")
                self.q.put(("log", "log_ab", dict(name=name)))
                if os.name == "nt":
                    import winsound
                    winsound.PlaySound(str(d / "o.wav"), winsound.SND_FILENAME)
                    time.sleep(0.6)
                    winsound.PlaySound(str(d / "m.wav"), winsound.SND_FILENAME)
                else:
                    open_path(d / "o.wav"); time.sleep(3); open_path(d / "m.wav")
            except Exception as ex:
                self.q.put(("log", "error_generic", dict(err=str(ex)[:200])))
        threading.Thread(target=work, daemon=True).start()

    def refresh_import(self):
        self.matched, unknown = importer.scan_sources(self.proj)
        self.itree.delete(*self.itree.get_children())
        for n, f in self.matched.items():
            self.itree.insert("", "end", iid=n, values=(f.name, T("st_ready_to"), ""))
        for f, sug in unknown:
            self.itree.insert("", "end", values=(f.name, T("st_unknown"), T("did_you_mean", s=", ".join(sug)) if sug else T("rename_hint")), tags=("unk",))
        self.log_line(T("import_found", n=len(self.matched), u=len(unknown)))

    def do_import(self):
        if not self.matched:
            messagebox.showinfo(APP_NAME, T("nothing_to_import")); return
        mode = self.cfg.get("mode", "auto")
        w = self.wwise_path()
        if mode == "auto" and not w:
            if messagebox.askyesno(APP_NAME, T("wwise_required", **self.need()) + "\n\n" + T("wwise_missing_switch")):
                self.cfg["mode"] = "manual"; self.save_cfg(); mode = "manual"
            else:
                return
        if mode == "auto" and not self.confirm_wwise(w):
            return
        wproj = self.ensure_wproj(w) if (mode == "auto" and w) else ""
        if wproj is None:
            return
        opts = dict(mode=mode, wwise=w, wproj=wproj, ffmpeg=self.cfg.get("ffmpeg", ""), trim=self.trim_var.get(),
                    loudness=self.loud_var.get(), vgm=self.cfg.get("vgm", ""))
        def done(items):
            self.itree.delete(*self.itree.get_children())
            ok = 0
            for it in items:
                good = it.status == "ok"; ok += good
                info = (T("fits_as", cfg=it.cfg, a=it.final_size, b=it.rec.size) if good else T(it.msg, **it.msg_kw))
                if good and it.msg:
                    info += "  " + T(it.msg, **it.msg_kw)
                self.itree.insert("", "end", iid=it.name, values=(it.src.name, "✔" if good else "✘", info), tags=("ok" if good else "bad",))
            self.log_line(T("import_summary", ok=ok, bad=len(items) - ok), "ok" if ok else "err")
            if ok:
                self.done.add("import")
        self.run_job(lambda ctx: importer.run_import(self.proj, dict(self.matched), opts, ctx), done)

    # ---------------------------------------------------------------- build
    def page_build(self, p):
        self.head(p, T("build_title"), T("build_text"))
        mods = builder.collect_mods(self.proj)
        ttk.Label(p, text=T("ready_count", n=len(mods)), font=self.f_big).pack(anchor="w")
        f = ttk.Frame(p); f.pack(anchor="w", pady=8)
        ttk.Label(f, text=T("mod_name") + ":").pack(side="left")
        self.mod_var = tk.StringVar(value=self.proj.settings.get("mod_name", "MyAudioMod"))
        ttk.Entry(f, textvariable=self.mod_var, width=30).pack(side="left", padx=8)
        self.bmode = tk.StringVar(value="copy")
        modes = ["copy", "inplace"] + (["dlc"] if self.proj.game == "knight" else [])
        for m in modes:
            ttk.Radiobutton(p, text=T("bmode_" + m), value=m, variable=self.bmode).pack(anchor="w", pady=2)
        b = ttk.Frame(p); b.pack(anchor="w", pady=12)
        ttk.Button(b, text=T("build_btn"), style="Accent.TButton", command=self.do_build).pack(side="left")
        ttk.Button(b, text=T("restore_btn"), command=self.do_restore).pack(side="left", padx=8)
        ttk.Button(b, text=T("open_output"), command=lambda: open_path(self.proj.output_dir)).pack(side="left")
        ttk.Button(b, text=T("clear_ready"), command=self.clear_ready).pack(side="left", padx=8)
        b2 = ttk.Frame(p); b2.pack(anchor="w")
        ttk.Button(b2, text=T("pack_export"), command=self.pack_export).pack(side="left")
        ttk.Button(b2, text=T("pack_import"), command=self.pack_import).pack(side="left", padx=8)
        self.nav(p, "cutscene", "build")

    def pack_export(self):
        name = safe_name(self.mod_var.get() or "MyAudioMod")
        f = filedialog.asksaveasfilename(defaultextension=".aaspack", initialfile=name + ".aaspack", filetypes=[("Arkham Audio pack", "*.aaspack")])
        if f:
            self.run_job(lambda ctx: pack.export_pack(self.proj, Path(f), name, ctx),
                         lambda n: self.log_line(T("pack_exported", n=n, path=f), "ok"))

    def pack_import(self):
        f = filedialog.askopenfilename(filetypes=[("Arkham Audio pack", "*.aaspack"), ("*", "*.*")])
        if not f:
            return
        def job(ctx):
            try:
                return pack.import_pack(self.proj, Path(f), ctx)
            except pack.PackError as ex:
                msg = str(ex)
                return msg
        def done(r):
            if isinstance(r, str):
                messagebox.showwarning(APP_NAME, T("pack_need_scan") if r == "need_scan" else T("pack_wrong_game", game=r.split(":", 1)[-1]))
            else:
                self.log_line(T("pack_imported", ok=r[0], bad=r[1], mod=r[2]), "ok" if r[0] else "err")
                self.goto("build")
        self.run_job(job, done)

    def do_build(self):
        issues = self.check_guard(force=True)
        if issues and not messagebox.askyesno(APP_NAME, T("guard_warn", list="\n".join(f"{n}: {T('guard_why_' + w)}" for n, w in issues))):
            return
        mode = self.bmode.get()
        name = safe_name(self.mod_var.get() or "MyAudioMod")
        self.proj.settings["mod_name"] = name; self.proj.save_settings()
        if mode == "inplace" and not messagebox.askyesno(APP_NAME, T("confirm_inplace")):
            return
        if mode == "dlc" and not self.proj.settings.get("game_dir"):
            messagebox.showinfo(APP_NAME, T("need_game_folder")); return
        def done(r):
            self.done.add("build")
            self.log_line(T("build_finished", ok=r["ok"], bad=r["bad"]), "ok")
            if r["files"]:
                open_path(Path(r["files"][0]).parent)
        self.run_job(lambda ctx: builder.build(self.proj, mode, name, ctx, self.proj.settings.get("game_dir", ""),
                                                          tools.find_vgmstream(self.cfg.get("vgm", "")) or ""), done)

    def do_restore(self):
        if messagebox.askyesno(APP_NAME, T("confirm_restore")):
            self.run_job(lambda ctx: builder.restore(self.proj, ctx))

    def clear_ready(self):
        if messagebox.askyesno(APP_NAME, T("confirm_clear")):
            for f in self.proj.ready_dir.glob("*.wem"):
                f.unlink()
            self.goto("build")

    # ---------------------------------------------------------------- cutscene
    def page_cutscene(self, p):
        self.head(p, T("cut_title"), T("cut_text"))
        b = ttk.Frame(p); b.pack(anchor="w", pady=6)
        ttk.Button(b, text=T("open_ak_in"), command=lambda: open_path(self.proj.dir / "akbank_in")).pack(side="left")
        ttk.Button(b, text=T("open_ak_out"), command=lambda: open_path(self.proj.dir / "akbank_out")).pack(side="left", padx=6)
        ttk.Button(p, text=T("patch_ak"), style="Accent.TButton", command=lambda: self.run_job(
            lambda ctx: akbank.patch_akbanks(self.proj, self.proj.dir / "akbank_in", self.proj.dir / "akbank_out", ctx),
            lambda r: self.log_line(T("ak_result", files=r["files"], n=r["patched"]), "ok"))).pack(anchor="w", pady=10)
        self.nav(p, "help", "cutscene", T("finish"))

    # ---------------------------------------------------------------- mod launcher
    def page_mods(self, p):
        game = self.proj.game
        self.head(p, T("mods_title"), T("mods_text"))
        ttk.Label(p, text=T("mods_lib", path=str(launcher.library_root(game))), style="Muted.TLabel", wraplength=800).pack(anchor="w")
        bar = ttk.Frame(p); bar.pack(anchor="w", pady=8)
        for txt, cmd in ((T("mods_add_folder"), self.mod_add_folder), (T("mods_add_zip"), self.mod_add_zip),
                         (T("mods_import_built"), self.mod_import_built), (T("mods_open"), lambda: open_path(launcher.library_root(game))),
                         (T("refresh"), self.refresh_mods)):
            ttk.Button(bar, text=txt, command=cmd).pack(side="left", padx=(0, 6))
        bar2 = ttk.Frame(p); bar2.pack(anchor="w", pady=(0, 4))
        ttk.Button(bar2, text=T("mods_export_patch"), command=self.mod_export_patch).pack(side="left", padx=(0, 6))
        ttk.Button(bar2, text=T("mods_import_patch"), command=self.mod_import_patch).pack(side="left")
        self.mod_active_lbl = ttk.Label(p, text="", font=self.f_big); self.mod_active_lbl.pack(anchor="w", pady=(4, 6))
        act = ttk.Frame(p); act.pack(anchor="w", pady=(0, 6))
        ttk.Button(act, text=T("mod_install"), style="Accent.TButton", command=lambda: self.mod_install(False)).pack(side="left")
        ttk.Button(act, text=T("mod_play"), style="Accent.TButton", command=lambda: self.mod_install(True)).pack(side="left", padx=8)
        ttk.Button(act, text=T("mod_uninstall"), command=self.mod_uninstall).pack(side="left")
        ttk.Button(act, text=T("mod_delete"), command=self.mod_delete).pack(side="left", padx=8)
        ttk.Label(p, text=T({"knight": "mods_method_dlc", "origins": "mods_method_origins"}.get(game, "mods_method_replace")),
                  style="Muted.TLabel", wraplength=800, justify="left").pack(anchor="w", pady=(0, 4))
        self.dlc_var = tk.BooleanVar(value=False)
        if game == "origins":
            ttk.Checkbutton(p, text=T("mods_origins_dlc"), variable=self.dlc_var).pack(anchor="w", pady=(0, 4))
        cols = (("name", 330, T("col_mod")), ("wads", 70, "WAD"), ("size", 90, T("col_size")), ("status", 230, T("col_status")))
        self.mtree = ttk.Treeview(p, columns=[c[0] for c in cols], show="headings", selectmode="browse", height=3)
        for c, w, h in cols:
            self.mtree.heading(c, text=h); self.mtree.column(c, width=w, anchor="w")
        self.mtree.tag_configure("active", foreground=OK); self.mtree.tag_configure("bad", foreground=BAD)
        self.mtree.pack(fill="x", pady=(0, 6))
        self.mtree.bind("<<TreeviewSelect>>", lambda _e: self.show_mod_detail())
        self.mod_detail = tk.Text(p, height=3, bg=PANEL, fg=FG, relief="flat", wrap="word", font=self.f_norm)
        self.mod_detail.pack(fill="x"); self.mod_detail.configure(state="disabled")
        self.mod_checks: dict = {}
        self.refresh_mods()

    def _game_dir(self):
        d = self.proj.settings.get("game_dir", "")
        if not d or not os.path.isdir(d):
            messagebox.showinfo(APP_NAME, T("need_game_folder")); self.goto("tools"); return ""
        return d

    def refresh_mods(self):
        game = self.proj.game
        act = launcher.active(game)
        self.mod_active_lbl.configure(text=T("mod_active_label", name=act["mod"]) if act else T("mod_none_active"),
                                      foreground=OK if act else MUTED)
        self.mtree.delete(*self.mtree.get_children())
        mods = launcher.list_mods(game)
        for m in mods:
            self.mtree.insert("", "end", iid=m.name, values=(m.name, len(m.wads), f"{m.size / 1048576:.0f} MB", "…"),
                              tags=("active",) if act and act["mod"] == m.name else ())
        gd = self.proj.settings.get("game_dir", "")
        if not mods or not gd or not os.path.isdir(gd):
            for m in mods:
                self.mtree.set(m.name, "status", T("mod_compat_unknown"))
            return
        def job(ctx):
            launcher.scan_game_wads(gd, fresh=True)
            return {m.name: launcher.check_mod(m, gd, self.proj.fmt) for m in mods}
        def done(res):
            self.mod_checks = res
            if not self.mtree.winfo_exists():
                return
            for name, chk in res.items():
                ok = sum(c.status == "ok" for c in chk)
                txt = T("mod_compat_ok") if ok == len(chk) else (T("mod_compat_part") if ok else T("mod_compat_bad"))
                if self.mtree.exists(name):
                    self.mtree.set(name, "status", txt)
                    if not ok:
                        self.mtree.item(name, tags=("bad",))
            self.show_mod_detail()
        self.run_job(job, done)

    def show_mod_detail(self):
        sel = self.mtree.selection() if self.mtree.winfo_exists() else ()
        self.mod_detail.configure(state="normal"); self.mod_detail.delete("1.0", "end")
        if sel:
            m = next((x for x in launcher.list_mods(self.proj.game) if x.name == sel[0]), None)
            if m:
                meta = " - ".join(str(m.meta[k]) for k in ("author", "version", "description") if m.meta.get(k))
                if meta:
                    self.mod_detail.insert("end", meta + "\n")
                for c in self.mod_checks.get(m.name, []):
                    st = T("wad_ok", target=c.targets[0].name) if c.status == "ok" else T("wad_" + c.status if c.status != "badwad" else "wad_bad")
                    self.mod_detail.insert("end", f"{c.rel}: {st}\n")
        self.mod_detail.configure(state="disabled")

    def _sel_mod(self):
        sel = self.mtree.selection()
        if not sel:
            messagebox.showinfo(APP_NAME, T("mod_select_first")); return None
        return next((m for m in launcher.list_mods(self.proj.game) if m.name == sel[0]), None)

    def mod_add_folder(self):
        src = filedialog.askdirectory(title=T("mods_add_folder"))
        if not src:
            return
        kind = launcher.classify_folder(Path(src))
        if kind == "empty":
            messagebox.showinfo(APP_NAME, T("mod_no_wads")); return
        coll = None
        if kind == "ambiguous":
            coll = messagebox.askyesno(APP_NAME, T("mod_folder_ambiguous"))
        self.run_job(lambda ctx: launcher.add_mod_folder(self.proj.game, src, ctx, coll), lambda r: self.refresh_mods())

    def mod_add_zip(self):
        f = filedialog.askopenfilename(filetypes=[("ZIP", "*.zip"), ("*", "*.*")])
        if f:
            self.run_job(lambda ctx: launcher.add_mod_zip(self.proj.game, f, ctx), lambda r: self.refresh_mods())

    def mod_import_built(self):
        def done(r):
            self.log_line(T("log_mod_added", n=len(r)), "ok" if r else "err"); self.refresh_mods()
        self.run_job(lambda ctx: launcher.import_built(self.proj.game, self.proj.output_dir, ctx), done)

    def mod_export_patch(self):
        m = self._sel_mod()
        gd = self._game_dir() if m else ""
        if not (m and gd):
            return
        f = filedialog.asksaveasfilename(defaultextension=".aaspatch", initialfile=safe_name(m.name) + ".aaspatch", filetypes=[("Arkham Audio patch", "*.aaspatch")])
        if not f:
            return
        def job(ctx):
            try:
                return launcher.export_patch(self.proj.game, m, gd, self.proj, Path(f), ctx)
            except launcher.LauncherError as ex:
                return str(ex)
        def done(r):
            if isinstance(r, str):
                messagebox.showwarning(APP_NAME, T("mod_error_incompatible"))
            else:
                self.log_line(T("patch_exported", name=m.name, size=f"{r['size'] / 1048576:.2f}", path=f), "ok")
        self.run_job(job, done)

    def mod_import_patch(self):
        gd = self._game_dir()
        f = filedialog.askopenfilename(filetypes=[("Arkham Audio patch", "*.aaspatch"), ("*", "*.*")]) if gd else ""
        if not f:
            return
        def job(ctx):
            try:
                return launcher.import_patch(self.proj.game, f, gd, self.proj, ctx)
            except (launcher.LauncherError, Exception) as ex:
                if isinstance(ex, Cancelled):
                    raise
                return "ERR:" + str(ex)
        def done(r):
            if r.startswith("ERR:"):
                messagebox.showwarning(APP_NAME, T("patch_no_original")); return
            self.log_line(T("patch_imported", name=r), "ok"); self.refresh_mods()
        self.run_job(job, done)

    def mod_install(self, play):
        m = self._sel_mod()
        gd = self._game_dir() if m else ""
        if not (m and gd):
            return
        act = launcher.active(self.proj.game)
        if act and act["mod"] != m.name and not messagebox.askyesno(APP_NAME, T("mod_replace_confirm", old=act["mod"], new=m.name)):
            return
        method = "replace" if (self.proj.game == "origins" and self.dlc_var.get()) else launcher.default_method(self.proj.game)
        game = self.proj.game
        def job(ctx):
            if act and act["mod"] == m.name and not play:
                return None
            if not (act and act["mod"] == m.name):
                try:
                    return launcher.install(game, m, gd, method, self.proj, ctx)
                except launcher.LauncherError as ex:
                    return str(ex)
                except ValueError as ex:                  # install location could not be worked out
                    return "layout:" + str(ex)
            return None
        def done(r):
            if isinstance(r, str):
                messagebox.showwarning(APP_NAME, T("mod_error_incompatible") if r == "incompatible" else T("error_generic", err=r)); return
            if r and r.get("skipped"):
                self.log_line(T("mod_skipped", n=r["skipped"]), "err")
            if play:
                how = launcher.play(game, gd)
                if how == "none":
                    messagebox.showinfo(APP_NAME, T("play_manual"))
            self.refresh_mods()
        self.run_job(job, done)

    def mod_uninstall(self):
        if messagebox.askyesno(APP_NAME, T("mod_confirm_uninstall")):
            self.run_job(lambda ctx: launcher.uninstall(self.proj.game, ctx), lambda r: self.refresh_mods())

    def mod_delete(self):
        m = self._sel_mod()
        if not m:
            return
        act = launcher.active(self.proj.game)
        if act and act["mod"] == m.name:
            messagebox.showinfo(APP_NAME, T("mod_confirm_uninstall")); return
        if messagebox.askyesno(APP_NAME, T("mod_confirm_delete", name=m.name)):
            launcher.delete_mod(self.proj.game, m.name); self.refresh_mods()

    # ---------------------------------------------------------------- help
    def page_help(self, p):
        self.head(p, T("help_title"), "")
        bt = ttk.Frame(p); bt.pack(anchor="w", pady=(0, 8))
        def save_diag():
            f = diagnostics.save_report(self.proj, self.cfg, self.log_lines)
            self.log_line(T("diag_saved", path=str(f)), "ok"); open_path(f.parent)
        ttk.Button(bt, text=T("diag_btn"), style="Accent.TButton", command=save_diag).pack(side="left")
        t = tk.Text(p, bg=PANEL, fg=FG, relief="flat", wrap="word", font=self.f_norm)
        t.pack(fill="both", expand=True)
        t.insert("1.0", T("help_body") + "\n\n" + f"{APP_NAME} {__version__}\n")
        t.configure(state="disabled")


def main():
    App().mainloop()
