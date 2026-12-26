<div align="center">

# EREVOS RADIO

**Text messages and files through any two-way radio.**<br>
No internet. No servers. No SIM card. No special modem.

[![tests](https://github.com/Steffskg/erevos-radio/actions/workflows/tests.yml/badge.svg)](https://github.com/Steffskg/erevos-radio/actions/workflows/tests.yml)
[![license](https://img.shields.io/badge/license-GPL--3.0--or--later-3ddc84)](LICENSE)
![python](https://img.shields.io/badge/python-3.11%2B-3ddc84)
![status](https://img.shields.io/badge/status-experimental-ffb02e)

**English** · [Ελληνικά](README.el.md)

![Two stations exchanging messages and a file](docs/console-en.png)

</div>

When the network is down, a cheap handheld radio still works, but it only
carries voice. EREVOS RADIO turns your text and files into sound, the radio
carries the sound, and the computer at the other end turns it back and
confirms that it arrived.

You need a computer and a radio at each end. **In the simplest setup there is
no cable at all**: hold the radio next to the computer, speaker to microphone.

- **It notices losses.** Every message to a station is acknowledged, and sent
  again if it was lost.
- **It gets through noise.** Error correction repairs damaged frames.
- **You can check it before you go on air.** One button runs a full test with
  no radio and no sound.
- **It is readable.** The modem, error correction and link are written from
  scratch in Python. The only dependencies are `numpy` and `sounddevice`.

## Which radio do I need?

**Any FM two-way radio is enough for messages and files.** A radio running
ACCESS-K1, the author's firmware for the UV-K1 family, adds more over a single
USB-C cable.

| What you want to do | Any radio | Radio with ACCESS-K1 |
|---|:---:|:---:|
| Send messages and files | ✅ | ✅ |
| Receive messages and files | ✅ | ✅ |
| Receive messages and files **over USB-C**, no audio cable | – | ✅ |
| See frequency, signal and battery; tune from the computer | – | ✅ |
| Listen on the computer and record to WAV | – | ✅ |
| Band scope with waterfall, click to tune | – | ✅ |
| Download the radio's logbook and recordings | – | ✅ |

Transmitting always goes through the speaker or an audio cable. The program
never transmits through the USB-C port.

### ACCESS RADIO FIRMWARE: which version fits your radio

The same radio is sold under many names. What counts is the hardware inside.

| | UV-K1 family | UV-K5 / UV-K6 family |
|---|---|---|
| **Inside** | PY32F071 processor, BK4829 radio chip | DP32G030 processor, BK4819 radio chip |
| **Firmware** | **ACCESS-K1** (1.7.0 or later for the UV-K1 tab) | **ACCESS-K5** |
| **In EREVOS RADIO** | Everything in the table above | Messages and files, like any radio |
| **Radios** | Quansheng UV-K1<br>Quansheng UV-K1(8) v3 "Mini Kong"<br>Quansheng UV-K5 V3 | Quansheng UV-K5, UV-K5(8), UV-K5(99), UV-K6, UV-5R Plus<br>Radtel RT-590, RT-600<br>Anysecu UV-K5, UV-K6<br>Retevis RA79<br>SCOM FC9 Pro<br>Berlin BL-558<br>Ruyage UV3D<br>Handytron UV-K9<br>KSUN UV60D<br>LSENG K5<br>Wurui K5<br>Cameloch UV-K5<br>Powerful UV-S5 |

**Get the firmware** from the author's GitHub profile:
**[github.com/Steffskg](https://github.com/Steffskg?tab=repositories)**

ACCESS-K1 is developed on a UV-K1(8). The other radios of its family share the
platform but have not been tried with it yet.

> ⚠️ **Never install the firmware of one family on the other.** The name on the
> case is not enough: a UV-K5 **V3** belongs to the UV-K1 family, an older UV-K5
> does not, and some units carry other processors. Check the hardware first. If
> you are not sure, do not flash.

<sub>Names from the [Quansheng UV-K5 wiki](https://github.com/ludwich66/Quansheng_UV-K5_Wiki/wiki/Brands),
[CHIRP](https://chirpmyradio.com/projects/chirp/wiki/Home) and
[quansheng_toolkit](https://github.com/knoinok/quansheng_toolkit). Know another
one? Open an issue.</sub>

## Quick start

**Linux (Debian, Ubuntu)**, Python 3.11 or newer:

```bash
sudo apt install python3 python3-tk python3-numpy libportaudio2 git
python3 -m pip install --user sounddevice     # Debian 12+: add --break-system-packages
git clone https://github.com/Steffskg/erevos-radio.git
cd erevos-radio
python3 erevos_gui.py
```

1. Press **SILENT TEST**. It checks the whole chain without a radio.
2. Type your callsign at the top right and press **START**.
3. Type a message and press **SEND**.

The other end runs the same program with the same settings in the **MODEM** tab.

<details>
<summary><b>Windows, menu entry, serial PTT</b></summary>

**Windows** (not yet tried on a real machine; the UV-K1 tab cannot connect
there). Install Python from python.org, then in the project folder:

```bat
py -m pip install -r requirements.txt
py erevos_gui.py
```

**Menu entry on Linux:** `./install-erevos.sh` adds EREVOS Radio to the
HamRadio menu and checks your system. Written for XFCE and rofi.

**Serial PTT:** `python3 -m pip install --user pyserial`, then choose the port
in the CONNECTION tab.

</details>

## What's new in 1.2

### The UV-K1 becomes the station's receiver

![The UV-K1 tab: radio state, live audio and band scope](docs/uv-k1-en.png)

**Why:** in a sound card setup, receiving is the fragile part. Room noise,
volume levels and cables all get in the way. The UV-K1 with ACCESS-K1 already
has the received audio in digital form, so 1.2 takes it straight from the USB-C
port.

| New | What it does | Why it is there |
|---|---|---|
| **Radio** | Frequency, mode, S-meter, battery. Tune from the computer. | One screen instead of two. |
| **Listen** | The radio's audio on your speakers, or saved to WAV. | Keep what was said. |
| **Modem RX** | Decodes EREVOS messages from the USB-C audio. | No audio cable, no room noise. |
| **Band scope** | The radio sweeps a band. Click a signal to tune to it. | Find activity without scanning by ear. |
| **Logbook** | What the radio logged while you were away. CSV export. | Know what you missed. |
| **Black box** | Plays or saves the radio's own recordings. | Hear what you missed. |

![Band scope and waterfall](docs/band-scope.gif)

The program only reads the radio's logs and recordings. It never changes or
deletes them. The radio does not receive while it sweeps a band.

<sub>The pictures show the real program with a simulated second station and a
simulated radio, so that no real callsign or traffic appears.</sub>

### Better for everyone, with any radio

- A **CANCEL** button stops a file while it is being sent.
- The output level slider is visible, text is easier to read, and all audio
  warnings are in both languages.

Everything is in the [changelog](CHANGELOG.md).

## Status: what is proven and what is not

| | |
|---|---|
| ✅ **Tested** | The modem, error correction and link, in software: self-tests, the test suite, two full stations over a simulated channel in real time. Two stations on one computer, speaker to microphone. |
| ✅ **Tested in software** | The UV-K1 link, against a model of the radio built from the firmware's own storage code, including an EREVOS message decoded from its USB-C audio. |
| ⚠️ **Not yet tested** | Messages between two real radios over the air. Audio cable with serial PTT. A real Windows computer. |
| ⚠️ **Missing** | Automatic station identification. Identify yourself as your licence requires. |

The project is experimental and the on-air format may still change.

**Have two radios? You can help.** One real test, good or bad, is worth more
than anything above:
[send a radio test report](https://github.com/Steffskg/erevos-radio/issues/new?template=radio-test-report.yml).

## How well does it work?

100-byte messages with white noise added, 40 attempts per row. Run it yourself:
`python3 tools/benchmark.py`

| Signal to noise in a 3 kHz voice channel | With error correction | Without |
|---:|:---:|:---:|
| +15 dB | 40/40 | 40/40 |
| +12 dB | 40/40 | 40/40 |
| +9 dB | 40/40 | 39/40 |
| **+6 dB** | **40/40** | **3/40** |
| +3 dB | 36/40 | 0/40 |
| 0 dB | 0/40 | 0/40 |

**It is slow, and made for text.** A short message takes 1 to 3 seconds. Files
move at roughly 200 bits per second with acknowledgements, so a 10 KB file that
does not compress takes about 7 minutes. Text compresses 2 to 4 times.

## How it works

```
text or file → compress → frame + CRC → error correction → scramble → tones → radio
```

| Layer | What it does |
|---|---|
| **Tones** | AFSK, 1200 baud, 1200/2200 Hz, inside the voice filter of any FM radio. 300 to 2400 baud. |
| **Timing** | Oerder–Meyr estimator with tracking of the clock drift between two sound cards. |
| **Equalisation** | Copes with a radio that passes one tone louder than the other. |
| **Error correction** | Convolutional code, rate 1/2, K=7, soft-decision Viterbi, interleaving. |
| **Integrity** | CRC-16 on every frame. |
| **Link** | Acknowledgements, retransmission, files in pieces, listen before talk. |

It uses the same tones as packet radio but its own frames, so it does not talk
to APRS or AX.25 stations. To build a compatible station, see the
[on-air protocol](docs/PROTOCOL.md).

<details>
<summary><b>Command line</b></summary>

```bash
python3 erevos_link.py --chat --call N0CALL     # text chat: /to /file /peers /stats /quit
python3 erevos_audio.py --devices               # list sound devices
python3 erevos_audio.py --monitor               # live input level and SNR
python3 erevos_audio.py --loopback              # transmit and hear yourself
python3 erevos_debug.py                         # stage-by-stage analysis of the audio path
python3 erevos_ptt.py --list                    # serial ports for PTT
python3 erevos_modem.py --selftest
python3 erevos_fec.py --selftest

# UV-K1 with ACCESS-K1 (frequencies in units of 10 Hz)
python3 erevos_k1.py                            # find the radio, print its state
python3 erevos_k1.py --sweep 14400000 14600000  # 144 to 146 MHz
python3 erevos_k1.py --tune 14550000            # 145.500 MHz
python3 erevos_k1.py --logbook
python3 erevos_k1.py --blackbox recordings/     # every recording as WAV
```

The UV-K1 link runs on Linux. macOS is untried, and the port has to be typed
by hand there. If the port is refused, add your user to the `dialout` group.
Only one program can use the port, so close CHIRP first.

Received files go to `~/erevos_inbox`, settings to `~/.erevos-radio.json`.

</details>

<details>
<summary><b>Tests</b></summary>

```bash
python3 -m pip install --user pytest
python3 -m pytest                  # about 1.5 minutes: the simulated air runs in real time
xvfb-run -a python3 -m pytest      # the same without a screen
```

Four UV-K1 tests need the radio model from the ACCESS-K1 repository
(`ACCESS_FS_RADIO=/path/to/access_fs_radio`) and are skipped without it.

</details>

## Legal

Transmit only on the frequencies, power and modes your licence allows, and
identify your station. Nothing is encrypted: compression is standard zlib and
the scrambler is documented in the [protocol](docs/PROTOCOL.md). Listening to,
recording and keeping other people's communications is restricted in many
countries. Check your local rules.

## Credits and license

EREVOS RADIO is written by **Steff_SKG** and is part of **Erevos**, a wider
project for communication that keeps working on its own.

The UV-K1 features exist thanks to the open Quansheng firmware community.
ACCESS RADIO FIRMWARE builds on the work of
[DualTachyon](https://github.com/DualTachyon),
[OneOfEleven](https://github.com/OneOfEleven), [fagci](https://github.com/fagci),
[egzumer](https://github.com/egzumer),
[kamilsss655](https://github.com/kamilsss655), [muzkr](https://github.com/muzkr) and
[armel](https://github.com/armel) (F4HWN).

Copyright © 2026 Steff_SKG. **GPL-3.0-or-later**, see [LICENSE](LICENSE): use it,
study it, change it and share it. If you distribute a modified version, keep it
under the same licence with its source code.
