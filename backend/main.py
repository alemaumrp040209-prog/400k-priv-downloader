import os, re, uuid, time, threading, socket, ipaddress
from pathlib import Path
from urllib.parse import urlparse
from typing import Optional

from fastapi import FastAPI, HTTPException, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
import yt_dlp

APP_NAME = "400K Priv Downloader API"
DOWNLOAD_ROOT = Path(os.getenv("DOWNLOAD_DIR", "/tmp/400k-downloads"))
DOWNLOAD_ROOT.mkdir(parents=True, exist_ok=True)
MAX_FILE_BYTES = int(os.getenv("MAX_FILE_BYTES", str(500 * 1024 * 1024)))
MAX_ACTIVE_JOBS = int(os.getenv("MAX_ACTIVE_JOBS", "2"))
JOB_TTL_SECONDS = 2 * 60 * 60
ALLOWED_HOSTS = {
    "youtube.com", "youtu.be", "youtube-nocookie.com", "googlevideo.com",
    "tiktok.com", "instagram.com", "facebook.com", "fb.watch",
    "vimeo.com", "dailymotion.com", "twitch.tv", "reddit.com",
    "x.com", "twitter.com"
}

app = FastAPI(title=APP_NAME, version="1.0.0")
origins = [x.strip() for x in os.getenv("ALLOWED_ORIGINS", "*").split(",") if x.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

jobs = {}
lock = threading.RLock()
active = 0

class UrlRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)

class DownloadRequest(UrlRequest):
    quality: str = Field(default="best", pattern="^(best|1080|720|480|360)$")
    format: str = Field(default="video_mp4", pattern="^(video_mp4|video_original|audio_mp3)$")


def validate_url(raw: str) -> str:
    try:
        parsed = urlparse(raw.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError()
        host = parsed.hostname.lower().rstrip(".")
        if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
            raise ValueError()
        # Permit only known public media providers; this also reduces SSRF exposure.
        if not any(host == d or host.endswith("." + d) for d in ALLOWED_HOSTS):
            raise HTTPException(400, "Este domínio ainda não é compatível com o downloader.")
        try:
            ip = ipaddress.ip_address(host)
            if not ip.is_global:
                raise ValueError()
        except ValueError:
            # Resolve host and reject private/reserved destinations.
            try:
                for result in socket.getaddrinfo(host, None):
                    addr = ipaddress.ip_address(result[4][0])
                    if not addr.is_global:
                        raise ValueError()
            except socket.gaierror:
                pass
        return raw.strip()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "Informe um link público válido de uma plataforma compatível.")


def base_ydl_opts():
    return {
        "quiet": True, "no_warnings": True, "noplaylist": True,
        "socket_timeout": 20, "retries": 2, "fragment_retries": 2,
        "max_filesize": MAX_FILE_BYTES, "restrictfilenames": True,
        "js_runtimes": {"node": {}},
    }


def cleanup_old_jobs():
    now = time.time()
    with lock:
        for jid, job in list(jobs.items()):
            if now - job.get("created", now) > JOB_TTL_SECONDS and job.get("status") in ("finished", "error"):
                folder = DOWNLOAD_ROOT / jid
                if folder.exists():
                    for f in folder.glob("*"):
                        try: f.unlink()
                        except OSError: pass
                    try: folder.rmdir()
                    except OSError: pass
                jobs.pop(jid, None)


@app.get("/api/health")
def health():
    import shutil
    return {"ok": True, "service": APP_NAME, "engine": "yt-dlp",
            "yt_dlp_version": yt_dlp.version.__version__,
            "ffmpeg_available": shutil.which("ffmpeg") is not None,
            "node_available": shutil.which("node") is not None,
            "active_jobs": active}


@app.post("/api/info")
def get_info(payload: UrlRequest):
    url = validate_url(payload.url)
    opts = base_ydl_opts()
    opts["skip_download"] = True
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info:
            raise RuntimeError("Não foi possível obter informações deste link.")
        heights = sorted({f.get("height") for f in info.get("formats", []) if f.get("height")}, reverse=True)
        return {"title": info.get("title") or "Conteúdo sem título", "thumbnail": info.get("thumbnail"),
                "duration": info.get("duration"), "uploader": info.get("uploader") or info.get("channel"),
                "qualities": heights[:12], "extractor": info.get("extractor_key")}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, f"Não foi possível ler este conteúdo: {str(exc)[:300]}")


