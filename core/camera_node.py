import multiprocessing as mp
import threading
import queue
import time
import cv2
import socket
import json
from datetime import datetime
import os

from .ai_processor import AIProcessor

# =========================================================================
# ⚙️ WORKER PROCESS (Berjalan di CPU Core yang terpisah secara independen)
# =========================================================================
def camera_worker_process(node_id, ip, model_path, frame_queue, cmd_queue, event_queue):
    print(f"[PROCESS-{node_id}] 🚀 Memulai pabrik di CPU Core independen...")

    # 1. Inisialisasi AI (YOLO) SECARA LOKAL di proses ini
    # Sangat penting agar model AI tidak berebut memori antar kamera
    ai = AIProcessor(model_path, camera_id=node_id)
    ai_enabled = False

    # 2. Koneksi Stream Video ke Raspberry Pi (uStreamer)
    stream_url = f"http://{ip}:8080/stream"
    cap = cv2.VideoCapture(stream_url)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 2) # Minimalisir delay (latency)

    # 3. Buffer Video untuk VAR (~150 frame = 5 detik mundur di 30fps)
    from collections import deque
    var_buffer = deque(maxlen=150)

    fps_counter = 0
    fps_start_time = time.time()
    is_saving_var = False

    def save_var_thread(frames, timestamp):
        """Menyimpan video di background thread agar tidak menjeda livestream"""
        os.makedirs("var_clips", exist_ok=True)
        filename = f"VAR_{timestamp}_{node_id}.mp4"
        filepath = os.path.join("var_clips", filename)

        if len(frames) == 0: return

        h, w = frames[0].shape[:2]
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(filepath, fourcc, 30.0, (w, h))

        for f in frames:
            out.write(f)
        out.release()
        
        print(f"[PROCESS-{node_id}] 📼 VAR Tersimpan: {filename}")
        event_queue.put({"type": "VAR_SAVED", "filename": filename})

    while True:
        # --- 1. CEK PERINTAH (COMMANDS) DARI WEB/WASIT ---
        try:
            while not cmd_queue.empty():
                cmd = cmd_queue.get_nowait()
                action = cmd.get('action')

                if action == 'STOP':
                    cap.release()
                    print(f"[PROCESS-{node_id}] 🛑 Proses dihentikan.")
                    return

                elif action == 'AI_TOGGLE':
                    ai_enabled = cmd.get('status', False)
                    print(f"[PROCESS-{node_id}] AI Status: {'ON' if ai_enabled else 'OFF'}")

                elif action == 'SAVE_VAR':
                    if not is_saving_var:
                        timestamp = cmd.get('timestamp')
                        frames_to_save = list(var_buffer)
                        threading.Thread(target=save_var_thread, args=(frames_to_save, timestamp), daemon=True).start()

                elif action == 'AUTO_CALIBRATE':
                    if len(var_buffer) > 0:
                        success = ai.auto_calibrate(var_buffer[-1])
                        event_queue.put({"type": "CALIB_RESULT", "success": success})
                    else:
                        event_queue.put({"type": "CALIB_RESULT", "success": False})

                elif action == 'RELOAD_CALIBRATION':
                    ai._load_calibration()
                    
                elif action == 'TOGGLE_COURT':
                    ai.toggle_court_overlay(cmd.get('status'))
                    
                elif action == 'TOGGLE_ZONE':
                    ai.toggle_zone_grid(cmd.get('status'))
                    
                elif action == 'RESET_STATS':
                    ai.reset_zone_stats()

        except queue.Empty:
            pass
        except Exception as e:
            print(f"[PROCESS-{node_id}] Error baca perintah: {e}")

        # --- 2. BACA FRAME DARI KAMERA ---
        ret, frame = cap.read()
        if not ret:
            time.sleep(0.01)
            continue

        # --- 3. PROSES MATA AI (YOLO) ---
        trigger_var = False
        if ai_enabled:
            annotated_frame, trigger_var = ai.process(frame)
        else:
            annotated_frame = frame.copy()

        # Jika ada pantulan/edge ball, lapor ke Web (Master VAR)
        if trigger_var:
            event_queue.put({"type": "AUTO_TRIGGER"})

        # --- 4. MASUKKAN KE MEMORI VAR ---
        var_buffer.append(annotated_frame)

        # --- 5. KIRIM KE WEB (Bypass lambatnya antrean) ---
        if frame_queue.full():
            try: frame_queue.get_nowait() # Buang frame lama jika web telat baca
            except: pass

        # Kompresi ke format JPG lalu kirim ke pipa (Queue)
        _, buffer = cv2.imencode('.jpg', annotated_frame, [cv2.IMWRITE_JPEG_QUALITY, 60])
        frame_queue.put(buffer.tobytes())

        # --- 6. HITUNG FPS & STATISTIK ---
        fps_counter += 1
        if time.time() - fps_start_time >= 1.0:
            event_queue.put({"type": "FPS_UPDATE", "fps": fps_counter})
            if ai.zone_mapper:
                event_queue.put({"type": "STATS_UPDATE", "stats": ai.get_zone_stats()})
                
            fps_counter = 0
            fps_start_time = time.time()

