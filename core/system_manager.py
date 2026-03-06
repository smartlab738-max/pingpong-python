import json
import os
from datetime import datetime
from .camera_node import CameraNode
from .mqtt_listener import NetSensorListener

class SystemManager:
    def __init__(self, config_path):
        self.nodes = {}
        self.base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.load_config(config_path)
        
        # Mulai mendengarkan sensor net via MQTT di background
        self.net_sensor = NetSensorListener(system_manager=self)
        self.net_sensor.start()

    def load_config(self, path):
        """Memuat konfigurasi dan membagi tugas ke CPU cores yang berbeda."""
        with open(path, 'r') as f:
            cfg = json.load(f)
        
        # Path model openvino
        model_path = os.path.join(self.base_path, 'models', 'best_openvino_model')

        for nid, c in cfg.items():
            # 🚀 OPTIMASI MULTIPROCESSING: 
            # Kita hanya melempar path modelnya. 
            # CameraNode akan membuat Process (Pabrik) AI independen!
            node = CameraNode(
                node_id=nid, 
                config=c, 
                model_path=model_path,
                on_auto_trigger=self.save_global_var
            )
            
            # Mulai menangkap video di CPU terpisah
            node.start_receiver()
            self.nodes[nid] = node

    def get_all_nodes(self): 
        return self.nodes

    def get_node(self, nid): 
        return self.nodes.get(nid)

    def stop_all(self):
        """Mematikan semua pabrik (proses) kamera dan sensor dengan aman."""
        for node in self.nodes.values():
            node.stop_receiver()
            
        if hasattr(self, 'net_sensor'):
            self.net_sensor.stop()

    # --- FUNGSI KONTROL ---

    def broadcast_command(self, action, w, h, fps):
        """Mengirim perintah ke SEMUA kamera."""
        res = {}
        act_lower = action.lower()
        
        for nid, node in self.nodes.items():
            # Kirim perintah TCP ke Raspi
            res[nid] = node.send_command(action, w, h, fps)
            
            # Atur Process lokal
            if act_lower in ['stop', 'restart_service', 'reboot_pi', 'shutdown_pi']:
                node.stop_receiver() 
            elif act_lower == 'start':
                if not node.running:
                    node.start_receiver() 
                    
        return res

    def single_command(self, nid, action, w, h, fps):
        """Mengirim perintah ke SATU kamera tertentu."""
        node = self.nodes.get(nid)
        act_lower = action.lower()
        
        if node:
            response = node.send_command(action, w, h, fps)
            
            if act_lower in ['stop', 'restart_service', 'reboot_pi', 'shutdown_pi']:
                node.stop_receiver() 
            elif act_lower == 'start':
                if not node.running:
                    node.start_receiver() 
                    
            return {nid: response}
            
        return {nid: "Not Found"}

    def set_ai_mode(self, target, enabled):
        """Menyalakan/mematikan AI melintasi pipa multiprocessing."""
        if target == 'ALL':
            for node in self.nodes.values(): 
                node.set_ai_status(enabled)
        else:
            node = self.nodes.get(target)
            if node: 
                node.set_ai_status(enabled)
        return {"status": "ok", "ai": enabled}

    # === FITUR MASTER VAR ===
    def save_global_var(self):
        """Memerintahkan semua proses kamera untuk menyimpan VAR serentak."""
        sync_time = datetime.now().strftime("%H%M%S")
        saved_count = 0
        
        for nid, node in self.nodes.items():
            if node.running and hasattr(node, 'save_var_clip'):
                res = node.save_var_clip(sync_timestamp=sync_time)
                if res.get("success"):
                    saved_count += 1
                    
        if saved_count > 0:
            return {
                "success": True, 
                "message": f"Berhasil merekam kejadian (Event {sync_time}) dari {saved_count} Kamera berbeda!"
            }
        else:
            return {
                "success": False, 
                "message": "Gagal menyimpan klip. Pastikan minimal ada 1 kamera yang sudah di-START."
            }