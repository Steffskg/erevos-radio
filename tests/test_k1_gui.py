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

    def winfo_children(self):
        return []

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


def test_language_change_keeps_the_tab(gui):
    """The whole window is rebuilt on a language change: the UV-K1 tab must
    stay the same object (its link, sweeps and tables live in it) and take
    the new parent and the new texts."""
    app, root = gui
    tab = app.k1
    tab.scope_rows = [[-120.0] * 8]
    tab.scope_span = (14400000, 1250, 8)
    before = app.lang
    app._set_lang('en' if before == 'el' else 'el')
    assert app.k1 is tab and tab.f is app.tab_k1
    assert app.lang != before
    assert tab.v_info.get() == tab.t('not_conn')
    assert app.v_state.get() == app.t('idle') and app.v_status.get() == app.t('st_ready')
    root.run_later(1)                   # the scope's repaint in the new canvas
    app._set_lang(before)
    assert tab.v_info.get() == tab.t('not_conn')


def test_a_file_transfer_can_be_cancelled(gui, monkeypatch, tmp_path):
    """The CANCEL button was missing: cancel_flag was wired into send_file
    but nothing ever set it, so a long transfer could not be stopped."""
    app, root = gui
    import erevos_gui as G
    path = tmp_path / 'big.bin'
    path.write_bytes(b'x' * 4096)
    sent = {}

    class Station:
        call = 'TEST'

        def estimate_seconds(self, n, ratio=1.0):
            return 60.0

        def send_file(self, dst, p, cancel=None):
            sent['cancel'] = cancel
            while not cancel():
                time.sleep(0.01)
            return False
    app.station = Station()
    app.busy = False
    app.v_dst.set('EREVOS2')
    monkeypatch.setattr(G.filedialog, 'askopenfilename', lambda *a, **k: str(path))
    monkeypatch.setattr(G.messagebox, 'askyesno', lambda *a, **k: True)
    app._send_file()
    end = time.time() + 3
    while 'cancel' not in sent and time.time() < end:
        time.sleep(0.02)
    assert sent['cancel'] is not None and sent['cancel']() is False
    app._cancel_tx()
    assert sent['cancel']() is True
    end = time.time() + 3
    while app.busy and time.time() < end:
        time.sleep(0.02)
    assert not app.busy


def test_scope_picture(gui):
    """The band scope's waterfall as one picture: a PPM of the canvas width,
    three rows a sweep, the strongest column the brightest."""
    app, root = gui
    tab = app.k1
    rows = [[-120.0] * 16 for _ in range(4)]
    for r in rows:
        r[10] = -60.0
    tab.scope_rows = rows
    tab.scope_span = (14400000, 1250, 16)
    a, lo, hi = tab._scope_levels()
    assert lo < -120 < hi and a.shape == (4, 16)
    ppm = tab._waterfall_image(a, lo, hi, 160, 60)
    head, body = ppm.split(b'\n', 1)
    assert head == b'P6 160 12 255' and len(body) == 160 * 12 * 3
    px = np.frombuffer(body, dtype=np.uint8).reshape(12, 160, 3).astype(int).sum(axis=2)
    assert px[0, 105] > px[0, 20] + 200             # column 10 of 16 -> x 100..109
    tab._paint_scope()
    assert 'peak 144.12500' in tab.v_scopeinfo.get() and '4 sweeps' in tab.v_scopeinfo.get()
    assert tab._nice_step(200000, 8) == 50000 and tab._nice_step(999, 8) == 200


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
    assert tab.k is not None and tab.v_info.get().startswith('ACCESS-K1 1.')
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
    # two requests in a row: the second waits its turn (it used to be dropped
    # with "the radio is working" whenever the 1 s state poll was in flight)
    tab._poll_state()
    tab._load_log()
    tab._load_bbox()
    assert tab.busy and len(tab.pending) == 2
    wait_jobs(tab, root)
    assert tab.logbook is not None and tab.v_bboxinfo.get() == '0' and not tab.pending
    # and a language change with the radio connected keeps the link
    app._set_lang('en' if app.lang == 'el' else 'el')
    assert app.k1 is tab and tab.k is not None
    assert tab.v_info.get().startswith('ACCESS-K1 1.')
    assert tab.engine is None
    np.testing.assert_equal(tab.k.frames > 100, True)
