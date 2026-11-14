# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Steff_SKG
"""
The real window, in real tkinter: only where there is a display (skipped
otherwise, e.g. on a CI machine without one; `xvfb-run pytest` gives one).
What a stand-in for tkinter cannot show: which tab a key opens, that a
language change rebuilds every widget without an error from a late callback,
that the themed slider moves its variable.
"""

import importlib
import sys

import pytest


@pytest.fixture
def app(monkeypatch, tmp_path):
    try:
        import tkinter as tk
        if not hasattr(tk, 'TkVersion'):
            pytest.skip('a stand-in tkinter is loaded')
        root = tk.Tk()
    except Exception as e:                               # noqa: BLE001
        pytest.skip(f'no display: {e}')
    for m in ('erevos_gui', 'erevos_k1_gui'):
        sys.modules.pop(m, None)
    G = importlib.import_module('erevos_gui')
    monkeypatch.setattr(G, 'CONFIG_PATH', str(tmp_path / 'cfg.json'))
    errors = []
    root.report_callback_exception = lambda *a: errors.append(a)
    a = G.ErevosApp(root)
    yield a, root, errors
    a.k1.disconnect()
    root.destroy()
    for m in ('erevos_gui', 'erevos_k1_gui'):
        sys.modules.pop(m, None)


def pump(root, n=12):
    for _ in range(n):
        root.update()


def test_keys_open_the_right_tabs(app):
    a, root, errors = app
    pump(root)
    names = [a.nb.tab(i, 'text').strip() for i in range(a.nb.index('end'))]
    assert len(names) == 8 and 'UV-K1' in names
    root.event_generate('<F1>')
    pump(root)
    assert a.nb.index(a.nb.select()) == a.nb.index('end') - 1       # the guide, the last tab
    a.nb.select(a.tab_diag)
    assert a.nb.select() == str(a.tab_diag)
    assert names[a.nb.index(a.tab_diag)] in ('DIAGNOSTICS', 'ΔΙΑΓΝΩΣΤΙΚΑ')
    assert not errors


def test_language_change_in_the_real_window(app):
    a, root, errors = app
    pump(root)
    tab = a.k1
    tab.scope_rows = [[-120.0 + (i % 7) for i in range(64)] for _ in range(5)]
    tab.scope_span = (14400000, 1250, 64)
    for lang in ('en', 'el', 'en'):
        a._set_lang(lang)
        pump(root, 30)                 # late callbacks of the old widgets fire here
        assert a.k1 is tab
    assert a.v_state.get() == 'OFFLINE' and a.v_status.get() == 'ready'
    assert tab.scope.find_all()        # the scope was repainted in its new canvas
    assert not errors, errors


def test_slider_moves_its_variable(app):
    a, root, errors = app
    import tkinter as tk
    v = tk.DoubleVar(value=0.5)
    s = a._scale(root, v, 0.05, 1.0, 0.05, 260)
    s.pack()
    pump(root)
    s.event_generate('<Button-1>', x=250, y=20)
    pump(root)
    assert abs(v.get() - 1.0) < 1e-9
    s.event_generate('<Button-1>', x=130, y=20)
    pump(root)
    assert 0.45 <= v.get() <= 0.6 and abs(v.get() / 0.05 - round(v.get() / 0.05)) < 1e-6
    s.focus_force()
    pump(root)
    s.event_generate('<Left>')
    pump(root)
    assert not errors
