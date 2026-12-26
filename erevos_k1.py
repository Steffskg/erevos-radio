#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Steff_SKG
"""
EREVOS RADIO <-> UV-K1 with ACCESS RADIO FIRMWARE, over USB-C.

The radio is the front end, EREVOS RADIO the station:

    LISTEN    the radio's RX audio on the computer (ACCESS AUDIO, 8 kHz,
              A-law, ACCESS-K1 1.2.0 and later), with frequency, RSSI and
              squelch, recorded to WAV if wanted
    MODEM RX  that same audio into the EREVOS modem: messages and files sent
              to this station are decoded without an audio cable
    STATE     frequency, modulation, signal, battery, the ACCESS modes
              (ACCESS CTRL, ACCESS-K1 1.7.0 and later)
    SCOPE     a band sweep for the waterfall; a click tunes the radio
    LOGBOOK   the SENTINEL records (every reception and transmission), the
              LINK marks and the waterfall snapshots, from ACCESS FS
    BLACK BOX the radio's recordings (IMA ADPCM) as WAV files

Nothing here writes ACCESS FS or transmits: TUNE sets the VFO, as a keypad
entry does. The serial framing and the session (hello, timestamp, retries)
are EREVOS FORGE's (forge/serialport.py, forge/spiflash.py, same author);
the protocols are the firmware's (App/app/access_*.h of ACCESS-K1).

    python3 erevos_k1.py                 # find the radio, print its state
    python3 erevos_k1.py --port /dev/ttyACM0 --sweep 14400000 14600000    # 10 Hz units
    python3 erevos_k1.py --logbook       # the SENTINEL records
    python3 erevos_k1.py --blackbox DIR  # every recording as a WAV file
"""

import errno
import glob
import os
import queue
import random
import select
import struct
import sys
import threading
import time
import wave

import numpy as np

try:
    import termios
except ImportError:          # Windows: no termios (the K1 link is Linux/macOS)
    termios = None

# ---------------------------------------------------------------------------
# Framing (EREVOS FORGE, forge/serialport.py)
# ---------------------------------------------------------------------------

OBFUS = bytes([0x16, 0x6c, 0x14, 0xe6, 0x2e, 0x91, 0x0d, 0x40,
               0x21, 0x35, 0xd5, 0x40, 0x13, 0x03, 0xe9, 0x80])
MAX_MSG = 512

CMD_HELLO, REPLY_HELLO = 0x0514, 0x0515
AUDIO_START, AUDIO_STOP, AUDIO_FRAME = 0x0A20, 0x0A22, 0x0A2F
FS_LIST, FS_READ, CLOCK_GET = 0x0A34, 0x0A36, 0x0A40
CTRL_STATE, CTRL_SWEEP, CTRL_TUNE = 0x0A50, 0x0A52, 0x0A54

T_REC, T_LOG = 3, 6
SENTINEL_ID = 1
LINK_ID = 0x200
WATERFALL_ID = 0x300

STATUS = {0: 'ok', 1: 'locked (power-on password)', 2: 'out of range', 3: 'not ready',
          4: 'busy (transmitting?)', 5: 'full', 6: 'CRC mismatch', 7: 'bad argument'}
FUNCTIONS = {0: 'idle', 1: 'TX', 2: 'monitor', 3: 'RX', 4: 'RX', 5: 'power save'}
MODULATIONS = {0: 'FM', 1: 'AM', 2: 'USB'}


class K1Error(Exception):
    pass


def _xor(data):
    return bytes(b ^ OBFUS[i % 16] for i, b in enumerate(data))


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def make_frame(msg):
    if len(msg) % 2:
        msg = msg + b'\x00'
    body = msg + crc16(msg).to_bytes(2, 'little')
    return b'\xab\xcd' + len(msg).to_bytes(2, 'little') + _xor(body) + b'\xdc\xba'


