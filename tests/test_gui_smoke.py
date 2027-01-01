"""Smoke tests for the desktop panel using a stub tkinter.

There is no display (or tkinter build) in CI, so we inject a minimal fake
`tkinter` that records widgets. This catches construction-time errors and
verifies the buttons are wired to the right actions.
"""
from __future__ import annotations

import sys
import types

import pytest


class FakeWidget:
    def __init__(self, master=None, **kw):
        self.master = master
        self.kw = dict(kw)
        self.command = kw.get("command")
        self.children = []
        if isinstance(master, FakeWidget):
            master.children.append(self)

    # geometry
    def pack(self, **k):
        self.pack_kw = k

    def grid(self, **k):
        self.grid_kw = k

    def pack_forget(self):
        pass

    def place(self, **k):
        pass

    # configuration
    def configure(self, **kw):
        if "command" in kw:
            self.command = kw["command"]
        self.kw.update(kw)

    config = configure

    def cget(self, key):
        return self.kw.get(key, "")

    def __setitem__(self, key, value):
        self.kw[key] = value

    # text / entry bits
    def insert(self, index, value=""):
        self._text = getattr(self, "_text", "") + str(value)
        return ""

    def get(self, *a, **k):
        return getattr(self, "_text", "")

    def delete(self, *a, **k):
        self._text = ""
        return ""

    def see(self, *a, **k):
        return ""

    def heading(self, *a, **k):
        return ""

    def column(self, *a, **k):
        return ""

    def get_children(self):
        return []

    def selection(self):
        return ()

    def item(self, *a, **k):
        return ("", "")

    # windowing
    def destroy(self):
        pass

    def protocol(self, *a, **k):
        return ""

    def after(self, ms, callback=None, *a):
        self.kw.setdefault("_afters", []).append(callback)
        return "after-id"

    def mainloop(self):
        return None

    def title(self, *a, **k):
        pass

    def geometry(self, *a, **k):
        pass

    def minsize(self, *a, **k):
        pass

    def iconphoto(self, *a, **k):
        pass

    def transient(self, *a, **k):
        pass

    def grab_set(self, *a, **k):
        pass

    def focus_set(self, *a, **k):
        pass


class FakeVar:
    def __init__(self, value=None, **kw):
        self._value = value

    def get(self):
        return self._value

    def set(self, value):
        self._value = value

    def trace_add(self, *a, **k):
        return "trace"


class FakePhotoImage:
    def __init__(self, *a, **kw):
        self.args = a

    def configure(self, **kw):
        pass


def _make_fake_tkinter():
    tk = types.ModuleType("tkinter")
    widgets = []

    class Tk(FakeWidget):
        def __init__(self, *a, **kw):
            super().__init__(None, **kw)
            widgets.append(self)

    def factory(name):
        def make(master=None, **kw):
            widget = FakeWidget(master, **kw)
            widgets.append(widget)
            return widget

        make.__name__ = name
        return make

    for widget_name in ("Frame", "Label", "Button", "Entry", "Text", "Checkbutton",
                        "Toplevel", "Canvas", "Listbox", "Scrollbar", "Menu"):
        setattr(tk, widget_name, factory(widget_name))
    tk.Tk = Tk
    tk.StringVar = FakeVar
    tk.BooleanVar = FakeVar
    tk.IntVar = FakeVar
    tk.PhotoImage = FakePhotoImage
    tk.END = "end"
    tk.LEFT = "left"

    ttk = types.ModuleType("tkinter.ttk")
    for widget_name in ("Treeview", "Notebook", "Scrollbar", "Progressbar", "Style"):
        setattr(ttk, widget_name, factory(widget_name))
    tk.ttk = ttk

    calls = {"info": [], "error": []}
    messagebox = types.ModuleType("tkinter.messagebox")
    messagebox.showinfo = lambda *a, **k: calls["info"].append(a)
    messagebox.showerror = lambda *a, **k: calls["error"].append(a)
    messagebox.showwarning = lambda *a, **k: None
    tk.messagebox = messagebox

    filedialog = types.ModuleType("tkinter.filedialog")
    filedialog.askopenfilename = lambda *a, **k: ""
    filedialog.asksaveasfilename = lambda *a, **k: ""
    filedialog.askdirectory = lambda *a, **k: ""
    tk.filedialog = filedialog

    simpledialog = types.ModuleType("tkinter.simpledialog")
    simpledialog.askstring = lambda *a, **k: "hunter2"
    tk.simpledialog = simpledialog

    return tk, ttk, messagebox, filedialog, simpledialog, widgets, calls


@pytest.fixture
def fake_tk(monkeypatch):
    tk, ttk, messagebox, filedialog, simpledialog, widgets, calls = _make_fake_tkinter()
    for name, mod in (("tkinter", tk), ("tkinter.ttk", ttk),
                      ("tkinter.messagebox", messagebox),
                      ("tkinter.filedialog", filedialog),
                      ("tkinter.simpledialog", simpledialog)):
        monkeypatch.setitem(sys.modules, name, mod)
    return types.SimpleNamespace(tk=tk, widgets=widgets, calls=calls)


