# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Steff_SKG
"""
The UV-K1 link (erevos_k1.py) against a model of the radio: ACCESS-K1's
own ACCESS FS code and a model of its radio side (tests/host/access_fs_radio.c
of the ACCESS-K1 repository) behind a pty.

    ACCESS_FS_RADIO=/path/to/access_fs_radio python3 -m pytest tests/test_k1.py

Without ACCESS_FS_RADIO only the offline tests run (codecs, record formats).
"""

import os
import struct
import subprocess
import time

import numpy as np
import pytest

import erevos_k1 as k1
import erevos_modem as modem

RADIO = os.environ.get('ACCESS_FS_RADIO')
needs_radio = pytest.mark.skipif(not RADIO, reason='ACCESS_FS_RADIO not set')


# ---------------------------------------------------------------- offline

def ima_encode(pcm):
    """The firmware's encoder (App/app/access_adpcm.h) in Python."""
    p, i, codes = 0, 0, []
    for s in pcm:
        step = k1._STEP[i]
        diff = int(s) - p
        c = 0
        if diff < 0:
            c, diff = 8, -diff
        vp = step >> 3
        if diff >= step:
            c |= 4
            diff -= step
            vp += step
        step >>= 1
        if diff >= step:
            c |= 2
            diff -= step
            vp += step
        step >>= 1
        if diff >= step:
            c |= 1
            vp += step
        p = max(-32768, min(32767, p - vp if c & 8 else p + vp))
        i = max(0, min(88, i + k1._INDEX[c & 7]))
        codes.append(c)
    return bytes(codes[j] | (codes[j + 1] << 4) for j in range(0, len(codes) - 1, 2))


def tone(n, f=1000.0, amp=12000):
    return (amp * np.sin(2 * np.pi * f * np.arange(n) / 8000.0)).astype(np.int16)


def test_alaw_matches_firmware_shape():
    # the firmware's decoder: 0x55 is the smallest positive... both signs, monotonic per sign
    assert k1.ALAW[0xD5] == 8 and k1.ALAW[0x55] == -8
    assert k1.ALAW.max() == 32256 and k1.ALAW.min() == -32256


def test_adpcm_round_trip():
    x = tone(8000)
    y = k1.adpcm_decode(ima_encode(x), 0, 0)
    snr = 10 * np.log10(np.sum(x[200:].astype(float) ** 2) /
                        np.sum((x[200:].astype(float) - y[200:]) ** 2))
    assert snr > 18


def test_records():
    s = struct.pack('<BBBBIIHhHHH', ord('S'), 1, 0, 1 | 4, 14550000, 1762600000, 125, -73, 12, 7, 0)
    e = k1.parse_sentinel(s)
    assert e['kind'] == 'RX' and abs(e['mhz'] - 145.5) < 1e-9 and e['seconds'] == 12.5
    assert e['peak_dbm'] == -73 and e['channel'] == 12 and e['blackbox'] == 7
    tx = struct.pack('<BBBBIIHhHHH', ord('S'), 1, 0, 2, 43350000, 99, 30, -160, 0, 0, 0)
    assert k1.parse_sentinel(tx)['kind'] == 'TX'
    m = struct.pack('<BBHIhhhh', ord('L'), 1, 3, 14550000, -80, -95, -70, -82)
    assert k1.parse_link_mark(m) == {'mark': 3, 'freq': 14550000, 'mhz': 145.5, 'dbm': -80,
                                     'min': -95, 'max': -70, 'avg': -82}
    w = struct.pack('<BBBBII4x', ord('W'), 1, 4, 2, 14400000, 2500) + bytes([70, 75, 80, 140] * 2)
    wf = k1.parse_waterfall(w)
    assert wf['bins'] == 4 and wf['rows'] == 2 and wf['dbm'][0][3] == -60
    assert k1.parse_sentinel(b'junk') is None and k1.bbox_part(b'B') is None


def test_upsample():
    x = k1.upsample(np.array([0, 6, 12], dtype=np.int16))
    assert len(x) == 18 and x[1] == 1.0 and x[6] == 6.0


