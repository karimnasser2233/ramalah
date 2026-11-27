# Windows Setup — Phone Control (Ramalah component 4)

One-time setup on Karim's **Windows 11 laptop** + **Nothing Phone (1)**.
No payments anywhere: platform-tools is free from Google, and no account
or purchase is needed at any step.

## 1. Install platform-tools (ADB) on the laptop

1. Download the Windows ZIP from Google's official page:
   **https://developer.android.com/tools/adb**
   (direct ZIP: https://dl.google.com/android/repository/platform-tools-latest-windows.zip)
2. Extract it, e.g. to `C:\platform-tools`.
3. Add it to PATH so `adb` works in any terminal:
   - Press `Win`, type **"Edit the system environment variables"**, open it.
   - **Environment Variables…** → under **User variables**, select **Path** → **Edit** → **New** → `C:\platform-tools` → OK.
   - Close and reopen PowerShell / Command Prompt.
4. Verify:
   ```powershell
   adb --version
   ```
   You should see something like `Android Debug Bridge version 1.0.41`.

## 2. Enable Developer Options + USB debugging on the phone

Nothing Phone (1) runs near-stock Android, so the path is the stock one:

1. **Settings → About phone → Build number** — tap **Build number 7 times**.
   (You'll see "You are now a developer!" — enter your lock PIN if asked.)
2. Go back: **Settings → System → Developer options**.
3. Turn on **USB debugging**.
4. (Optional, for wireless use later) Turn on **Wireless debugging** in the
   same screen — see step 5.

## 3. First-time authorisation (RSA prompt)

1. Connect the phone to the laptop with a USB cable.
2. On the laptop:
   ```powershell
   adb devices
   ```
3. On the phone a prompt appears: **"Allow USB debugging?"** with the
   laptop's RSA key fingerprint.
   - Tick **"Always allow from this computer"**.
   - Tap **Allow**.
4. Run `adb devices` again. The phone should now show as `device`, not
   `unauthorized`:
   ```
   List of devices attached
   <serial>    device
   ```
5. Copy that `<serial>` into `devices.json` (see `devices.example.json`):
   ```json
   {"devices": [{"serial": "<serial>", "name": "phone1",
                 "model": "Nothing Phone (1)"}]}
   ```

If the prompt never appears: unplug, turn USB debugging off and on again,
plug back in, and check the phone's notification shade for a USB option —
set USB mode to **File transfer / MTP** if it is on "Charging only".

To remove the laptop's access later: on the phone,
**Settings → System → Developer options → Revoke USB debugging authorisations**.

## 4. Quick check with Ramalah

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python zaky_phones.py list
python zaky_phones.py --device phone1 battery
python zaky_phones.py --device phone1 screenshot shot.png
```

## 5. Wireless ADB (optional, Android 11+ — no cable after pairing)

Useful when the phone sits on the desk away from the laptop. The phone
and laptop must be on the **same Wi-Fi network**.

1. On the phone: **Settings → System → Developer options → Wireless debugging** → ON.
2. Tap **"Pair device with pairing code"** — it shows an IP + port
   (e.g. `192.168.1.5:37821`) and a 6-digit code.
3. On the laptop:
   ```powershell
   adb pair 192.168.1.5:37821
   # enter the 6-digit code when asked
   ```
4. The Wireless debugging screen also shows the main address/port
   (e.g. `192.168.1.5:5555`). Connect to it:
   ```powershell
   adb connect 192.168.1.5:5555
   adb devices
   ```
5. The phone now appears in `adb devices` as `192.168.1.5:5555` — use that
   as the "serial" in `devices.json`, or use `AdbShellTransport` in Python
   for a direct connection with no adb server:
   ```python
   from zaky_phones import AdbShellTransport, PhoneController
   ctrl = PhoneController(transport=AdbShellTransport("192.168.1.5", 5555))
   ```

Notes:
- Pairing is needed **once per laptop**; `adb connect` is needed again
  after the phone reboots or the Wi-Fi changes (the port can change).
- Wireless debugging turns itself off when the phone reboots — re-enable
  it in Developer options if the connection drops.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `adb` is not recognized | PATH step missed — reopen the terminal after editing PATH, or use `C:\platform-tools\adb.exe` directly |
| `adb devices` shows nothing | Try another cable / USB port; set phone USB mode to File transfer; reinstall the Google USB driver (Android Studio → SDK Manager → Google USB Driver) |
| Device shows `unauthorized` | Accept the RSA prompt on the phone (step 3); tick "Always allow" |
| Device shows `offline` | `adb kill-server`, then `adb start-server`, then `adb devices` |
| Wireless `adb connect` fails | Same Wi-Fi? Phone's Wireless debugging still on? Port changed — check the current port on the phone |
| `screencap` returns garbage | Screen is off — run `screen-on` first, or unlock |