class FrameParser:
    """Incremental frame decoder: feed() returns the messages."""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, data):
        self.buf.extend(data)
        out = []
        while True:
            start = self.buf.find(b'\xab\xcd')
            if start < 0:
                del self.buf[:max(0, len(self.buf) - 1)]
                return out
            del self.buf[:start]
            if len(self.buf) < 4:
                return out
            n = self.buf[2] | (self.buf[3] << 8)
            if n == 0 or n > MAX_MSG:
                del self.buf[:2]
                continue
            end = 4 + n + 2
            if len(self.buf) < end + 2:
                return out
            if self.buf[end:end + 2] != b'\xdc\xba':
                del self.buf[:2]
                continue
            msg = _xor(bytes(self.buf[4:end]))[:-2]
            del self.buf[:end + 2]
            if len(msg) >= 4:
                out.append(msg)


def open_raw(port, baud=38400):
    if termios is None:
        raise K1Error('the UV-K1 link needs Linux or macOS (termios)')
    try:
        fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError as e:
        if e.errno == errno.EACCES:
            raise K1Error(f'no permission for {port} (is the user in the "dialout" group?)')
        raise K1Error(f'{port}: {e.strerror}')
    try:
        attrs = termios.tcgetattr(fd)
        speed = getattr(termios, f'B{baud}')
        cc = attrs[6]
        cc[termios.VMIN] = 0
        cc[termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSANOW,
                          [0, 0, termios.CS8 | termios.CREAD | termios.CLOCAL,
                           0, speed, speed, cc])
        termios.tcflush(fd, termios.TCIFLUSH)
    except (termios.error, OSError) as e:
        os.close(fd)
        raise K1Error(f'{port}: cannot configure the port: {e}')
    return fd


def find_ports():
    """USB serial ports that may be a UV-K1 (its CDC-ACM port first)."""
    return sorted(glob.glob('/dev/ttyACM*')) + sorted(glob.glob('/dev/ttyUSB*'))


def version_of(firmware):
    """(1, 7, 0) from 'ACCESS-K1 1.7.0'; None for another firmware."""
    parts = firmware.split()
    if len(parts) < 2 or not parts[0].startswith('ACCESS-K1'):
        return None
    try:
        return tuple(int(x) for x in parts[1].split('.')[:3])
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Codecs
# ---------------------------------------------------------------------------

def _alaw_table():
    t = np.zeros(256, dtype=np.int16)
    for code in range(256):
        c = code ^ 0x55
        v = (c & 0x0F) << 4
        seg = (c & 0x70) >> 4
        if seg == 0:
            v += 8
        else:
            v += 0x108
            if seg > 1:
                v <<= seg - 1
        t[code] = v if c & 0x80 else -v
    return t


ALAW = _alaw_table()        # as the firmware's ACCESS_AUDIO_AlawDecode


def alaw_decode(codes):
    """A-law bytes -> int16 (the radio's PA4 level times 16)."""
    return ALAW[np.frombuffer(bytes(codes), dtype=np.uint8)]


_STEP = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
         50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230,
         253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963,
         1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327,
         3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487,
         12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767]
_INDEX = [-1, -1, -1, -1, 2, 4, 6, 8]


def adpcm_decode(codes, predictor, index):
    """IMA ADPCM (App/app/access_adpcm.h), low nibble first -> int16."""
    out = np.empty(len(codes) * 2, dtype=np.int16)
    p, i = int(predictor), max(0, min(88, int(index)))
    k = 0
    for b in bytes(codes):
        for c in (b & 15, b >> 4):
            step = _STEP[i]
            d = step >> 3
            if c & 4:
                d += step
            if c & 2:
                d += step >> 1
            if c & 1:
                d += step >> 2
            p = p - d if c & 8 else p + d
            p = -32768 if p < -32768 else (32767 if p > 32767 else p)
            i = max(0, min(88, i + _INDEX[c & 7]))
            out[k] = p
            k += 1
    return out


def write_wav(path, pcm, rate=8000):
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.asarray(pcm, dtype='<i2').tobytes())


