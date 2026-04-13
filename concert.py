"""
Katseye Home Concert Experience
Real-time audio-reactive lightstick controller.

Usage:
    python concert.py                    # Auto-detect audio + lightstick
    python concert.py --no-stick         # Visualization only
    python concert.py --device 38        # Use specific audio device index
    python concert.py --list-devices     # List available audio devices
"""

import argparse
import asyncio
import sys
import time
import numpy as np
import pyaudiowpatch as pyaudio
from collections import deque

try:
    from katseye import KatseyeLightstick
except ImportError:
    KatseyeLightstick = None

CHUNK_SIZE = 2048

# Global audio buffer — must be module-level for PyAudio callback
_audio_buf = deque(maxlen=5)

def _audio_callback(in_data, frame_count, time_info, status):
    _audio_buf.append(in_data)
    return (None, pyaudio.paContinue)


def find_loopback(pa, device_index=None):
    if device_index is not None:
        return device_index
    wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
    default_name = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])["name"]
    for i in range(pa.get_device_count()):
        d = pa.get_device_info_by_index(i)
        if d.get("isLoopbackDevice") and d["name"].replace(" [Loopback]", "") == default_name:
            return i
    for i in range(pa.get_device_count()):
        if pa.get_device_info_by_index(i).get("isLoopbackDevice"):
            return i
    raise RuntimeError("No loopback device found")


def bar(v, w=20):
    n = int(max(0, min(1, v)) * w)
    return "#" * n + "-" * (w - n)


def render(bn, mn, hn, beat, r, g, b, battery, fps, ble_ok, device):
    beat_str = " ** BEAT **" if beat else ""
    batt = f"{battery}%" if battery else "N/A"
    ble = "OK" if ble_ok else "OFF"
    color_box = f"\033[48;2;{r};{g};{b}m      \033[0m"
    sys.stdout.write(
        f"\033[H\033[J\n"
        f"  KATSEYE HOME CONCERT\n"
        f"  Audio: {device}\n\n"
        f"  Bass   {bar(bn)}{beat_str}\n"
        f"  Mids   {bar(mn)}\n"
        f"  Highs  {bar(hn)}\n\n"
        f"  Color  {color_box}  #{r:02X}{g:02X}{b:02X}\n"
        f"  Battery: {batt}  BLE: {ble}  FPS: {fps:.0f}\n\n"
        f"  Ctrl+C to stop\n")
    sys.stdout.flush()


