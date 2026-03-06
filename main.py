import uvicorn
from fastapi import FastAPI
import atexit
import os
from core.system_manager import SystemManager
from api.routes_web import router as web_router
from api.routes_control import router as control_router
from api.routes_calib import router as calib_router
from api.routes_var import router as var_router

app = FastAPI(title="Smart PingPong VAR API", version="2.5")

print("\n=============================================")
print("🏓 Memulai Smart PingPong (FastAPI Engine) 🏓")
print("=============================================\n")

# Inisialisasi System Manager
config_path = os.path.join("config", "cameras.json")
os.makedirs("config", exist_ok=True)
if not os.path.exists(config_path):
    with open(config_path, 'w') as f: 
        f.write("{}")

manager = SystemManager(config_path)
app.state.manager = manager

app.include_router(web_router)
app.include_router(control_router)
app.include_router(calib_router)
app.include_router(var_router)

def cleanup_on_exit():
    print("\n[SYSTEM] Memutuskan semua koneksi kamera & MQTT secara aman!")
    manager.stop_all()

atexit.register(cleanup_on_exit)

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=5000, log_level="info", reload=False)