def upsample(pcm8k, factor=6):
    """8 kHz -> 48 kHz for the modem (linear; AFSK sits below 2.4 kHz)."""
    x = np.asarray(pcm8k, dtype=np.float32)
    if len(x) == 0:
        return x
    n = len(x) * factor
    return np.interp(np.arange(n) / factor, np.arange(len(x)), x).astype(np.float32)


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------

def parse_sentinel(data, rec=None):
    """One SENTINEL record (App/app/access_sentinel.h) -> dict, or None."""
    if len(data) < 20 or data[0] != ord('S') or data[1] != 1:
        return None
    mod, flags = data[2], data[3]
    freq, start, dur, peak, chan, bbox = struct.unpack_from('<IIHhHH', data, 4)
    return {'kind': 'TX' if flags & 2 else 'RX', 'freq': freq,
            'mhz': freq / 100000.0, 'mod': MODULATIONS.get(mod, str(mod)),
            'start': start, 'unix': bool(flags & 1), 'seconds': dur / 10.0,
            'peak_dbm': peak, 'channel': chan, 'blackbox': bbox if flags & 4 else 0,
            'part': rec['part'] if rec else None}


def parse_link_mark(data):
    """A LINK mark (ACCESS LINK app) -> dict, or None."""
    if len(data) < 16 or data[0] != ord('L') or data[1] != 1:
        return None
    n, freq, rssi, lo, hi, avg = struct.unpack_from('<HIhhhh', data, 2)
    return {'mark': n, 'freq': freq, 'mhz': freq / 100000.0, 'dbm': rssi,
            'min': lo, 'max': hi, 'avg': avg}


def parse_waterfall(data):
    """A waterfall snapshot (ACCESS SPECTRUM, F then 8; the ACCESS Waterfall app of
    ACCESS-K1 1.7) -> dict, or None. Row 0 is the newest."""
    if len(data) < 16 or data[0] != ord('W') or data[1] != 1:
        return None
    n = data[2]
    start, step = struct.unpack_from('<II', data, 4)
    rows = data[3]
    levels = np.frombuffer(bytes(data[16:16 + n * rows]), dtype=np.uint8).astype(np.int16) - 200
    return {'start': start, 'step': step, 'bins': n, 'rows': rows,
            'dbm': levels.reshape(rows, n) if rows else levels}


def bbox_part(data):
    """A black box record (App/app/access_bbox.h) -> (pcm, info) or None."""
    if len(data) < 13 or data[0] != ord('B') or data[1] != 1 or data[3] != 1:
        return None
    freq, pred, idx, rssi = struct.unpack_from('<IhBB', data, 4)
    pcm = adpcm_decode(data[12:-1], pred, idx)
    flags = data[-1]
    return pcm, {'freq': freq, 'mhz': freq / 100000.0, 'mod': MODULATIONS.get(data[2], ''),
                 'rssi_dbm': rssi - 160, 'lost': bool(flags & 1), 'last': bool(flags & 2)}


# ---------------------------------------------------------------------------
# The radio
# ---------------------------------------------------------------------------

