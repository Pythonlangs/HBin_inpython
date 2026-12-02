"""HBin Studio: a small window for writing and running HBin+ and HBin- programs.

Put this file in the same folder as hbin_plus.py and hbin_old.py, then run it.
It does not change the interpreters: it only calls their run() function and shows
what they print, while they print it.

On a phone (for example Pydroid 3) it switches to a compact layout with smaller
buttons and a hex keypad. You can force either layout:
    python hbin_studio.py --mobile      or      python hbin_studio.py --desktop
(or set the environment variable HBIN_MOBILE to 1 or 0).
"""

import contextlib
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

import hbin_old
import hbin_plus

VERSIONS = {
    "HBin+  (2 bytes, 16 registers)": hbin_plus,
    "HBin-  (1 digit, 2 registers)": hbin_old,
}

EXAMPLES = {
    hbin_plus: {
        "Hi": "-- prints Hi\n1048 7001 1069 7001\n",
        "Count 1 to 9": "-- counts 1 to 9, one per line\n1000\n0109\n2001\n7000\n7002\n0200\n",
        "Wait (slow count)": (
            "-- counts 1 to 5, half a second apart (d005 = wait 5 tenths of a second)\n"
            "1000\n0105\n2001\n7000\n7002\nd005\n0200\n"
        ),
        "If / else": (
            "-- prints Y if register 0 is 5, otherwise N\n"
            "1005\nf005\n1159 7101\n0300\n114e 7101\n0400\n"
        ),
        "Signed numbers": "-- prints -5\nbittype = int\n1000 3005 7000\n",
        "Memory": "-- writes Hi into memory, then reads it back\n1048 m1 1069 m1 m2\nm0 7001 m0 7001\n",
    },
    hbin_old: {
        "Hi": "-- prints Hi and a new line\n14 68 8 16 69 8 1A 8\n",
        "Count 1 to 9": "-- counts 1 to 9, one per line\n10 D9 21 7 A 1A 8 B E\n",
        "Wait (slow count)": (
            "-- counts 1 to 5, half a second apart (W5 = wait 5 tenths of a second)\n"
            "10 D5 21 7 A 1A 8 B W5 E\n"
        ),
        "If / else": (
            "-- prints Y if A is 5, otherwise N\n"
            "15\nF1 0 5\n0 65 69 8\nF3\n0 64 6E 8\nF4\n"
        ),
        "Memory": "-- writes Hi into memory, then reads it back\n14 68 M1 16 69 M1 M2\nM0 8 M0 8\n",
    },
}

EXAMPLE_PROMPT = "Load an example..."
LINE_IN_ERROR = re.compile(r"at line ([0-9a-fA-F]{4})")
DEBUG_PREFIXES = ("DEBUG:", "[memory]", "[wait]")
MAX_OUTPUT = 200_000        # characters of output shown (a phone has little memory)
HELP_SIZE_PHONE = 8         # biggest help text size on a phone (the editor uses 11)
HELP_FIT_CHARS = 66         # the help tables are about this many characters wide
HELP_SIZE_DESKTOP = 11
HELP_SIZE_MIN, HELP_SIZE_MAX = 6, 20

# (label, text inserted) for the hex keypad; "\b" means backspace
KEY_ROWS = [
    [(c, c) for c in "01234567"],
    [(c, c) for c in "89abcdef"],
]
KEY_EXTRA = [("m", "m", 1), ("w", "w", 1), ("--", "-- ", 1), ("Space", " ", 2), ("Enter", "\n", 2), ("Del", "\b", 1)]


def is_android() -> bool:
    return (
        sys.platform == "android"
        or hasattr(sys, "getandroidapilevel")
        or "ANDROID_ROOT" in os.environ
        or "ANDROID_DATA" in os.environ
    )


def forced_layout():
    """True (phone), False (desktop), or None (decide from the device)."""
    if "--mobile" in sys.argv:
        return True
    if "--desktop" in sys.argv:
        return False
    value = os.environ.get("HBIN_MOBILE", "").strip().lower()
    if value in ("1", "true", "yes"):
        return True
    if value in ("0", "false", "no"):
        return False
    return None


def visible(text: str, plain: bool = False) -> str:
    """Show control characters as something visible (NUL would be invisible otherwise).
    plain=True uses <00> style codes, for phones whose fonts lack the symbols."""
    out = []
    for ch in text:
        code = ord(ch)
        if (code < 32 and ch not in "\n\t") or code == 127:
            if plain:
                out.append(f"<{code:02x}>")
            else:
                out.append(chr(0x2400 + code) if code < 32 else "\u2421")
        else:
            out.append(ch)
    return "".join(out)