@pytest.fixture
def gui_cfg(tmp_path):
    from telegramdrive.config import Config

    cfg = Config(
        cache_dir=str(tmp_path / "cache"),
        db_path=str(tmp_path / "db.sqlite"),
        session_file=str(tmp_path / "session"),
        mount_point=str(tmp_path / "mount"),
        mirror_dir=str(tmp_path / "mirror"),
    )
    cfg.ensure_dirs()
    return cfg


def _buttons(widgets):
    """Real buttons/checkbuttons: they carry `text` *and* a command."""
    return [w for w in widgets
            if w.kw.get("text") and w.command is not None
            and "\n" not in w.kw["text"]]


def test_gui_builds_and_wires_buttons(fake_tk, gui_cfg, monkeypatch, tmp_path):
    from telegramdrive import gui

    monkeypatch.setenv("HOME", str(tmp_path))
    gui.run_gui(gui_cfg)

    labels = {b.kw["text"] for b in _buttons(fake_tk.widgets)}
    for expected in ("Mount drive", "Open drive folder", "Sign in…", "Settings…",
                     "Quit", "Upload file…", "Download selected…", "Refresh"):
        assert expected in labels, f"missing button: {expected}"
    assert all(b.command for b in _buttons(fake_tk.widgets)) , "unwired button"


def test_gui_settings_saves_config(fake_tk, gui_cfg, monkeypatch, tmp_path):
    from telegramdrive import gui

    monkeypatch.setenv("HOME", str(tmp_path))
    gui.run_gui(gui_cfg)

    settings = [b for b in _buttons(fake_tk.widgets) if b.kw["text"] == "Settings…"][0]
    settings.command()  # opens the dialog with prefilled entries

    save = [b for b in _buttons(fake_tk.widgets) if b.kw["text"] == "Save"][-1]
    save.command()

    from telegramdrive.config import load_config

    assert load_config().phone is not None  # dialog saved without exploding


def test_gui_quit_closes(fake_tk, gui_cfg, monkeypatch, tmp_path):
    from telegramdrive import gui

    monkeypatch.setenv("HOME", str(tmp_path))
    gui.run_gui(gui_cfg)
    quit_btn = [b for b in _buttons(fake_tk.widgets) if b.kw["text"] == "Quit"][0]
    quit_btn.command()  # must not raise


def test_gui_mount_button_launches_mount(fake_tk, gui_cfg, monkeypatch, tmp_path):
    from telegramdrive import desktop, gui

    monkeypatch.setenv("HOME", str(tmp_path))
    started = {}

    class FakeProc:
        def __init__(self, cmd, **kw):
            started["cmd"] = cmd
            self.stdout = iter(())
            self.returncode = 0

        def poll(self):
            return 0

    monkeypatch.setattr("subprocess.Popen", FakeProc)
    monkeypatch.setattr(desktop, "is_mounted", lambda path: False)
    monkeypatch.setattr(desktop, "cli_path", lambda: "/usr/bin/telegramdrive")
    gui_cfg.api_id = 12345
    gui_cfg.api_hash = "abc123"

    gui.run_gui(gui_cfg)
    mount = [b for b in _buttons(fake_tk.widgets) if b.kw["text"] == "Mount drive"][0]
    mount.command()
    assert started["cmd"] == ["/usr/bin/telegramdrive", "mount"]


def test_gui_signin_without_config_opens_settings(fake_tk, gui_cfg, monkeypatch, tmp_path):
    from telegramdrive import gui

    monkeypatch.setenv("HOME", str(tmp_path))
    gui.run_gui(gui_cfg)  # cfg has no api_id/api_hash
    signin = [b for b in _buttons(fake_tk.widgets) if b.kw["text"] == "Sign in…"][0]
    signin.command()
    # It explained what to do and opened the settings dialog instead of crashing.
    assert fake_tk.calls["info"], "expected an explanatory dialog"
    assert any(w.kw.get("text") == "Save" for w in fake_tk.widgets)


def test_first_run_opens_settings_automatically(fake_tk, gui_cfg, monkeypatch, tmp_path):
    """A fresh install must not require hunting for the Settings button."""
    from telegramdrive import gui

    monkeypatch.setenv("HOME", str(tmp_path))
    gui.run_gui(gui_cfg)  # no api_id/api_hash yet

    root = fake_tk.widgets[0]
    scheduled = [cb for cb in root.kw.get("_afters", []) if cb is not None]
    assert any(getattr(cb, "__name__", "") == "do_settings" for cb in scheduled), \
        "the setup dialog was not scheduled for first run"


def test_settings_save_rejects_blank_credentials(fake_tk, gui_cfg, monkeypatch, tmp_path):
    from telegramdrive import gui

    monkeypatch.setenv("HOME", str(tmp_path))
    gui.run_gui(gui_cfg)
    settings = [b for b in _buttons(fake_tk.widgets) if b.kw["text"] == "Settings…"][0]
    settings.command()
    save = [b for b in _buttons(fake_tk.widgets) if b.kw["text"] == "Save"][-1]
    save.command()  # entries are empty
    assert fake_tk.calls["error"], "expected a validation error"
