# EREVOS RADIO: on-air protocol

Everything another program needs to talk to an EREVOS RADIO station. The
format may still change while the project is experimental (`version` field).

## Frame

```
PREAMBLE  32 × 0x55
SYNC      2D D4 5A E3
LEN       payload length, 1 byte → FEC-coded (28 bits, interleaver width 4)
BODY      header + payload + CRC-16  → FEC-coded (interleaver width 16)
TRAILER   4 × 0x55
```

- Everything from `LEN` to the end of `BODY` is XORed with PRBS-9
  (x⁹ + x⁵ + 1, register seed 0x1FF) after coding.
- Header, 27 bytes, big-endian: `version u8 (=1)`, `type u8`,
  `src 9 bytes`, `dst 9 bytes`, `msg_id u16`, `seq u16`, `total u16`,
  `payload_len u8`. Callsigns are upper-case ASCII, zero-padded.
- Type: `0` text, `1` file header (`u32 size` + file name, `seq` = 0xFFFF,
  `total` = number of chunks), `2` file chunk, `3` acknowledgement (empty
  payload, echoes `msg_id` and `seq` of the frame it acknowledges). Bit
  `0x80` = payload is zlib-compressed.
- Payload ≤ 200 bytes. CRC-16/CCITT-FALSE over header + payload.
- FEC: convolutional, rate 1/2, K=7, polynomials 0o171 / 0o133,
  terminated in state 0. With FEC off, `LEN` and `BODY` are sent uncoded
  (still scrambled). Mark (1200 Hz) = bit 1.

## Signal

- AFSK, 1200 baud, mark 1200 Hz, space 2200 Hz (Bell 202 tones) by default;
  300 to 2400 baud and other tones can be set. Both ends must match.
- The FEC, scrambling and framing are EREVOS RADIO's own: the tones are those
  of AX.25 packet radio, the frames are not. It does not talk to APRS or
  AX.25 stations.

## Link

- Stop-and-wait: every addressed frame is acknowledged (twice by default, so a
  lost acknowledgement does not cost a retransmission) and sent again if no
  acknowledgement arrives. `CQ` frames are not acknowledged.
- A repeated frame is acknowledged again and delivered once.
- Listen before talk: a station waits for a quiet channel before transmitting.
