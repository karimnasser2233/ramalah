"""Probe the CABLE audio devices: which (rate, channels) input combos
actually open on this laptop. Run from the jarvis folder:

    .\\.venv\\Scripts\\python.exe calls\\audio_probe.py

Tests each real device INDEX (not the name — sounddevice refuses a
name that matches several host APIs). Prints a table of what works.
No audio is recorded or played.
"""

import sys

import sounddevice as sd

TARGET = "CABLE"


def _cable_devices(kind):
    out = []
    for i, dev in enumerate(sd.query_devices()):
        if TARGET.lower() not in dev["name"].lower():
            continue
        if kind == "input" and dev["max_input_channels"] > 0:
            out.append((i, dev))
        if kind == "output" and dev["max_output_channels"] > 0:
            out.append((i, dev))
    return out


def main():
    combos = [(16000, 1), (16000, 2), (16000, 4), (48000, 2),
              (48000, 1), (44100, 2), (44100, 1), (8000, 1)]
    print("CABLE input devices (CABLE Output):")
    for i, dev in _cable_devices("input"):
        print(f"  [{i}] {dev['name']} | in={dev['max_input_channels']} "
              f"| hostapi={dev['hostapi']}")
    print()
    for i, dev in _cable_devices("input"):
        print(f"Input open tests on [{i}] {dev['name']}:")
        for rate, ch in combos:
            if ch > dev["max_input_channels"]:
                print(f"  {rate} Hz {ch}ch : SKIP (max {dev['max_input_channels']}ch)")
                continue
            try:
                stream = sd.InputStream(samplerate=rate, channels=ch,
                                        dtype="int16", device=i,
                                        blocksize=int(rate * 0.1))
                stream.close()
                print(f"  {rate} Hz {ch}ch : OK")
            except Exception as exc:  # noqa: BLE001 — report, don't crash
                print(f"  {rate} Hz {ch}ch : FAIL ({exc})")
        print()
    print("CABLE output devices (CABLE Input):")
    for i, dev in _cable_devices("output"):
        print(f"  [{i}] {dev['name']} | out={dev['max_output_channels']} "
              f"| hostapi={dev['hostapi']}")
    print()
    for i, dev in _cable_devices("output"):
        print(f"Output open tests on [{i}] {dev['name']}:")
        for rate, ch in combos:
            if ch > dev["max_output_channels"]:
                print(f"  {rate} Hz {ch}ch : SKIP (max {dev['max_output_channels']}ch)")
                continue
            try:
                stream = sd.OutputStream(samplerate=rate, channels=ch,
                                         dtype="int16", device=i,
                                         blocksize=int(rate * 0.1))
                stream.close()
                print(f"  {rate} Hz {ch}ch : OK")
            except Exception as exc:  # noqa: BLE001 — report, don't crash
                print(f"  {rate} Hz {ch}ch : FAIL ({exc})")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