# =========================================================================
# 🏢 MANAJER NODE (Berjalan di Aplikasi Web Utama, menjembatani perintah)
# =========================================================================
class CameraNode:
    def __init__(self, node_id, config, model_path, on_auto_trigger=None):
        self.id = node_id
        self.ip = config['ip']
        self.label = config.get('label', f"Camera {node_id}")
        self.model_path = model_path
        self.on_auto_trigger = on_auto_trigger

        # IPC (Inter-Process Communication / Pipa Komunikasi Lintas Core CPU)
        self.frame_queue = mp.Queue(maxsize=2)  # Pipa Gambar
        self.cmd_queue = mp.Queue()             # Pipa Tombol/Perintah
        self.event_queue = mp.Queue()           # Pipa Laporan/Alarm

        self.process = None
        self.running = False
        self.ai_enabled = False
        self.current_fps = 0.0
        self.latest_frame = None
        self.latest_stats = None
        
        self._last_calib_result = None

        self.event_thread = None

    def start_receiver(self):
        if self.running: return
        self.running = True

        # Lahirkan Process baru
        self.process = mp.Process(
            target=camera_worker_process,
            args=(self.id, self.ip, self.model_path, self.frame_queue, self.cmd_queue, self.event_queue),
            daemon=True
        )
        self.process.start()

        # Listener untuk menangkap laporan dari pabrik anak
        self.event_thread = threading.Thread(target=self._event_listener, daemon=True)
        self.event_thread.start()

    def stop_receiver(self):
        self.running = False
        if self.process and self.process.is_alive():
            self.cmd_queue.put({"action": "STOP"})
            self.process.join(timeout=3)
            if self.process.is_alive():
                self.process.terminate()
        self.process = None

    def _event_listener(self):
        """Pusat penerima sinyal dari Process Kamera"""
        while self.running:
            try:
                event = self.event_queue.get(timeout=0.5)
                etype = event.get("type")

                if etype == "AUTO_TRIGGER":
                    print(f"[VAR] 🚨 Kejadian (Auto-Trigger) Terdeteksi di {self.id}!")
                    if self.on_auto_trigger:
                        threading.Thread(target=self.on_auto_trigger).start()

                elif etype == "FPS_UPDATE":
                    self.current_fps = event.get("fps", 0)
                    
                elif etype == "STATS_UPDATE":
                    self.latest_stats = event.get("stats")

                elif etype == "CALIB_RESULT":
                    self._last_calib_result = event.get("success")

            except queue.Empty:
                pass
            except Exception as e:
                print(f"[{self.id}] Event Listener Error: {e}")

    # === FUNGSI JEMBATAN WEB -> PROCESS ===
    def get_frame(self):
        try:
            if not self.frame_queue.empty():
                self.latest_frame = self.frame_queue.get_nowait()
        except queue.Empty:
            pass
        return self.latest_frame

    def get_fps(self): return self.current_fps
    
    def get_zone_stats(self): return self.latest_stats

    def set_ai_status(self, enabled):
        self.ai_enabled = enabled
        self.cmd_queue.put({"action": "AI_TOGGLE", "status": enabled})

    def save_var_clip(self, sync_timestamp=None):
        ts = sync_timestamp or datetime.now().strftime("%H%M%S")
        self.cmd_queue.put({"action": "SAVE_VAR", "timestamp": ts})
        return {"success": True, "message": "Proses penyimpanan VAR sedang berjalan di background..."}

    # Wrapper Kalibrasi (Polling)
    def auto_calibrate(self):
        self._last_calib_result = None
        self.cmd_queue.put({"action": "AUTO_CALIBRATE"})
        # Tunggu respon dari CPU sebelah maksimal 3 detik
        for _ in range(30):
            if self._last_calib_result is not None:
                return self._last_calib_result
            time.sleep(0.1)
        return False

    def reload_calibration(self): self.cmd_queue.put({"action": "RELOAD_CALIBRATION"})
    def toggle_court_overlay(self, enabled): self.cmd_queue.put({"action": "TOGGLE_COURT", "status": enabled})
    def toggle_zone_grid(self, enabled): self.cmd_queue.put({"action": "TOGGLE_ZONE", "status": enabled})
    def reset_zone_stats(self): self.cmd_queue.put({"action": "RESET_STATS"})

    def send_command(self, action, w=0, h=0, fps=0):
        """Kirim perintah sistem ke TCP cmd.py di Raspberry Pi"""
        try:
            client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            client.settimeout(2.0)
            client.connect((self.ip, 8000))
            payload = json.dumps({"action": action, "width": w, "height": h, "fps": fps})
            client.send(payload.encode())
            res = client.recv(1024).decode()
            client.close()
            return res
        except Exception as e:
            return f"Error Socket: {e}"