class K1:
    """One USB-C session with a UV-K1. A reader thread takes everything the
    radio sends: replies go to the request that waits for them, stream
    frames to on_audio(pcm int16[64], info dict)."""

    def __init__(self, port, timeout=0.6, log=None, on_audio=None):
        self.port = port
        self.timeout = timeout
        self.log = log or (lambda m: None)
        self.on_audio = on_audio
        self.fd = open_raw(port)
        self.timestamp = None
        self.firmware = ''
        self.version = None
        self._lock = threading.Lock()
        self._waiters = []
        self._running = True
        self._streaming = False
        self._keepalive_at = 0.0
        self.frames = 0
        self.lost = 0
        self._last_seq = None
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    # ---- plumbing ------------------------------------------------------------

    def close(self):
        if self._streaming:
            try:
                self.audio_stop()
            except K1Error:
                pass
        self._running = False
        self._reader.join(timeout=1.0)
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _read_loop(self):
        parser = FrameParser()
        while self._running:
            if self._streaming and time.monotonic() >= self._keepalive_at:
                self._keepalive_at = time.monotonic() + 1.0
                try:
                    self._send(struct.pack('<HHB3xI', AUDIO_START, 8, 1, self.timestamp or 0))
                except K1Error:
                    pass
            try:
                r, _, _ = select.select([self.fd], [], [], 0.05)
            except (OSError, ValueError):
                return
            if not r:
                continue
            try:
                chunk = os.read(self.fd, 4096)
            except BlockingIOError:
                continue
            except OSError:
                self._running = False
                return
            for msg in parser.feed(chunk):
                typ = msg[0] | (msg[1] << 8)
                try:
                    if typ == AUDIO_FRAME:
                        self._audio(msg)
                        continue
                    with self._lock:
                        for w in self._waiters:
                            if w['type'] == typ and w['reply'] is None and \
                                    (w['match'] is None or w['match'](msg)):
                                w['reply'] = msg
                                w['event'].set()
                                break
                except Exception as e:                   # noqa: BLE001
                    self.log(f'K1 reader: {e}')

    def _audio(self, msg):
        if len(msg) < 16 + 64:
            return
        seq, flags, count, rssi, _pad, freq = struct.unpack_from('<HBBHHI', msg, 4)
        if self._last_seq is not None and (seq - self._last_seq) & 0xFFFF != 1:
            self.lost += (seq - self._last_seq - 1) & 0xFFFF
        self._last_seq = seq
        self.frames += 1
        if self.on_audio:
            pcm = alaw_decode(msg[16:16 + count])
            self.on_audio(pcm, {'seq': seq, 'squelch': bool(flags & 1), 'tx': bool(flags & 2),
                                'lost': bool(flags & 4), 'freq': freq,
                                'dbm': rssi / 2.0 - 160.0})

    def _send(self, msg):
        data = memoryview(make_frame(msg))
        end = time.monotonic() + 2.0
        while data:
            try:
                n = os.write(self.fd, data)
                data = data[n:]
            except BlockingIOError:
                if time.monotonic() > end:
                    raise K1Error(f'{self.port}: the port does not take data')
                time.sleep(0.005)
            except OSError as e:
                raise K1Error(f'{self.port}: {e.strerror} (radio unplugged?)')

    def exchange(self, msg, reply_type, timeout=None, match=None):
        w = {'type': reply_type, 'match': match, 'reply': None, 'event': threading.Event()}
        with self._lock:
            self._waiters.append(w)
        try:
            self._send(msg)
            w['event'].wait(timeout or self.timeout)
            return w['reply']
        finally:
            with self._lock:
                self._waiters.remove(w)

    def hello(self):
        """The radio answers from its main loop, so while it is busy with
        something slow (erasing a flash sector, a sweep, a menu) the answer
        can be late: ask again, waiting longer each time (about 6 s in all)
        before giving up."""
        self.timestamp = random.getrandbits(32)
        msg = struct.pack('<HHI', CMD_HELLO, 4, self.timestamp)
        for wait in (0.7, 1.3, 2.0, 2.0):
            r = self.exchange(msg, REPLY_HELLO, timeout=wait)
            if r is not None and len(r) >= 20:
                self.firmware = r[4:20].split(b'\x00', 1)[0].decode('ascii', 'replace').strip()
                self.version = version_of(self.firmware)
                return self.firmware
        raise K1Error(f'no answer from the radio on {self.port} (is it on, in normal mode, '
                      'and is no other program using the port?)')

    def _request(self, body, reply_type, n, tries=5, timeout=None):
        """body without the timestamp; the reply has n data bytes + CRC."""
        last = 'no answer'
        for attempt in range(tries):
            if self.timestamp is None or (attempt and last == 'no answer'):
                self.hello()
            r = self.exchange(body + struct.pack('<I', self.timestamp), reply_type,
                              timeout=timeout, match=lambda m: _crc_ok(m, n))
            if r is not None:
                return r
            last = 'no answer'
        raise K1Error(f'the radio does not answer correctly on {self.port}: {last}')

    def need(self, version, what):
        if self.version is None:
            self.hello()
        if self.version is None or self.version < version:
            raise K1Error(f'{what} needs ACCESS-K1 {".".join(map(str, version))} or later '
                          f'(this radio: {self.firmware or "?"})')

    # ---- ACCESS CTRL ---------------------------------------------------------

    def state(self):
        self.need((1, 7, 0), 'the radio state')
        r = self._request(struct.pack('<HH', CTRL_STATE, 4), CTRL_STATE + 1, 28)
        d = bytes(r[4:32])
        if d[0]:
            raise K1Error('STATE: ' + STATUS.get(d[0], str(d[0])))
        rx, tx, rssi, batt, pct, sh_set, sh_lvl, sq, chan, vfo, _p, unix = \
            struct.unpack_from('<IIhHBBBBHBBI', d, 4)
        flags = d[3]
        return {'function': FUNCTIONS.get(d[1], str(d[1])), 'receiving': d[1] in (3, 4),
                'transmitting': d[1] == 1, 'mod': MODULATIONS.get(d[2], str(d[2])),
                'rx': rx, 'tx': tx, 'rx_mhz': rx / 100000.0, 'dbm': rssi,
                'battery_v': batt / 100.0, 'battery_pct': pct, 'shield': sh_set,
                'shield_level': sh_lvl, 'squelch': sq, 'channel': chan, 'vfo': vfo,
                'unix': unix or None, 'blind': bool(flags & 1), 'blackbox': bool(flags & 2),
                'recording': bool(flags & 4), 'sentinel': bool(flags & 8),
                'sweeping': bool(flags & 16), 'locked': bool(flags & 32)}

    def sweep(self, start, step, count):
        """Levels in dBm at start + i*step (10 Hz units), any count: asked
        128 points at a time. The radio does not receive meanwhile."""
        self.need((1, 7, 0), 'the band sweep')
        out = []
        while len(out) < count:
            n = min(128, count - len(out))
            f0 = start + len(out) * step
            r = self._request(struct.pack('<HHIIHH', CTRL_SWEEP, 16, f0, step, n, 0),
                              CTRL_SWEEP + 1, lambda m: 4 + (m[6] | (m[7] << 8)), timeout=2.0)
            if r[4]:
                raise K1Error('SWEEP: ' + STATUS.get(r[4], str(r[4])))
            got = r[6] | (r[7] << 8)
            out.extend(int(b) - 200 for b in r[8:8 + got])
        return out

    def tune(self, freq, mod=None):
        """Set the VFO (10 Hz units); mod 'FM', 'AM', 'USB' or None."""
        self.need((1, 7, 0), 'tuning from the computer')
        m = 0xFF if mod is None else {'FM': 0, 'AM': 1, 'USB': 2}[mod]
        r = self._request(struct.pack('<HHIB3x', CTRL_TUNE, 12, int(freq), m), CTRL_TUNE + 1, 8)
        if r[4]:
            raise K1Error('TUNE: ' + STATUS.get(r[4], str(r[4])))
        return struct.unpack_from('<I', r, 8)[0]

    # ---- ACCESS AUDIO --------------------------------------------------------

    def audio_start(self):
        self.need((1, 2, 0), 'the RX audio')
        r = self._request(struct.pack('<HHB3x', AUDIO_START, 8, 1), AUDIO_START + 1, 6)
        if r[4]:
            raise K1Error('AUDIO START: ' + {1: 'locked', 2: 'busy', 3: 'bad request',
                                             4: 'USB-C only'}.get(r[4], str(r[4])))
        self._last_seq = None
        self._keepalive_at = time.monotonic() + 1.0
        self._streaming = True

    def audio_stop(self):
        self._streaming = False
        self._request(struct.pack('<HH', AUDIO_STOP, 4), AUDIO_STOP + 1, 2, tries=2)

    @property
    def streaming(self):
        return self._streaming

    # ---- ACCESS FS (read only) -------------------------------------------------

    def fs_list(self, type_id=0xFF):
        self.need((1, 3, 0), 'ACCESS FS')
        out, cursor = [], 0
        while cursor != 0xFFFFFFFF:
            r = self._request(struct.pack('<HHIBBH', FS_LIST, 12, cursor, type_id, 7, 0),
                              FS_LIST + 1, lambda m: 8 + 16 * m[5])
            if r[4]:
                raise K1Error('ACCESS FS LIST: ' + STATUS.get(r[4], str(r[4])))
            n = r[5]
            cursor = struct.unpack_from('<I', r, 8)[0]
            for i in range(n):
                addr, tm, rid, part, ln, typ, flags = struct.unpack_from('<IIHHHBB', r, 12 + 16 * i)
                out.append({'addr': addr, 'time': tm, 'id': rid, 'part': part, 'len': ln,
                            'type': typ, 'keep': bool(flags & 1)})
        return out

    def fs_read(self, addr, length):
        data = bytearray()
        while len(data) < length:
            off = len(data)
            n = min(128, length - off)
            body = struct.pack('<HHIHBx', FS_READ, 12, addr, off, n)
            for _ in range(5):
                if self.timestamp is None:
                    self.hello()
                r = self.exchange(body + struct.pack('<I', self.timestamp), FS_READ + 1)
                if r is None or len(r) < 14:
                    continue
                a, o, size, status, crc = struct.unpack_from('<IHBBH', r, 4)
                if status:
                    raise K1Error(f'ACCESS FS READ: {STATUS.get(status, status)}')
                if a == addr and o == off and size == n and \
                        crc16(bytes(r[4:12]) + bytes(r[14:14 + size])) == crc:
                    data += r[14:14 + n]
                    break
            else:
                raise K1Error('ACCESS FS READ: no correct answer')
        return bytes(data)

    def clock(self):
        r = self._request(struct.pack('<HH', CLOCK_GET, 4), CLOCK_GET + 1, 16)
        unix, valid = struct.unpack_from('<IB', r, 4)
        return unix if valid else None

    # ---- the logbook and the black box -------------------------------------------

    def logbook(self, progress=None):
        """SENTINEL records, LINK marks, waterfall snapshots, newest first."""
        recs = [r for r in self.fs_list(T_LOG)]
        out = {'sentinel': [], 'link': [], 'waterfall': []}
        for i, r in enumerate(recs):
            data = self.fs_read(r['addr'], r['len'])
            if r['id'] == SENTINEL_ID:
                e = parse_sentinel(data, r)
                if e:
                    out['sentinel'].append(e)
            elif r['id'] == LINK_ID:
                e = parse_link_mark(data)
                if e:
                    e['time'] = r['time']
                    out['link'].append(e)
            elif r['id'] == WATERFALL_ID:
                e = parse_waterfall(data)
                if e:
                    e['time'] = r['time']
                    out['waterfall'].append(e)
            if progress:
                progress(i + 1, len(recs))
        for k in ('sentinel', 'link', 'waterfall'):
            out[k].sort(key=lambda e: (e.get('start') or e.get('time') or 0), reverse=True)
        return out

    def blackbox(self):
        """{reception id: [records in part order]} (no audio read yet)."""
        recs = {}
        for r in self.fs_list(T_REC):
            recs.setdefault(r['id'], []).append(r)
        for v in recs.values():
            v.sort(key=lambda r: r['part'])
        return recs

    def blackbox_wav(self, records, path):
        """One reception -> WAV; returns its info."""
        pcm, info = [], None
        for r in records:
            got = bbox_part(self.fs_read(r['addr'], r['len']))
            if got is None:
                continue
            p, i = got
            pcm.append(p)
            info = info or dict(i, time=r['time'])
        if not pcm:
            raise K1Error('no black box audio in these records')
        allpcm = np.concatenate(pcm)
        write_wav(path, allpcm)
        info['seconds'] = len(allpcm) / 8000.0
        return info


