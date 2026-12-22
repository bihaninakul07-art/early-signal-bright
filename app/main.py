"""FastAPI backend: serves the website and the model endpoints."""
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Literal

import joblib
import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request as HttpRequest, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from features import COURSES, LABELS, STAGES, add_derived  # noqa: E402

BUNDLE = joblib.load(ROOT / "artifacts" / "models.joblib")
REPORT = json.loads((ROOT / "artifacts" / "report.json").read_text())
STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Early Signal", description="Student dropout risk")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


# A single demo account. Set DEMO_USER, DEMO_PASSWORD and SECRET_KEY in the host's settings to change them.
USER = os.getenv("DEMO_USER", "demo")
PASSWORD = os.getenv("DEMO_PASSWORD", "signal123")
SECRET = os.getenv("SECRET_KEY") or secrets.token_hex(32)  # random key: a restart signs everyone out
COOKIE, LIFETIME = "session", 8 * 3600


def sign(expires: str) -> str:
    return hmac.new(SECRET.encode(), f"{USER}:{expires}".encode(), hashlib.sha256).hexdigest()


def logged_in(request: HttpRequest) -> bool:
    expires, _, signature = request.cookies.get(COOKIE, "").partition(".")
    if not expires.isdigit() or int(expires) < time.time():
        return False
    return hmac.compare_digest(signature.encode(), sign(expires).encode())


def require_login(request: HttpRequest):
    if not logged_in(request):
        raise HTTPException(401, "Please sign in.")


class Credentials(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)


@app.get("/login")
def login_page():
    return FileResponse(STATIC / "login.html")


@app.get("/api/demo")
def demo():
    """Show the demo account on the login page only while the default password is in use."""
    return {"username": USER, "password": PASSWORD} if "DEMO_PASSWORD" not in os.environ else {}


@app.post("/api/login")
def login(body: Credentials, request: HttpRequest, response: Response):
    ok_user = hmac.compare_digest(body.username.encode(), USER.encode())
    ok_password = hmac.compare_digest(body.password.encode(), PASSWORD.encode())
    if not (ok_user and ok_password):
        time.sleep(0.5)  # slows down guessing a little
        raise HTTPException(401, "Wrong username or password.")
    expires = str(int(time.time()) + LIFETIME)
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(COOKIE, f"{expires}.{sign(expires)}", max_age=LIFETIME,
                        httponly=True, samesite="lax", secure=https)
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


class Student(BaseModel):
    course: int = Field(ge=1, le=17)
    age: int = Field(ge=17, le=70)
    application_order: int = Field(ge=0, le=9)
    daytime: int = Field(ge=0, le=1)
    scholarship: int = Field(ge=0, le=1)
    displaced: int = Field(ge=0, le=1)
    fees_paid: int = Field(1, ge=0, le=1)
    debtor: int = Field(0, ge=0, le=1)
    enrolled: int = Field(0, ge=0, le=30)
    evaluations: int = Field(0, ge=0, le=50)
    approved: int = Field(0, ge=0, le=30)
    grade: float = Field(0, ge=0, le=20)


class Request(BaseModel):
    stage: Literal["admission", "semester1"]
    student: Student

    @model_validator(mode="after")
    def check_units(self):
        if self.stage == "semester1" and self.student.approved > self.student.enrolled:
            raise ValueError("Units passed cannot be more than units enrolled.")
        return self


def risk(stage, frame, name=None):
    b = BUNDLE[stage]
    return b["models"][name or b["winner"]].predict_proba(frame[b["columns"]])[:, 1]


@app.get("/")
def home(request: HttpRequest):
    if not logged_in(request):
        return RedirectResponse("/login", status_code=303)
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "winners": {s: b["winner"] for s, b in BUNDLE.items()}}


@app.get("/api/report", dependencies=[Depends(require_login)])
def report():
    return {**REPORT, "courses": COURSES, "labels": LABELS, "stage_features": STAGES}


@app.post("/api/predict", dependencies=[Depends(require_login)])
def predict(req: Request):
    stage, b = req.stage, BUNDLE[req.stage]
    frame = add_derived(pd.DataFrame([req.student.model_dump()]))
    base = float(risk(stage, frame)[0])

    # "What moves this score": swap one input at a time for a typical student's value.
    effects = []
    for col in b["columns"]:
        if col == "pass_rate":
            continue
        other = frame.copy()
        other[col] = REPORT["defaults"][col]
        if stage == "semester1" and col in ("approved", "enrolled"):
            if other["approved"].iloc[0] > other["enrolled"].iloc[0]:
                continue
            other = add_derived(other)
        change = base - float(risk(stage, other)[0])
        if abs(change) >= 0.01:
            effects.append({"label": LABELS[col], "change": change})
    effects.sort(key=lambda e: -abs(e["change"]))

    return {
        "stage": stage, "winner": b["winner"], "risk": base, "threshold": b["threshold"],
        "flag": base >= b["threshold"],
        "models": {n: float(risk(stage, frame, n)[0]) for n in b["models"]},
        "effects": effects[:4],
    }


@app.get("/api/samples/{sample_id}", dependencies=[Depends(require_login)])
def sample(sample_id: int, stage: Literal["admission", "semester1"] = "semester1"):
    row = next((s for s in REPORT["samples"] if s["id"] == sample_id), None)
    if row is None:
        raise HTTPException(404, "No held-out student with that id.")
    p = float(risk(stage, pd.DataFrame([row]))[0])
    return {"risk": p, "flag": p >= BUNDLE[stage]["threshold"], "actual": row["actual"]}