async def run_concert(no_stick=False, device_index=None):
    # Connect lightstick first (before audio)
    stick = None
    battery = None
    if not no_stick and KatseyeLightstick:
        stick = KatseyeLightstick()
        print("Connecting to lightstick (activate BT mode if first time)...")
        try:
            await stick.connect(timeout=60.0)
            try:
                battery = await stick.get_battery()
                print(f"Battery: {battery}%")
            except Exception:
                pass
        except Exception as e:
            print(f"Lightstick: {e}")
            stick = None

    # Start audio
    pa = pyaudio.PyAudio()
    dev_idx = find_loopback(pa, device_index)
    dev_info = pa.get_device_info_by_index(dev_idx)
    dev_name = dev_info["name"]
    print(f"Audio: {dev_name}")

    # Confirm lightstick
    if stick and stick.client and stick.client.is_connected:
        await stick.set_color(128, 0, 255)
        print("Lightstick confirmed! Purple flash.")
        await asyncio.sleep(1)

    _audio_buf.clear()
    stream = pa.open(
        format=pyaudio.paFloat32, channels=2, rate=48000,
        input=True, input_device_index=dev_idx,
        frames_per_buffer=CHUNK_SIZE, stream_callback=_audio_callback)

    print("Starting... play some music!")
    await asyncio.sleep(1)

    # Audio analysis state
    bp = mp = hp = ep = 0.001
    flash = 0.0
    sr, sg, sb = 128.0, 0.0, 255.0  # start purple
    color_idx = 0
    last_send = 0.0
    count = 0
    hist = deque(maxlen=20)
    ble_ok = stick is not None

    # FPS tracking
    frames = 0
    fps_t = time.time()
    fps = 0.0

    # For display
    d_bn = d_mn = d_hn = 0.0
    d_beat = False

    try:
        while True:
            if _audio_buf:
                data = _audio_buf.popleft()
                samp = np.frombuffer(data, dtype=np.float32).reshape(-1, 2).mean(axis=1)
                fft = np.abs(np.fft.rfft(samp * np.hanning(len(samp))))
                freq = np.fft.rfftfreq(len(samp), 1 / 48000)

                bass = float(np.mean(fft[(freq >= 20) & (freq < 250)]))
                mids = float(np.mean(fft[(freq >= 250) & (freq < 4000)]))
                highs = float(np.mean(fft[(freq >= 4000) & (freq < 20000)]))
                energy = float(np.sqrt(np.mean(samp ** 2)))

                bp = max(bass, bp * 0.995)
                mp = max(mids, mp * 0.995)
                hp = max(highs, hp * 0.995)
                ep = max(energy, ep * 0.998)

                bn = min(1, bass / max(bp, 0.001))
                mn = min(1, mids / max(mp, 0.001))
                hn = min(1, highs / max(hp, 0.001))
                loud = min(1, energy / max(ep, 0.0001) * 2)

                # Bass-focused beat detection
                hist.append(bass)
                beat = len(hist) > 5 and bass > np.mean(list(hist)[:-1]) * 1.3
                if beat:
                    flash = 1.0
                    color_idx += 1  # cycle color on each beat
                flash *= 0.5

                # Color palette — cycles through on each bass hit
                palette = [
                    (1.0, 0.0, 0.4),   # hot pink
                    (0.6, 0.0, 1.0),   # purple
                    (0.0, 0.4, 1.0),   # blue
                    (0.0, 1.0, 0.6),   # teal
                    (1.0, 0.3, 0.0),   # orange
                    (1.0, 0.0, 0.8),   # magenta
                    (0.2, 0.0, 1.0),   # indigo
                    (0.0, 1.0, 0.0),   # green
                ]
                cr, cg, cb = palette[color_idx % len(palette)]

                # Bass drives brightness with MUCH more contrast
                # Cube the bass for dramatic dim-to-bright swings
                pulse = bn * bn * bn
                brightness = 0.05 + pulse * 0.95  # 5% floor, huge range

                # Base color scaled by bass pulse
                tr = cr * brightness
                tg = cg * brightness
                tb = cb * brightness

                # Beat flash — spike to near-white on hits
                tr = min(1, tr + flash * 0.9)
                tg = min(1, tg + flash * 0.7)
                tb = min(1, tb + flash * 0.5)

                sr += (tr * 255 - sr) * 0.7  # very fast response
                sg += (tg * 255 - sg) * 0.7
                sb += (tb * 255 - sb) * 0.7

                r = int(max(5, sr))
                g = int(max(0, sg))
                b = int(max(5, sb))

                d_bn, d_mn, d_hn, d_beat = bn, mn, hn, beat

                # FPS
                frames += 1
                now = time.time()
                if now - fps_t >= 1.0:
                    fps = frames / (now - fps_t)
                    frames = 0
                    fps_t = now

                # Render UI
                render(d_bn, d_mn, d_hn, d_beat, r, g, b, battery, fps, ble_ok, dev_name)

                # Send to lightstick
                if stick and stick.client and stick.client.is_connected:
                    if now - last_send >= 0.08:
                        try:
                            await stick.set_color(r, g, b)
                            last_send = now
                            count += 1
                            ble_ok = True
                        except Exception:
                            ble_ok = False
                elif stick:
                    ble_ok = False
            else:
                await asyncio.sleep(0.01)

    except KeyboardInterrupt:
        print(f"\n\nConcert over! Sent {count} color updates.")
    finally:
        stream.stop_stream()
        stream.close()
        pa.terminate()
        if stick:
            try:
                await stick.off()
                await stick.disconnect()
            except Exception:
                pass


def list_devices():
    p = pyaudio.PyAudio()
    print("\nLoopback devices:\n")
    for i in range(p.get_device_count()):
        d = p.get_device_info_by_index(i)
        if d.get("isLoopbackDevice"):
            print(f"  [{i}] {d['name']}")
    p.terminate()
    print("\nUse --device <index> to select one.")


def main():
    parser = argparse.ArgumentParser(description="Katseye Home Concert Experience")
    parser.add_argument("--no-stick", action="store_true", help="Visualization only")
    parser.add_argument("--device", type=int, default=None, help="Audio device index")
    parser.add_argument("--list-devices", action="store_true", help="List audio devices")
    args = parser.parse_args()
    if args.list_devices:
        list_devices()
        return
    asyncio.run(run_concert(no_stick=args.no_stick, device_index=args.device))


if __name__ == "__main__":
    main()