def run_download(job_id: str, url: str, quality: str, output_format: str):
    global active
    folder = DOWNLOAD_ROOT / job_id
    folder.mkdir(parents=True, exist_ok=True)
    def progress_hook(data):
        with lock:
            job = jobs.get(job_id)
            if not job: return
            if data.get("status") == "downloading":
                job["status"] = "downloading"
                job["stage"] = "Baixando mídia"
                total = data.get("total_bytes") or data.get("total_bytes_estimate")
                done = data.get("downloaded_bytes", 0)
                job["progress"] = round(min(99, done * 100 / total), 1) if total else None
                job["downloaded_bytes"] = done
                job["total_bytes"] = total
                job["speed"] = data.get("speed")
                job["eta"] = data.get("eta")
            elif data.get("status") == "finished":
                job["progress"] = 99
                job["stage"] = "Finalizando arquivo"
    opts = base_ydl_opts()
    opts.update({"outtmpl": str(folder / "%(title).80s-%(id)s.%(ext)s"), "progress_hooks": [progress_hook]})
    if quality == "best": limit = None
    else: limit = int(quality)
    if output_format == "audio_mp3":
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
    elif output_format == "video_original":
        opts["format"] = (f"bv*[height<={limit}]+ba/b[height<={limit}]" if limit else "bv*+ba/b")
    else:
        opts["format"] = (f"bv*[height<={limit}][ext=mp4]+ba[ext=m4a]/b[height<={limit}][ext=mp4]/b" if limit else "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b")
        opts["merge_output_format"] = "mp4"
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        files = [p for p in folder.iterdir() if p.is_file() and not p.name.endswith((".part", ".ytdl"))]
        if not files:
            raise RuntimeError("O mecanismo terminou sem gerar um arquivo.")
        result = max(files, key=lambda p: p.stat().st_size)
        if result.stat().st_size > MAX_FILE_BYTES:
            result.unlink(missing_ok=True)
            raise RuntimeError("O arquivo ultrapassou o limite permitido de tamanho.")
        with lock:
            jobs[job_id].update({"status": "finished", "progress": 100, "stage": "Concluído",
                                 "filename": result.name, "file_path": str(result), "size": result.stat().st_size})
    except Exception as exc:
        with lock:
            if job_id in jobs:
                jobs[job_id].update({"status": "error", "stage": "Falha", "error": str(exc)[:500]})
    finally:
        with lock:
            active = max(0, active - 1)


@app.post("/api/download", status_code=202)
def start_download(payload: DownloadRequest, background: BackgroundTasks, request: Request):
    global active
    cleanup_old_jobs()
    url = validate_url(payload.url)
    with lock:
        if active >= MAX_ACTIVE_JOBS:
            raise HTTPException(429, "O servidor está ocupado. Tente novamente em instantes.")
        job_id = uuid.uuid4().hex
        jobs[job_id] = {"id": job_id, "status": "queued", "progress": 0, "stage": "Na fila", "created": time.time(),
                        "url": url, "quality": payload.quality, "format": payload.format}
        active += 1
    background.add_task(run_download, job_id, url, payload.quality, payload.format)
    return {"id": job_id, "status": "queued"}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    with lock:
        job = jobs.get(job_id)
        if not job: raise HTTPException(404, "Download não encontrado ou expirado.")
        return {k: v for k, v in job.items() if k not in ("file_path", "url", "created")}


@app.get("/api/jobs/{job_id}/file")
def get_file(job_id: str):
    with lock:
        job = jobs.get(job_id)
        if not job or job.get("status") != "finished": raise HTTPException(404, "Arquivo ainda não está pronto.")
        path = Path(job["file_path"])
        filename = job["filename"]
    if not path.exists(): raise HTTPException(410, "O arquivo temporário expirou. Faça o download novamente.")
    return FileResponse(path, filename=filename, media_type="application/octet-stream")