def test_version():
    assert k1.version_of('ACCESS-K1 1.7.0') == (1, 7, 0)
    assert k1.version_of('ACCESS-K1 1.12.3') == (1, 12, 3)
    assert k1.version_of('5.8.0 F4HWN') is None


# ---------------------------------------------------------------- the radio

def afsk_8k(text):
    """An EREVOS text frame as the K1 would hear it: 8 kHz int16."""
    bits = modem.build_frame(modem.TYPE_TEXT, 'N0CALL', 'CQ', text.encode())
    x = modem.modulate(bits, amplitude=0.5)                     # 48 kHz
    x = np.convolve(x, np.ones(6) / 6, mode='same')[::6]        # crude low-pass, decimate
    sil = np.zeros(4000)
    return (np.concatenate([sil, x, sil]) * 20000).astype('<i2')


class Radio:
    def __init__(self, path, audio=None):
        import tty                       # not on Windows: only with ACCESS_FS_RADIO
        self.m, self.s = os.openpty()
        tty.setraw(self.s)
        env = dict(os.environ)
        if audio:
            env['ACCESS_RADIO_AUDIO'] = audio
        self.p = subprocess.Popen([RADIO, path], stdin=self.m, stdout=self.m,
                                  stderr=subprocess.DEVNULL, env=env)
        self.port = os.ttyname(self.s)
        self.wait_until_ready()

    def wait_until_ready(self, seconds=25.0):
        """The model of the radio needs a moment to come up (it maps a 2 MB
        flash image); on a busy machine that moment is longer than the
        handshake a real, already-running radio needs. Wait for the first
        answer here, so no test depends on how loaded the machine is."""
        end = time.time() + seconds
        last, good = None, 0
        while time.time() < end:
            try:
                k = k1.K1(self.port, timeout=0.4)
            except k1.K1Error as e:
                last = e
                time.sleep(0.2)
                continue
            try:
                k.hello()
                good += 1
            except k1.K1Error as e:
                last, good = e, 0
            finally:
                k.close()
            if good >= 2:               # two in a row: it is really up
                return
            time.sleep(0.1)
        raise AssertionError('the model of the radio never answered: %s' % last)

    def close(self):
        self.p.terminate()
        self.p.wait()
        os.close(self.m)
        os.close(self.s)


@pytest.fixture
def radio(tmp_path):
    img = tmp_path / 'flash.img'
    img.write_bytes(b'\xff' * 0x200000)
    audio = tmp_path / 'rx.raw'
    audio.write_bytes(afsk_8k('Hello from the UV-K1 over USB-C').tobytes())
    r = Radio(str(img), str(audio))
    yield r
    r.close()


def _once(k, body, reply, n, timeout=None):
    return k.exchange(body + struct.pack('<I', k.timestamp), reply, timeout=timeout,
                      match=lambda m: k1._crc_ok(m, n))


def upload(k, typ, data, rid, part, unix=1762600000):
    """Test helper: one ACCESS FS record (EREVOS RADIO itself never writes)."""
    r = _once(k, struct.pack('<HHBBHHHI', 0x0A38, 16, typ, 0, rid, part, len(data), unix), 0x0A39, 8)
    assert r is not None and r[4] == 0, r
    addr = struct.unpack_from('<I', r, 8)[0]
    for off in range(0, len(data), 128):
        chunk = data[off:off + 128]
        msg = struct.pack('<HHIHBx', 0x0A3A, 12 + len(chunk), addr, off, len(chunk))
        r = k.exchange(msg + struct.pack('<I', k.timestamp) + chunk, 0x0A3B,
                       match=lambda m: k1._crc_ok(m, 8))
        assert r is not None and r[11] == 0
    r = _once(k, struct.pack('<HHIHH', 0x0A3C, 12, addr, k1.crc16(data), 0), 0x0A3D, 6)
    assert r is not None and r[8] == 0
    return addr


