# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Steff_SKG
"""
The UV-K1 tab (erevos_k1_gui.py) inside the whole GUI, with a stand-in for
tkinter (no display needed): the window is built, then the tab's actions run
against the model of the radio (ACCESS_FS_RADIO, see test_k1.py) and their
results are checked in the tab's variables and lists.
"""

import importlib
import os
import sys
import time
import types

import numpy as np
import pytest

import test_k1 as base
from test_k1 import radio  # noqa: F401  (the fixture)

needs_radio = base.needs_radio


class Var:
    def __init__(self, master=None, value=None, **kw):
        self.v = value

    def get(self):
        return self.v

    def set(self, v):
        self.v = v

    def trace_add(self, *a, **k):
        pass


class Widget:
    """Any widget: every method exists and does nothing."""
    _items = None

    def __init__(self, *a, **k):
        self.kw = dict(k)
        self.rows = {}
        self.sel = ()

    def __getattr__(self, name):
        if name.startswith('winfo_'):
            return lambda *a, **k: 400
        return lambda *a, **k: Widget()

    def __getitem__(self, key):
        return self.kw.get(key, '#000000')

    def __setitem__(self, key, value):
        self.kw[key] = value

    def configure(self, *a, **k):
        self.kw.update(k)

    config = configure

    def cget(self, key):
        return self.kw.get(key)

    # Treeview
    def insert(self, parent, index, iid=None, values=()):
        iid = iid or str(len(self.rows) + 1)
        self.rows[iid] = values
        return iid

    def get_children(self, *a):
        return tuple(self.rows)

    def delete(self, *items):
        for i in items:
            self.rows.pop(i, None)

    def selection(self):
        return self.sel


class Root(Widget):
    def __init__(self):
        super().__init__()
        self.later = []

    def after(self, ms, fn=None, *a):
        if fn:
            self.later.append(fn)
        return 'after#'

    def run_later(self, rounds=3):
        for _ in range(rounds):
            todo, self.later = self.later, []
            for fn in todo:
                fn()


def fake_tk():
    tk = types.ModuleType('tkinter')
    for name in ('Frame', 'Label', 'Button', 'Canvas', 'Entry', 'Text', 'Scale', 'Spinbox',
                 'Checkbutton', 'Radiobutton', 'Menu', 'Toplevel', 'Scrollbar', 'Listbox',
                 'PanedWindow', 'Message', 'LabelFrame', 'PhotoImage', 'OptionMenu'):
        setattr(tk, name, type(name, (Widget,), {}))
    tk.Tk = Root
    tk.StringVar = tk.IntVar = tk.DoubleVar = tk.BooleanVar = Var
    tk.TclError = RuntimeError
    for c in ('END', 'INSERT', 'DISABLED', 'NORMAL', 'BOTH', 'X', 'Y', 'LEFT', 'RIGHT', 'TOP',
              'BOTTOM', 'W', 'E', 'N', 'S', 'NW', 'WORD', 'HORIZONTAL', 'VERTICAL', 'SEL'):
        setattr(tk, c, c.lower())
    ttk = types.ModuleType('tkinter.ttk')
    for name in ('Notebook', 'Combobox', 'Scrollbar', 'Progressbar', 'Treeview', 'Style',
                 'Frame', 'Label', 'Button', 'Separator', 'Spinbox', 'Checkbutton'):
        setattr(ttk, name, type(name, (Widget,), {}))
    fd = types.ModuleType('tkinter.filedialog')
    fd.asksaveasfilename = fd.askopenfilename = fd.askdirectory = lambda *a, **k: ''
    mb = types.ModuleType('tkinter.messagebox')
    mb.calls = []
    for name in ('showinfo', 'showerror', 'showwarning', 'askyesno', 'askokcancel'):
        setattr(mb, name, lambda *a, _n=name, **k: mb.calls.append((_n, a)) or True)
    font = types.ModuleType('tkinter.font')
    font.families = lambda *a, **k: ('DejaVu Sans Mono',)
    font.Font = Widget
    tk.ttk, tk.filedialog, tk.messagebox, tk.font = ttk, fd, mb, font
    return {'tkinter': tk, 'tkinter.ttk': ttk, 'tkinter.filedialog': fd,
            'tkinter.messagebox': mb, 'tkinter.font': font}


