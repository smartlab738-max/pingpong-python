from fastapi import Request

def get_manager(request: Request):
    return request.app.state.manager