"""
Katseye Lightstick Controller — GUI
"""

import asyncio
import threading
import time
import numpy as np
import pyaudiowpatch as pyaudio
import customtkinter as ctk
from collections import deque
from katseye import KatseyeLightstick

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# ── Audio ───────────────────────────────────────────────────────────────

_audio_buf = deque(maxlen=5)

def _audio_cb(in_data, frame_count, time_info, status):
    _audio_buf.append(in_data)
    return (None, pyaudio.paContinue)


def get_loopback_devices():
    p = pyaudio.PyAudio()
    devices = []
    try:
        wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_name = p.get_device_info_by_index(wasapi["defaultOutputDevice"])["name"]
    except Exception:
        default_name = None
    for i in range(p.get_device_count()):
        d = p.get_device_info_by_index(i)
        if d.get("isLoopbackDevice"):
            name = d["name"].replace(" [Loopback]", "")
            devices.append((i, name, name == default_name))
    p.terminate()
    return devices


# ── BLE Thread ──────────────────────────────────────────────────────────

class BLEThread:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.stick = KatseyeLightstick()

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def submit(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    @property
    def is_connected(self):
        return self.stick.is_connected


# ── App ─────────────────────────────────────────────────────────────────

PALETTE = [
    (1.0, 0.0, 0.4),   (0.6, 0.0, 1.0),   (0.0, 0.4, 1.0),   (0.0, 1.0, 0.6),
    (1.0, 0.3, 0.0),   (1.0, 0.0, 0.8),   (0.2, 0.0, 1.0),   (0.0, 1.0, 0.0),
]


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Katseye Lightstick Controller")
        self.geometry("460x610")
        self.resizable(False, False)

        self.ble = BLEThread()
        self.concert_running = False
        self.loopback_devices = get_loopback_devices()

        self._build_ui()

    # ── UI ──

    def _build_ui(self):
        # Header
        ctk.CTkLabel(self, text="KATSEYE", font=("Segoe UI", 28, "bold")).pack(pady=(18, 0))
        ctk.CTkLabel(self, text="Lightstick Controller", font=("Segoe UI", 13)).pack(pady=(0, 12))

        # Connection
        f1 = ctk.CTkFrame(self)
        f1.pack(fill="x", padx=18, pady=(0, 8))

        ctk.CTkLabel(f1, text="1.  Connection", font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=14, pady=(10, 2))

        self.instructions = ctk.CTkLabel(f1,
            text="Hold both buttons on the lightstick until the light\nstarts flashing blue, then click Connect.",
            font=("Segoe UI", 11), text_color="#AAAAAA", justify="left")
        self.instructions.pack(anchor="w", padx=14, pady=(0, 4))

        row = ctk.CTkFrame(f1, fg_color="transparent")
        row.pack(fill="x", padx=14)
        self.dot = ctk.CTkLabel(row, text="\u2B24", text_color="gray", font=("Segoe UI", 12))
        self.dot.pack(side="left")
        self.status = ctk.CTkLabel(row, text="Not connected", font=("Segoe UI", 12))
        self.status.pack(side="left", padx=(6, 0))
        self.batt = ctk.CTkLabel(row, text="", font=("Segoe UI", 12))
        self.batt.pack(side="right")

        self.conn_btn = ctk.CTkButton(f1, text="Connect", command=self._connect, height=36, font=("Segoe UI", 13))
        self.conn_btn.pack(fill="x", padx=14, pady=(6, 10))

        # Test
        f2 = ctk.CTkFrame(self)
        f2.pack(fill="x", padx=18, pady=(0, 8))

        ctk.CTkLabel(f2, text="2.  Test", font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=14, pady=(10, 2))
        ctk.CTkLabel(f2, text="Cycles through 8 colors to verify your lightstick.", font=("Segoe UI", 11), text_color="gray").pack(anchor="w", padx=14)

        self.test_btn = ctk.CTkButton(f2, text="Run Color Test", command=self._test, height=36,
                                       font=("Segoe UI", 13), state="disabled")
        self.test_btn.pack(fill="x", padx=14, pady=(6, 10))

        # Concert
        f3 = ctk.CTkFrame(self)
        f3.pack(fill="x", padx=18, pady=(0, 8))

        ctk.CTkLabel(f3, text="3.  Concert Mode", font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=14, pady=(10, 2))
        ctk.CTkLabel(f3, text="Reacts to whatever music is playing on your PC.", font=("Segoe UI", 11), text_color="gray").pack(anchor="w", padx=14)

        arow = ctk.CTkFrame(f3, fg_color="transparent")
        arow.pack(fill="x", padx=14, pady=(6, 0))
        ctk.CTkLabel(arow, text="Audio output:", font=("Segoe UI", 12)).pack(side="left")

        names = [d[1] for d in self.loopback_devices]
        default = next((d[1] for d in self.loopback_devices if d[2]), names[0] if names else "")
        self.dev_var = ctk.StringVar(value=default)
        self.dev_menu = ctk.CTkOptionMenu(arow, variable=self.dev_var, values=names,
                                           font=("Segoe UI", 11), width=260)
        self.dev_menu.pack(side="left", padx=(6, 0))

        self.concert_btn = ctk.CTkButton(f3, text="Start Concert Mode", command=self._toggle_concert,
                                          height=42, font=("Segoe UI", 14, "bold"), state="disabled",
                                          fg_color="#7B2FBE", hover_color="#9B4FDE")
        self.concert_btn.pack(fill="x", padx=14, pady=(8, 4))

        self.concert_row = ctk.CTkFrame(f3, fg_color="transparent")
        self.concert_row.pack(fill="x", padx=14, pady=(0, 10))
        self.preview_label = ctk.CTkLabel(self.concert_row, text="Live color:", font=("Segoe UI", 11), text_color="gray")
        self.preview = ctk.CTkFrame(self.concert_row, width=32, height=32, corner_radius=6, fg_color="#000000")
        self.preview.pack_propagate(False)
        self.concert_label = ctk.CTkLabel(self.concert_row, text="", font=("Segoe UI", 11), text_color="gray")
        # Hidden until concert starts
        self.concert_row.pack_forget()

        # Footer
        ctk.CTkLabel(self, text="github.com/ThatButters/Katseye-Lightstick",
                     font=("Segoe UI", 10), text_color="#555555").pack(side="bottom", pady=(0, 12))

    # ── Connection ──

    def _connect(self):
        if self.ble.is_connected:
            self._do_disconnect()
            return

        self.conn_btn.configure(text="Searching...", state="disabled")
        self.dot.configure(text_color="orange")
        self.status.configure(text="Searching for lightstick...")

        def worker():
            fut = self.ble.submit(self.ble.stick.connect(timeout=60.0))
            try:
                fut.result(timeout=65)
                batt_fut = self.ble.submit(self.ble.stick.get_battery())
                try:
                    battery = batt_fut.result(timeout=5)
                except Exception:
                    battery = None
                self.after(0, lambda: self._connected(battery))
            except Exception as e:
                self.after(0, lambda: self._conn_failed(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _connected(self, battery):
        self.dot.configure(text_color="#00CC66")
        self.status.configure(text="Connected")
        self.batt.configure(text=f"Battery: {battery}%" if battery else "")
        self.instructions.configure(text="Lightstick connected! You can disconnect and\nreconnect anytime by putting it back in pairing mode.")
        self.conn_btn.configure(text="Disconnect", state="normal", fg_color="#CC3333", hover_color="#EE5555")
        self.test_btn.configure(state="normal")
        self.concert_btn.configure(state="normal")

    def _conn_failed(self, err):
        self.dot.configure(text_color="red")
        self.status.configure(text="Not found — is it in Bluetooth mode?")
        self.conn_btn.configure(text="Connect", state="normal")

    def _do_disconnect(self):
        if self.concert_running:
            self._stop_concert()
        self.ble.submit(self.ble.stick.disconnect())
        self.dot.configure(text_color="gray")
        self.status.configure(text="Not connected")
        self.batt.configure(text="")
        self.instructions.configure(text="Hold both buttons on the lightstick until the light\nstarts flashing blue, then click Connect.")
        self.conn_btn.configure(text="Connect", state="normal",
                                fg_color=ctk.ThemeManager.theme["CTkButton"]["fg_color"],
                                hover_color=ctk.ThemeManager.theme["CTkButton"]["hover_color"])
        self.test_btn.configure(state="disabled")
        self.concert_btn.configure(state="disabled")

    # ── Test ──

    def _test(self):
        self.test_btn.configure(text="Testing...", state="disabled")
        def worker():
            f = self.ble.submit(self.ble.stick.test_colors())
            try:
                f.result(timeout=15)
            except Exception:
                pass
            self.after(0, lambda: self.test_btn.configure(text="Run Color Test", state="normal"))
        threading.Thread(target=worker, daemon=True).start()

    # ── Concert ──

    def _toggle_concert(self):
        if self.concert_running:
            self._stop_concert()
        else:
            self._start_concert()

    def _start_concert(self):
        sel = self.dev_var.get()
        dev_idx = next((d[0] for d in self.loopback_devices if d[1] == sel), None)
        if dev_idx is None:
            return

        self.concert_running = True
        self.concert_btn.configure(text="Stop Concert Mode", fg_color="#CC3333", hover_color="#EE5555")
        self.concert_row.pack(fill="x", padx=14, pady=(0, 10))
        self.preview_label.pack(side="left")
        self.preview.pack(side="left", padx=(6, 0))
        self.concert_label.pack(side="left", padx=(8, 0))
        self.concert_label.configure(text="Playing — enjoy the show!", text_color="#00CC66")
        self.test_btn.configure(state="disabled")
        self.dev_menu.configure(state="disabled")

        threading.Thread(target=self._concert_loop, args=(dev_idx,), daemon=True).start()

    def _stop_concert(self):
        self.concert_running = False
        self.concert_btn.configure(text="Start Concert Mode", fg_color="#7B2FBE", hover_color="#9B4FDE")
        self.preview_label.pack_forget()
        self.preview.pack_forget()
        self.concert_label.pack_forget()
        self.concert_row.pack_forget()
        self.preview.configure(fg_color="#000000")
        self.test_btn.configure(state="normal")
        self.dev_menu.configure(state="normal")
        if self.ble.is_connected:
            self.ble.submit(self.ble.stick.set_color(0, 0, 0))

    def _concert_loop(self, dev_idx):
        _audio_buf.clear()
        pa = pyaudio.PyAudio()
        try:
            stream = pa.open(format=pyaudio.paFloat32, channels=2, rate=48000,
                             input=True, input_device_index=dev_idx,
                             frames_per_buffer=2048, stream_callback=_audio_cb)
        except Exception as e:
            self.after(0, lambda: self._concert_error(str(e)))
            pa.terminate()
            return

        # Purple flash to confirm
        if self.ble.is_connected:
            try:
                self.ble.submit(self.ble.stick.set_color(128, 0, 255)).result(timeout=3)
            except Exception:
                pass

        bp = mp = hp = 0.001
        flash = 0.0
        sr, sg, sb = 128.0, 0.0, 255.0
        color_idx = 0
        last_send = 0.0
        hist = deque(maxlen=20)

        while self.concert_running:
            if _audio_buf:
                data = _audio_buf.popleft()
                samp = np.frombuffer(data, dtype=np.float32).reshape(-1, 2).mean(axis=1)
                fft = np.abs(np.fft.rfft(samp * np.hanning(len(samp))))
                freq = np.fft.rfftfreq(len(samp), 1 / 48000)

                bass = float(np.mean(fft[(freq >= 20) & (freq < 250)]))
                bp = max(bass, bp * 0.995)
                bn = min(1, bass / max(bp, 0.001))

                hist.append(bass)
                beat = len(hist) > 5 and bass > np.mean(list(hist)[:-1]) * 1.3
                if beat:
                    flash = 1.0
                    color_idx += 1
                flash *= 0.5

                cr, cg, cb = PALETTE[color_idx % len(PALETTE)]
                pulse = bn ** 3
                bri = 0.05 + pulse * 0.95

                tr = min(1, cr * bri + flash * 0.9)
                tg = min(1, cg * bri + flash * 0.7)
                tb = min(1, cb * bri + flash * 0.5)

                sr += (tr * 255 - sr) * 0.7
                sg += (tg * 255 - sg) * 0.7
                sb += (tb * 255 - sb) * 0.7

                r, g, b = int(max(5, sr)), int(max(0, sg)), int(max(5, sb))

                hx = f"#{r:02X}{g:02X}{b:02X}"
                self.after(0, lambda c=hx: self.preview.configure(fg_color=c))

                now = time.time()
                if now - last_send >= 0.08 and self.ble.is_connected:
                    try:
                        self.ble.submit(self.ble.stick.set_color(r, g, b)).result(timeout=1)
                        last_send = now
                    except Exception:
                        pass
            else:
                time.sleep(0.01)

        stream.stop_stream()
        stream.close()
        pa.terminate()

    def _concert_error(self, msg):
        self.concert_running = False
        self.concert_label.configure(text=f"Audio error: {msg}", text_color="red")
        self.concert_btn.configure(text="Start Concert Mode", fg_color="#7B2FBE", hover_color="#9B4FDE")
        self.dev_menu.configure(state="normal")
        self.test_btn.configure(state="normal")

    def destroy(self):
        self.concert_running = False
        if self.ble.is_connected:
            try:
                self.ble.submit(self.ble.stick.off()).result(timeout=2)
                self.ble.submit(self.ble.stick.disconnect()).result(timeout=2)
            except Exception:
                pass
        super().destroy()


if __name__ == "__main__":
    App().mainloop()
