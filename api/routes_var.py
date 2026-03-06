from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, FileResponse
import os

from .dependencies import get_manager

router = APIRouter(tags=["VAR System"])

@router.post("/api/var/save/{nid}")
def save_var(nid: str, manager = Depends(get_manager)):
    node = manager.get_node(nid)
    if not node: 
        return JSONResponse(content={"success": False, "message": "Kamera tidak ditemukan"}, status_code=404)
    if not node.running: 
        return JSONResponse(content={"success": False, "message": "Kamera mati! Tidak ada video yang direkam."}, status_code=400)
        
    if hasattr(node, 'save_var_clip'):
        res = node.save_var_clip()
        return JSONResponse(content=res)
        
    return JSONResponse(content={"success": False, "message": "Fitur VAR belum tersedia di node ini"}, status_code=501)

@router.post("/api/var/save_all")
def save_all_var(manager = Depends(get_manager)):
    if not manager: 
        return JSONResponse(content={"success": False, "message": "Sistem Error: Manager tidak aktif"}, status_code=500)
    
    res = manager.save_global_var()
    return JSONResponse(content=res)

@router.get("/api/var/list")
def list_var_clips():
    var_dir = "var_clips"
    os.makedirs(var_dir, exist_ok=True)
    files = [f for f in os.listdir(var_dir) if f.endswith('.mp4')]
    files.sort(reverse=True) 
    return JSONResponse(content=files)

@router.get("/var_clips/{filename}")
def serve_var_clip(filename: str):
    filepath = os.path.abspath(os.path.join("var_clips", filename))
    if os.path.exists(filepath):
        return FileResponse(filepath, media_type="video/mp4")
    
    return JSONResponse(content={"error": "File video tidak ditemukan"}, status_code=404)