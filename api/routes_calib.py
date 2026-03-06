from fastapi import APIRouter, Form, Depends
from fastapi.responses import JSONResponse
import json
import os
import numpy as np
import cv2

from .dependencies import get_manager
from core.court_detector import CourtDetector

router = APIRouter(tags=["Calibration & Stats"])

@router.post("/api/calibrate/auto/{nid}")
def auto_calibrate(nid: str, manager = Depends(get_manager)):
    node = manager.get_node(nid)
    if not node: 
        return JSONResponse(content={"success": False, "message": "Kamera tidak ditemukan"}, status_code=404)
    if not node.running: 
        return JSONResponse(content={"success": False, "message": "Kamera sedang mati. Nyalakan dulu."}, status_code=400)
    
    if hasattr(node, 'var_buffer') and len(node.var_buffer) > 0:
        frame = node.var_buffer[-1].copy()
    else:
        frame_bytes = node.get_frame()
        if not frame_bytes: 
            return JSONResponse(content={"success": False, "message": "Frame belum siap. Tunggu sebentar."}, status_code=400)
        nparr = np.frombuffer(frame_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    
    success = node.ai.auto_calibrate(frame)
    return JSONResponse(content={
        "success": success, 
        "message": "Kalibrasi Otomatis Berhasil!" if success else "Gagal mendeteksi meja. Silakan coba kalibrasi manual."
    })

@router.post("/api/calibrate")
def manual_calibrate(
    camera_id: str = Form(...), 
    corners: str = Form(...),
    manager = Depends(get_manager)
):
    try:
        corners_raw = json.loads(corners)
        corners_np = np.array([[pt['x'], pt['y']] for pt in corners_raw], dtype=np.float32)
        
        detector = CourtDetector()
        detector.set_manual_corners(corners_np)
        detector.compute_homography(scale_factor=2.0)
        
        cal_dir = "config/calibration"
        os.makedirs(cal_dir, exist_ok=True)
        cal_path = os.path.join(cal_dir, f"{camera_id}_homography.json")
        detector.save_calibration(cal_path)
        
        node = manager.get_node(camera_id)
        if node and node.ai:
            node.ai._load_calibration()
        
        return JSONResponse(content={"success": True, "camera_id": camera_id, "message": "Kalibrasi tersimpan!"})
    except Exception as e:
        return JSONResponse(content={"success": False, "error": str(e)}, status_code=500)

@router.get("/api/calibration_status/{nid}")
def get_calibration_status(nid: str):
    cal_path = f"config/calibration/{nid}_homography.json"
    calibrated = os.path.exists(cal_path)
    return JSONResponse(content={"camera_id": nid, "calibrated": calibrated})

@router.get("/api/fps/{nid}")
def get_fps(nid: str, manager = Depends(get_manager)):
    node = manager.get_node(nid)
    if not node:
        return JSONResponse(content={"camera_id": nid, "fps": None, "error": "Not found"}, status_code=404)
    
    fps = node.get_fps() if hasattr(node, 'get_fps') else None
    return JSONResponse(content={"camera_id": nid, "fps": fps})