class QueueWriter:
    """A file-like object: the running program writes here and the window reads from the queue."""

    def __init__(self):
        self.queue = queue.Queue()

    def write(self, text):
        if text:
            self.queue.put(text)
        return len(text)

    def flush(self):
        pass


def execute(module, source: str, debug: bool, out):
    """Run a program with one of the interpreters, writing what it prints to out.
    Returns (list of error messages, was it stopped?)."""
    _, marker = module.split_debug(source.splitlines())     # a -DEBUG- line also turns debug on
    saved = module.DEBUG
    module.DEBUG = debug or marker
    module.AT_LINE_START = True
    errors, stopped = [], False
    try:
        with contextlib.redirect_stdout(out):
            if module.DEBUG:
                module.debug_line("DEBUG: " + repr(source))
            module.run(source)
    except module.HBinStopped:
        stopped = True
    except module.HBinError as e:
        errors = list(e.messages)
    except Exception as e:                                   # a bug in the interpreter, not in the program
        errors = [f"internal error: {e}"]
    finally:
        module.DEBUG = saved
    return errors, stopped


class Studio(tk.Tk):
    def __init__(self, compact=None):
        super().__init__()
        self.title("HBin Studio")
        if compact is None:
            compact = forced_layout()
        if compact is None:
            compact = is_android() or self.winfo_screenwidth() < 720
        self.compact = compact

        self.mono = tkfont.nametofont("TkFixedFont").copy()
        self.mono.configure(size=11 if compact else 13)
        self.small = tkfont.nametofont("TkDefaultFont").copy()
        self.small.configure(size=10 if compact else self.small.cget("size"))
        if compact:
            style = ttk.Style(self)
            style.configure("Compact.TButton", padding=(3, 1), font=self.small)
            style.configure("Compact.TCheckbutton", font=self.small)
            self.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")
        else:
            self.geometry("920x720")
            self.minsize(560, 400)

        self.path = None
        self.running = False
        self.current_module = None
        self.writer = None
        self.line_count = 0
        self.keys_shown = compact
        self.version = tk.StringVar(value=list(VERSIONS)[0])
        self.debug = tk.BooleanVar(value=False)
        self.example = tk.StringVar(value=EXAMPLE_PROMPT)
        self.reset_stream()

        self.build_toolbar()
        self.status = ttk.Label(self, text="Ready", anchor="w", padding=(8, 3), font=self.small)
        self.status.pack(fill="x", side="bottom")          # packed before the panes, so it is never squeezed out
        if compact:
            self.build_keypad()
        self.build_panes()
        self.bind_keys()
        self.update_examples()
        self.set_text(EXAMPLES[self.module()]["Hi"])

    # ---------- layout ----------

    def button(self, parent, text, command):
        if self.compact:       # a fixed small width: ttk buttons are otherwise at least 11 characters wide
            return ttk.Button(parent, text=text, command=command, style="Compact.TButton", width=5)
        return ttk.Button(parent, text=text, command=command)

    def build_toolbar(self):
        if self.compact:
            self.build_toolbar_compact()
        else:
            self.build_toolbar_desktop()

    def build_toolbar_desktop(self):
        top = ttk.Frame(self, padding=(6, 6, 6, 2))
        top.pack(fill="x")
        self.run_button = self.button(top, "Run", self.run_program)
        self.run_button.pack(side="right")
        self.stop_button = self.button(top, "Stop", self.stop_program)
        self.stop_button.pack(side="right", padx=6)
        self.button(top, "Clear output", self.clear_output).pack(side="right")
        self.button(top, "Open", self.open_file).pack(side="left")
        self.button(top, "Save", self.save_file).pack(side="left", padx=(4, 10))
        ttk.Checkbutton(top, text="Debug", variable=self.debug).pack(side="left", padx=4)
        self.button(top, "Help", self.show_help).pack(side="left", padx=4)

        second = ttk.Frame(self, padding=(6, 2, 6, 6))
        second.pack(fill="x")
        self.versions_box = ttk.Combobox(second, textvariable=self.version, values=list(VERSIONS),
                                         state="readonly", width=28)
        self.versions_box.pack(side="left")
        self.examples_box = ttk.Combobox(second, textvariable=self.example, state="readonly", width=24)
        self.examples_box.pack(side="left", padx=8)
        self.finish_toolbar()

    def build_toolbar_compact(self):
        row1 = ttk.Frame(self, padding=(3, 3, 3, 0))
        row1.pack(fill="x")
        self.run_button = self.button(row1, "Run", self.run_program)
        self.stop_button = self.button(row1, "Stop", self.stop_program)
        for b in (self.run_button, self.stop_button,
                  self.button(row1, "Open", self.open_file),
                  self.button(row1, "Save", self.save_file),
                  self.button(row1, "Help", self.show_help)):
            b.pack(side="left", expand=True, fill="x", padx=1)

        row2 = ttk.Frame(self, padding=(3, 3, 3, 0))
        row2.pack(fill="x")
        self.versions_box = ttk.Combobox(row2, textvariable=self.version, values=list(VERSIONS),
                                         state="readonly", font=self.small)
        self.versions_box.pack(side="left", expand=True, fill="x")
        ttk.Checkbutton(row2, text="Debug", variable=self.debug, style="Compact.TCheckbutton").pack(side="left", padx=4)

        row3 = ttk.Frame(self, padding=(3, 3, 3, 3))
        row3.pack(fill="x")
        self.examples_box = ttk.Combobox(row3, textvariable=self.example, state="readonly", font=self.small)
        self.examples_box.pack(side="left", expand=True, fill="x")
        self.button(row3, "Clear", self.clear_output).pack(side="left", padx=(4, 1))
        self.button(row3, "Keys", self.toggle_keys).pack(side="left", padx=1)
        self.finish_toolbar()

    def finish_toolbar(self):
        self.versions_box.bind("<<ComboboxSelected>>", lambda e: self.update_examples())
        self.examples_box.bind("<<ComboboxSelected>>", self.pick_example)
        self.stop_button.state(["disabled"])

    def scrollbar(self, parent, command, orient="vertical"):
        if self.compact:       # a wider bar is easier to hit with a finger
            return tk.Scrollbar(parent, orient=orient, command=command, width=18)
        return ttk.Scrollbar(parent, orient=orient, command=command)

    def build_panes(self):
        self.panes = ttk.PanedWindow(self, orient="vertical")
        self.panes.pack(fill="both", expand=True)
        top, bottom = ttk.Frame(self.panes), ttk.Frame(self.panes)
        self.panes.add(top, weight=3)
        self.panes.add(bottom, weight=2)

        # editor with a gutter that shows the line numbers in hex (the same numbers the errors use)
        self.gutter = tk.Text(top, width=5, padx=4, pady=2, border=0, font=self.mono, state="disabled",
                              takefocus=0, cursor="arrow", background="#ececec", foreground="#777777")
        self.editor = tk.Text(top, undo=True, wrap="none", font=self.mono, padx=4, pady=2,
                              background="white", foreground="black", insertbackground="black")
        scroll = self.scrollbar(top, self.scroll_editor)
        self.editor.configure(yscrollcommand=lambda first, last: self.on_editor_scroll(scroll, first, last))
        self.gutter.pack(side="left", fill="y")
        scroll.pack(side="right", fill="y")
        self.editor.pack(side="left", fill="both", expand=True)
        self.editor.tag_configure("errline", background="#ffd6d6")
        self.editor.bind("<<Modified>>", self.on_modified)

        # output
        self.output = tk.Text(bottom, height=8, wrap="word", font=self.mono, state="disabled", padx=4, pady=2,
                              background="#fafafa", foreground="black")
        out_scroll = self.scrollbar(bottom, self.output.yview)
        self.output.configure(yscrollcommand=out_scroll.set)
        out_scroll.pack(side="right", fill="y")
        self.output.pack(side="left", fill="both", expand=True)
        self.output.tag_configure("error", foreground="#b00020")
        self.output.tag_configure("debug", foreground="#666666")

    def build_keypad(self):
        """Hex keys, so you don't have to switch the phone keyboard between letters and numbers."""
        self.keypad = ttk.Frame(self, padding=2)
        self.keypad.pack(fill="x", side="bottom")
        for c in range(8):
            self.keypad.columnconfigure(c, weight=1, uniform="key")
        for r, row in enumerate(KEY_ROWS):
            for c, (label, text) in enumerate(row):
                self.key(label, text).grid(row=r, column=c, sticky="nsew", padx=1, pady=1)
        col = 0
        for label, text, span in KEY_EXTRA:
            self.key(label, text).grid(row=2, column=col, columnspan=span, sticky="nsew", padx=1, pady=1)
            col += span

    def key(self, label, text):
        return ttk.Button(self.keypad, text=label, style="Compact.TButton", takefocus=False, width=3,
                          command=lambda: self.key_press(text))

    def key_press(self, text):
        if text == "\b":
            if self.editor.tag_ranges("sel"):
                self.editor.delete("sel.first", "sel.last")
            else:
                self.editor.delete("insert-1c", "insert")
        else:
            self.editor.insert("insert", text)
        self.editor.see("insert")

    def toggle_keys(self):
        if self.keys_shown:
            self.keypad.pack_forget()
        else:
            self.keypad.pack(fill="x", side="bottom", before=self.panes)
        self.keys_shown = not self.keys_shown

    def bind_keys(self):
        mod = "Command" if sys.platform == "darwin" else "Control"
        self.editor.bind(f"<{mod}-Return>", lambda e: (self.run_program(), "break")[1])
        self.bind(f"<{mod}-o>", lambda e: self.open_file())
        self.bind(f"<{mod}-s>", lambda e: self.save_file())

    # ---------- editor ----------

    def module(self):
        return VERSIONS[self.version.get()]

    def scroll_editor(self, *args):
        self.editor.yview(*args)
        self.gutter.yview(*args)

    def on_editor_scroll(self, scroll, first, last):
        scroll.set(first, last)
        self.gutter.yview_moveto(first)

    def on_modified(self, event=None):
        if self.editor.edit_modified():
            self.refresh_gutter()
            self.editor.edit_modified(False)

    def refresh_gutter(self):
        count = int(self.editor.index("end-1c").split(".")[0])
        if count != self.line_count:
            self.line_count = count
            self.gutter.configure(state="normal")
            self.gutter.delete("1.0", "end")
            self.gutter.insert("1.0", "\n".join(f"{n:04x}" for n in range(1, count + 1)))
            self.gutter.configure(state="disabled")
        self.gutter.yview_moveto(self.editor.yview()[0])

    def set_text(self, text):
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", text)
        self.editor.edit_reset()
        self.editor.tag_remove("errline", "1.0", "end")
        self.refresh_gutter()

    def update_examples(self):
        self.examples_box["values"] = list(EXAMPLES[self.module()])
        self.example.set(EXAMPLE_PROMPT)

    def pick_example(self, event=None):
        name = self.example.get()
        examples = EXAMPLES[self.module()]
        if name in examples:
            self.set_text(examples[name])
            self.path = None
            self.title("HBin Studio")
        self.example.set(EXAMPLE_PROMPT)
        if not self.compact:                 # on a phone, focusing the editor would pop up the keyboard
            self.editor.focus_set()

    # ---------- files ----------

    def open_file(self):
        path = filedialog.askopenfilename(filetypes=[("HBin programs", "*.hbin"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as e:
            messagebox.showerror("Open", f"Could not read the file:\n{e}")
            return
        if text.lstrip().startswith("{\\rtf"):
            messagebox.showerror("Open", "This is a rich text (RTF) file, not plain text.\n"
                                         "Save it as plain text first.")
            return
        self.set_text(text)
        self.path = path
        self.title(f"HBin Studio - {path}")

    def save_file(self):
        path = self.path or filedialog.asksaveasfilename(
            defaultextension=".hbin", filetypes=[("HBin programs", "*.hbin"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.editor.get("1.0", "end-1c") + "\n")
        except OSError as e:
            messagebox.showerror("Save", f"Could not save the file:\n{e}")
            return
        self.path = path
        self.title(f"HBin Studio - {path}")
        self.status.configure(text=f"Saved {path}")

    def show_help(self):
        window = tk.Toplevel(self)
        window.title("HBin help")
        if self.compact:
            window.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")
        else:
            window.geometry("760x640")

        font = self.mono.copy()
        if self.compact:
            # the biggest size (up to HELP_SIZE_PHONE) at which the help tables fit across the screen
            room = self.winfo_screenwidth() - 40            # margins and the scroll bar
            size = HELP_SIZE_MIN
            for candidate in range(HELP_SIZE_PHONE, HELP_SIZE_MIN - 1, -1):
                font.configure(size=candidate)
                if font.measure("m" * HELP_FIT_CHARS) <= room:
                    size = candidate
                    break
            font.configure(size=size)
        else:
            font.configure(size=HELP_SIZE_DESKTOP)

        def resize(step):
            font.configure(size=max(HELP_SIZE_MIN, min(HELP_SIZE_MAX, font.cget("size") + step)))

        buttons = ttk.Frame(window)
        buttons.pack(side="bottom", fill="x", padx=4, pady=3)
        self.button(buttons, "A-", lambda: resize(-1)).pack(side="left", expand=True, fill="x", padx=1)
        self.button(buttons, "A+", lambda: resize(1)).pack(side="left", expand=True, fill="x", padx=1)
        self.button(buttons, "Close", window.destroy).pack(side="left", expand=True, fill="x", padx=1)

        text = tk.Text(window, wrap="none", font=font, padx=6, pady=4)
        across = self.scrollbar(window, text.xview, "horizontal")      # long lines can be scrolled sideways
        down = self.scrollbar(window, text.yview)
        text.configure(xscrollcommand=across.set, yscrollcommand=down.set)
        across.pack(side="bottom", fill="x")
        down.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        text.insert("1.0", self.module().HELP)
        text.configure(state="disabled")
        window.help_font = font          # kept so the size can be checked and changed

    # ---------- running ----------

    def reset_stream(self):
        self.at_line_start = True
        self.line_tag = ""
        self.shown_chars = 0
        self.truncated = False

    def clear_output(self):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")
        self.editor.tag_remove("errline", "1.0", "end")
        self.reset_stream()

    def run_program(self):
        if self.running:
            return
        module = self.module()
        source = self.editor.get("1.0", "end-1c")
        debug = self.debug.get()
        self.clear_output()
        self.running = True
        self.current_module = module
        self.run_button.state(["disabled"])
        self.stop_button.state(["!disabled"])
        self.status.configure(text="Running...")

        self.writer = QueueWriter()
        result = {}

        def work():
            result["errors"], result["stopped"] = execute(module, source, debug, self.writer)

        started = time.time()
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        self.after(40, lambda: self.wait_for(thread, result, started))

    def stop_program(self):
        if self.running and self.current_module is not None:
            self.current_module.request_stop()
            self.status.configure(text="Stopping...")

    def drain(self):
        """Show whatever the program has printed so far."""
        parts = []
        try:
            while True:
                parts.append(self.writer.queue.get_nowait())
        except queue.Empty:
            pass
        if parts:
            self.append_output("".join(parts))

    def append_output(self, data):
        if self.truncated:
            return
        room = MAX_OUTPUT - self.shown_chars
        cut = len(data) > room
        if cut:
            data = data[:max(room, 0)]
        data = visible(data, plain=self.compact)
        self.shown_chars += len(data)
        self.output.configure(state="normal")
        pos = 0
        while pos < len(data):
            nl = data.find("\n", pos)
            end = len(data) if nl == -1 else nl + 1
            piece = data[pos:end]
            if self.at_line_start:
                self.line_tag = "debug" if piece.startswith(DEBUG_PREFIXES) else ""
            if self.line_tag:
                self.output.insert("end", piece, self.line_tag)
            else:
                self.output.insert("end", piece)
            self.at_line_start = piece.endswith("\n")
            pos = end
        if cut:
            self.truncated = True
            if not self.at_line_start:
                self.output.insert("end", "\n")
            self.output.insert("end", "... the output is too long to show, the rest is not displayed ...\n", "debug")
            self.at_line_start = True
        self.output.see("end")
        self.output.configure(state="disabled")

    def wait_for(self, thread, result, started):
        self.drain()
        if thread.is_alive():
            self.after(40, lambda: self.wait_for(thread, result, started))
            return
        self.drain()
        self.running = False
        self.run_button.state(["!disabled"])
        self.stop_button.state(["disabled"])
        self.show_end(result["errors"], result["stopped"], time.time() - started)

    def show_end(self, errors, stopped, seconds):
        self.output.configure(state="normal")
        if (errors or stopped) and not self.at_line_start:
            self.output.insert("end", "\n")
            self.at_line_start = True
        if stopped:
            self.output.insert("end", "Stopped.\n", "debug")
        for message in errors:
            self.output.insert("end", f"Error: {message}\n", "error")
            for match in LINE_IN_ERROR.finditer(message):
                line = int(match.group(1), 16)
                if 1 <= line <= self.line_count:
                    self.editor.tag_add("errline", f"{line}.0", f"{line}.end+1c")
        self.output.see("end")
        self.output.configure(state="disabled")
        if stopped:
            self.status.configure(text=f"Stopped after {seconds:.2f} s")
        elif errors:
            self.status.configure(text=f"Stopped by {len(errors)} error(s)")
        else:
            self.status.configure(text=f"Done in {seconds:.2f} s")


def main() -> None:
    Studio().mainloop()


if __name__ == "__main__":
    main()