def _crc_ok(r, n):
    """Reply r: n data bytes at 4 (n may depend on the reply), then their CRC."""
    try:
        if callable(n):
            n = n(r)
        return len(r) >= 6 + n and crc16(bytes(r[4:4 + n])) == r[4 + n] | (r[5 + n] << 8)
    except IndexError:
        return False


def open_radio(port=None, **kw):
    """The first port that answers as an ACCESS-K1 (or the one given)."""
    ports = [port] if port else find_ports()
    errors = []
    for p in ports:
        try:
            k = K1(p, **kw)
        except K1Error as e:
            errors.append(str(e))
            continue
        try:
            k.hello()
            if k.version is not None:
                return k
            errors.append(f'{p}: {k.firmware or "?"} is not ACCESS-K1')
        except K1Error as e:
            errors.append(str(e))
        k.close()
    raise K1Error('no UV-K1 with ACCESS RADIO FIRMWARE found' +
                  (': ' + '; '.join(errors) if errors else ' (no USB serial port)'))


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def _when(e):
    if e.get('unix'):
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e['start']))
    return f'+{e["start"]}s after power-on'


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description='EREVOS RADIO <-> UV-K1 (ACCESS RADIO FIRMWARE)')
    ap.add_argument('--port')
    ap.add_argument('--sweep', nargs=2, type=int, metavar=('START', 'STOP'),
                    help='band sweep, 10 Hz units (e.g. 14400000 14600000)')
    ap.add_argument('--step', type=int, default=1250, help='sweep step, 10 Hz units')
    ap.add_argument('--tune', type=int, metavar='FREQ', help='set the VFO, 10 Hz units')
    ap.add_argument('--logbook', action='store_true')
    ap.add_argument('--blackbox', metavar='DIR', help='save every recording as WAV')
    a = ap.parse_args(argv)
    with open_radio(a.port) as k:
        print(f'{k.port}: {k.firmware}')
        if a.tune:
            print('tuned to', k.tune(a.tune) / 100000.0, 'MHz')
        if a.sweep:
            n = (a.sweep[1] - a.sweep[0]) // a.step + 1
            for i, v in enumerate(k.sweep(a.sweep[0], a.step, n)):
                f = (a.sweep[0] + i * a.step) / 100000.0
                print(f'{f:10.4f} MHz {v:5d} dBm ' + '#' * max(0, (v + 130) // 2))
        if a.logbook:
            lb = k.logbook()
            for e in lb['sentinel']:
                print(f'{_when(e)}  {e["kind"]}  {e["mhz"]:.5f} {e["mod"]}  {e["seconds"]:.1f} s'
                      + (f'  {e["peak_dbm"]} dBm' if e['kind'] == 'RX' else ''))
            for e in lb['link']:
                print(f'LINK mark {e["mark"]}: {e["mhz"]:.5f} MHz {e["dbm"]} dBm '
                      f'(min {e["min"]} max {e["max"]} avg {e["avg"]})')
            print(f'{len(lb["waterfall"])} waterfall snapshots')
        if a.blackbox:
            os.makedirs(a.blackbox, exist_ok=True)
            for rid, recs in sorted(k.blackbox().items()):
                path = os.path.join(a.blackbox, f'blackbox_{rid:05d}.wav')
                info = k.blackbox_wav(recs, path)
                print(f'{path}: {info["mhz"]:.5f} MHz, {info["seconds"]:.1f} s')
        if not (a.tune or a.sweep or a.logbook or a.blackbox):
            s = k.state()
            for key in ('function', 'rx_mhz', 'mod', 'dbm', 'battery_v', 'battery_pct',
                        'channel', 'shield', 'shield_level', 'blackbox', 'sentinel', 'blind'):
                print(f'{key:14s} {s[key]}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except K1Error as e:
        print('error:', e, file=sys.stderr)
        sys.exit(1)