@needs_radio
def test_state_sweep_tune(radio):
    with k1.open_radio(radio.port) as k:
        assert k.version >= (1, 7, 0)
        s = k.state()
        assert abs(s['rx_mhz'] - 145.5) < 1e-9 and s['dbm'] == -72 and s['sentinel']
        lv = k.sweep(14400000, 1250, 161)                 # 144-146 MHz, 12.5 kHz, 2 requests
        assert len(lv) == 161
        assert max(lv) >= -62 and lv[lv.index(max(lv))] >= -62
        assert lv[120] >= -74                              # 145.500 MHz
        assert min(lv) <= -120
        assert k.tune(43350000, 'FM') == 43350000
        s = k.state()
        assert abs(s['rx_mhz'] - 433.5) < 1e-9 and s['dbm'] == -65


@needs_radio
def test_logbook_and_blackbox(radio):
    with k1.open_radio(radio.port) as k:
        r = _once(k, struct.pack('<HHII', 0x0A32, 12, 0x31544D46, 1762600000), 0x0A33, 6, timeout=60)
        assert r is not None and r[4] == 0
        for i in range(3):
            upload(k, 6, struct.pack('<BBBBIIHhHHH', ord('S'), 1, 0, 1, 14550000 + i * 2500,
                                     1762600000 + i * 60, 50 + i, -80 + i, 0, 0, 0), 1, i)
        upload(k, 6, struct.pack('<BBHIhhhh', ord('L'), 1, 1, 14550000, -80, -95, -70, -82), 0x200, 0)
        upload(k, 6, struct.pack('<BBBBII4x', ord('W'), 1, 4, 1, 14400000, 2500) + bytes([70, 75, 80, 140]),
               0x300, 0)
        # a reception of two parts, as the black box writes them
        x = tone(16128)
        for part in range(2):
            seg = x[part * 8064:(part + 1) * 8064]
            # each part starts from the encoder state reached so far: the test
            # restarts it at 0 (still decodable alone, as the format requires)
            data = struct.pack('<BBBBIhBB', ord('B'), 1, 0, 1, 14550000, 0, 0, 90) + \
                ima_encode(seg) + bytes([2 if part else 0])
            upload(k, 3, data, 9, part)
        lb = k.logbook()
        assert [round(e['mhz'], 3) for e in lb['sentinel']] == [145.55, 145.525, 145.5]
        assert lb['link'][0]['avg'] == -82 and lb['waterfall'][0]['dbm'][0][3] == -60
        bb = k.blackbox()
        assert list(bb) == [9] and [r['part'] for r in bb[9]] == [0, 1]
        path = str(radio.port).replace('/', '_') + '.wav'
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', path)
        try:
            info = k.blackbox_wav(bb[9], out)
            assert abs(info['seconds'] - 16128 / 8000) < 1e-6 and info['rssi_dbm'] == -70
            import wave
            with wave.open(out) as w:
                y = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').astype(float)
            c = np.corrcoef(y[200:8000], x[200:8000])[0, 1]
            assert c > 0.98
        finally:
            if os.path.exists(out):
                os.remove(out)


@needs_radio
def test_audio_stream_into_the_modem(radio):
    got = []
    with k1.open_radio(radio.port, on_audio=lambda pcm, info: got.append((pcm, info))) as k:
        k.audio_start()
        n = len(afsk_8k('Hello from the UV-K1 over USB-C')) / 8000.0
        time.sleep(n + 1.5)
        k.audio_stop()
        frames = k.frames
    assert frames >= 125 * n * 0.8
    assert any(info['squelch'] for _, info in got)
    assert all(abs(info['freq'] - 14550000) == 0 for _, info in got)
    pcm = np.concatenate([p for p, _ in got])
    x = k1.upsample(pcm) / 32768.0
    frames = modem.receive(x)
    assert any(f.get('payload') == b'Hello from the UV-K1 over USB-C' or
               b'Hello from the UV-K1' in bytes(f.get('payload', b'')) for f in frames), frames
