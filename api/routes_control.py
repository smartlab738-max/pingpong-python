from fastapi import APIRouter, Form, Depends
from fastapi.responses import JSONResponse

# Mengambil fungsi jembatan
from .dependencies import get_manager

# Membuat Router khusus untuk Kontrol
router = APIRouter(tags=["Controls"])

@router.post("/api/control")
def control_camera(
    target: str = Form(...),
    action: str = Form(...),
    width: int = Form(0),
    height: int = Form(0),
    fps: int = Form(0),
    manager = Depends(get_manager) # Manager otomatis terisi!
):
    """
    Rute untuk menangani tombol START, STOP, RESTART, dll.
    """
    if target == 'ALL': 
        res = manager.broadcast_command(action, width, height, fps)
    else: 
        res = manager.single_command(target, action, width, height, fps)
    
    return JSONResponse(content=res)

@router.post("/api/toggle_ai")
def toggle_ai(
    target: str = Form('ALL'), 
    status: str = Form(...),
    manager = Depends(get_manager)
):
    """
    Rute untuk menyalakan atau mematikan deteksi YOLO (AI).
    """
    is_enabled = (status.lower() == 'true')
    res = manager.set_ai_mode(target, is_enabled)
    return JSONResponse(content=res)