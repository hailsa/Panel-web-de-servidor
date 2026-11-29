"""SHC dashboard web application."""

from __future__ import annotations

import os
import asyncio
import hmac
import time
import re
from uuid import UUID
from collections import defaultdict
from contextlib import suppress
from pathlib import Path

import httpx
import websockets
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import auth

BASE_DIR = Path(__file__).resolve().parent
SOCKET_PATH = os.getenv("SHC_COLLECTOR_SOCKET", "/run/shc-monitor/collector.sock")
TOKEN_FILE = Path(os.getenv("SHC_COLLECTOR_TOKEN_FILE", "/run/secrets/collector_token"))
APP_VERSION = "v0.10.4"

app = FastAPI(title="SHC Monitor", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
_login_attempts: dict[str, list[float]] = defaultdict(list)


@app.on_event("startup")
def startup() -> None:
    auth.init_db()


@app.middleware("http")
async def require_login(request: Request, call_next):
    if request.url.path in {"/login", "/health"} or request.url.path.startswith("/static/"):
        return await call_next(request)
    username = auth.session_user(request.cookies.get("shc_session"))
    if not username:
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Iniciá sesión"}, status_code=401)
        return RedirectResponse("/login", status_code=303)
    request.state.username = username
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path != "/logout":
        origin = request.headers.get("origin")
        expected = f"https://{request.headers.get('host', '')}"
        if origin != expected:
            return JSONResponse({"detail": "Origen inválido"}, status_code=403)
    if (request.method == "GET" and request.headers.get("sec-fetch-mode") == "navigate"
            and request.headers.get("sec-fetch-site") in {"same-origin", "none"} and not request.url.path.startswith("/api/")):
        auth.session_user(request.cookies.get("shc_session"), touch=True)
    return await call_next(request)


@app.get("/api/session/status")
def session_status():
    return JSONResponse({}, headers={"Cache-Control": "no-store"})


@app.post("/api/session/activity")
def session_activity(request: Request):
    if request.headers.get("X-SHC-Action") != "confirm":
        return JSONResponse({}, status_code=403)
    user = auth.session_user(request.cookies.get("shc_session"), touch=True)
    return JSONResponse({}, status_code=200 if user else 401, headers={"Cache-Control": "no-store"})


async def watch_session(websocket: WebSocket):
    while auth.session_user(websocket.cookies.get("shc_session")):
        await asyncio.sleep(2)
    await websocket.close(code=1008)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if auth.session_user(request.cookies.get("shc_session")):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request=request, name="login.html", context={"version": APP_VERSION})


@app.post("/login")
async def login(request: Request):
    form = await request.form()
    username = str(form.get("username", ""))[:64]
    password = str(form.get("password", ""))
    client = request.client.host if request.client else "unknown"
    _login_attempts[client] = [stamp for stamp in _login_attempts[client] if time.monotonic() - stamp < 300]
    if len(_login_attempts[client]) >= 5:
        return templates.TemplateResponse(request=request, name="login.html", context={"version": APP_VERSION, "error": "Demasiados intentos. Esperá cinco minutos."}, status_code=429)
    token = auth.authenticate(username, password, client_ip=client, user_agent=request.headers.get("user-agent", "")[:256])
    if not token:
        _login_attempts[client].append(time.monotonic())
        return templates.TemplateResponse(request=request, name="login.html", context={"version": APP_VERSION, "error": "Usuario o contraseña incorrectos"}, status_code=401)
    _login_attempts.pop(client, None)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie("shc_session", token, max_age=auth.SESSION_SECONDS, secure=True, httponly=True, samesite="strict")
    return response


@app.post("/logout")
async def logout(request: Request):
    session_token = request.cookies.get("shc_session")
    form = await request.form()
    submitted = str(form.get("csrf_token", ""))
    expected = auth.logout_csrf_token(session_token)
    if not expected or not hmac.compare_digest(submitted, expected):
        return JSONResponse({"detail": "Solicitud de cierre de sesión inválida"}, status_code=403)
    auth.revoke(session_token)
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie("shc_session")
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def page_context(request: Request, active: str) -> dict[str, str]:
    return {
        "active": active,
        "version": APP_VERSION,
        "logout_csrf_token": auth.logout_csrf_token(request.cookies.get("shc_session")),
    }


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context=page_context(request, "dashboard"))


