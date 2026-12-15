"""The window of tools/studio.py: draw, pack and publish as buttons."""

import os
import pathlib
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

import check
import studio


def open_folder(path: pathlib.Path):
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


class Window:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events = queue.Queue()
        self.process = None
        self.stopped = False
        self.busy = False
        root.title("OpenRAGE picture packs")
        root.minsize(680, 560)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.game = tk.StringVar(value=next(iter(studio.GAMES)))
        self.program = tk.StringVar(value=str(studio.find_program() or ""))
        self.folder = tk.StringVar()
        self.again = tk.BooleanVar()
        self.smaller = tk.BooleanVar(value=True)
        self.notes = tk.StringVar()
        self.categories = {c: tk.BooleanVar(value=c in studio.GAMES[self.game.get()]) for c in check.CATEGORIES}
        self.buttons = []
        self.build()
        self.poll()
        self.choose_game()

    def build(self):
        page = ttk.Frame(self.root, padding=16)
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)

        top = ttk.Frame(page)
        top.grid(sticky="ew")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="Game").grid(row=0, column=0, sticky="w", padx=(0, 8))
        game = ttk.Combobox(top, textvariable=self.game, values=list(studio.GAMES), state="readonly", width=12)
        game.grid(row=0, column=1, sticky="w")
        game.bind("<<ComboboxSelected>>", lambda _: self.choose_game())
        ttk.Label(top, text="OpenRAGE").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(8, 0))
        ttk.Entry(top, textvariable=self.program).grid(row=1, column=1, sticky="ew", pady=(8, 0))
        self.button(top, "Browse…", self.choose_program).grid(row=1, column=2, padx=(8, 0), pady=(8, 0))

        ttk.Label(top, text="Game folder").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=(8, 0))
        self.folders = ttk.Combobox(top, textvariable=self.folder)
        self.folders.grid(row=2, column=1, sticky="ew", pady=(8, 0))
        self.button(top, "Browse…", self.choose_folder).grid(row=2, column=2, padx=(8, 0), pady=(8, 0))

        draw = self.step(page, "1. Draw the pictures")
        row = ttk.Frame(draw)
        row.pack(anchor="w")
        for category, on in self.categories.items():
            ttk.Checkbutton(row, text=category.capitalize(), variable=on).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(draw, text="Draw pictures that are there already again", variable=self.again).pack(anchor="w")
        row = ttk.Frame(draw)
        row.pack(anchor="w", pady=(8, 0))
        self.button(row, "Draw pictures", self.draw).pack(side="left")
        ttk.Button(row, text="Open folder", command=self.open_pictures).pack(side="left", padx=8)

        pack = self.step(page, "2. Make the pack")
        text = "Make the files smaller (no visible difference)"
        ttk.Checkbutton(pack, text=text, variable=self.smaller).pack(anchor="w")
        self.button(pack, "Make pack", self.pack).pack(anchor="w", pady=(8, 0))

        publish = self.step(page, "3. Publish the release")
        row = ttk.Frame(publish)
        row.pack(fill="x")
        ttk.Label(row, text="What is new (optional)").pack(side="left", padx=(0, 8))
        ttk.Entry(row, textvariable=self.notes).pack(side="left", fill="x", expand=True)
        self.button(publish, "Publish…", self.publish).pack(anchor="w", pady=(8, 0))

        row = ttk.Frame(page)
        row.grid(sticky="ew", pady=(16, 8))
        row.columnconfigure(0, weight=1)
        self.bar = ttk.Progressbar(row)
        self.bar.grid(row=0, column=0, sticky="ew")
        self.count = ttk.Label(row, width=14, anchor="e")
        self.count.grid(row=0, column=1, padx=8)
        self.stop_button = ttk.Button(row, text="Stop", command=self.stop, state="disabled")
        self.stop_button.grid(row=0, column=2)

        self.text = scrolledtext.ScrolledText(page, height=9, wrap="word", state="disabled")
        self.text.grid(sticky="nsew")
        page.rowconfigure(page.grid_size()[1] - 1, weight=1)

    def step(self, page, title) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(page, text=title, padding=10)
        frame.grid(sticky="ew", pady=(12, 0))
        return frame

    def button(self, parent, text, command) -> ttk.Button:
        """A button that is off while a step runs."""
        button = ttk.Button(parent, text=text, command=command)
        self.buttons.append(button)
        return button

    # The steps run in threads; everything they report goes through `events`.

    def work(self, job, done=None):
        if self.busy:
            return
        self.set_busy(True)

        def body():
            try:
                result = job()
                self.events.put(lambda: self.finish(done, result))
            except Exception as e:  # shown to the user, whatever it is
                message = "Stopped." if self.stopped else f"Error: {e}"
                failed = not self.stopped
                self.events.put(lambda: self.fail(message, failed))

        threading.Thread(target=body, daemon=True).start()

    def finish(self, done, result):
        self.set_busy(False)
        if done:
            done(result)

    def fail(self, message, show):
        self.set_busy(False)
        self.write(message)
        if show:
            messagebox.showerror("OpenRAGE picture packs", message, parent=self.root)

    def set_busy(self, busy):
        self.busy = busy
        for button in self.buttons:
            button.configure(state="disabled" if busy else "normal")
        self.stop_button.configure(state="disabled")
        self.count.configure(text="")
        if busy:
            self.stopped = False
            self.bar.configure(mode="indeterminate")
            self.bar.start(12)
        else:
            self.process = None
            self.bar.stop()
            self.bar.configure(mode="determinate", value=0)

    def poll(self):
        while not self.events.empty():
            self.events.get()()
        self.root.after(80, self.poll)

    def log(self, line):
        self.events.put(lambda: self.write(line))

    def write(self, line):
        self.text.configure(state="normal")
        self.text.insert("end", line + "\n")
        self.text.configure(state="disabled")
        self.text.see("end")

    def progress(self, done, total):
        def show():
            self.bar.stop()
            self.bar.configure(mode="determinate", maximum=max(total, 1), value=done)
            self.count.configure(text=f"{done} / {total}")

        self.events.put(show)

    def choose_game(self):
        folders = studio.game_folders(self.game.get())
        self.folders.configure(values=folders)
        self.folder.set(folders[0] if folders else "")
        for category, on in self.categories.items():
            on.set(category in studio.GAMES[self.game.get()])
        self.refresh()

    def refresh(self):
        game = self.game.get()
        self.work(lambda: studio.status(game), lambda lines: self.write("\n".join(lines) + "\n"))

    def choose_program(self):
        path = filedialog.askopenfilename(title="OpenRAGE's program (openrage-gui)", parent=self.root)
        if path:
            self.program.set(path)

    def choose_folder(self):
        path = filedialog.askdirectory(title="The game's folder", parent=self.root)
        if path:
            self.folder.set(path)

    def open_pictures(self):
        open_folder(studio.PICTURES)

    def draw(self):
        game, again, path = self.game.get(), self.again.get(), self.program.get().strip()
        folder = self.folder.get().strip()
        categories = [c for c, on in self.categories.items() if on.get()]
        if not categories:
            messagebox.showinfo("OpenRAGE picture packs", "Choose at least one category.", parent=self.root)
            return

        def started(process):
            self.process = process
            self.events.put(lambda: self.stop_button.configure(state="normal"))

        def job():
            program = pathlib.Path(path) if path else None
            if program and program.is_file():
                studio.remember_program(program)
            report = {"log": self.log, "progress": self.progress, "started": started}
            studio.render(game, program, folder, categories, again, **report)

        self.work(job, lambda _: self.write("Look through a few pictures, then make the pack.\n"))

    def stop(self):
        if self.process:
            self.stopped = True
            self.process.terminate()

    def pack(self):
        game, quality = self.game.get(), studio.QUALITY if self.smaller.get() else None
        self.work(lambda: studio.make_pack(game, quality, self.log, self.progress))

    def publish(self):
        game, notes = self.game.get(), self.notes.get().strip()
        self.work(lambda: studio.Plan(game, notes), self.confirm)

    def confirm(self, plan):
        steps = plan.steps()
        if not steps:
            self.write(f"Nothing to publish: {plan.tag} is this pack already.")
            return
        question = "This will:\n\n" + "\n\n".join(f"• {s}" for s in steps) + "\n\nGo ahead?"
        if messagebox.askyesno("Publish the pack", question, default="no", parent=self.root):
            self.work(lambda: plan.carry_out(self.log), lambda _: self.write("Done.\n"))
        else:
            self.write("Nothing was published.")

    def close(self):
        if self.busy and not messagebox.askyesno("Quit", "A step is still running. Quit anyway?", parent=self.root):
            return
        self.stop()
        self.root.destroy()


def main() -> int:
    try:
        root = tk.Tk()
    except tk.TclError as e:
        print(f"The window cannot be opened ({e}); see --help for the commands.", file=sys.stderr)
        return 1
    Window(root)
    root.mainloop()
    return 0
