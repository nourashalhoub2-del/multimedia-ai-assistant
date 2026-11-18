# ViewSense local demo runbook (Windows + Android)

Use this checklist for the live LAN setup verified on **2026-11-18**. The Windows laptop and Android phone must be on the same Wi-Fi. Replace `<LAN_IP>` and `<device>` below; never paste viewer credentials into chat, tickets, logs, or commits.

## Before the demo

1. Start **Docker Desktop** and wait for **Engine running**. From the repository root, prepare LiveKit for the current Wi-Fi:

   ```powershell
   python scripts/livekit_lan_setup.py
   cd livekit
   docker compose up -d
   cd ..
   ```

2. One time, in **elevated PowerShell**, allow only the Private network profile:

   ```powershell
   New-NetFirewallRule -DisplayName "ViewSense LiveKit TCP" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 7880,7881 -Profile Private
   New-NetFirewallRule -DisplayName "ViewSense LiveKit UDP" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 7881,7882 -Profile Private
   New-NetFirewallRule -DisplayName "ViewSense backend" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 -Profile Private
   ```

3. Enable streaming and room creation. This sets `LIVEKIT_ROOM_CONTROL=livekit`; frame ingestion and sampling remain off:

   ```powershell
   python scripts/sync_backend_livekit_env.py --streaming on
   ```

4. Start the backend in terminal 1:

   ```powershell
   cd backend
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers
   ```

5. Start the dashboard in terminal 2:

   ```powershell
   cd frontend/dashboard
   npm run dev
   ```

6. On the phone, type the full URL `http://<LAN_IP>:8000/api/v1/health` in the browser. After it responds, start the app from terminal 3:

   ```powershell
   cd frontend/mobile_flutter
   flutter run -d <device> --dart-define=VIEWSENSE_API_BASE_URL=http://<LAN_IP>:8000/api/v1/
   ```

## During the demo

7. On the phone: **Camera → Agree and start live stream → Share with dashboard**. Keep the phone screen on and stay in the app; leaving it ends the session.

8. With the share dialog open and USB debugging enabled, read both values without switching apps:

   ```powershell
   adb shell uiautomator dump /sdcard/viewsense_ui.xml
   adb pull /sdcard/viewsense_ui.xml "$env:TEMP\viewsense_ui.xml"
   $ui = Get-Content -Raw "$env:TEMP\viewsense_ui.xml"
   [regex]::Matches($ui, '[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}') | Select-Object -First 1 -ExpandProperty Value
   [regex]::Matches($ui, 'vs_[A-Za-z0-9_-]+') | Select-Object -First 1 -ExpandProperty Value
   adb shell rm /sdcard/viewsense_ui.xml
   Remove-Item "$env:TEMP\viewsense_ui.xml"
   ```

9. Open `http://localhost:5173`, paste the Session ID and viewer credential into the dashboard, then select **Connect**.

## Troubleshooting

| Symptom | Fix |
|---|---|
| **Camera could not start** / **Live stream could not start** | Confirm camera permission and live-stream consent, phone reachability to the health URL, streaming is on, and LiveKit is running. Stop the session and start a new one after fixing the cause. |
| `requested room does not exist` | Run `python scripts/sync_backend_livekit_env.py --streaming on`, restart uvicorn, then start a new phone session. |
| After reboot, token request returns 503 / Docker is unavailable | Start Docker Desktop, wait for **Engine running**, then run `docker compose up -d` in `livekit/`. |
| `docker compose up` reports a reserved UDP port | Regenerate the current single-port 7882 setup with `python scripts/livekit_lan_setup.py --force`, restart LiveKit, then rerun the sync script. |
| Phone opens a Google search | Type the complete address including `http://`: `http://<LAN_IP>:8000/api/v1/health`. |
| Dashboard says the credential is invalid | The grant expires when its session ends. Start a new phone session and use its new viewer credential. |
| `flutter run` says `Lost connection to device` | Keep the phone unlocked and the USB cable connected; verify `adb devices`, then rerun the same `flutter run` command. A lost app connection ends the session, so create a new one. |

## After the demo

10. Stop the phone session, disconnect the dashboard, and restore the safe streaming default:

    ```powershell
    cd <repo-root>
    python scripts/sync_backend_livekit_env.py --streaming off
    ```

    Then press `Ctrl+C` in the Flutter, dashboard, and backend terminals.