@app.get("/usuarios", response_class=HTMLResponse)
def users_page(request: Request):
    return templates.TemplateResponse(request=request, name="users.html", context=page_context(request, "users"))


@app.get("/estado-servidor", response_class=HTMLResponse)
def server_status_page(request: Request):
    return templates.TemplateResponse(request=request, name="server_status.html", context=page_context(request, "status"))


async def _collector_get(path: str) -> JSONResponse:
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        transport = httpx.AsyncHTTPTransport(uds=SOCKET_PATH)
        async with httpx.AsyncClient(transport=transport, base_url="http://collector", timeout=8) as client:
            response = await client.get(path, headers={"Authorization": f"Bearer {token}"})
            response.raise_for_status()
            return JSONResponse(response.json())
    except Exception as exc:
        return JSONResponse(
            {"available": False, "reason": "Collector no disponible", "detail": type(exc).__name__},
            status_code=503,
        )


async def _collector_post(path: str, payload: dict) -> JSONResponse:
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        transport = httpx.AsyncHTTPTransport(uds=SOCKET_PATH)
        async with httpx.AsyncClient(transport=transport, base_url="http://collector", timeout=8) as client:
            response = await client.post(path, json=payload, headers={"Authorization": f"Bearer {token}"})
            response.raise_for_status()
            return JSONResponse(response.json())
    except Exception as exc:
        return JSONResponse(
            {"accepted": False, "reason": "No se pudo ejecutar la acción", "detail": type(exc).__name__},
            status_code=503,
        )


@app.get("/maquinas-virtuales", response_class=HTMLResponse)
def vm_page(request: Request):
    return templates.TemplateResponse(request=request, name="virtual_machines.html", context=page_context(request, "vms"))


@app.get('/maquinas-virtuales/crear',response_class=HTMLResponse)
def vm_creation_page(request: Request):
    return templates.TemplateResponse(request=request,name='vm_create.html',context=page_context(request,'vms'))


@app.get('/api/vm-creation/options')
async def vm_creation_options():
    return await vm_proxy('/v1/vm-creation/options')


@app.post('/api/vm-creation/{operation}')
async def vm_creation_action(operation: str,request: Request):
    if operation not in {'preview','create','browse'}:return JSONResponse({'detail':'Operación inválida'},status_code=400)
    payload=await request.json()
    if not isinstance(payload,dict):return JSONResponse({'detail':'Solicitud inválida'},status_code=400)
    if operation=='create' and request.headers.get('x-shc-action')!='confirm':return JSONResponse({'detail':'Confirmación requerida'},status_code=403)
    return await vm_proxy('/v1/vm-creation/'+operation,payload)


@app.get("/maquinas-virtuales/{domain}", response_class=HTMLResponse)
def vm_detail_page(request: Request, domain: UUID):
    context = page_context(request, "vms")
    context["domain"] = str(domain)
    return templates.TemplateResponse(request=request, name="virtual_machine.html", context=context)


async def vm_proxy(path, payload=None):
    try:
        transport = httpx.AsyncHTTPTransport(uds=SOCKET_PATH)
        token = TOKEN_FILE.read_text().strip()
        async with httpx.AsyncClient(transport=transport, base_url="http://collector", timeout=115) as client:
            response = await client.request("GET" if payload is None else "POST", path, json=payload,
                                            headers={"Authorization": f"Bearer {token}"})
        return JSONResponse(response.json(), status_code=response.status_code)
    except Exception:
        return JSONResponse({"detail": "No se pudo contactar al collector"}, status_code=503)


@app.get("/api/vms")
async def vms():
    return await vm_proxy("/v1/vms")


@app.get('/docker', response_class=HTMLResponse)
def docker_page(request: Request):
    return templates.TemplateResponse(request=request,name='docker.html',context=page_context(request,'docker'))


@app.get('/docker/{container_id}', response_class=HTMLResponse)
def docker_detail_page(request: Request, container_id: str):
    if not re.fullmatch(r'[a-f0-9]{64}',container_id):
        return RedirectResponse('/docker',status_code=303)
    context=page_context(request,'docker')
    context['container_id']=container_id
    return templates.TemplateResponse(request=request,name='docker_container.html',context=context)


@app.get('/api/docker')
async def docker_inventory():
    return await vm_proxy('/v1/docker')


