from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
import asyncio
from .dependencies import get_manager

router = APIRouter(tags=["Web & Stream"])

templates = Jinja2Templates(directory="web/templates")

@router.get("/", response_class=HTMLResponse)
async def index(request: Request, manager = Depends(get_manager)):
    nodes = manager.get_all_nodes()
    return templates.TemplateResponse("dashboard.html", {"request": request, "nodes": nodes})

async def gen_video(nid: str, manager):
    node = manager.get_node(nid)
    while True:
        if node:
            frame = node.get_frame()
            if frame:
                yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')
            else:
                await asyncio.sleep(0.05)
        else:
            await asyncio.sleep(0.1)
            
        await asyncio.sleep(0.01)

@router.get("/video_feed/{nid}")
async def video_feed(nid: str, request: Request):
    manager = request.app.state.manager
    return StreamingResponse(gen_video(nid, manager), media_type='multipart/x-mixed-replace; boundary=frame')