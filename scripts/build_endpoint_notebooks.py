#!/usr/bin/env python3
# ruff: noqa: E501
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from pprint import pformat
from textwrap import dedent


@dataclass(frozen=True)
class Endpoint:
    name: str
    method: str
    path: str
    purpose: str
    params: dict[str, object]
    body: dict[str, object] | None = None


@dataclass(frozen=True)
class NotebookSpec:
    filename: str
    title: str
    slug: str
    docs: tuple[str, ...]
    endpoints: tuple[Endpoint, ...]
    samples: dict[str, object]
    focus: str
    analysis_code: str
    exercises: tuple[str, ...]
    warnings: tuple[str, ...] = ()


ENDPOINT_LABELS = {
    "create_token": "Create Token",
    "check_token": "Check Token",
    "tick": "Tick",
    "snapshot": "Snapshot",
    "quotes": "Quotes",
    "footprint": "Footprint",
    "historical_bars_batch": "Historical Bars",
    "historical_bars_single": "Historical Bars (single symbol)",
    "gainers_losers": "Gainers & Losers",
    "top_active": "Top Active",
    "company_profile": "Company Profile",
    "analyst_target_price": "Analyst Target Price",
    "analyst_rating": "Analyst Rating",
    "get_watchlist": "Get Watchlist",
    "get_watchlist_instruments": "Get Watchlist Instruments",
    "account_list": "Account List",
    "account_balance": "Account Balance",
    "account_positions": "Account Positions",
    "order_history": "Order History",
    "open_order": "Open Order",
    "order_detail": "Order Detail",
    "order_preview": "Order Preview",
}

VISUAL_ASSETS = {
    "cover": ("3 ขั้นตอนเริ่มต้นใช้ Webull Open API", "../docs/assets/webull-openapi-quickstart/01-cover.png"),
    "overview": ("ทำความเข้าใจกับ Webull OpenAPI", "../docs/assets/webull-openapi-quickstart/02-api-overview.png"),
    "app_key": ("วิธีขอ App Key และ App Secret", "../docs/assets/webull-openapi-quickstart/03-app-key-secret.png"),
    "market_data": ("วิธี Claim ข้อมูล Market Data LV1", "../docs/assets/webull-openapi-quickstart/04-claim-market-data.png"),
    "access_token": ("วิธีขอ Access Token", "../docs/assets/webull-openapi-quickstart/05-access-token.png"),
    "examples": ("ตัวอย่างการใช้งาน API", "../docs/assets/webull-openapi-quickstart/06-api-examples.png"),
}

SPEC_VISUAL_KEYS = {
    "00-auth-token": ("cover", "app_key", "access_token"),
    "01-stock-market-data": ("overview", "market_data", "examples"),
    "02-screener-fundamentals": ("overview", "market_data", "examples"),
    "03-watchlist-readonly": ("overview", "examples"),
    "04-account-assets-order-query": ("overview", "access_token", "examples"),
    "05-order-preview-guardrails": ("overview", "access_token", "examples"),
    "06-option-market-data": ("overview", "market_data", "examples"),
}


def endpoint_label(endpoint: Endpoint) -> str:
    return ENDPOINT_LABELS.get(endpoint.name, endpoint.name.replace("_", " ").title())


def visual_markdown(slug: str) -> str:
    lines = [
        "## Visual Quick Start",
        "",
        "ดูรูปภาพรวมก่อน แล้วค่อย run cell ด้านล่างทีละช่อง.",
        "",
    ]
    for key in SPEC_VISUAL_KEYS.get(slug, ("cover", "overview")):
        alt_text, path = VISUAL_ASSETS[key]
        lines.append(f"![{alt_text}]({path})")
        lines.append("")
    return "\n".join(lines).strip()