@app.get('/api/journal/metadata')
async def journal_metadata():
    response=await vm_proxy('/v1/journal/metadata')
    response.headers['Cache-Control']='no-store'
    return response


@app.post('/api/journal/query')
async def journal_query(request: Request):
    payload=await request.json()
    if not isinstance(payload,dict):return JSONResponse({'detail':'Consulta inválida'},status_code=400)
    response=await vm_proxy('/v1/journal/query',payload)
    response.headers['Cache-Control']='no-store'
    return response


@app.get('/api/docker/{container_id}')
async def docker_detail(container_id: str):
    if not re.fullmatch(r'[a-f0-9]{64}',container_id): return JSONResponse({'detail':'ID inválido'},status_code=400)
    return await vm_proxy('/v1/docker/'+container_id)


@app.get('/api/docker/{container_id}/logs')
async def docker_logs(container_id: str):
    if not re.fullmatch(r'[a-f0-9]{64}',container_id): return JSONResponse({'detail':'ID inválido'},status_code=400)
    return await vm_proxy('/v1/docker/'+container_id+'/logs')


@app.post('/api/docker/{container_id}')
async def docker_action(container_id: str,request: Request):
    if not re.fullmatch(r'[a-f0-9]{64}',container_id): return JSONResponse({'detail':'ID inválido'},status_code=400)
    if request.headers.get('x-shc-action')!='confirm':return JSONResponse({'detail':'Confirmación requerida'},status_code=403)
    payload=await request.json()
    if not isinstance(payload,dict):return JSONResponse({'detail':'Solicitud inválida'},status_code=400)
    return await vm_proxy('/v1/docker/'+container_id,payload)


@app.get('/actualizaciones', response_class=HTMLResponse)
def updates_page(request: Request):
    return templates.TemplateResponse(request=request, name='updates.html', context=page_context(request, 'updates'))


@app.get('/api/updates')
async def updates_inventory():
    return await vm_proxy('/v1/updates')


@app.get('/api/updates/summary')
async def updates_summary():
    return await vm_proxy('/v1/updates/summary')


@app.post('/api/updates')
async def updates_action(request: Request):
    if request.headers.get('x-shc-action') != 'confirm':
        return JSONResponse({'detail': 'Confirmación requerida'}, status_code=403)
    payload = await request.json()
    if not isinstance(payload, dict) or payload.get('action') not in {'refresh', 'preview', 'apply', 'logs', 'changelog'}:
        return JSONResponse({'detail': 'Acción inválida'}, status_code=400)
    return await vm_proxy('/v1/updates', payload)


@app.get('/api/vm-network-options')
async def vm_network_options():
    return await vm_proxy('/v1/vm-network-options')


@app.get("/api/vms/{domain}")
async def vm_details(domain: UUID):
    return await vm_proxy(f"/v1/vms/{domain}")


@app.post("/api/vms/{domain}")
async def vm_action(domain: UUID, request: Request):
    if request.headers.get("x-shc-action") != "confirm":
        return JSONResponse({"detail": "Confirmación requerida"}, status_code=403)
    payload = await request.json()
    if not isinstance(payload, dict) or payload.get("action") in {"list", "detail", "console", "guest-ports", "guest-updates"}:
        return JSONResponse({"detail": "Acción inválida"}, status_code=400)
    return await vm_proxy(f"/v1/vms/{domain}", payload)


@app.websocket("/ws/vms/{domain}/console")
async def vm_console(websocket: WebSocket, domain: UUID):
    if not auth.session_user(websocket.cookies.get("shc_session")) or websocket.headers.get("origin") != f"https://{websocket.headers.get('host', '')}":
        await websocket.close(code=1008)
        return
    token = TOKEN_FILE.read_text().strip()
    try:
        async with websockets.unix_connect(SOCKET_PATH, uri=f"ws://collector/v1/vms/{domain}/console",
                additional_headers={"Authorization": f"Bearer {token}"}, max_size=1048576) as upstream:
            await websocket.accept()

            async def outbound():
                while True: await upstream.send(await websocket.receive_bytes())

            async def inbound():
                async for chunk in upstream:
                    await websocket.send_bytes(chunk)

            tasks = [asyncio.create_task(outbound()), asyncio.create_task(inbound()), asyncio.create_task(watch_session(websocket))]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks: task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except Exception:
        with suppress(RuntimeError): await websocket.close(code=1011)


