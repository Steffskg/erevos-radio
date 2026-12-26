# Changelog

## 1.2.0

The UV-K1 as the station's receiver, and a round of fixes. Includes 1.1,
which was never published separately.

### Added

- **UV-K1 tab** for a Quansheng UV-K1 running ACCESS-K1 1.7.0 or later, over
  USB-C: radio state and tuning, live RX audio with WAV recording, a band
  scope with a waterfall, the radio's logbook with CSV export, and its black
  box recordings.
- **Modem RX from the UV-K1**: messages and files decoded straight from the
  radio's USB-C audio, with no audio cable.
- `erevos_k1.py` on the command line: state, `--sweep`, `--tune`,
  `--logbook`, `--blackbox`.
- **CANCEL** button that stops a file while it is being sent.

### Fixed

- The output level slider was invisible.
- Messages about a busy sound device, CPU overload and a dropped audio stream
  were in Greek only.
- Secondary text had too little contrast in several places.
- The guide inside the program promised about twice the real file transfer
  speed. It now agrees with the measured figure (about 25 bytes per second
  with acknowledgements).

### Documentation

- New README in English and in Greek, and the on-air protocol in
  [docs/PROTOCOL.md](docs/PROTOCOL.md).

## 1.0.0 (5 November 2026)

First public release: AFSK modem with forward error correction, a link layer
with acknowledgements and retransmission, text messages and files, a window in
English and Greek.
