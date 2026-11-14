# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Steff_SKG
"""
EREVOS RADIO - the UV-K1 tab.

The UV-K1 with ACCESS RADIO FIRMWARE on the USB-C port becomes the
station's front end (erevos_k1.py does the talking):

    RADIO      frequency, mode, signal, battery, the radio's ACCESS modes;
               tune it from here
    LISTEN     its RX audio on the computer's speakers, recorded to WAV,
               and, if wanted, into the modem: EREVOS frames received
               without an audio cable
    SCOPE      a waterfall of a band, swept by the radio; click to tune
    LOGBOOK    SENTINEL (every reception and transmission), LINK marks,
               waterfall snapshots: list and CSV
    BLACK BOX  the radio's recordings: list, play, save as WAV

The work with the radio runs in threads; the widgets are only touched from
Tk's own loop (root.after).
"""

import contextlib
import csv
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np

import erevos_k1 as k1

OUT_DIR = os.path.expanduser('~/erevos-radio-k1')

T = {
 'tab': ('  UV-K1  ', '  UV-K1  '),
 'c_link': ('ΣΥΝΔΕΣΗ UV-K1', 'UV-K1 LINK'),
 'c_link_sub': ('ACCESS RADIO FIRMWARE · USB-C', 'ACCESS RADIO FIRMWARE · USB-C'),
 'port': ('Θύρα', 'Port'),
 'find': ('ΕΥΡΕΣΗ', 'FIND'),
 'connect': ('ΣΥΝΔΕΣΗ', 'CONNECT'),
 'disconnect': ('ΑΠΟΣΥΝΔΕΣΗ', 'DISCONNECT'),
 'not_conn': ('Δεν είναι συνδεδεμένος ασύρματος.', 'No radio connected.'),
 'link_hint': ('Ο UV-K1 με ACCESS-K1 1.7.0 ή νεότερο, ανοιχτός, στο USB-C. Το FORGE και '
               'το CHIRP πρέπει να είναι κλειστά (μία θύρα, ένα πρόγραμμα).',
               'The UV-K1 with ACCESS-K1 1.7.0 or later, switched on, on USB-C. Close EREVOS '
               'FORGE and CHIRP first (one port, one program).'),
 'c_radio': ('ΑΣΥΡΜΑΤΟΣ', 'RADIO'),
 'tune': ('ΣΥΝΤΟΝΙΣΜΟΣ', 'TUNE'),
 'tune_hint': ('Βάζει το VFO στη συχνότητα (MHz), όπως αν την πληκτρολογούσες στον ασύρματο.',
               'Sets the VFO to the frequency (MHz), as if typed on the radio.'),
 'c_listen': ('ΑΚΡΟΑΣΗ', 'LISTEN'),
 'listen_on': ('▶ ΑΚΡΟΑΣΗ', '▶ LISTEN'),
 'listen_off': ('■ ΤΕΛΟΣ', '■ STOP'),
 'speaker': ('Στα ηχεία του υπολογιστή', 'On the computer\'s speakers'),
 'record': ('Εγγραφή WAV', 'Record WAV'),
 'modem_rx': ('Λήψη modem από τον UV-K1', 'Modem RX from the UV-K1'),
 'modem_hint': ('Με ενεργό, η ΕΝΑΡΞΗ του σταθμού παίρνει τη λήψη από τον UV-K1 (USB-C) αντί '
                'για την κάρτα ήχου. Η εκπομπή μένει ως έχει (ηχεία/καλώδιο).',
                'When on, the station\'s START takes its RX from the UV-K1 (USB-C) instead of '
                'the sound card. Transmitting stays as it is (speakers/cable).'),
 'c_scope': ('ΦΑΣΜΑ ΖΩΝΗΣ', 'BAND SCOPE'),
 'from': ('Από MHz', 'From MHz'),
 'to': ('Έως MHz', 'To MHz'),
 'step': ('Βήμα kHz', 'Step kHz'),
 'sweep': ('ΣΑΡΩΣΗ', 'SWEEP'),
 'run': ('▶ ΣΥΝΕΧΩΣ', '▶ CONTINUOUS'),
 'halt': ('■ ΤΕΛΟΣ', '■ STOP'),
 'scope_hint': ('Ο ασύρματος σαρώνει (περίπου 1 ms ανά σημείο, χωρίς λήψη στο μεταξύ). '
                'Κλικ στο φάσμα: συντονισμός εκεί.',
                'The radio sweeps (about 1 ms a point, no reception meanwhile). '
                'Click the scope: tune there.'),
 'c_log': ('ΗΜΕΡΟΛΟΓΙΟ (SENTINEL)', 'LOGBOOK (SENTINEL)'),
 'load': ('ΛΗΨΗ ΑΠΟ ΤΟΝ ΑΣΥΡΜΑΤΟ', 'DOWNLOAD FROM THE RADIO'),
 'csv': ('ΑΠΟΘΗΚΕΥΣΗ CSV', 'SAVE CSV'),
 'log_hint': ('Κάθε λήψη και εκπομπή, αν στο μενού του ασυρμάτου Sentnl = ON. Και τα σημάδια '
              'του ACCESS LINK και τα στιγμιότυπα του ACCESS SPECTRUM.',
              'Every reception and transmission, with Sentnl = ON in the radio\'s menu. Also '
              'ACCESS LINK marks and ACCESS SPECTRUM snapshots.'),
 'c_bbox': ('ΜΑΥΡΟ ΚΟΥΤΙ', 'BLACK BOX'),
 'play': ('▶ ΠΑΙΞΙΜΟ', '▶ PLAY'),
 'save_wav': ('ΑΠΟΘΗΚΕΥΣΗ WAV', 'SAVE WAV'),
 'save_all': ('ΟΛΑ ΣΕ WAV', 'ALL AS WAV'),
 'bbox_hint': ('Ό,τι έγραψε ο ασύρματος με BlkBox = ON. Τίποτα δεν σβήνεται από εδώ.',
               'What the radio recorded with BlkBox = ON. Nothing is deleted from here.'),
 'busy': ('Περίμενε, ο ασύρματος δουλεύει…', 'Wait, the radio is working…'),
 'scope_empty': ('ΣΑΡΩΣΗ για να φανεί η ζώνη', 'SWEEP to see the band'),
 'h_when': ('ΠΟΤΕ', 'WHEN'), 'h_kind': ('ΕΙΔΟΣ', 'KIND'), 'h_freq': ('MHz', 'MHz'),
 'h_mod': ('ΔΙΑΜ', 'MOD'), 'h_secs': ('ΔΕΥΤ', 'SECS'), 'h_peak': ('ΚΟΡΥΦΗ dBm', 'PEAK dBm'),
 'h_ch': ('ΚΑΝ', 'CH'), 'h_bb': ('ΜΑΥΡΟ Κ. / LINK', 'BLACK BOX / LINK'),
 'h_id': ('ID', 'ID'), 'h_rssi': ('dBm', 'dBm'),
 'no_clock': ('χωρίς ρολόι', 'no clock'),
 'need_conn': ('Πρώτα ΣΥΝΔΕΣΗ με τον UV-K1.', 'CONNECT to the UV-K1 first.'),
}