@app.get("/api/snapshot")
async def snapshot() -> JSONResponse:
    return await _collector_get("/v1/snapshot")


@app.get("/api/users")
async def users() -> JSONResponse:
    return await _collector_get("/v1/users")


@app.get("/api/server-status")
async def server_status() -> JSONResponse:
    return await _collector_get("/v1/server-status")


@app.post("/api/system/power")
async def power(request: Request) -> JSONResponse:
    if request.headers.get("x-shc-action") != "confirm":
        return JSONResponse({"accepted": False, "reason": "Confirmación requerida"}, status_code=403)
    payload = await request.json()
    if payload.get("action") not in {"reboot", "poweroff"}:
        return JSONResponse({"accepted": False, "reason": "Acción no válida"}, status_code=400)
    return await _collector_post("/v1/system/power", payload)


@app.websocket("/ws/terminal")
async def terminal(websocket: WebSocket):
    if not auth.session_user(websocket.cookies.get("shc_session")):
        await websocket.close(code=1008)
        return
    origin = websocket.headers.get("origin")
    if origin != f"https://{websocket.headers.get('host', '')}":
        await websocket.close(code=1008)
        return
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    try:
        async with websockets.unix_connect(SOCKET_PATH, uri="ws://collector/v1/terminal", additional_headers={"Authorization": f"Bearer {token}"}) as collector:
            await websocket.accept()

            async def browser_to_collector():
                while True:
                    await collector.send(await websocket.receive_text())

            async def collector_to_browser():
                async for data in collector:
                    await websocket.send_text(data)

            tasks = [asyncio.create_task(browser_to_collector()), asyncio.create_task(collector_to_browser()),
                     asyncio.create_task(watch_session(websocket))]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except Exception:
        with suppress(RuntimeError):
            await websocket.close(code=1011)


@app.get('/archivos', response_class=HTMLResponse)
def files_page(request: Request):
    return templates.TemplateResponse(request=request, name='files.html', context=page_context(request, 'files'))


@app.post('/api/files')
async def files(request: Request):
    if request.headers.get('X-SHC-Action') != 'confirm':
        return JSONResponse({'detail': 'Origen de la acción inválido'}, status_code=403)
    payload = await request.json()
    if not isinstance(payload, dict):
        return JSONResponse({'detail': 'Solicitud inválida'}, status_code=400)
    response = await vm_proxy('/v1/files', payload)
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.get("/api/vms/{domain}/guest-ports")
async def vm_guest_ports(domain: UUID):
    return await vm_proxy(f"/v1/vms/{domain}/guest-ports")

@app.get("/api/web-sessions")
def web_sessions():
    return JSONResponse({"sessions": auth.active_sessions()}, headers={"Cache-Control": "no-store"})


@app.get('/servicios', response_class=HTMLResponse)
@app.get('/almacenamiento', response_class=HTMLResponse)
@app.get('/aplicaciones', response_class=HTMLResponse)
def catalog_page(request: Request):
    section, title = {
        '/servicios': ('services', 'Servicios'),
        '/almacenamiento': ('storage', 'Almacenamiento'),
        '/aplicaciones': ('applications', 'Aplicaciones'),
    }[request.url.path]
    return templates.TemplateResponse(request=request, name='catalog.html',
                                      context={**page_context(request, section), 'catalog_title': title})


@app.get('/api/catalog/{section}')
async def catalog(section: str):
    if section not in {'services', 'storage', 'applications'}:
        return JSONResponse({}, status_code=404)
    response = await vm_proxy('/v1/catalog/' + section)
    response.headers['Cache-Control'] = 'no-store'
    return response

@app.get('/api/vms/{domain}/updates')
async def vm_updates_inventory(domain: UUID):
    response = await vm_proxy(f'/v1/vms/{domain}/updates', {'operation': 'inventory'})
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.post('/api/vms/{domain}/updates')
async def vm_updates_action(domain: UUID, request: Request):
    if request.headers.get('x-shc-action') != 'confirm':
        return JSONResponse({'detail': 'Confirmación requerida'}, status_code=403)
    payload = await request.json()
    if not isinstance(payload, dict) or payload.get('action') not in {'refresh', 'preview', 'apply', 'logs', 'changelog'}:
        return JSONResponse({'detail': 'Solicitud inválida'}, status_code=400)
    return await vm_proxy(f'/v1/vms/{domain}/updates', {**payload, 'operation': payload['action']})
