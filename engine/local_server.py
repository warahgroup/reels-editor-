"""Runs the engine on this computer for tests and development.  python local_server.py"""
import os
import threading

import uvicorn
from fastapi import FastAPI, Header, HTTPException

from sabha.app_client import Job
from sabha.compute import Local
from sabha.pipeline import run_job

SECRET = os.environ.get("ENGINE_SECRET", "dev-secret")
app = FastAPI()


@app.post("/")
def start(body: dict, x_engine_secret: str = Header("")):
    if x_engine_secret != SECRET:
        raise HTTPException(401)

    def go():
        print("run", body["job_id"], flush=True)
        print("end", run_job(Job(body["base_url"], SECRET, body["job_id"], body["run_id"]), Local()), flush=True)
    threading.Thread(target=go, daemon=True).start()
    return {"ok": True}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8900)), log_level="warning")