class K1Tab:
    """The UV-K1 tab inside EREVOS RADIO's notebook."""

    def __init__(self, app, parent):
        import erevos_gui as G
        self.G = G
        self.app = app
        self.root = app.root
        self.f = parent
        self.k = None
        self.jobs = queue.Queue()
        self.pending = []               # what the user asked for while the port was busy
        self.busy = False
        self.listening = False
        self.recording = None
        self.rec_pcm = []
        self.play_q = None
        self.play_thread = None
        self.scope_run = False
        self.scope_rows = []
        self.scope_span = None
        self.logbook = None
        self.bbox = {}
        self._bb_freq = {}
        self._bb_rssi = {}
        self.level = 0.0
        self.last_state = None
        self.engine = None              # the station's AudioEngine when it takes K1 RX

        self.v_port = tk.StringVar(value=app.cfg.get('k1_port', ''))
        self.v_info = tk.StringVar(value=self.t('not_conn'))
        self.v_freq = tk.StringVar(value='—')
        self.v_line2 = tk.StringVar(value='')
        self.v_modes = tk.StringVar(value='')
        self.v_tune = tk.StringVar(value=app.cfg.get('k1_tune', '145.500'))
        self.v_tmod = tk.StringVar(value='FM')
        self.v_speaker = tk.BooleanVar(value=app.cfg.get('k1_speaker', True))
        self.v_record = tk.BooleanVar(value=False)
        self.v_modem = tk.BooleanVar(value=app.cfg.get('k1_modem', False))
        self.v_from = tk.StringVar(value=app.cfg.get('k1_from', '144.000'))
        self.v_to = tk.StringVar(value=app.cfg.get('k1_to', '146.000'))
        self.v_step = tk.StringVar(value=app.cfg.get('k1_step', '12.5'))
        self.v_listeninfo = tk.StringVar(value='')
        self.v_scopeinfo = tk.StringVar(value='')
        self.v_loginfo = tk.StringVar(value='')
        self.v_bboxinfo = tk.StringVar(value='')
        self._build()
        self.root.after(200, self._tick)

    def t(self, key):
        v = T.get(key) or (key, key)
        return v[0 if self.app.lang == 'el' else 1]

    # ------------------------------------------------------------------ widgets

    def _build(self):
        G, a, f = self.G, self.app, self.f

        c = a._card(f, self.t('c_link'), self.t('c_link_sub'))
        row = tk.Frame(c, bg=G.CARD)
        row.pack(fill='x')
        tk.Label(row, text=self.t('port'), bg=G.CARD, fg=G.GREEN, font=G.MONO_S).pack(side='left')
        self.cb_port = ttk.Combobox(row, textvariable=self.v_port, width=18,
                                    values=k1.find_ports(), font=G.MONO_S)
        self.cb_port.pack(side='left', padx=8)
        a._btn(row, self.t('find'), self._find).pack(side='left')
        self.b_conn = a._btn(row, self.t('connect'), self._toggle_conn, 'solid', width=14)
        self.b_conn.pack(side='left', padx=8)
        tk.Label(row, textvariable=self.v_info, bg=G.CARD, fg=G.MID, font=G.MONO_S).pack(side='left',
                                                                                          padx=8)
        a._hint(c, self.t('link_hint'))

        c = a._card(f, self.t('c_radio'))
        top = tk.Frame(c, bg=G.CARD)
        top.pack(fill='x')
        tk.Label(top, textvariable=self.v_freq, bg=G.CARD, fg=G.GLOW,
                 font=(G.MONO_L[0], 26, 'bold')).pack(side='left')
        right = tk.Frame(top, bg=G.CARD)
        right.pack(side='left', padx=18)
        tk.Label(right, textvariable=self.v_line2, bg=G.CARD, fg=G.GREEN, font=G.MONO_B,
                 anchor='w').pack(anchor='w')
        tk.Label(right, textvariable=self.v_modes, bg=G.CARD, fg=G.AMBER, font=G.MONO_S,
                 anchor='w').pack(anchor='w')
        self.meter = tk.Canvas(c, height=26, bg=G.PANEL, highlightthickness=0)
        self.meter.pack(fill='x', pady=(10, 4))
        row = tk.Frame(c, bg=G.CARD)
        row.pack(fill='x', pady=(6, 0))
        a._entry(row, self.v_tune, 12, G.MONO_B, 'center').pack(side='left', ipady=5)
        ttk.Combobox(row, textvariable=self.v_tmod, values=('FM', 'AM', 'USB'), width=5,
                     state='readonly', font=G.MONO_S).pack(side='left', padx=8)
        a._btn(row, self.t('tune'), self._tune).pack(side='left')
        a._hint(c, self.t('tune_hint'))

        c = a._card(f, self.t('c_listen'))
        row = tk.Frame(c, bg=G.CARD)
        row.pack(fill='x')
        self.b_listen = a._btn(row, self.t('listen_on'), self._toggle_listen, 'solid', width=14)
        self.b_listen.pack(side='left')
        for var, key in ((self.v_speaker, 'speaker'), (self.v_record, 'record'),
                         (self.v_modem, 'modem_rx')):
            tk.Checkbutton(row, text=self.t(key), variable=var, bg=G.CARD, fg=G.GREEN,
                           selectcolor=G.VOID, activebackground=G.CARD, font=G.MONO_S,
                           highlightthickness=0, bd=0,
                           command=self._record_toggled if key == 'record' else None
                           ).pack(side='left', padx=(14, 0))
        self.vu = tk.Canvas(c, height=10, bg=G.PANEL, highlightthickness=0)
        self.vu.pack(fill='x', pady=(10, 2))
        tk.Label(c, textvariable=self.v_listeninfo, bg=G.CARD, fg=G.MID, font=G.MONO_XS,
                 anchor='w').pack(fill='x')
        a._hint(c, self.t('modem_hint'))

        c = a._card(f, self.t('c_scope'))
        row = tk.Frame(c, bg=G.CARD)
        row.pack(fill='x')
        for key, var in (('from', self.v_from), ('to', self.v_to), ('step', self.v_step)):
            tk.Label(row, text=self.t(key), bg=G.CARD, fg=G.GREEN, font=G.MONO_S).pack(side='left')
            a._entry(row, var, 9, G.MONO_S, 'center').pack(side='left', padx=(6, 14), ipady=3)
        a._btn(row, self.t('sweep'), self._sweep_once).pack(side='left')
        self.b_run = a._btn(row, self.t('run'), self._toggle_scope)
        self.b_run.pack(side='left', padx=8)
        self.scope = tk.Canvas(c, height=300, bg=G.VOID, highlightthickness=0, cursor='crosshair')
        self.scope.pack(fill='x', pady=(10, 4))
        self.scope.bind('<Button-1>', self._scope_click)
        self.scope.bind('<Motion>', self._scope_hover)
        self.scope.bind('<Leave>', lambda e: self.scope.delete('cursor'))
        self.scope.bind('<Configure>', self._scope_resized)
        tk.Label(c, textvariable=self.v_scopeinfo, bg=G.CARD, fg=G.MID, font=G.MONO_XS,
                 anchor='w').pack(fill='x')
        a._hint(c, self.t('scope_hint'))

        c = a._card(f, self.t('c_log'))
        row = tk.Frame(c, bg=G.CARD)
        row.pack(fill='x')
        a._btn(row, self.t('load'), self._load_log, 'solid').pack(side='left')
        a._btn(row, self.t('csv'), self._save_csv).pack(side='left', padx=8)
        tk.Label(row, textvariable=self.v_loginfo, bg=G.CARD, fg=G.MID, font=G.MONO_XS).pack(
            side='left', padx=8)
        cols = ('when', 'kind', 'freq', 'mod', 'secs', 'peak', 'ch', 'bb')
        self.tv_log = ttk.Treeview(c, columns=cols, show='headings', height=9)
        for col, w in zip(cols, (190, 70, 110, 60, 70, 70, 50, 110)):
            self.tv_log.heading(col, text=self.t('h_' + col), anchor='w')
            self.tv_log.column(col, width=w, anchor='w')
        self.tv_log.pack(fill='x', pady=(8, 0))
        a._hint(c, self.t('log_hint'))

        c = a._card(f, self.t('c_bbox'))
        row = tk.Frame(c, bg=G.CARD)
        row.pack(fill='x')
        a._btn(row, self.t('load'), self._load_bbox, 'solid').pack(side='left')
        a._btn(row, self.t('play'), self._play_bbox).pack(side='left', padx=8)
        a._btn(row, self.t('save_wav'), self._save_bbox).pack(side='left')
        a._btn(row, self.t('save_all'), self._save_all_bbox).pack(side='left', padx=8)
        tk.Label(row, textvariable=self.v_bboxinfo, bg=G.CARD, fg=G.MID, font=G.MONO_XS).pack(
            side='left', padx=8)
        cols = ('id', 'when', 'freq', 'secs', 'rssi')
        self.tv_bb = ttk.Treeview(c, columns=cols, show='headings', height=6)
        for col, w in zip(cols, (70, 190, 110, 70, 70)):
            self.tv_bb.heading(col, text=self.t('h_' + col), anchor='w')
            self.tv_bb.column(col, width=w, anchor='w')
        self.tv_bb.pack(fill='x', pady=(8, 0))
        a._hint(c, self.t('bbox_hint'))

    def rebuild(self, parent):
        """A language change rebuilt the notebook: new widgets in the new
        parent, with the link, the sweep history and the tables kept."""
        self.f = parent
        self._build()
        if self.k:
            self.v_info.set(f'{self.k.firmware}')
            self.b_conn.configure(text=self.t('disconnect'))
        else:
            self.v_info.set(self.t('not_conn'))
        if self.listening:
            self.b_listen.configure(text=self.t('listen_off'))
        if self.scope_run:
            self.b_run.configure(text=self.t('halt'))
        if self.scope_rows:
            self.root.after(80, self._paint_scope)
        if self.logbook:
            self._fill_log(self.logbook)
        if self.bbox:
            rows = [(rid, recs, self._bb_freq.get(rid, 0), self._bb_rssi.get(rid, 0))
                    for rid, recs in sorted(self.bbox.items(), reverse=True)]
            self._fill_bbox(rows)

    # ------------------------------------------------------------------ plumbing

    def _say(self, text, tag='sys'):
        with contextlib.suppress(Exception):
            self.app._say('[UV-K1] ' + text, tag)

    def _job(self, fn, done=None, wait=True):
        """Run fn() off the Tk thread; done(result) back on it. One job at a
        time on the port: what the user asked for waits its turn (wait=True),
        the periodic state poll is simply skipped when the radio is busy."""
        if not self.k:
            messagebox.showinfo('EREVOS', self.t('need_conn'))
            return
        if self.busy:
            if wait and len(self.pending) < 8:
                self.pending.append((fn, done))
            elif wait:
                self._say(self.t('busy'), 'warn')
            return
        self.busy = True

        def run():
            try:
                res, err = fn(), None
            except Exception as e:                       # noqa: BLE001
                res, err = None, e
            self.jobs.put((done, res, err))
        threading.Thread(target=run, daemon=True).start()

    def _tick(self):
        try:
            while True:
                done, res, err = self.jobs.get_nowait()
                self.busy = False
                if err:
                    self._say(str(err), 'warn')
                elif done:
                    done(res)
        except queue.Empty:
            pass
        if not self.busy and self.pending:
            if self.k:
                self._job(*self.pending.pop(0))
            else:
                self.pending.clear()
        self._paint_meter()
        self.root.after(150, self._tick)

    # ------------------------------------------------------------------ link

    def _find(self):
        ports = k1.find_ports()
        self.cb_port.configure(values=ports)
        if ports and self.v_port.get() not in ports:
            self.v_port.set(ports[0])

    def _toggle_conn(self):
        if self.k:
            self.disconnect()
            return
        port = self.v_port.get().strip() or None
        try:
            self.k = k1.open_radio(port, on_audio=self._on_audio)
        except k1.K1Error as e:
            messagebox.showerror('EREVOS', str(e))
            return
        self.v_port.set(self.k.port)
        self.app.cfg['k1_port'] = self.k.port
        self.v_info.set(f'{self.k.firmware}')
        self.b_conn.configure(text=self.t('disconnect'))
        self._say(f'{self.k.port}: {self.k.firmware}', 'ok')
        self._poll_state()

    def disconnect(self):
        self.scope_run = False
        self.pending.clear()
        if self.listening:
            self._stop_listen()
        if self.k:
            with contextlib.suppress(Exception):
                self.k.close()
        self.k = None
        self.v_info.set(self.t('not_conn'))
        self.b_conn.configure(text=self.t('connect'))
        self.v_freq.set('—')
        self.v_line2.set('')
        self.v_modes.set('')

    def _poll_state(self):
        if not self.k:
            return
        if not self.busy and not self.scope_run:
            self._job(self.k.state, self._show_state, wait=False)
        self.root.after(1000, self._poll_state)

    def _show_state(self, s):
        self.last_state = s
        self.v_freq.set(f'{s["rx_mhz"]:.5f}')
        ch = f'CH {s["channel"]}' if s['channel'] else 'VFO'
        what = {'TX': 'TX', 'RX': 'RX'}.get(s['function'], s['function'])
        self.v_line2.set(f'{s["mod"]}  ·  {ch}  ·  {what}  ·  {s["dbm"]} dBm  ·  '
                         f'{s["battery_v"]:.2f} V {s["battery_pct"]}%')
        modes = []
        if s['shield']:
            modes.append(f'SHIELD {"AUTO" if s["shield"] == 4 else "S" + str(s["shield"])}'
                         f'→{s["shield_level"]}')
        if s['blind']:
            modes.append('BLIND')
        if s['blackbox']:
            modes.append('BLACK BOX' + (' ●REC' if s['recording'] else ''))
        if s['sentinel']:
            modes.append('SENTINEL')
        if s['locked']:
            modes.append('KEYS LOCKED')
        self.v_modes.set('   '.join(modes))

    def _paint_meter(self):
        G = self.G
        s = self.last_state
        try:
            w = max(10, self.meter.winfo_width())
        except tk.TclError:                              # rebuilt under us
            return
        self.meter.delete('all')
        if s:
            dbm = s['dbm']
            x = int((dbm + 130) / 90 * w)
            col = G.RED if s['transmitting'] else (G.GREEN if s['receiving'] else G.GHOST)
            self.meter.create_rectangle(0, 4, max(0, min(w, x)), 22, fill=col, width=0)
            for i, lab in enumerate(('S1', 'S3', 'S5', 'S7', 'S9', '+20', '+40')):
                d = (-141 + 12 * i) if i < 5 else (-93 + 20 * (i - 4))
                xx = int((d + 130) / 90 * w)
                if 0 <= xx < w:
                    self.meter.create_line(xx, 0, xx, 26, fill=G.EDGE)
                    self.meter.create_text(xx + 3, 13, text=lab, anchor='w',
                                           fill=G.VOID if xx + 24 < x and col != G.GHOST else G.FAINT,
                                           font=G.MONO_XS)
        lw = max(10, self.vu.winfo_width())
        self.vu.delete('all')
        self.vu.create_rectangle(0, 0, int(min(1.0, self.level * 4) * lw), 10,
                                 fill=G.GREEN, width=0)

    # ------------------------------------------------------------------ tune

    def _tune(self):
        try:
            f = int(round(float(self.v_tune.get().replace(',', '.')) * 100000))
        except ValueError:
            messagebox.showerror('EREVOS', 'MHz?')
            return
        self.app.cfg['k1_tune'] = self.v_tune.get()
        mod = self.v_tmod.get()
        self._job(lambda: self.k.tune(f, mod), lambda r: self._say(f'VFO {r / 100000:.5f} MHz {mod}', 'ok'))

    # ------------------------------------------------------------------ listen

    def _on_audio(self, pcm, info):
        """Reader thread: 64 samples at 8 kHz."""
        x = pcm.astype(np.float32) / 32768.0
        self.level = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
        if self.recording is not None:
            self.rec_pcm.append(pcm.copy())
        if self.play_q is not None and self.v_speaker.get():
            with contextlib.suppress(queue.Full):
                self.play_q.put_nowait(x)
        eng = self.engine
        if eng is not None:
            eng.feed(k1.upsample(pcm) / 32768.0)
        self._last_info = info

    def _toggle_listen(self):
        if self.listening:
            self._stop_listen()
        else:
            self._start_listen()

    def _start_listen(self):
        if not self.k:
            messagebox.showinfo('EREVOS', self.t('need_conn'))
            return
        try:
            self.k.audio_start()
        except k1.K1Error as e:
            messagebox.showerror('EREVOS', str(e))
            return
        self.listening = True
        self.b_listen.configure(text=self.t('listen_off'))
        self._start_speaker()
        if self.v_record.get():
            self._record_toggled()
        self._listen_info()

    def _stop_listen(self):
        self.listening = False
        with contextlib.suppress(Exception):
            self.k.audio_stop()
        self._stop_speaker()
        if self.recording is not None:
            self._finish_recording()
        self.b_listen.configure(text=self.t('listen_on'))
        self.v_listeninfo.set('')

    def _listen_info(self):
        if not self.listening or not self.k:
            return
        info = getattr(self, '_last_info', None) or {}
        sq = 'SQUELCH OPEN' if info.get('squelch') else 'squelch closed'
        tx = '  TX' if info.get('tx') else ''
        rec = f'  ● REC {len(self.rec_pcm) * 64 / 8000:.0f} s' if self.recording else ''
        self.v_listeninfo.set(f'{self.k.frames} frames  ·  lost {self.k.lost}  ·  {sq}{tx}'
                              f'  ·  {info.get("dbm", 0):.0f} dBm{rec}')
        self.root.after(500, self._listen_info)

    def _start_speaker(self):
        try:
            import sounddevice as sd
        except Exception:                                # noqa: BLE001
            return
        self.play_q = queue.Queue(maxsize=200)

        def run(q=self.play_q):
            try:
                with sd.OutputStream(samplerate=48000, channels=1, dtype='float32') as st:
                    while self.play_q is q:
                        try:
                            x = q.get(timeout=0.3)
                        except queue.Empty:
                            continue
                        st.write(k1.upsample(x * 32768.0).reshape(-1, 1) / 32768.0)
            except Exception as e:                       # noqa: BLE001
                self.jobs.put((None, None, e))
        self.play_thread = threading.Thread(target=run, daemon=True)
        self.play_thread.start()

    def _stop_speaker(self):
        self.play_q = None

    def _record_toggled(self):
        if self.v_record.get() and self.listening and self.recording is None:
            os.makedirs(OUT_DIR, exist_ok=True)
            self.recording = os.path.join(OUT_DIR, time.strftime('k1_%Y%m%d_%H%M%S.wav'))
            self.rec_pcm = []
        elif not self.v_record.get() and self.recording is not None:
            self._finish_recording()

    def _finish_recording(self):
        path, pcm = self.recording, self.rec_pcm
        self.recording, self.rec_pcm = None, []
        if pcm:
            k1.write_wav(path, np.concatenate(pcm))
            self._say(f'WAV: {path}', 'ok')

    def modem_source(self, engine):
        """Called by the station's START: K1 RX into this AudioEngine."""
        if not (self.v_modem.get() and self.k):
            return False
        engine.use_external()
        self.engine = engine
        if not self.listening:
            self._start_listen()
        return True

    def modem_release(self):
        self.engine = None

    def settings(self):
        """What the app saves in its config file."""
        return {'k1_port': self.v_port.get(), 'k1_tune': self.v_tune.get(),
                'k1_speaker': self.v_speaker.get(), 'k1_modem': self.v_modem.get(),
                'k1_from': self.v_from.get(), 'k1_to': self.v_to.get(),
                'k1_step': self.v_step.get()}

    # ------------------------------------------------------------------ scope

    def _span(self):
        try:
            f0 = int(round(float(self.v_from.get().replace(',', '.')) * 100000))
            f1 = int(round(float(self.v_to.get().replace(',', '.')) * 100000))
            st = int(round(float(self.v_step.get().replace(',', '.')) * 100))
        except ValueError:
            return None
        if st <= 0 or f1 <= f0:
            return None
        n = min(512, (f1 - f0) // st + 1)
        for k in ('from', 'to', 'step'):
            self.app.cfg['k1_' + k] = getattr(self, 'v_' + k).get()
        return f0, st, n

    def _sweep_once(self, again=False):
        span = self._span()
        if not span:
            messagebox.showerror('EREVOS', 'MHz / kHz?')
            self.scope_run = False
            return
        if span != self.scope_span:
            self.scope_rows = []
            self.scope_span = span
        f0, st, n = span

        def done(levels):
            self.scope_rows.insert(0, levels)
            del self.scope_rows[180:]
            self._paint_scope()
            if self.scope_run:
                self.root.after(50, lambda: self._sweep_once(True))
        if again and not self.scope_run:
            return
        self._job(lambda: self.k.sweep(f0, st, n), done)

    def _toggle_scope(self):
        self.scope_run = not self.scope_run
        self.b_run.configure(text=self.t('halt') if self.scope_run else self.t('run'))
        if self.scope_run:
            self._sweep_once(True)

    TRACE_H = 104           # the newest sweep as a trace: rows 0..TRACE_H
    AXIS_H = 16             # frequency marks under it
    ROW_PX = 3              # one sweep of the waterfall

    def _scope_levels(self):
        """Noise floor and range of the picture, from what was measured: the
        lower quartile of everything is the floor, 55 dB above it is white."""
        n = len(self.scope_rows[0])
        rows = [r for r in self.scope_rows if len(r) == n]
        a = np.asarray(rows, dtype=np.float32)
        lo = float(np.percentile(a, 25)) - 3.0
        return a, lo, lo + 55.0

    def _waterfall_image(self, a, lo, hi, w, h):
        """rows x n levels -> a w x h picture (PPM), through the app's palette."""
        pal = getattr(self, '_pal_rgb', None)
        if pal is None:
            pal = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in self.app._palette()],
                           dtype=np.uint8)
            self._pal_rgb = pal
        rows = max(1, min(len(a), h // self.ROW_PX))
        idx = np.clip((a[:rows] - lo) / (hi - lo) * (len(pal) - 1), 0, len(pal) - 1).astype(np.intp)
        cols = np.minimum((np.arange(w) * a.shape[1]) // w, a.shape[1] - 1)
        img = pal[idx[:, cols]]                                      # rows x w x 3
        img = np.repeat(img, self.ROW_PX, axis=0)
        return b'P6 %d %d 255\n' % (w, img.shape[0]) + img.tobytes()

    @staticmethod
    def _nice_step(span, about=8):
        """A round spacing (1, 2, 5 x 10^k) giving about that many marks."""
        raw = max(1, span // about)
        k = 1
        while k * 10 <= raw:
            k *= 10
        for m in (1, 2, 5, 10):
            if m * k >= raw:
                return m * k
        return 10 * k

    def _paint_scope(self):
        G = self.G
        c = self.scope
        try:
            c.delete('all')
            w, h = max(100, c.winfo_width()), max(100, c.winfo_height())
        except tk.TclError:                              # rebuilt under us
            return
        if not self.scope_rows or not self.scope_span:
            c.create_text(w // 2, h // 2, text=self.t('scope_empty'), fill=G.FAINT, font=G.MONO_S)
            return
        a, lo, hi = self._scope_levels()
        f0, st, n = self.scope_span
        last = a[0]
        bw = w / n
        top = self.TRACE_H

        def y_of(d):
            return top - 2 - (max(lo, min(hi, d)) - lo) / (hi - lo) * (top - 12)

        # level grid, every 20 dB
        d = int(np.ceil(lo / 20.0) * 20)
        while d < hi:
            y = y_of(d)
            c.create_line(0, y, w, y, fill=G.EDGE, dash=(2, 4))
            c.create_text(4, y - 1, text=f'{d}', anchor='sw', fill=G.FAINT, font=G.MONO_XS)
            d += 20
        # the newest sweep: filled, with a bright edge
        pts = []
        for i, v in enumerate(last):
            pts += [i * bw + bw / 2, y_of(float(v))]
        if len(pts) >= 4:
            c.create_polygon(pts[0], top, *pts, pts[-2], top, fill=G.GHOST, outline='')
            c.create_line(*pts, fill=G.GREEN, width=2)
        peak = int(np.argmax(last))
        px, py = peak * bw + bw / 2, y_of(float(last[peak]))
        c.create_polygon(px - 5, py - 11, px + 5, py - 11, px, py - 3, fill=G.AMBER, outline='')
        lab = f'{(f0 + peak * st) / 100000:.5f}  {int(last[peak])} dBm'
        if px > w / 2:                                   # beside the marker, on the roomy side
            c.create_text(px - 9, max(8, py - 7), text=lab, anchor='e', fill=G.AMBER, font=G.MONO_XS)
        else:
            c.create_text(px + 9, max(8, py - 7), text=lab, anchor='w', fill=G.AMBER, font=G.MONO_XS)
        # frequency marks at round spacings (10 Hz units)
        c.create_line(0, top, w, top, fill=G.EDGE)
        span = (n - 1) * st
        step = self._nice_step(span, max(3, w // 130))
        m = -(-f0 // step) * step
        while m <= f0 + span:
            x = (m - f0) / st * bw + bw / 2
            c.create_line(x, top, x, top + 4, fill=G.MID)
            txt = f'{m / 100000:.3f}'.rstrip('0').rstrip('.') if step >= 100 else f'{m / 100000:.5f}'
            c.create_text(max(2, min(w - 2, x)), top + 10, text=txt, fill=G.MID, font=G.MONO_XS,
                          anchor='w' if x < 24 else ('e' if x > w - 24 else 'center'))
            m += step
        # the waterfall: newest sweep on top
        wy = top + self.AXIS_H
        self._scope_img = tk.PhotoImage(data=self._waterfall_image(a, lo, hi, w, h - wy), format='ppm')
        c.create_image(0, wy, image=self._scope_img, anchor='nw')
        self.v_scopeinfo.set(f'{f0 / 100000:.4f} - {(f0 + (n - 1) * st) / 100000:.4f} MHz · '
                             f'{n} points · peak {(f0 + peak * st) / 100000:.5f} MHz '
                             f'{int(last[peak])} dBm · {len(a)} sweeps')

    def _scope_resized(self, _e=None):
        if getattr(self, '_scope_after', None):
            with contextlib.suppress(Exception):
                self.root.after_cancel(self._scope_after)
        self._scope_after = self.root.after(60, self._paint_scope)

    def _freq_at(self, x):
        if not self.scope_span:
            return None
        f0, st, n = self.scope_span
        w = max(100, self.scope.winfo_width())
        i = max(0, min(n - 1, int(x / (w / n))))
        return f0 + i * st

    def _scope_hover(self, e):
        f = self._freq_at(e.x)
        if f and self.scope_rows:
            i = (f - self.scope_span[0]) // self.scope_span[1]
            w = max(100, self.scope.winfo_width())
            self.scope.delete('cursor')
            self.scope.create_line(e.x, 0, e.x, self.scope.winfo_height(), fill=self.G.CYAN,
                                   tags='cursor')
            left = e.x > w - 190
            self.scope.create_text(e.x + (-6 if left else 6), 10, anchor='ne' if left else 'nw',
                                   fill=self.G.CYAN, tags='cursor',
                                   text=f'{f / 100000:.5f}  {int(self.scope_rows[0][i])} dBm',
                                   font=self.G.MONO_XS)

    def _scope_click(self, e):
        f = self._freq_at(e.x)
        if f and self.k:
            self.v_tune.set(f'{f / 100000:.5f}')
            was = self.scope_run
            self.scope_run = False
            self.b_run.configure(text=self.t('run'))

            def done(r):
                self._say(f'VFO {r / 100000:.5f} MHz', 'ok')
                if was:
                    self._toggle_scope()
            self.root.after(300, lambda: self._job(lambda: self.k.tune(f), done))

    # ------------------------------------------------------------------ logbook

    def _when(self, e):
        if e.get('unix'):
            return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e['start']))
        s = int(e['start'])                              # seconds since power-on
        return f'+{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d} ({self.t("no_clock")})'

    def _fill_log(self, lb):
        self.tv_log.delete(*self.tv_log.get_children())
        for e in lb['sentinel']:
            self.tv_log.insert('', 'end', values=(
                self._when(e), e['kind'], f'{e["mhz"]:.5f}', e['mod'], f'{e["seconds"]:.1f}',
                e['peak_dbm'] if e['kind'] == 'RX' else '', e['channel'] or '',
                e['blackbox'] or ''))
        for e in lb['link']:
            self.tv_log.insert('', 'end', values=(
                time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e['time'])) if e['time'] else '',
                f'LINK {e["mark"]}', f'{e["mhz"]:.5f}', '', '', e['dbm'], '',
                f'{e["min"]}/{e["max"]}/{e["avg"]}'))
        self.v_loginfo.set(f'{len(lb["sentinel"])} SENTINEL · {len(lb["link"])} LINK · '
                           f'{len(lb["waterfall"])} waterfall')

    def _load_log(self):
        def done(lb):
            self.logbook = lb
            self._fill_log(lb)
            if lb['waterfall']:
                wf = lb['waterfall'][0]
                self.scope_span = (wf['start'], wf['step'], wf['bins'])
                self.scope_rows = [list(r) for r in wf['dbm']]
                self._paint_scope()
        self._job(self.k.logbook, done)

    def _save_csv(self):
        if not self.logbook:
            return
        path = filedialog.asksaveasfilename(defaultextension='.csv',
                                            initialfile=time.strftime('k1_logbook_%Y%m%d.csv'))
        if not path:
            return
        with open(path, 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['when', 'kind', 'mhz', 'mod', 'seconds', 'peak_dbm', 'channel', 'blackbox'])
            for e in self.logbook['sentinel']:
                w.writerow([k1._when(e), e['kind'], f'{e["mhz"]:.5f}', e['mod'], e['seconds'],
                            e['peak_dbm'] if e['kind'] == 'RX' else '', e['channel'] or '',
                            e['blackbox'] or ''])
        self._say(f'CSV: {path}', 'ok')

    # ------------------------------------------------------------------ black box

    def _load_bbox(self):
        def fetch():
            out = []
            for rid, recs in sorted(self.k.blackbox().items(), reverse=True):
                head = self.k.fs_read(recs[0]['addr'], 12)
                freq = int.from_bytes(head[4:8], 'little') if head[:1] == b'B' else 0
                out.append((rid, recs, freq, head[11] - 160 if len(head) > 11 else 0))
            return out

        def done(lst):
            self.bbox = {rid: recs for rid, recs, _, _ in lst}
            self._bb_freq = {rid: f for rid, _, f, _ in lst}
            self._bb_rssi = {rid: r for rid, _, _, r in lst}
            self._fill_bbox(lst)
        self._job(fetch, done)

    def _fill_bbox(self, lst):
        self.tv_bb.delete(*self.tv_bb.get_children())
        for rid, recs, freq, rssi in lst:
            secs = sum(r['len'] - 13 for r in recs) * 2 / 8000
            when = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(recs[0]['time'])) \
                if recs[0]['time'] else '—'
            self.tv_bb.insert('', 'end', iid=str(rid),
                              values=(rid, when, f'{freq / 100000:.5f}', f'{secs:.1f}', rssi))
        self.v_bboxinfo.set(f'{len(lst)}')

    def _selected_bbox(self):
        sel = self.tv_bb.selection()
        return int(sel[0]) if sel else None

    def _play_bbox(self):
        rid = self._selected_bbox()
        if rid is None:
            return
        tmp = os.path.join(OUT_DIR, f'.play_{rid}.wav')
        os.makedirs(OUT_DIR, exist_ok=True)

        def done(info):
            try:
                import sounddevice as sd
                import wave
                with wave.open(tmp) as w:
                    pcm = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2')
                sd.play(k1.upsample(pcm) / 32768.0, 48000)
            except Exception as e:                       # noqa: BLE001
                self._say(str(e), 'warn')
        self._job(lambda: self.k.blackbox_wav(self.bbox[rid], tmp), done)

    def _save_bbox(self):
        rid = self._selected_bbox()
        if rid is None:
            return
        path = filedialog.asksaveasfilename(defaultextension='.wav',
                                            initialfile=f'blackbox_{rid:05d}.wav')
        if path:
            self._job(lambda: self.k.blackbox_wav(self.bbox[rid], path),
                      lambda info: self._say(f'WAV: {path} ({info["seconds"]:.1f} s)', 'ok'))

    def _save_all_bbox(self):
        if not self.bbox:
            return
        folder = filedialog.askdirectory(initialdir=OUT_DIR)
        if not folder:
            return
        items = dict(self.bbox)

        def run():
            for rid, recs in items.items():
                self.k.blackbox_wav(recs, os.path.join(folder, f'blackbox_{rid:05d}.wav'))
            return len(items)
        self._job(run, lambda n: self._say(f'{n} WAV → {folder}', 'ok'))