@pytest.fixture
def gui(monkeypatch, tmp_path):
    for name, mod in fake_tk().items():
        monkeypatch.setitem(sys.modules, name, mod)
    for m in ('erevos_gui', 'erevos_k1_gui'):
        sys.modules.pop(m, None)
    G = importlib.import_module('erevos_gui')
    monkeypatch.setattr(G, 'CONFIG_PATH', str(tmp_path / 'cfg.json'))
    importlib.import_module('erevos_k1_gui').OUT_DIR = str(tmp_path / 'k1')
    root = Root()
    app = G.ErevosApp(root)
    yield app, root
    app.k1.disconnect()
    for m in ('erevos_gui', 'erevos_k1_gui'):
        sys.modules.pop(m, None)


def test_window_builds(gui):
    app, root = gui
    assert app.k1.t('tab').strip() == 'UV-K1'
    assert app.k1.v_info.get() in ('No radio connected.', 'Δεν είναι συνδεδεμένος ασύρματος.')
    assert set(app.k1.settings()) >= {'k1_port', 'k1_modem', 'k1_from'}


def wait_jobs(tab, root, seconds=8.0):
    end = time.time() + seconds
    while time.time() < end:
        tab._tick()
        root.later.clear()          # the periodic re-arms (poll, paint): not in a test
        if not tab.busy and tab.jobs.empty():
            return
        time.sleep(0.05)
    raise AssertionError('the job did not finish')


@needs_radio
def test_tab_against_the_radio(gui, radio):
    app, root = gui
    tab = app.k1
    tab.v_port.set(radio.port)
    tab._toggle_conn()
    assert tab.k is not None and tab.v_info.get().startswith('ACCESS-K1 1.7')
    wait_jobs(tab, root)
    assert tab.v_freq.get() == '145.50000' and 'SENTINEL' in tab.v_modes.get()
    # the scope: one sweep, painted, click to tune
    tab.v_from.set('145.000')
    tab.v_to.set('146.000')
    tab.v_step.set('12.5')
    tab._sweep_once()
    wait_jobs(tab, root)
    assert len(tab.scope_rows) == 1 and len(tab.scope_rows[0]) == 81
    assert 'peak 145.80000' in tab.v_scopeinfo.get()
    f = tab._freq_at(400 * 64 / 81 + 1)
    assert f == 14580000
    tab.v_tune.set('433.500')
    tab._tune()
    wait_jobs(tab, root)
    tab._poll_state()
    wait_jobs(tab, root)
    assert tab.v_freq.get() == '433.50000'
    # the logbook and the black box, empty on a fresh ACCESS FS: no error
    tab._load_log()
    wait_jobs(tab, root)
    # listening: frames arrive, a recording is written, the modem gets audio
    rx = []

    class Engine:
        def use_external(self):
            self.ext = True

        def feed(self, b):
            rx.append(len(b))
    tab.v_modem.set(True)
    eng = Engine()
    assert tab.modem_source(eng) and eng.ext and tab.listening
    tab.v_record.set(True)
    tab._record_toggled()
    time.sleep(1.5)
    tab._listen_info()
    assert 'frames' in tab.v_listeninfo.get()
    tab._toggle_listen()
    assert not tab.listening and rx and all(n == 384 for n in rx)
    wavs = os.listdir(importlib.import_module('erevos_k1_gui').OUT_DIR)
    assert any(w.endswith('.wav') for w in wavs)
    tab.modem_release()
    assert tab.engine is None
    np.testing.assert_equal(tab.k.frames > 100, True)