def markdown_cell(source: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": dedent(source).strip() + "\n"}


def code_cell(source: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": dedent(source).strip() + "\n",
    }


COMMON_SETUP_CODE = r"""
import base64
import hashlib
import hmac
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

try:
    NOTEBOOK_DISPLAY = display
except NameError:
    def display(value: object) -> None:
        print(value)
else:
    display = NOTEBOOK_DISPLAY

BASE_URL = "https://api.webull.co.th"
HOST = "api.webull.co.th"
REGION = "th"
LIVE_MODE = os.getenv("WEBULL_TUTORIAL_LIVE", "0") == "1"
OUTPUT_ROOT = Path(os.getenv("WEBULL_TUTORIAL_OUTPUT_DIR", "outputs/webull-th-endpoints"))
OUTPUT_DIR = OUTPUT_ROOT / NOTEBOOK_SLUG
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def read_env_file(path: str | Path) -> dict[str, str]:
    env_path = Path(path)
    if not env_path.exists():
        return {}
    values: dict[str, str] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def env_value(key: str, file_values: dict[str, str], default: str = "") -> str:
    return os.getenv(key, file_values.get(key, default)).strip()


def redact(value: object, keep: int = 4) -> str:
    text = str(value or "")
    if not text:
        return "<missing>"
    if len(text) <= keep * 2:
        return "*" * len(text)
    return f"{text[:keep]}...{text[-keep:]}"


def redact_nested(value: object) -> object:
    sensitive = {"account_id", "accountId", "account_number", "accountNumber", "token"}
    if isinstance(value, dict):
        return {
            key: redact(val, keep=3) if key in sensitive else redact_nested(val)
            for key, val in value.items()
        }
    if isinstance(value, list):
        return [redact_nested(item) for item in value]
    return value


def save_json(name: str, payload: object) -> Path:
    path = OUTPUT_DIR / f"{name}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def save_records_csv(name: str, payload: object) -> pd.DataFrame:
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict):
        records = payload.get("data", payload)
    else:
        records = []
    if isinstance(records, dict):
        records = [records]
    frame = pd.DataFrame(records)
    if not frame.empty:
        frame.to_csv(OUTPUT_DIR / f"{name}.csv", index=False)
    return frame


env_file = Path(".env.webull-th") if Path(".env.webull-th").exists() else Path(".env")
file_values = read_env_file(env_file)

APP_KEY = env_value("WEBULL_APP_KEY", file_values)
APP_SECRET = env_value("WEBULL_APP_SECRET", file_values)
ACCESS_TOKEN = env_value("WEBULL_ACCESS_TOKEN", file_values)
ACCOUNT_ID = env_value("WEBULL_ACCOUNT_ID", file_values)

if LIVE_MODE and (not APP_KEY or not APP_SECRET):
    raise RuntimeError("Live mode requires WEBULL_APP_KEY and WEBULL_APP_SECRET")

print(
    {
        "live_mode": LIVE_MODE,
        "base_url": BASE_URL,
        "env_file": str(env_file),
        "app_key": redact(APP_KEY),
        "secret_present": bool(APP_SECRET),
        "token_present": bool(ACCESS_TOKEN),
        "account_id": redact(ACCOUNT_ID),
        "output_dir": str(OUTPUT_DIR),
    }
)
"""


REQUEST_HELPER_CODE = r"""
def build_signature_headers(
    *,
    path: str,
    query_params: dict[str, object],
    body: dict[str, object] | None = None,
    algorithm: str = "HMAC-SHA256",
) -> dict[str, str]:
    timestamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    nonce = str(uuid.uuid4())
    body_str = json.dumps(body, separators=(",", ":"), ensure_ascii=False) if body else ""

    sign_params = {key: str(value) for key, value in query_params.items() if value is not None}
    sign_params.update(
        {
            "host": HOST,
            "x-app-key": APP_KEY,
            "x-signature-algorithm": algorithm,
            "x-signature-nonce": nonce,
            "x-signature-version": "1.0",
            "x-timestamp": timestamp,
        }
    )

    sorted_params = "&".join(f"{key}={value}" for key, value in sorted(sign_params.items()))
    string_to_sign = f"{path}&{sorted_params}"
    if body_str:
        body_md5 = hashlib.md5(body_str.encode()).hexdigest().upper()
        string_to_sign = f"{string_to_sign}&{body_md5}"

    encoded_string = quote(string_to_sign, safe="")
    digest = hashlib.sha256 if algorithm == "HMAC-SHA256" else hashlib.sha1
    signature = base64.b64encode(
        hmac.new((APP_SECRET + "&").encode(), encoded_string.encode(), digest).digest()
    ).decode()

    headers = {
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/json",
        "x-version": "v2",
        "x-app-key": APP_KEY,
        "x-timestamp": timestamp,
        "x-signature-version": "1.0",
        "x-signature-algorithm": algorithm,
        "x-signature-nonce": nonce,
        "x-signature": signature,
        "x-webull-client-source": "sdk",
    }
    if ACCESS_TOKEN:
        headers["x-access-token"] = ACCESS_TOKEN
    return headers


def call_endpoint(
    endpoint: dict[str, object],
    *,
    sample: object,
    query_params: dict[str, object] | None = None,
    body: dict[str, object] | None = None,
) -> object:
    if not LIVE_MODE:
        return sample

    query = {key: value for key, value in (query_params or {}).items() if value is not None}
    request_body = body or None
    path = str(endpoint["path"])
    headers = build_signature_headers(path=path, query_params=query, body=request_body)
    method = str(endpoint["method"]).upper()
    response = requests.request(
        method,
        f"{BASE_URL}{path}",
        headers=headers,
        params=query,
        json=request_body,
        timeout=30,
    )
    try:
        payload = response.json()
    except ValueError:
        payload = {"raw_text": response.text}
    if response.status_code >= 400:
        raise RuntimeError({"status_code": response.status_code, "payload": payload})
    return payload


print("request helpers ready")
"""


def endpoint_table_code(spec: NotebookSpec) -> str:
    rows = [
        {
            "name": endpoint.name,
            "label": endpoint_label(endpoint),
            "method": endpoint.method,
            "path": endpoint.path,
            "purpose": endpoint.purpose,
            "params": endpoint.params,
            "body": endpoint.body,
        }
        for endpoint in spec.endpoints
    ]
    return f"""
NOTEBOOK_SLUG = {json.dumps(spec.slug)}
ENDPOINTS = {pformat(rows, sort_dicts=False)}
"""


def samples_code(spec: NotebookSpec) -> str:
    return f"SAMPLE_RESPONSES = {pformat(spec.samples, sort_dicts=False)}\n"


def run_endpoints_code(spec: NotebookSpec) -> str:
    return """
def resolve_endpoint_value(value: object) -> object:
    if value == "from_env_or_sample":
        return ACCOUNT_ID or "offline-account-001"
    if value == "from_env":
        return APP_KEY or "offline-app-key"
    if isinstance(value, dict):
        return {key: resolve_endpoint_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_endpoint_value(item) for item in value]
    return value


results = {}
saved_paths = {}

for endpoint in ENDPOINTS:
    name = endpoint["name"]
    query_params = resolve_endpoint_value(endpoint.get("params") or {})
    body = resolve_endpoint_value(endpoint.get("body"))
    payload = call_endpoint(
        endpoint,
        sample=SAMPLE_RESPONSES[name],
        query_params=query_params,
        body=body,
    )
    clean_payload = redact_nested(payload)
    results[name] = clean_payload
    saved_paths[name] = str(save_json(name, clean_payload))

print({"endpoints": list(results), "saved_paths": saved_paths})
"""


def notebook_intro(spec: NotebookSpec) -> str:
    docs = "\n".join(f"- {url}" for url in spec.docs)
    endpoints = "\n".join(
        f"- `{endpoint.method} {endpoint.path}` - {endpoint_label(endpoint)}"
        for endpoint in spec.endpoints
    )
    return "\n".join(
        [
            f"# {spec.title}",
            "",
            visual_markdown(spec.slug),
            "",
            "Learning goals:",
            "- รู้ว่า endpoint ในหมวดนี้ใช้ทำอะไร",
            "- เริ่มจาก offline sample response ก่อนใช้ credential จริง",
            "- บันทึก raw JSON ทุก endpoint เพื่อกลับมาตรวจ response ได้",
            "- แปลง response เป็น DataFrame หรือกราฟเมื่อเหมาะสม",
            "",
            "Official sources:",
            docs,
            "",
            "Endpoints covered:",
            endpoints,
        ]
    )


def build_notebook(spec: NotebookSpec) -> dict:
    warning_text = "\n".join(f"- {item}" for item in spec.warnings) or "- No write calls in this notebook."
    exercises = "\n".join(f"{index}. {item}" for index, item in enumerate(spec.exercises, start=1))
    cells = [
        markdown_cell(notebook_intro(spec)),
        markdown_cell(
            """
            ## Safety Defaults

            ค่า default คือ offline mode (`WEBULL_TUTORIAL_LIVE=0`) จึง run ได้โดยไม่ต้องมี credential.
            ถ้าจะยิง API จริง ให้ตั้งค่า `.env.webull-th` หรือ `.env` แล้วเปิด `WEBULL_TUTORIAL_LIVE=1`.

            ### โค้ดช่องถัดไปทำอะไร

            - กำหนดชื่อ notebook เพื่อใช้ตั้งชื่อโฟลเดอร์ output
            - สร้างรายการ endpoint ที่ notebook นี้จะเรียก เช่น method, path, parameter และ body
            - ยังไม่ยิง API จริง เป็นแค่การเตรียมแผนที่ endpoint ให้ cell ถัด ๆ ไปใช้ร่วมกัน
            """
        ),
        code_cell(endpoint_table_code(spec)),
        markdown_cell(
            """
            ### โค้ดช่องถัดไปทำอะไร

            - import library ที่ใช้กับ API, JSON, DataFrame และไฟล์ output
            - ตั้งค่า `BASE_URL`, host ไทย, live/offline mode และโฟลเดอร์ output
            - อ่านค่า credential จาก `.env.webull-th` หรือ `.env` แต่ไม่พิมพ์ secret ออกมาตรง ๆ
            - สร้าง helper สำหรับ redact ข้อมูลส่วนตัว, save JSON และ export CSV
            """
        ),
        code_cell(COMMON_SETUP_CODE),
        markdown_cell(
            f"""
            ## Endpoint Map

            หมวดนี้โฟกัส: {spec.focus}

            ### โค้ดช่องถัดไปทำอะไร

            - แสดง endpoint ทั้งหมดใน notebook นี้เป็นตารางอ่านง่าย
            - ใช้ตรวจเร็ว ๆ ว่าแต่ละ endpoint เป็น `GET` หรือ `POST`
            - ช่วยให้เห็น path จริงก่อนเริ่มเรียก API หรืออ่าน sample response
            """
        ),
        code_cell(
            """
            pd.DataFrame(
                [
                    {
                        "name": endpoint["name"],
                        "method": endpoint["method"],
                        "path": endpoint["path"],
                        "purpose": endpoint["purpose"],
                    }
                    for endpoint in ENDPOINTS
                ]
            )
            """
        ),
        markdown_cell(
            """
            ## Offline Samples

            Cell ถัดไปคือ sample response สำหรับโหมด offline. โครงสร้างนี้ใช้เพื่อสอนการอ่าน JSON,
            ไม่ใช่ข้อมูลตลาดแบบ real-time.

            ### โค้ดช่องถัดไปทำอะไร

            - สร้างตัวแปร `SAMPLE_RESPONSES` เป็นข้อมูลจำลองสำหรับทุก endpoint
            - ทำให้ run notebook ได้ทันที แม้ยังไม่มี App Key, App Secret หรือ token
            - ใช้ฝึกอ่านโครงสร้าง JSON ก่อนค่อยเปิด live mode
            """
        ),
        code_cell(samples_code(spec)),
        markdown_cell(
            """
            ## Request Helper

            Helper นี้สร้าง signed request สำหรับ live mode ด้วย `HMAC-SHA256`.
            ใน offline mode จะคืน sample response ทันที.

            ### โค้ดช่องถัดไปทำอะไร

            - สร้าง header ที่ Webull ต้องใช้ เช่น `x-app-key`, timestamp, nonce และ signature
            - รวม query/body ให้เป็น request ที่ส่งด้วย `requests.request`
            - ถ้าอยู่ offline mode จะไม่ยิง internet และคืน sample response แทน
            - ถ้า live API error จะ raise error พร้อม status code และ payload เพื่อ debug
            """
        ),
        code_cell(REQUEST_HELPER_CODE),
        markdown_cell(
            """
            ## Run Endpoints

            ทุก response จะถูก redacted แล้ว save เป็น JSON ใน `OUTPUT_DIR`.

            ### โค้ดช่องถัดไปทำอะไร

            - วนเรียก endpoint ทุกตัวใน `ENDPOINTS`
            - แทน placeholder เช่น account id ด้วยค่าจาก env หรือ sample
            - redact token/account id ก่อนเก็บใน `results`
            - save raw JSON แยกเป็นไฟล์เพื่อให้เปิดดูย้อนหลังหรือแคปหน้าจอได้
            """
        ),
        code_cell(run_endpoints_code(spec)),
        markdown_cell(
            """
            ## Inspect and Export

            ### โค้ดช่องถัดไปทำอะไร

            - นำผลลัพธ์จาก `results` มาแปลงเป็นตาราง, CSV หรือกราฟตามชนิด endpoint
            - ช่วยให้คนทั่วไปอ่าน response ได้ง่ายกว่า raw JSON
            - output สำคัญจะถูกเก็บไว้ใน `OUTPUT_DIR` เพื่อกลับมาเปิดดูได้ภายหลัง
            """
        ),
        code_cell(spec.analysis_code),
        markdown_cell(
            f"""
            ## Guardrails and Non-Goals

            {warning_text}
            """
        ),
        markdown_cell(
            f"""
            ## Exercises

            {exercises}
            """
        ),
    ]

    for index, cell in enumerate(cells):
        cell["id"] = f"{spec.slug}-{index:02d}"

    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {
                "name": "python",
                "pygments_lexer": "ipython3",
            },
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


OPTION_MARKET_DATA_FILENAME = "06_option_market_data.ipynb"
OPTION_MARKET_DATA_SLUG = "06-option-market-data"


def build_option_market_data_notebook() -> dict:
    """Build the SDK-first tutorial for the three read-only option endpoints.

    The option reference pages and the Thai signature guide currently disagree
    about the signature algorithm.  The official SDK keeps that implementation
    detail in one place, so this notebook intentionally does not recreate the
    generic raw-HTTP helper used by the earlier endpoint notebooks.
    """

    option_visual_markdown = visual_markdown(OPTION_MARKET_DATA_SLUG).replace(
        "\n", "\n            "
    )
    cells = [
        markdown_cell(
            f"""
            # Webull Thailand Endpoint Tutorial: Option Market Data

            Tutorial นี้สอนการอ่านข้อมูล US options แบบ read-only ผ่าน official
            Webull Python SDK: tick, snapshot และ historical bars. ไม่มี cell ใด
            ส่ง, แก้ไข หรือยกเลิกคำสั่งซื้อขาย.

            {option_visual_markdown}

            ## Audience and prerequisites

            เหมาะกับผู้ที่เคยเปิด `00_auth_token.ipynb` และเข้าใจการเก็บค่าใน
            `.env` แล้ว. ควรมี Python environment ของ repo นี้, Webull App Key /
            App Secret ของตนเอง และ OpenAPI market-data entitlement ก่อนเปิด live
            mode.

            ## Learning goals

            - เรียก Option Tick, Option Snapshot และ Option Historical Bars อย่างปลอดภัย
            - เข้าใจความต่างระหว่าง option symbol เดี่ยวกับรายการ symbols สูงสุด 20 ตัว
            - แปลง response เป็นตารางสำหรับตรวจ tick, Greeks, implied volatility และ bars
            - แยกปัญหา credential, entitlement, symbol ที่หมดอายุ และ rate limit ออกจากกัน

            ## วิธีเรียนแบบ Step by Step

            0. ติดตั้ง environment และเปิด notebook โดยคง offline mode ไว้ก่อน
            1. ตั้งค่า UAT/live mode และเลือก option contract ที่จะใช้
            2. แยกความต่างของ `OPTION_SYMBOL` กับ `OPTION_SYMBOLS`
            3. เปรียบเทียบ Tick, Snapshot และ Historical Bars จาก endpoint map
            4. ดู sample response ที่รันได้โดยไม่มี credential
            5. ให้ official SDK จัดการ token และ signature
            6. ดึงและแปลง Snapshot ทีละขั้น
            7. ดึงและแปลง Tick ทีละขั้น
            8. ดึงและแปลง Historical Bars ทีละขั้น
            9. ตรวจไฟล์ JSON/CSV ที่ export แล้ว
            10. ทำ exercise คำนวณ bid-ask spread อย่างมี guard
            11. แก้ปัญหา entitlement, symbol และ rate limit ก่อนใช้ live ต่อ

            ## Step 0 — เตรียมเครื่องและเปิด notebook

            ทำครั้งเดียวใน terminal ของ repo:

            ```bash
            python -m venv .venv
            source .venv/bin/activate
            python -m pip install -e ".[dev]"
            jupyter lab
            ```

            เปิด notebook นี้แล้วเลือก **Run All** ใน offline mode ก่อน. เมื่อทุก step
            ทำงานแล้วจึงค่อยตั้ง `WEBULL_TUTORIAL_LIVE=1` และใช้ option contract ที่ยัง
            active พร้อม market-data entitlement ของตนเอง.

            เมื่อต้องการเปิด live mode ให้เก็บ App Key/App Secret ใน `.env.webull-th` หรือ
            `.env` ที่ไม่ commit แล้วเปิด Jupyter จาก terminal เดิม เช่น:

            ```bash
            export WEBULL_TUTORIAL_LIVE=1
            export WEBULL_OPTION_SYMBOL="YOUR_ACTIVE_OPTION_SYMBOL"
            jupyter lab
            ```

            ถ้าจะดึง Snapshot/Bars หลายตัว ให้เพิ่ม `WEBULL_OPTION_SYMBOLS` เป็นรายการ
            comma-separated (ไม่เกิน 20 ตัว). `WEBULL_TUTORIAL_LIVE` เป็น environment
            variable ที่ต้องตั้งใน terminal ไม่ใช่ secret ที่ใส่ใน output ของ notebook.

            ## Official sources

            - https://developer.webull.co.th/apis/docs/reference/trade-api/option-market-data
            - https://developer.webull.co.th/apis/docs/reference/trade-api/option-tick
            - https://developer.webull.co.th/apis/docs/reference/trade-api/option-snapshot
            - https://developer.webull.co.th/apis/docs/reference/trade-api/option-historical-bars
            - https://developer.webull.co.th/apis/docs/authentication/signature
            - https://developer.webull.com/apis/docs/sdk/
            - https://github.com/webull-inc/webull-openapi-python-sdk

            ## Endpoints covered

            - `GET /openapi/market-data/option/tick` — tick ของ option contract เดียว
            - `GET /openapi/market-data/option/snapshot` — snapshot ของ option สูงสุด 20 contracts
            - `GET /openapi/market-data/option/bars` — historical bars ของ option สูงสุด 20 contracts

            ## Important safety note

            Option contract ตัวอย่างจากเอกสารอาจหมดอายุแล้วเมื่อคุณเปิด notebook.
            ก่อนใช้ live mode ต้องตั้ง `WEBULL_OPTION_SYMBOL` หรือ
            `WEBULL_OPTION_SYMBOLS` เป็น contract ที่ active และมีสิทธิ์เข้าถึงจริง.
            `api.webull.co.th` คือ production host ของ Webull Thailand; tutorial นี้ใช้
            UAT host เป็นค่าเริ่มต้นและไม่ hard-code production request.
            """
        ),
        markdown_cell(
            """
            ## Step 1 — ตั้งค่าและตรวจความปลอดภัย

            ค่า default คือ offline mode (`WEBULL_TUTORIAL_LIVE=0`) จึง run ได้โดย
            ไม่มี credential. Live mode ต้องเปิดอย่างตั้งใจผ่าน environment variable.

            ### โค้ดช่องถัดไปทำอะไร

            - อ่าน App Key และ App Secret จาก `.env.webull-th` หรือ `.env` โดยไม่พิมพ์ค่าออกมา
            - ตั้ง option symbol, symbols list, timeframe และ output directory ที่เป็นของ notebook นี้
            - จำกัด snapshot/bars ไว้ไม่เกิน 20 symbols ตาม API reference
            - ใช้ UAT endpoint เป็นค่าเริ่มต้น และเปิดทางให้ override หลังตรวจเอกสารล่าสุด
            - แสดงเฉพาะค่าที่ redact แล้ว เพื่อให้ตรวจ configuration ได้โดยไม่เผย secret
            """
        ),
        code_cell(
            r'''
            from __future__ import annotations

            import json
            import os
            from pathlib import Path

            import pandas as pd

            try:
                NOTEBOOK_DISPLAY = display
            except NameError:
                def display(value: object) -> None:
                    print(value)
            else:
                display = NOTEBOOK_DISPLAY

            NOTEBOOK_SLUG = "06-option-market-data"
            LIVE_MODE = os.getenv("WEBULL_TUTORIAL_LIVE", "0") == "1"
            OUTPUT_ROOT = Path(
                os.getenv("WEBULL_TUTORIAL_OUTPUT_DIR", "outputs/webull-th-endpoints")
            )
            OUTPUT_DIR = OUTPUT_ROOT / NOTEBOOK_SLUG
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


            def read_env_file(path: str | Path) -> dict[str, str]:
                env_path = Path(path)
                if not env_path.exists():
                    return {}
                values: dict[str, str] = {}
                for line in env_path.read_text(encoding="utf-8").splitlines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#") or "=" not in stripped:
                        continue
                    key, value = stripped.split("=", 1)
                    values[key.strip()] = value.strip().strip('"').strip("'")
                return values


            def env_value(key: str, file_values: dict[str, str], default: str = "") -> str:
                return os.getenv(key, file_values.get(key, default)).strip()


            def redact(value: object, keep: int = 4) -> str:
                text = str(value or "")
                if not text:
                    return "<missing>"
                if len(text) <= keep * 2:
                    return "*" * len(text)
                return f"{text[:keep]}...{text[-keep:]}"


            def redact_nested(value: object) -> object:
                sensitive = {"account_id", "accountId", "account_number", "accountNumber", "token"}
                if isinstance(value, dict):
                    return {
                        key: redact(item, keep=3) if key in sensitive else redact_nested(item)
                        for key, item in value.items()
                    }
                if isinstance(value, list):
                    return [redact_nested(item) for item in value]
                return value


            def save_json(name: str, payload: object) -> Path:
                path = OUTPUT_DIR / f"{name}.json"
                path.write_text(
                    json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                return path


            env_file = Path(".env.webull-th") if Path(".env.webull-th").exists() else Path(".env")
            file_values = read_env_file(env_file)

            APP_KEY = env_value("WEBULL_APP_KEY", file_values)
            APP_SECRET = env_value("WEBULL_APP_SECRET", file_values)
            ENVIRONMENT = env_value("WEBULL_ENV", file_values, "uat").lower()
            if ENVIRONMENT not in {"uat", "prod"}:
                raise ValueError("WEBULL_ENV must be 'uat' or 'prod'")
            REGION = env_value("WEBULL_OPTION_REGION", file_values, "th").lower()
            API_ENDPOINT = env_value(
                "WEBULL_OPTION_API_ENDPOINT",
                file_values,
                "th-api.uat.webullbroker.com" if ENVIRONMENT == "uat" else "",
            )
            TOKEN_DIR = Path(
                env_value(
                    "WEBULL_OPTION_TOKEN_DIR",
                    file_values,
                    str(Path.home() / ".config" / "webull-openapi" / "th"),
                )
            ).expanduser()
            OPTION_SYMBOL = env_value("WEBULL_OPTION_SYMBOL", file_values).upper()
            option_symbols_text = env_value("WEBULL_OPTION_SYMBOLS", file_values)
            OPTION_SYMBOLS = [
                symbol.strip().upper()
                for symbol in option_symbols_text.split(",")
                if symbol.strip()
            ]
            if not OPTION_SYMBOL and OPTION_SYMBOLS:
                OPTION_SYMBOL = OPTION_SYMBOLS[0]
            if not OPTION_SYMBOL:
                OPTION_SYMBOL = "AAPL260522C00300000"
            if not OPTION_SYMBOLS:
                OPTION_SYMBOLS = [OPTION_SYMBOL]
            if len(OPTION_SYMBOLS) > 20:
                raise ValueError("Option Snapshot and Historical Bars support at most 20 symbols")

            CATEGORY = "US_OPTION"
            TIMESPAN = env_value("WEBULL_OPTION_TIMESPAN", file_values, "D").upper()
            TICK_COUNT = env_value("WEBULL_OPTION_TICK_COUNT", file_values, "30")
            BAR_COUNT = env_value("WEBULL_OPTION_BAR_COUNT", file_values, "30")
            REAL_TIME_REQUIRED = (
                env_value("WEBULL_OPTION_REAL_TIME_REQUIRED", file_values, "false").lower()
                == "true"
            )

            if LIVE_MODE and (not APP_KEY or not APP_SECRET):
                raise RuntimeError("Live mode requires WEBULL_APP_KEY and WEBULL_APP_SECRET")

            print(
                {
                    "live_mode": LIVE_MODE,
                    "environment": ENVIRONMENT,
                    "region": REGION,
                    "api_endpoint": API_ENDPOINT,
                    "app_key": redact(APP_KEY),
                    "secret_present": bool(APP_SECRET),
                    "option_symbol": OPTION_SYMBOL,
                    "option_symbols": OPTION_SYMBOLS,
                    "timespan": TIMESPAN,
                    "token_dir": str(TOKEN_DIR),
                    "output_dir": str(OUTPUT_DIR),
                }
            )
            '''
        ),
        markdown_cell(
            """
            ## Step 2 — เลือก input ให้ตรงกับ endpoint

            ใช้ `OPTION_SYMBOL` (contract เดียว) สำหรับ **Tick** และใช้
            `OPTION_SYMBOLS` (comma-separated ได้สูงสุด 20 contracts) สำหรับ **Snapshot**
            กับ **Historical Bars**. ถ้าไม่กำหนด `WEBULL_OPTION_SYMBOLS` list จะเริ่มจาก
            symbol เดี่ยวโดยอัตโนมัติ; ถ้ากำหนดทั้งคู่ Tick จะใช้ symbol เดี่ยวตามที่ตั้งไว้.
            ค่า sample มีไว้ให้ notebook run ได้เท่านั้น; ก่อน live ให้แทนด้วย contract ที่ยัง
            active ของคุณ.

            ## Step 3 — ดู endpoint map ก่อนเรียกจริง

            ทั้งสาม endpoint เป็น read-only. `tick` รับ symbol เดียว; `snapshot` และ
            `bars` รับรายการ comma-separated หรือ list ได้ไม่เกิน 20 contracts.

            ### โค้ดช่องถัดไปทำอะไร

            - สรุป parameter ที่จำเป็นและ rate limit จาก official option reference
            - ชี้ให้เห็นว่า bars จำกัดไว้ที่ 1 request ต่อวินาทีต่อ App Key
            - ช่วยเลือก `timespan` ที่ API รองรับก่อนเปิด live mode
            - ไม่มี network call หรือการส่งคำสั่งซื้อขายใน cell นี้
            """
        ),
        code_cell(
            r'''
            ENDPOINTS = [
                {
                    "name": "option_tick",
                    "method": "GET",
                    "path": "/openapi/market-data/option/tick",
                    "parameters": "symbol, category=US_OPTION, count (max 1200)",
                    "rate_limit": "60 requests/minute",
                },
                {
                    "name": "option_snapshot",
                    "method": "GET",
                    "path": "/openapi/market-data/option/snapshot",
                    "parameters": "symbols (max 20), category=US_OPTION",
                    "rate_limit": "60 requests/minute",
                },
                {
                    "name": "option_historical_bars",
                    "method": "GET",
                    "path": "/openapi/market-data/option/bars",
                    "parameters": "symbols (max 20), category=US_OPTION, timespan, count",
                    "rate_limit": "1 request/second/App Key",
                },
            ]
            pd.DataFrame(ENDPOINTS)
            '''
        ),
        markdown_cell(
            """
            ## Step 4 — เริ่มจาก offline samples

            Sample เหล่านี้แสดง schema ที่สอดคล้องกับ documentation เท่านั้น ไม่ใช่ราคา
            live และไม่ใช่คำแนะนำซื้อขาย. Contract example มีไว้เพื่อสอนรูปแบบ response;
            อย่านำไปใช้เป็น symbol จริงโดยไม่ตรวจวันหมดอายุ.

            ### โค้ดช่องถัดไปทำอะไร

            - สร้าง response จำลองสำหรับ Tick, Snapshot และ Historical Bars
            - ทำให้ notebook run top-to-bottom ได้โดยไม่มี App Key, App Secret หรือ entitlement
            - เก็บ numeric field เป็น string ตามรูปแบบ response ของ API
            - เตรียมข้อมูลสำหรับขั้นตอน parsing และ export ใน cell ถัดไป
            """
        ),
        code_cell(
            r'''
            SAMPLE_RESPONSES = {
                "option_tick": {
                    "symbol": "AAPL260522C00300000",
                    "instrument_id": "470059643",
                    "result": [
                        {
                            "time": "1761182953043",
                            "price": "48.07",
                            "volume": "1",
                            "side": "S",
                        },
                        {
                            "time": "1761182893043",
                            "price": "48.12",
                            "volume": "2",
                            "side": "B",
                        },
                    ],
                },
                "option_snapshot": [
                    {
                        "instrument_id": "470059643",
                        "symbol": "AAPL260522C00300000",
                        "price": "47.35",
                        "open": "48.17",
                        "high": "48.655",
                        "low": "46.855",
                        "pre_close": "47.704",
                        "volume": "48906",
                        "change": "-0.354",
                        "change_ratio": "-0.0074",
                        "last_trade_time": 1761131406558,
                        "strike_price": "135.0",
                        "gamma": "1.0E-4",
                        "delta": "-0.0023",
                        "rho": "-0.001",
                        "theta": "-0.0037",
                        "vega": "0.0077",
                        "imp_vol": "0.609",
                        "open_interest": "14331",
                        "quote_time": 1761131406558,
                        "bid": "47.30",
                        "ask": "47.40",
                        "bid_size": "12",
                        "ask_size": "9",
                    }
                ],
                "option_historical_bars": {
                    "result": [
                        {
                            "symbol": "AAPL260522C00300000",
                            "instrument_id": "470059643",
                            "result": [
                                {
                                    "time": "2021-12-28T09:00:09.945+0000",
                                    "open": "1.3362",
                                    "close": "1.3362",
                                    "high": "1.3362",
                                    "low": "1.3362",
                                    "volume": "10",
                                },
                                {
                                    "time": "2021-12-29T09:00:09.945+0000",
                                    "open": "1.3000",
                                    "close": "1.4200",
                                    "high": "1.4600",
                                    "low": "1.2800",
                                    "volume": "18",
                                },
                            ],
                        }
                    ]
                },
            }
            SAMPLE_RESPONSES
            '''
        ),
        markdown_cell(
            """
            ## Step 5 — เตรียม official SDK (เฉพาะ live mode)

            SDK เป็นผู้จัดการ signature และ token storage ให้แทนการส่ง signed HTTP
            request ด้วยตัวเอง. เอกสาร option endpoints และ Thai signature guide มีข้อความ
            เรื่อง HMAC-SHA1/HMAC-SHA256 ที่ไม่สอดคล้องกัน ดังนั้น tutorial นี้จึงให้ SDK
            เลือกและสร้าง signature ภายในโดยไม่ส่ง App Secret เอง.

            ### โค้ดช่องถัดไปทำอะไร

            - สร้าง `ApiClient` และ `DataClient` เฉพาะเมื่อเปิด live mode
            - ใช้ `Category.US_OPTION` และ `Timespan` ของ SDK แทน string shortcut ที่พิมพ์เอง
            - เตรียม SDK methods สำหรับ tick, snapshot และ historical bars โดยยังไม่เรียกใน offline mode
            - แปลง non-200 response เป็น error สั้น ๆ โดยไม่แสดง credential
            """
        ),
        code_cell(
            r'''
            def response_json_or_raise(response: object) -> object:
                status_code = getattr(response, "status_code", None)
                if status_code is not None and int(status_code) >= 400:
                    raise RuntimeError(f"Webull API returned HTTP {status_code}")
                return response.json()


            def build_option_data_client() -> object:
                from webull.core.client import ApiClient
                from webull.data.data_client import DataClient

                TOKEN_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
                TOKEN_DIR.chmod(0o700)
                token_file = TOKEN_DIR / "token.txt"
                token_file.touch(exist_ok=True)
                token_file.chmod(0o600)

                api_client = ApiClient(APP_KEY, APP_SECRET, REGION)
                if API_ENDPOINT:
                    api_client.add_endpoint(REGION, API_ENDPOINT)
                api_client.set_token_dir(str(TOKEN_DIR))
                return DataClient(api_client)


            def sdk_timespan_name() -> str:
                from webull.data.common.timespan import Timespan

                try:
                    return Timespan[TIMESPAN].name
                except KeyError as error:
                    supported = ", ".join(
                        ["M1", "M5", "M15", "M30", "M60", "M120", "M240", "D", "W", "M", "Y"]
                    )
                    raise ValueError(f"WEBULL_OPTION_TIMESPAN must be one of: {supported}") from error

            def fetch_live_snapshot(data_client: object) -> object:
                from webull.data.common.category import Category

                return response_json_or_raise(
                    data_client.option_market_data.get_option_snapshot(
                        OPTION_SYMBOLS,
                        Category.US_OPTION.name,
                    )
                )


            def fetch_live_tick(data_client: object) -> object:
                from webull.data.common.category import Category

                return response_json_or_raise(
                    data_client.option_market_data.get_option_tick(
                        OPTION_SYMBOL,
                        Category.US_OPTION.name,
                        count=TICK_COUNT,
                    )
                )


            def fetch_live_bars(data_client: object) -> object:
                from webull.data.common.category import Category

                return response_json_or_raise(
                    data_client.option_market_data.get_option_history_bars(
                        OPTION_SYMBOLS,
                        Category.US_OPTION.name,
                        sdk_timespan_name(),
                        count=BAR_COUNT,
                        real_time_required=REAL_TIME_REQUIRED,
                    )
                )


            data_client = build_option_data_client() if LIVE_MODE else None
            print(
                "Live SDK is ready." if LIVE_MODE else "Offline mode: the next steps use sample responses."
            )
            '''
        ),
        markdown_cell(
            """
            ## Step 6 — ดึงและอ่าน Option Snapshot

            เริ่มด้วย Snapshot เพราะเห็น quote, Greeks, implied volatility และ open interest
            ของ contract ได้ในภาพเดียว. Offline mode อ่าน sample; live mode เรียก
            `get_option_snapshot` เพียงครั้งเดียวและบันทึก JSON ที่ redact แล้ว.

            ### โค้ดช่องถัดไปทำอะไร

            - เลือก sample หรือเรียก `get_option_snapshot` ตาม `WEBULL_TUTORIAL_LIVE`
            - เก็บ JSON ที่ sanitize แล้ว ก่อนแปลงค่าตัวเลขและเวลาเป็นตาราง
            - แปลง `change_ratio` และ `imp_vol` จาก decimal เป็นเปอร์เซ็นต์
            - export `option-snapshot.csv` เพื่อใช้ตรวจข้อมูลภายหลังโดยไม่เป็นคำแนะนำลงทุน
            """
        ),
        code_cell(
            r'''
            snapshot_raw = (
                fetch_live_snapshot(data_client)
                if LIVE_MODE
                else SAMPLE_RESPONSES["option_snapshot"]
            )
            snapshot_payload = redact_nested(snapshot_raw)
            snapshot_json_path = save_json("option_snapshot", snapshot_payload)

            snapshots = pd.DataFrame(snapshot_payload)
            snapshot_numeric_columns = [
                "price",
                "bid",
                "ask",
                "strike_price",
                "change",
                "change_ratio",
                "imp_vol",
                "open_interest",
                "delta",
                "gamma",
                "theta",
                "vega",
            ]
            for column in snapshot_numeric_columns:
                if column in snapshots:
                    snapshots[column] = pd.to_numeric(snapshots[column], errors="coerce")
            for column in ["last_trade_time", "quote_time"]:
                if column in snapshots:
                    snapshots[column] = pd.to_datetime(
                        pd.to_numeric(snapshots[column], errors="coerce"),
                        unit="ms",
                        utc=True,
                        errors="coerce",
                    )
            if not snapshots.empty:
                snapshots["change_pct"] = snapshots["change_ratio"] * 100
                snapshots["imp_vol_pct"] = snapshots["imp_vol"] * 100
                snapshots.to_csv(OUTPUT_DIR / "option-snapshot.csv", index=False)

            snapshot_columns = [
                "symbol",
                "strike_price",
                "price",
                "bid",
                "ask",
                "change_pct",
                "imp_vol_pct",
                "delta",
                "gamma",
                "theta",
                "vega",
                "open_interest",
            ]
            snapshot_summary = snapshots[
                [column for column in snapshot_columns if column in snapshots]
            ].copy()
            print({"rows": len(snapshots), "json": str(snapshot_json_path)})
            display(snapshot_summary)
            '''
        ),
        markdown_cell(
            """
            ## Step 7 — ดึงและอ่าน Option Tick

            Tick รับ `OPTION_SYMBOL` เพียง contract เดียวและคืนรายการธุรกรรมล่าสุด. ให้ดู
            `time`, `price`, `volume` และ `side` เป็นข้อมูลตลาดตามช่วงเวลาที่เรียก—not a
            recommendation to trade.

            ### โค้ดช่องถัดไปทำอะไร

            - เลือก sample หรือเรียก `get_option_tick` สำหรับ contract เดียว
            - redact และบันทึก JSON ก่อนแปลง epoch milliseconds เป็นเวลา UTC
            - แปลงราคาและปริมาณเป็นตัวเลข เพื่อให้ตรวจรายการล่าสุดได้ง่ายขึ้น
            - export `option-tick.csv` และแสดงเพียงแถวแรก ๆ ของตาราง
            """
        ),
        code_cell(
            r'''
            tick_raw = (
                fetch_live_tick(data_client)
                if LIVE_MODE
                else SAMPLE_RESPONSES["option_tick"]
            )
            tick_payload = redact_nested(tick_raw)
            tick_json_path = save_json("option_tick", tick_payload)

            tick_rows = tick_payload.get("result", []) if isinstance(tick_payload, dict) else []
            ticks = pd.DataFrame(tick_rows)
            if not ticks.empty:
                ticks["time"] = pd.to_datetime(
                    pd.to_numeric(ticks["time"], errors="coerce"),
                    unit="ms",
                    utc=True,
                    errors="coerce",
                )
                for column in ["price", "volume"]:
                    ticks[column] = pd.to_numeric(ticks[column], errors="coerce")
                ticks.to_csv(OUTPUT_DIR / "option-tick.csv", index=False)

            print({"rows": len(ticks), "json": str(tick_json_path)})
            display(ticks.head())
            '''
        ),
        markdown_cell(
            """
            ## Step 8 — ดึงและอ่าน Option Historical Bars

            Historical Bars คืน response แบบซ้อนกัน: contract แต่ละตัวมีรายการ OHLCV ของตัวเอง.
            Step นี้จะแตก nested response ให้เป็นตารางเดียว. ใน live mode อย่า rerun cell นี้
            ถี่กว่า 1 ครั้งต่อวินาทีต่อ App Key.

            ### โค้ดช่องถัดไปทำอะไร

            - เลือก sample หรือเรียก `get_option_history_bars` ด้วย `TIMESPAN` ที่ SDK รองรับ
            - redact และบันทึก JSON ก่อนแตก response ให้เป็น rows ของ OHLCV
            - แปลงเวลาเป็น UTC และแปลง open/high/low/close/volume เป็นตัวเลข
            - sort ตามเวลา แล้ว export `option-bars.csv` สำหรับการตรวจข้อมูลต่อไป
            """
        ),
        code_cell(
            r'''
            bars_raw = (
                fetch_live_bars(data_client)
                if LIVE_MODE
                else SAMPLE_RESPONSES["option_historical_bars"]
            )
            bars_payload = redact_nested(bars_raw)
            bars_json_path = save_json("option_historical_bars", bars_payload)

            bar_groups = bars_payload.get("result", []) if isinstance(bars_payload, dict) else []
            bar_rows = [
                {**bar, "symbol": group.get("symbol"), "instrument_id": group.get("instrument_id")}
                for group in bar_groups
                if isinstance(group, dict)
                for bar in group.get("result", [])
            ]
            bars = pd.DataFrame(bar_rows)
            if not bars.empty:
                bars["time"] = pd.to_datetime(bars["time"], utc=True, errors="coerce")
                for column in ["open", "high", "low", "close", "volume"]:
                    bars[column] = pd.to_numeric(bars[column], errors="coerce")
                bars = bars.sort_values("time").reset_index(drop=True)
                bars.to_csv(OUTPUT_DIR / "option-bars.csv", index=False)

            print({"rows": len(bars), "json": str(bars_json_path)})
            display(bars.head())
            '''
        ),
        markdown_cell(
            """
            ## Step 9 — ตรวจไฟล์ที่ export แล้ว

            ตอนนี้ควรมี JSON ที่ sanitize แล้วของทั้งสาม endpoint และ CSV ที่อ่านง่ายเมื่อ
            response มีแถวข้อมูล. ไฟล์ทั้งหมดอยู่ใต้ `outputs/` ซึ่ง repo ตั้งใจไม่ติดตามใน Git.

            ### โค้ดช่องถัดไปทำอะไร

            - รวบรวมชื่อไฟล์ JSON และ CSV ที่แต่ละ step สร้างไว้
            - แสดง path แบบ relative เพื่อให้เห็นผลลัพธ์โดยไม่เปิดข้อมูล credential
            - ช่วยเช็กว่า run แบบ offline หรือ live สร้าง artifact ครบตามที่คาดไว้
            - ไม่เรียก API เพิ่มและไม่แก้ไขข้อมูลตลาดที่ได้มา
            """
        ),
        code_cell(
            r'''
            output_files = [
                path.relative_to(OUTPUT_ROOT).as_posix()
                for path in sorted(OUTPUT_DIR.iterdir())
                if path.suffix in {".json", ".csv"}
            ]
            output_summary = pd.DataFrame({"saved_file": output_files})
            print({"output_dir": str(OUTPUT_DIR), "file_count": len(output_files)})
            display(output_summary)
            '''
        ),
        markdown_cell(
            """
            ## Step 10 — Exercise: คำนวณ bid-ask spread

            ลองตั้ง `WEBULL_OPTION_SYMBOL` เป็น active contract ของคุณ แล้วเปิด live mode
            จากนั้นตรวจ spread อย่างระมัดระวัง: quote ที่กว้างหรือไม่มี bid/ask อาจสะท้อน
            liquidity, market hours หรือ entitlement—not a trade signal.

            ### โค้ดช่องถัดไปทำอะไร

            - ใช้ snapshot ที่ได้จาก step ก่อนหน้าเป็น answer scaffold
            - คำนวณ absolute และ percentage bid-ask spread เมื่อทั้งสองราคาใช้ได้
            - ไม่ส่ง order หรือเปลี่ยนค่า configuration ใด ๆ
            - เปิดพื้นที่ให้เพิ่ม validation ของ symbol, quote time และ market session ต่อได้
            """
        ),
        code_cell(
            r'''
            exercise_snapshot = snapshots.copy()
            if {"bid", "ask"}.issubset(exercise_snapshot.columns):
                exercise_snapshot["bid_ask_spread"] = (
                    exercise_snapshot["ask"] - exercise_snapshot["bid"]
                )
                midpoint = (exercise_snapshot["ask"] + exercise_snapshot["bid"]) / 2
                exercise_snapshot["bid_ask_spread_pct"] = pd.Series(
                    float("nan"), index=exercise_snapshot.index, dtype="float64"
                )
                valid_midpoint = midpoint.notna() & midpoint.ne(0)
                exercise_snapshot.loc[valid_midpoint, "bid_ask_spread_pct"] = (
                    exercise_snapshot.loc[valid_midpoint, "bid_ask_spread"]
                    / midpoint.loc[valid_midpoint]
                    * 100
                )

            # TODO: before comparing contracts, add checks for expiry, quote_time and market session.
            exercise_snapshot[[
                column
                for column in ["symbol", "bid", "ask", "bid_ask_spread", "bid_ask_spread_pct"]
                if column in exercise_snapshot
            ]]
            '''
        ),
        markdown_cell(
            """
            ## Step 11 — Troubleshooting, guardrails และขั้นต่อไป

            - **HTTP 403:** ตรวจ OpenAPI market-data entitlement ก่อนเปลี่ยน App Key; 403 อาจหมายถึง
              subscription/permission ไม่ใช่ credential ผิดเสมอไป.
            - **400, empty result หรือ symbol หาไม่เจอ:** ใช้ contract ที่ยัง active และตรวจว่า Tick
              ใช้ `WEBULL_OPTION_SYMBOL` ส่วน Snapshot/Bars ใช้ `WEBULL_OPTION_SYMBOLS`.
            - **ถูก rate limit:** tick และ snapshot จำกัด 60 requests/minute; historical bars จำกัด
              1 request/second/App Key. รอแล้วค่อย run cell ใหม่แทนการกดซ้ำ.
            - **ค่าในตารางดูแปลก:** `change_ratio` และ `imp_vol` เป็น decimal, timestamp เป็น UTC,
              และ numeric values หลายตัวถูกส่งเป็น string—parse ก่อนคำนวณเสมอ.
            - notebook นี้เป็นสื่อการเรียนรู้ด้าน data access; option price, Greeks และ IV
              ไม่ใช่คำทำนายหรือคำแนะนำลงทุน. Extension ที่ปลอดภัยคือเพิ่ม active-contract discovery
              แบบ read-only ก่อนเลือก symbol แทน sample contract ที่หมดอายุ.
            """
        ),
    ]

    for index, cell in enumerate(cells):
        cell["id"] = f"{OPTION_MARKET_DATA_SLUG}-{index:02d}"

    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {
                "name": "python",
                "pygments_lexer": "ipython3",
            },
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


AUTH_SPEC = NotebookSpec(
    filename="00_auth_token.ipynb",
    title="Webull Thailand Endpoint Tutorial: Authentication Token",
    slug="00-auth-token",
    docs=(
        "https://developer.webull.co.th/apis/docs/reference/custom/authentication/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/create-token/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/check-token/",
    ),
    focus="Create Token และ Check Token สำหรับ server-to-server authentication",
    endpoints=(
        Endpoint(
            "create_token",
            "POST",
            "/openapi/auth/token/create",
            "Create access token; token may require app verification before normal use.",
            {},
            {"app_key": "from_env"},
        ),
        Endpoint(
            "check_token",
            "POST",
            "/openapi/auth/token/check",
            "Check whether a token is NORMAL, PENDING, INVALID, or EXPIRED.",
            {},
            {"access_token": "from_env_or_sample"},
        ),
    ),
    samples={
        "create_token": {
            "access_token": "offline-demo-token",
            "expires_in_days": 15,
            "status": "PENDING",
            "message": "Verify the token in the Webull app before live use.",
        },
        "check_token": {
            "access_token": "offline-demo-token",
            "status": "NORMAL",
            "checked_at": "2026-07-06T00:00:00Z",
        },
    },
    analysis_code=r"""
summary = pd.DataFrame(
    [
        {
            "endpoint": name,
            "status": payload.get("status") if isinstance(payload, dict) else None,
            "saved_json": saved_paths[name],
        }
        for name, payload in results.items()
    ]
)
summary.to_csv(OUTPUT_DIR / "auth-token-summary.csv", index=False)
summary
""",
    warnings=(
        "อย่าใส่ App Secret ลง notebook, screenshot, หรือ git history",
        "Token จริงเป็น credential; output ใน notebook นี้ต้อง redact ก่อนแชร์",
    ),
    exercises=(
        "ลองปิด live mode แล้วดูว่า sample response ถูก save ที่ไหน",
        "เปิดไฟล์ JSON ที่ save แล้วดู field `status` ของ token",
        "เขียน checklist สั้น ๆ ว่าเมื่อ token เป็น PENDING ต้องทำอะไรต่อ",
    ),
)


STOCK_SPEC = NotebookSpec(
    filename="01_stock_market_data.ipynb",
    title="Webull Thailand Endpoint Tutorial: Stock Market Data",
    slug="01-stock-market-data",
    docs=(
        "https://developer.webull.co.th/apis/docs/reference/trade-api/stock-market-data/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/tick/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/snapshot/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/quotes/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/footprint/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/historical-bars/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/bars/",
    ),
    focus="AAPL read-only market data และ close price plot",
    endpoints=(
        Endpoint("tick", "GET", "/openapi/market-data/stock/tick", "Tick-by-tick trades.", {"symbol": "AAPL", "category": "US_STOCK", "count": 5}),
        Endpoint("snapshot", "GET", "/openapi/market-data/stock/snapshot", "Realtime market snapshot.", {"symbol": "AAPL", "category": "US_STOCK"}),
        Endpoint("quotes", "GET", "/openapi/market-data/stock/quotes", "Bid/ask quote depth.", {"symbol": "AAPL", "category": "US_STOCK", "depth": 5}),
        Endpoint("footprint", "GET", "/openapi/market-data/stock/footprint", "Recent footprint records.", {"symbol": "AAPL", "category": "US_STOCK", "timespan": "D", "count": 5}),
        Endpoint("historical_bars_batch", "POST", "/openapi/market-data/stock/batch-bars", "Batch historical bars.", {}, {"symbols": ["AAPL"], "category": "US_STOCK", "timespan": "D", "count": 8}),
        Endpoint("historical_bars_single", "GET", "/openapi/market-data/stock/bars", "Single-symbol historical bars.", {"symbol": "AAPL", "category": "US_STOCK", "timespan": "D", "count": 8, "real_time_required": "true"}),
    ),
    samples={
        "tick": [
            {"symbol": "AAPL", "time": "2026-01-21T14:30:01Z", "price": "274.35", "volume": "100", "direction": "BUY"},
            {"symbol": "AAPL", "time": "2026-01-21T14:30:00Z", "price": "274.31", "volume": "200", "direction": "SELL"},
        ],
        "snapshot": {"symbol": "AAPL", "latest_price": "274.35", "change": "3.95", "change_ratio": "1.46", "volume": "48600000"},
        "quotes": {"symbol": "AAPL", "bids": [{"price": "274.34", "size": "300"}], "asks": [{"price": "274.36", "size": "250"}]},
        "footprint": [{"symbol": "AAPL", "time": "2026-01-21", "buy_volume": "26000000", "sell_volume": "22600000"}],
        "historical_bars_batch": {
            "AAPL": [
                {"symbol": "AAPL", "time": "2026-01-12T05:00:00.000+0000", "open": "261.10", "high": "264.11", "low": "260.70", "close": "263.42", "volume": "42110000"},
                {"symbol": "AAPL", "time": "2026-01-13T05:00:00.000+0000", "open": "264.00", "high": "265.20", "low": "261.90", "close": "262.80", "volume": "39000000"},
            ]
        },
        "historical_bars_single": [
            {"tickerId": "913256135", "symbol": "AAPL", "time": "2026-01-12T05:00:00.000+0000", "open": "261.10", "high": "264.11", "low": "260.70", "close": "263.42", "volume": "42110000"},
            {"tickerId": "913256135", "symbol": "AAPL", "time": "2026-01-13T05:00:00.000+0000", "open": "264.00", "high": "265.20", "low": "261.90", "close": "262.80", "volume": "39000000"},
            {"tickerId": "913256135", "symbol": "AAPL", "time": "2026-01-14T05:00:00.000+0000", "open": "263.20", "high": "267.00", "low": "262.50", "close": "266.10", "volume": "45500000"},
            {"tickerId": "913256135", "symbol": "AAPL", "time": "2026-01-15T05:00:00.000+0000", "open": "266.50", "high": "269.10", "low": "265.80", "close": "268.70", "volume": "47200000"},
        ],
    },
    analysis_code=r"""
import plotly.graph_objects as go

bars = pd.DataFrame(results["historical_bars_single"]).rename(columns={"time": "date"})
bars["date"] = pd.to_datetime(bars["date"], errors="coerce")
for column in ["open", "high", "low", "close", "volume"]:
    bars[column] = pd.to_numeric(bars[column], errors="coerce")
bars = bars.sort_values("date").reset_index(drop=True)
bars.to_csv(OUTPUT_DIR / "aapl-bars.csv", index=False)

fig = go.Figure()
fig.add_trace(go.Scatter(x=bars["date"], y=bars["close"], mode="lines+markers", name="Close"))
fig.update_layout(
    title="AAPL Close Price from Stock Historical Bars",
    xaxis_title="Date",
    yaxis_title="Close",
    template="plotly_white",
    height=520,
)
chart_path = OUTPUT_DIR / "aapl-close-chart.html"
fig.write_html(chart_path, include_plotlyjs=True)
print({"csv": str(OUTPUT_DIR / "aapl-bars.csv"), "chart": str(chart_path)})
fig
""",
    warnings=(
        "Market data permission/subscription อาจจำกัด endpoint ที่เรียกได้ใน live mode",
        "Notebook นี้ไม่ใช้ข้อมูลราคาเป็นคำทำนายผลตอบแทน",
    ),
    exercises=(
        "เปลี่ยน `count` ของ historical bars เป็น 20 แล้วดูจำนวน rows",
        "เพิ่ม EMA 22 จาก `close` แล้ว plot ทับเส้นเดิม",
        "เปรียบเทียบ field ที่ต่างกันระหว่าง snapshot กับ quotes",
    ),
)


SCREENER_FUNDAMENTALS_SPEC = NotebookSpec(
    filename="02_screener_fundamentals.ipynb",
    title="Webull Thailand Endpoint Tutorial: Screener and Fundamentals",
    slug="02-screener-fundamentals",
    docs=(
        "https://developer.webull.co.th/apis/docs/reference/trade-api/screener/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/get-gainers-losers/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/get-top-active/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/fundamentals/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/get-company-profile/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/get-analyst-target-price/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/get-analyst-rating/",
    ),
    focus="Screener ranking และ AAPL fundamentals/analyst data",
    endpoints=(
        Endpoint("gainers_losers", "GET", "/openapi/market-data/screener/gainers-losers", "Top gainers or losers.", {"category": "US_STOCK", "order": "CHANGE_RATIO", "direction": "DESC", "limit": 5}),
        Endpoint("top_active", "GET", "/openapi/market-data/screener/top-active", "Most active stocks.", {"category": "US_STOCK", "order": "VOLUME", "limit": 5}),
        Endpoint("company_profile", "GET", "/openapi/instrument/company/profile", "Company profile.", {"symbol": "AAPL", "category": "US_STOCK"}),
        Endpoint("analyst_target_price", "GET", "/openapi/instrument/analyst/target-price", "Analyst target price summary.", {"symbol": "AAPL", "category": "US_STOCK"}),
        Endpoint("analyst_rating", "GET", "/openapi/instrument/analyst/rating", "Analyst rating counts.", {"symbol": "AAPL", "category": "US_STOCK"}),
    ),
    samples={
        "gainers_losers": [{"symbol": "AAPL", "name": "Apple Inc.", "change_ratio": "1.46", "last_price": "274.35"}],
        "top_active": [{"symbol": "AAPL", "volume": "48600000", "turnover": "13200000000", "relative_volume_10d": "1.12"}],
        "company_profile": {"symbol": "AAPL", "company_name": "Apple Inc.", "sector": "Technology", "industry": "Consumer Electronics"},
        "analyst_target_price": {"symbol": "AAPL", "high": "320.00", "low": "220.00", "mean": "285.00", "median": "282.00"},
        "analyst_rating": {"symbol": "AAPL", "strong_buy": 12, "buy": 18, "hold": 10, "sell": 2, "strong_sell": 0},
    },
    analysis_code=r"""
tables = {}
for name, payload in results.items():
    frame = save_records_csv(name, payload)
    tables[name] = {"rows": len(frame), "columns": list(frame.columns)}

target = pd.DataFrame([results["analyst_target_price"]])
rating = pd.DataFrame([results["analyst_rating"]])
print({"tables": tables})
display(target)
rating
""",
    warnings=("Analyst target/rating เป็นข้อมูลอ้างอิง ไม่ใช่คำแนะนำซื้อขายหรือการรับประกันราคา",),
    exercises=(
        "ลองเปลี่ยน screener direction เป็น ASC เพื่อดู losers",
        "แปลง analyst rating เป็นเปอร์เซ็นต์ของจำนวน analyst ทั้งหมด",
        "รวม company profile กับ analyst target price เป็นตารางเดียว",
    ),
)


WATCHLIST_SPEC = NotebookSpec(
    filename="03_watchlist_readonly.ipynb",
    title="Webull Thailand Endpoint Tutorial: Watchlist Read-only",
    slug="03-watchlist-readonly",
    docs=(
        "https://developer.webull.co.th/apis/docs/reference/trade-api/watchlist/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/get-watchlist/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/get-watchlist-instruments/",
    ),
    focus="Get Watchlist และ Get Watchlist Instruments แบบ read-only",
    endpoints=(
        Endpoint("get_watchlist", "GET", "/openapi/market-data/watchlist/list", "Get all watchlists.", {}),
        Endpoint("get_watchlist_instruments", "GET", "/openapi/market-data/watchlist/instruments/list", "Get instruments in a watchlist.", {"watchlist_id": "offline-watchlist-001"}),
    ),
    samples={
        "get_watchlist": [{"watchlist_id": "offline-watchlist-001", "name": "US Tech", "sort_order": 100}],
        "get_watchlist_instruments": [
            {"watchlist_id": "offline-watchlist-001", "symbol": "AAPL", "category": "US_STOCK", "sort_order": 100},
            {"watchlist_id": "offline-watchlist-001", "symbol": "MSFT", "category": "US_STOCK", "sort_order": 90},
        ],
    },
    analysis_code=r"""
watchlists = save_records_csv("watchlists", results["get_watchlist"])
instruments = save_records_csv("watchlist-instruments", results["get_watchlist_instruments"])
display(watchlists)
instruments
""",
    warnings=(
        "Create/Update/Delete watchlist และ Add/Remove instruments เป็น write endpoints; notebook นี้ไม่ execute",
        "ถ้าจะทำ phase 2 ต้องมี confirmation cell และ dry-run flag แยก",
    ),
    exercises=(
        "เลือก watchlist id จาก response แล้วใช้เป็น parameter สำหรับ instruments",
        "นับจำนวน instruments ต่อ watchlist",
        "export watchlist instruments เป็น CSV เพื่อใช้กับ research pipeline",
    ),
)


ACCOUNT_ORDER_SPEC = NotebookSpec(
    filename="04_account_assets_order_query.ipynb",
    title="Webull Thailand Endpoint Tutorial: Account, Assets, and Order Query",
    slug="04-account-assets-order-query",
    docs=(
        "https://developer.webull.co.th/apis/docs/reference/trade-api/account-list/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/account-balance/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/account-position/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/order-history/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/order-open/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/order-detail/",
    ),
    focus="Account/assets/order query with account id redaction",
    endpoints=(
        Endpoint("account_list", "GET", "/openapi/account/list", "Query account list.", {}),
        Endpoint("account_balance", "GET", "/openapi/assets/balance", "Query account balance by account id.", {"account_id": "from_env_or_sample"}),
        Endpoint("account_positions", "GET", "/openapi/assets/positions", "Query positions by account id.", {"account_id": "from_env_or_sample"}),
        Endpoint("order_history", "GET", "/openapi/trade/order/history", "Query orders from the past 7 days.", {"account_id": "from_env_or_sample", "page_size": 20}),
        Endpoint("open_order", "GET", "/openapi/trade/order/open", "Query pending orders.", {"account_id": "from_env_or_sample", "page_size": 20}),
        Endpoint("order_detail", "GET", "/openapi/trade/order/detail", "Query order detail by order id.", {"account_id": "from_env_or_sample", "order_id": "offline-order-001"}),
    ),
    samples={
        "account_list": [{"account_id": "offline-account-001", "account_type": "MARGIN", "status": "NORMAL"}],
        "account_balance": {"account_id": "offline-account-001", "net_liquidation": "100000.00", "cash": "25000.00", "currency": "USD"},
        "account_positions": [{"account_id": "offline-account-001", "symbol": "AAPL", "quantity": "10", "market_value": "2743.50"}],
        "order_history": [{"account_id": "offline-account-001", "order_id": "offline-order-001", "symbol": "AAPL", "side": "BUY", "status": "FILLED"}],
        "open_order": [],
        "order_detail": {"account_id": "offline-account-001", "order_id": "offline-order-001", "symbol": "AAPL", "status": "FILLED"},
    },
    analysis_code=r"""
for name, payload in results.items():
    save_records_csv(name, payload)

account_list = pd.DataFrame(results["account_list"])
positions = pd.DataFrame(results["account_positions"])
orders = pd.DataFrame(results["order_history"])
display(account_list)
display(positions)
orders
""",
    warnings=(
        "Account ID เป็นข้อมูลส่วนตัวและต้อง redact ก่อนแชร์",
        "Order query เป็น read-only; notebook นี้ไม่มี place/replace/cancel",
    ),
    exercises=(
        "ตรวจว่า account id ใน output ถูก redact ก่อน screenshot",
        "คำนวณ market value รวมจาก positions",
        "กรอง order_history เฉพาะ symbol AAPL",
    ),
)


ORDER_PREVIEW_SPEC = NotebookSpec(
    filename="05_order_preview_guardrails.ipynb",
    title="Webull Thailand Endpoint Tutorial: Order Preview Guardrails",
    slug="05-order-preview-guardrails",
    docs=(
        "https://developer.webull.co.th/apis/docs/reference/trade-api/trading/",
        "https://developer.webull.co.th/apis/docs/reference/trade-api/common-order-preview/",
    ),
    focus="Order Preview only; no Place, Replace, or Cancel execution",
    endpoints=(
        Endpoint(
            "order_preview",
            "POST",
            "/openapi/trade/order/preview",
            "Estimate cost and amount for a simple order.",
            {},
            {
                "account_id": "from_env_or_sample",
                "symbol": "AAPL",
                "category": "US_STOCK",
                "side": "BUY",
                "order_type": "LIMIT",
                "quantity": "1",
                "limit_price": "250.00",
                "time_in_force": "DAY",
            },
        ),
    ),
    samples={
        "order_preview": {
            "account_id": "offline-account-001",
            "symbol": "AAPL",
            "side": "BUY",
            "estimated_amount": "250.00",
            "estimated_fee": "0.00",
            "status": "PREVIEW_ONLY",
        }
    },
    analysis_code=r"""
preview = pd.DataFrame([results["order_preview"]])
preview.to_csv(OUTPUT_DIR / "order-preview.csv", index=False)
preview
""",
    warnings=(
        "ไม่มี cell ใดใน notebook นี้เรียก Order Place, Order Replace, หรือ Order Cancel",
        "Preview ไม่ได้แปลว่า order จะส่งจริงหรือ fill จริง",
        "ถ้าจะเพิ่ม live order ในอนาคต ต้องแยก notebook และมี explicit confirmation gate",
    ),
    exercises=(
        "เปลี่ยน quantity ใน body เป็น 2 แล้วดู estimated_amount ใน offline sample",
        "เพิ่ม validation ว่า quantity ต้องมากกว่า 0 ก่อน preview",
        "เขียน checklist ว่าต้องตรวจอะไรบ้างก่อนอนุญาต live order",
    ),
)


SPECS = (
    AUTH_SPEC,
    STOCK_SPEC,
    SCREENER_FUNDAMENTALS_SPEC,
    WATCHLIST_SPEC,
    ACCOUNT_ORDER_SPEC,
    ORDER_PREVIEW_SPEC,
)


README_TEMPLATE = """# Webull Thailand Endpoint Tutorial Notebooks

ชุด notebook นี้แยกตามหมวด endpoint เพื่อให้มือใหม่เรียนทีละส่วนได้ง่ายขึ้น.

ทุก notebook:

- ใช้ offline mode เป็นค่าเริ่มต้น (`WEBULL_TUTORIAL_LIVE=0`)
- มี sample response เพื่อ run ได้โดยไม่ต้องมี credential
- save raw JSON ลง `outputs/webull-th-endpoints/<notebook-slug>/`
- ใช้ `api.webull.co.th` และ `HMAC-SHA256` เมื่อเปิด live mode
- ไม่ฝัง App Key, App Secret, token, หรือ account id จริง

## Visual Quick Start

![3 ขั้นตอนเริ่มต้นใช้ Webull Open API](../docs/assets/webull-openapi-quickstart/01-cover.png)

![ทำความเข้าใจกับ Webull OpenAPI](../docs/assets/webull-openapi-quickstart/02-api-overview.png)

![วิธีขอ App Key และ App Secret](../docs/assets/webull-openapi-quickstart/03-app-key-secret.png)

![วิธี Claim ข้อมูล Market Data LV1](../docs/assets/webull-openapi-quickstart/04-claim-market-data.png)

![วิธีขอ Access Token](../docs/assets/webull-openapi-quickstart/05-access-token.png)

![ตัวอย่างการใช้งาน API](../docs/assets/webull-openapi-quickstart/06-api-examples.png)

## Learning Order

1. [Auth Token](00_auth_token.ipynb)
2. [Stock Market Data](01_stock_market_data.ipynb)
3. [Screener and Fundamentals](02_screener_fundamentals.ipynb)
4. [Watchlist Read-only](03_watchlist_readonly.ipynb)
5. [Account, Assets, and Order Query](04_account_assets_order_query.ipynb)
6. [Order Preview Guardrails](05_order_preview_guardrails.ipynb)
7. [Option Market Data](06_option_market_data.ipynb)

## Quick Beginner Path

ถ้าต้องการเริ่มจากตัวอย่างเดียวก่อน ให้เปิด
[Webull Thailand Beginner Notebook](webull_th_beginner.ipynb).

## Quantopian-Style Research Path

ถ้าต้องการ notebook แนว Quantopian lecture ที่ใช้ Webull historical bars เป็น
data source ให้เปิด [Webull Quantopian-Style Research Notebooks](quantopian_style/README.md).
"""


def write_notebook(path: Path, spec: NotebookSpec) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    notebook = build_notebook(spec)
    path.write_text(json.dumps(notebook, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_option_market_data_notebook(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    notebook = build_option_market_data_notebook()
    path.write_text(json.dumps(notebook, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_all(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for spec in SPECS:
        write_notebook(output_dir / spec.filename, spec)
    write_option_market_data_notebook(output_dir / OPTION_MARKET_DATA_FILENAME)
    (output_dir / "README.md").write_text(README_TEMPLATE, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build endpoint-split Webull TH tutorial notebooks.")
    parser.add_argument("--out-dir", default="notebooks")
    args = parser.parse_args()
    output_dir = Path(args.out_dir)
    write_all(output_dir)
    print(f"Wrote {len(SPECS) + 1} endpoint notebooks to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
