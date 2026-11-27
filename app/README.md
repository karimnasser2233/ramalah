# Ramalah app window

- `zaky_app.py` — standalone desktop window (pywebview/WebView2),
  single-instance guard, tray, hotkeys, notifications, floating orb,
  crash recovery (max 3 restarts). Entry point for Zaky.exe.
  Windows only; imports cleanly on Linux and refuses to create a
  window there with a clear message.
- `vr_info.py` — LAN address + VR URLs + local QR code (segno/qrcode,
  optional). `get_vr_info()` is the contract the `/api/vr-info` route
  mirrors.
- `window-state.json` — created at runtime (window size/position);
  only-if-missing, never shipped.

Deep links: `zaky://dashboard`, `zaky://terminal`, `zaky://vr`.
