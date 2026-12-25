# -*- coding: utf-8 -*-
"""
◤PG◢ E-SPORTS — Fast & Stable Guest Account Generator, Bio Updater & Clan Join Helper
- Parallel direct-IP and proxy deployments with shared register pacing + 429 backoff
- Dead proxies skipped automatically so generation falls back to direct egress
- Rotating HTTP/HTTPS proxy support (PROXY_URLS env or data/proxies.txt)
- Dynamic OB version propagation + GetLoginData retry + detailed Clan Join diagnostics
"""

import hmac
import hashlib
import base64
import re
import requests
from urllib.parse import urlencode
from requests.adapters import HTTPAdapter
import string
import random
import secrets
import json
import time
import os
import uuid
import threading
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Optional, List, Any, Tuple

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import urllib3
import socket

try:
    import db
except Exception:
    db = None

try:
    import reqClan_pb2
except Exception:
    reqClan_pb2 = None

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
try:
    import urllib3.util.connection as _u3_conn
    _u3_conn.allowed_gai_family = lambda: socket.AF_INET
except Exception:
    pass

# ==================== CONFIG ====================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.abspath(
    os.environ.get("PG_DATA_DIR")
    or os.environ.get("DATA_DIR")
    or os.path.join(CURRENT_DIR, "data")
)
os.makedirs(DATA_DIR, exist_ok=True)
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.json")
DEVICES_FILE = os.path.join(DATA_DIR, "devices.json")
PROXIES_FILE = os.path.join(DATA_DIR, "proxies.txt")

try:
    GEN_MAX_WORKERS = max(4, min(24, int(os.environ.get("GEN_MAX_WORKERS", "16") or "16")))
except (TypeError, ValueError):
    GEN_MAX_WORKERS = 16

REGISTER_DELAY_SEC = 0.0

_RAW_PROXY_ENV = str(
    os.environ.get("PROXY_URLS")
    or os.environ.get("PROXY_URL")
    or os.environ.get("GEN_PROXY_LIST")
    or ""
).strip()


class Config:
    ACCOUNTS_FILE = ACCOUNTS_FILE
    API_HEX_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    API_SECRET_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"

    AES_KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
    AES_IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])

    CLIENT_SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    APP_ID = 100067
    RELEASE_VER = "OB56"
    GAME_VERSION = "1.135.3"
    GAME_VERSION_CODE = "2019121492"
    GA_SV = str(int(time.time()))
    UNITY_VERSION = "2018.4.12f1"
    UNITY_VERSION_MREG = "2022.3.47f1"
    DEFAULT_VERCFG_SIGN = "1.4ef81b4991eb0446"
    NATIVE_94_LOGIN = "KqsHT2ks9O4N+sVZTOqMeV37ppIC1nG+tL1GPghFV4lGq6TbiU/u4uZt1MP91BpKO1OuPsvBGyG8SuEGL+N1S2MlVaw="
    NATIVE_94_LOGIN_DATA = "KqsHT3ULIcWB8KKLa008PXiWAzXXYWBofoqs0m90mgP8tbSAV7V2ghevS+Bx5aNVvj89Ve86lzE7ValB+C94uD+h3Jc="
    NATIVE_106 = "https://dl.cdn.freefiremobile.com/live/ABHotUpdates/|https://dl-core.cdn.freefiremobile.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685"

    URL_GUEST_REGISTER = "https://100067.connect.garena.com/api/v2/oauth/guest:register"
    URL_TOKEN_GRANT = "https://100067.connect.garena.com/api/v2/oauth/guest/token:grant"
    URL_TOKEN_GRANT_FORM = "https://100067.connect.garena.com/oauth/guest/token/grant"
    URL_DATADOME_SDK = "https://api-sdk.datadome.co/sdk/"
    DATADOME_KEY = "AE3F04AD3F0D3A462481A337485081"
    # Opt-in legacy external join helper; disabled by default (old endpoint is dead).
    EXTERNAL_JOIN_URL = os.environ.get("PG_EXTERNAL_JOIN_URL", "").strip()
    URL_MAJOR_LOGIN = "https://loginbp.ppmainecoonghj.com/MajorLogin"
    URL_MAJOR_REGISTER = "https://loginbp.ppmainecoonghj.com/MajorRegister"
    URL_NEWBIE_CHOICE = "https://loginbp.ppmainecoonghj.com/ChooseNewbieChoice"
    URL_GETLOGIN_IND = "https://clientbp.freefireind.in/GetLoginData"

    # Exact region -> language table from APK L.g (BD maps to en, not bn).
    REGION_LANG = {
        "IND": "en", "IN": "en", "BD": "en", "ID": "id", "TH": "th", "VN": "vi",
        "BR": "pt", "SAC": "es", "TW": "zh-TW", "EU": "en", "EUROPE": "en",
        "ME": "ar", "MENA": "ar", "UAE": "ar", "PK": "ur", "SG": "en", "SGP": "en",
        "MY": "en", "PH": "en", "RU": "ru", "CIS": "ru", "NA": "en", "US": "en",
        "USA": "en", "AMERICA": "en", "AMER": "en", "CA": "en", "MX": "es",
    }

    BRAND = "◤PG◢ E-SPORTS"
    PASSWORD_PREFIX = "PG"
    NICK_PREFIX = "P"


# Exact L.x alias map (applied after upper-casing; ALL -> IND).
_REGION_X_MAP = {
    "IN": "IND",
    "US": "USA",
    "AMERICA": "USA",
    "AMER": "USA",
    "SGP": "SG",
    "MENA": "ME",
    "UAE": "ME",
    "EU": "EUROPE",
    "RUSSIA": "RU",
    "CIS": "RU",
    "LATAM": "SAC",
}


def normalize_region(region: Any, default: str = "BD") -> str:
    """Exact APK L.x: upper-case, ALL->IND, then alias-map."""
    s = str(region or "").strip().upper()
    if not s:
        return default
    if s == "ALL":
        return "IND"
    return _REGION_X_MAP.get(s, s)


# Exact P.p alias map used by P.e lock-region match.
_REGION_P_MAP = {
    "IN": "IND",
    "NA": "US",
    "AMERICA": "US",
    "USA": "US",
    "MENA": "ME",
    "EU": "EUROPE",
}


def region_matches(jwt_region: Any, requested_region: Any) -> bool:
    """Exact APK P.e(JWT lock_region, requested_region)."""
    a = str(jwt_region or "").strip().upper()
    b = str(requested_region or "").strip().upper()
    a = _REGION_P_MAP.get(a, a)
    b = _REGION_P_MAP.get(b, b)
    if not a:
        return False
    if a == b:
        return True
    if b == "BR" and a == "SAC":
        return True
    return b == "LATAM" and a == "SAC"


def normalize_server_region(region: Any, default: str = "BD") -> str:
    """Exact APK L.u on P.a raw region: upper, ALL->IND, BR->SAC, USA/NA->US."""
    s = str(region or "").strip().upper() or default
    if s == "ALL":
        return "IND"
    if s == "BR":
        return "SAC"
    if s in ("USA", "NA"):
        return "US"
    return s


REGIONAL_IPS = {
    "BD": ["103.145.210.140", "103.191.178.178", "103.191.179.228", "103.108.144.50"],
    "IND": ["103.212.144.10", "49.36.128.45", "106.51.72.18", "117.211.89.20"],
    "ME": ["178.130.120.15", "82.167.12.33", "212.100.220.14"],
    "SG": ["103.252.112.5", "118.189.15.22", "165.225.112.44"],
    "ID": ["103.10.66.12", "180.252.88.19", "114.124.200.55"],
    "PK": ["110.37.224.15", "182.185.120.25"],
    "VN": ["14.161.20.15", "113.160.224.10", "171.244.10.18"],
    "TH": ["1.46.128.10", "49.228.100.12", "171.96.200.14"],
    "BR": ["177.71.128.15", "187.45.192.20", "200.160.2.10"],
    "NA": ["104.244.42.10", "172.56.21.14", "198.51.100.22"],
    "US": ["104.244.42.10", "172.56.21.14", "198.51.100.22"],
    "SAC": ["181.48.10.12", "190.210.44.15"],
    "EU": ["185.60.112.15", "195.12.230.20"],
}

REGIONAL_AREAS = {
    "BD": [("Dhaka", "A"), ("Chittagong", "B"), ("Rajshahi", "C"), ("Sylhet", "E"), ("Khulna", "D")],
    "IND": [("Mumbai", "A"), ("Delhi", "B"), ("Bangalore", "C"), ("Kolkata", "D")],
    "ME": [("Riyadh", "A"), ("Dubai", "B"), ("Jeddah", "C"), ("Cairo", "D")],
    "SG": [("Singapore", "A")],
    "ID": [("Jakarta", "A"), ("Surabaya", "B"), ("Bandung", "C")],
    "PK": [("Karachi", "A"), ("Lahore", "B"), ("Islamabad", "C")],
    "VN": [("Hanoi", "A"), ("Ho Chi Minh", "B")],
    "TH": [("Bangkok", "A"), ("Chiang Mai", "B")],
    "BR": [("Sao Paulo", "A"), ("Rio de Janeiro", "B")],
    "NA": [("New York", "A"), ("Los Angeles", "B")],
    "US": [("New York", "A"), ("Los Angeles", "B")],
    "SAC": [("Bogota", "A"), ("Lima", "B")],
    "EU": [("Frankfurt", "A"), ("London", "B")],
}

DEVICES = [
    ("Asus ASUS_AI2501_B", "Android OS 12 / API-31 (SP1A.210812.016.C2)", "Adreno (TM) 640", "OpenGL ES 3.2"),
    ("Redmi Note 12 Pro", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 618", "OpenGL ES 3.2"),
    ("Samsung SM-M135F", "Android OS 13 / API-33 (TP1A.220624.014)", "Mali-G68", "OpenGL ES 3.2"),
    ("Realme RMX3630", "Android OS 12 / API-31 (SP1A.210812.016)", "Adreno (TM) 610", "OpenGL ES 3.2"),
    ("Vivo V2149", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 642L", "OpenGL ES 3.2"),
    ("OnePlus CPH2411", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 730", "OpenGL ES 3.2"),
    ("Poco M4 Pro 5G", "Android OS 12 / API-31 (SP1A.210812.016)", "Mali-G57 MC2", "OpenGL ES 3.2"),
]

DEVICE_MODELS = [
    ("Redmi Note 12 Pro", "13"),
    ("Samsung SM-M135F", "13"),
    ("Realme RMX3630", "12"),
    ("Vivo V2149", "13"),
    ("OnePlus CPH2411", "13"),
    ("Poco M4 Pro 5G", "12"),
    ("Xiaomi POCO X3", "11"),
]

FIELD_22 = bytes.fromhex(
    "4747524501010100620200001052aa0d669c6a368f08338060d2ee0690053af84a41edcd3558556ec10f24f46c93ac64"
    "ca41a16732c46a2cb071246a79b8929032f9e1b6f4ef331bd53cabf29b09b97349a46e9863c0314e1a0d80819fef8aab"
    "f03876b3d037db354a7ccb5c1bce96411fb3753f6f50e44c69c4ed617fa30efb8ffc0517ff2f636739be1f304d999cfd"
    "6fd48bf69454199794c3dc88f55a4bdbd66534d5a061359cdfd1fb680cd37918df9fdb3cf7d80067b0a3506c90063cf6"
    "2b2ccec11e23913a2fd7c4ef091331967bb518a5ad1e551146b90821be800883abadde39d6c80a5d798611466c748f07"
    "5481806c5842ce45e6bd4e3368ec08fe2ec41ceb880cd86249eb71693f79f0bccf9e590c3fae12519fe08c7a1905d092"
    "7690109e0df28574bb14847225db1a59230e6662ed7730e15ff9a6c815cb41b420edeada735a4b03e181037c37c2c850"
    "257311df2f07b0a56e759372cbd0268e3f13a292ee4373e38ab5096e0342a5e0d7fec6da2bbc265d74baadd2b24ee4f7"
    "4862f82c21d6694bac53f8ce80312a30068a6276a641c19b11d0305c6fe2f531ac7de578b29f543697f5c73663e6f23a"
    "a15277b6122dcd4d4171e38f9ac0b173f39c58416a16c5c1f4a35acd065ce78f449cf538a249339e763272d458e4ed86"
    "c976591a9c066b3a37111e44091eb6b5a795249f3e5145db022a6055f2cc675936391312f688f89627845df222a91156"
    "555225be36f9714a0ba50246d0f003bda3c9c1292ab73b4f79635ddd023218eda93a302d79e023404c14396544a930b9"
    "8ed54771aca7fec10d095587685b473e81a9619764fad9256529dcd6e911f4f4629612287d4ee3ec5389f6ec4ec020b0"
    "e2aac017232a9197be9e46239ce690fe5d4872b2e98e651510c971667f3aca8b59f3e9d50e43"
)
# Exact nativeEncodeOpenIdXor: repeating 9-byte pattern reset at each 32-byte block.
KEYSTREAM = (b"000201700" * 4)[:32]

# Native AES key/IV rotation pairs (index 0 -> 1 -> 2, next key only on HTTP 500).
AES_KEYS = (
    bytes.fromhex("343e213f444d462a34552b3a54242e34"),
    bytes.fromhex("266c3837682a2557396a34356a247961"),
    bytes.fromhex("5967267463254445756836255a635e38"),
)
AES_IVS = (
    bytes.fromhex("747275312a654e217449432e627d6a7e"),
    bytes.fromhex("4a683725246761247965692a74617023"),
    bytes.fromhex("366f795a4472323245337963686a4d25"),
)

_VERSION_CONFIG_CACHE: Dict[str, Tuple[float, Tuple[str, str, str, str, str]]] = {}
_VERSION_CACHE_TTL = 1800.0
_VERCFG_SIGN_CACHE: Dict[str, str] = {}
_FILE_LOCK = threading.Lock()
_CACHE_LOCK = threading.Lock()
_VER_FETCH_LOCK = threading.Lock()
_POOL_LOCK = threading.Lock()
_SHARED_GEN_POOL: Optional[ThreadPoolExecutor] = None

# Proxy pool management
_IP_LOCK = threading.Lock()
_PROXY_LIST_CACHE: List[str] = []
_PROXY_RR_IDX: int = 0

# Proxy health tracking (persisted to disk)
_PROXY_HEALTH_FILE = os.path.join(DATA_DIR, "proxy_health.json")
_PROXY_HEALTH_LOCK = threading.Lock()
_PROXY_HEALTH: Dict[str, Dict[str, Any]] = {}  # proxy_url -> {success, failure, last_ok, last_fail, latency_ms, enabled}

# Shared guest:register pacing. A small queue gap plus a shared cooldown keeps
# parallel creation from bursting the Garena edge into 429/503 responses.
_REG_LOCK = threading.Lock()
_LAST_REG_AT = 0.0
_REG_MIN_GAP = 1.6
_REG_COOLDOWN_UNTIL = 0.0

# Single-flight guard + cooperative cancel for batch generation.
_GEN_RUN_LOCK = threading.Lock()
_GEN_ACTIVE_EVENT: Optional[threading.Event] = None
_GEN_LOCAL = threading.local()


def cancel_generation() -> None:
    """Ask the in-flight generation batch to stop retrying/creating."""
    ev = _GEN_ACTIVE_EVENT
    if ev is not None:
        ev.set()


def _gen_cancelled() -> bool:
    ev = getattr(_GEN_LOCAL, "cancel_event", None)
    return bool(ev is not None and ev.is_set())


def _gen_sleep(seconds: float) -> bool:
    """Sleep, waking early if the current generation batch is cancelled."""
    delay = max(0.0, float(seconds or 0.0))
    ev = getattr(_GEN_LOCAL, "cancel_event", None)
    if ev is not None:
        return ev.wait(delay)
    time.sleep(delay)
    return False

# Proxy health is tracked and used for smart failover.

def _normalize_proxy_line(raw: str) -> Optional[str]:
    s = str(raw or "").strip()
    if not s or s.startswith("#"):
        return None
    if "://" in s:
        return s
    parts = s.split(":")
    if len(parts) == 2:
        return f"http://{parts[0]}:{parts[1]}"
    if len(parts) == 4:
        return f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"
    return None


def _load_proxy_health() -> None:
    global _PROXY_HEALTH
    with _PROXY_HEALTH_LOCK:
        if os.path.exists(_PROXY_HEALTH_FILE):
            try:
                with open(_PROXY_HEALTH_FILE, "r", encoding="utf-8") as f:
                    _PROXY_HEALTH = json.load(f)
            except Exception:
                _PROXY_HEALTH = {}


def _save_proxy_health() -> None:
    with _PROXY_HEALTH_LOCK:
        try:
            tmp = _PROXY_HEALTH_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(_PROXY_HEALTH, f)
            os.replace(tmp, _PROXY_HEALTH_FILE)
        except Exception:
            pass


def _init_proxy_health_for_url(proxy_url: str) -> None:
    with _PROXY_HEALTH_LOCK:
        if proxy_url not in _PROXY_HEALTH:
            _PROXY_HEALTH[proxy_url] = {
                "success": 0,
                "failure": 0,
                "last_ok": 0,
                "last_fail": 0,
                "latency_ms": 0,
                "enabled": True,
            }


def _record_proxy_success(proxy_url: str, latency_ms: int = 0) -> None:
    with _PROXY_HEALTH_LOCK:
        if proxy_url not in _PROXY_HEALTH:
            _init_proxy_health_for_url(proxy_url)
        h = _PROXY_HEALTH[proxy_url]
        h["success"] = h.get("success", 0) + 1
        h["last_ok"] = int(time.time())
        if latency_ms:
            h["latency_ms"] = int((h.get("latency_ms", 0) * 0.8) + (latency_ms * 0.2))
    _save_proxy_health()


def _record_proxy_failure(proxy_url: str, error: str = "") -> None:
    with _PROXY_HEALTH_LOCK:
        if proxy_url not in _PROXY_HEALTH:
            _init_proxy_health_for_url(proxy_url)
        h = _PROXY_HEALTH[proxy_url]
        h["failure"] = h.get("failure", 0) + 1
        h["last_fail"] = int(time.time())
    _save_proxy_health()


def _set_proxy_enabled(proxy_url: str, enabled: bool) -> None:
    with _PROXY_HEALTH_LOCK:
        if proxy_url not in _PROXY_HEALTH:
            _init_proxy_health_for_url(proxy_url)
        _PROXY_HEALTH[proxy_url]["enabled"] = enabled
    _save_proxy_health()


def get_proxy_health() -> Dict[str, Dict[str, Any]]:
    with _PROXY_HEALTH_LOCK:
        return dict(_PROXY_HEALTH)


def _get_proxy_score(proxy_url: str) -> float:
    """Higher = better. Prefers low failure rate, recent success, low latency."""
    with _PROXY_HEALTH_LOCK:
        h = _PROXY_HEALTH.get(proxy_url, {})
    if not h.get("enabled", True):
        return -1.0
    total = h.get("success", 0) + h.get("failure", 0)
    if total == 0:
        return 100.0  # untested proxy gets priority
    failure_rate = h.get("failure", 0) / total
    age_ok = time.time() - h.get("last_ok", 0) if h.get("last_ok") else 0
    age_fail = time.time() - h.get("last_fail", 0) if h.get("last_fail") else 0
    # Score: 100 * (1 - failure_rate) + latency_bonus - age_penalty
    score = 100.0 * (1.0 - failure_rate)
    score -= max(0, (age_fail - 300) / 60) * 2  # penalty if failed recently (<5 min)
    score -= h.get("latency_ms", 0) / 100.0  # slight latency penalty
    return max(score, -50.0)


def reload_proxies(extra_raw: str = "") -> List[str]:
    global _PROXY_LIST_CACHE
    raw_items: List[str] = []
    src = extra_raw or _RAW_PROXY_ENV
    if src:
        raw_items.extend(re.split(r"[\n,;]+", src))
    if os.path.exists(PROXIES_FILE):
        try:
            with open(PROXIES_FILE, "r", encoding="utf-8") as f:
                raw_items.extend(f.read().splitlines())
        except Exception:
            pass
    cleaned, seen = [], set()
    for item in raw_items:
        p = _normalize_proxy_line(item)
        if p and p not in seen:
            seen.add(p)
            cleaned.append(p)
            _init_proxy_health_for_url(p)
    with _IP_LOCK:
        _PROXY_LIST_CACHE = cleaned
    return cleaned


def save_proxies_text(raw_text: str) -> List[str]:
    lines = []
    for line in str(raw_text or "").splitlines():
        p = _normalize_proxy_line(line)
        if p:
            lines.append(p)
    with _FILE_LOCK:
        tmp = PROXIES_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + ("\n" if lines else ""))
        os.replace(tmp, PROXIES_FILE)
    return reload_proxies()


def get_proxies_text() -> str:
    if os.path.exists(PROXIES_FILE):
        try:
            with open(PROXIES_FILE, "r", encoding="utf-8") as f:
                return f.read()
        except Exception:
            pass
    return "\n".join(_PROXY_LIST_CACHE)


def get_proxy_count() -> int:
    with _IP_LOCK:
        return len(_PROXY_LIST_CACHE)


_load_proxy_health()
reload_proxies()


def get_cooldown_remaining() -> int:
    """Kept for API compatibility: there is no pre-emptive cooldown."""
    return 0


def get_cooldown_info() -> Tuple[int, str]:
    return 0, ""


def get_cooldown_status() -> Dict[str, Any]:
    return {
        "cooling_down": False,
        "remaining": 0,
        "strikes": 0,
        "proxies": get_proxy_count(),
    }


def _proxy_is_usable(proxy_url: str) -> bool:
    """A proxy with failures and zero successes is dead; skip it and go direct."""
    with _PROXY_HEALTH_LOCK:
        h = _PROXY_HEALTH.get(proxy_url, {})
    if not h.get("enabled", True):
        return False
    if int(h.get("success", 0) or 0) == 0 and int(h.get("failure", 0) or 0) >= 1:
        return False
    return True


def _pick_egress_proxy(exclude: Optional[set] = None) -> Optional[str]:
    global _PROXY_RR_IDX
    with _IP_LOCK:
        if not _PROXY_LIST_CACHE:
            return None
        # Score all available proxies, prefer healthy ones; skip dead proxies so
        # the generator falls back to direct egress instead of failing over them.
        available = []
        for cand in _PROXY_LIST_CACHE:
            if exclude and cand in exclude:
                continue
            if not _proxy_is_usable(cand):
                continue
            score = _get_proxy_score(cand)
            available.append((score, cand))
        if not available:
            return None
        # Sort by score descending, then round-robin among top scorers
        available.sort(key=lambda x: x[0], reverse=True)
        top_score = available[0][0]
        top_proxies = [p for s, p in available if s >= top_score - 1.0]
        # Round-robin among top proxies
        for step in range(len(top_proxies)):
            idx = (_PROXY_RR_IDX + step) % len(top_proxies)
            cand = top_proxies[idx]
            _PROXY_RR_IDX = (idx + 1) % len(top_proxies)
            return cand
        return top_proxies[0]


def get_shared_generator_pool() -> ThreadPoolExecutor:
    global _SHARED_GEN_POOL
    with _POOL_LOCK:
        if _SHARED_GEN_POOL is None:
            _SHARED_GEN_POOL = ThreadPoolExecutor(
                max_workers=GEN_MAX_WORKERS,
                thread_name_prefix="pg_gen",
            )
        return _SHARED_GEN_POOL


def _build_session(proxy_url: Optional[str] = None) -> requests.Session:
    s = requests.Session()
    adapter = HTTPAdapter(pool_connections=8, pool_maxsize=8, max_retries=0)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    if proxy_url:
        s.proxies.update({"http": proxy_url, "https": proxy_url})
    return s


def _make_msdk_ua(
    lang: Optional[str] = None,
    region: str = "BD",
    game_version: Optional[str] = None,
    device_profile: Optional[Dict[str, Any]] = None,
) -> str:
    """Exact L.w UA: GarenaMSDK/4.0.44(<model> ;Android <ver>;<lang>;<region>;app 1.135.3 2019121492;)"""
    prof = device_profile if isinstance(device_profile, dict) else {}
    model = str(prof.get("ua_model") or prof.get("model") or "CPH2643")
    android_ver = prof.get("android_ver")
    if not android_ver:
        sys_sw = str(prof.get("system_software") or "")
        m = re.search(r"Android OS\s+([0-9]+)", sys_sw)
        android_ver = m.group(1) if m else "16"
    # Exact L.w: only the literal "IND" is rewritten to "IN"; no L.x alias expansion.
    reg_raw = str(region or "BD").strip().upper() or "BD"
    reg_ua = "IN" if reg_raw == "IND" else reg_raw
    lang_code = lang or Config.REGION_LANG.get(reg_raw, "en")
    return (
        f"GarenaMSDK/4.0.44({model} ;Android {android_ver};{lang_code};"
        f"{reg_ua};app 1.135.3 2019121492;)"
    )


def _host_from_url(url: Optional[str]) -> str:
    s = str(url or "")
    s = s.replace("https://", "").replace("http://", "")
    cut = s.find("/")
    if cut >= 0:
        s = s[:cut]
    return s


def _unity_ua(unity_version: str) -> str:
    return f"UnityPlayer/{unity_version} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)"


def _client_ip_headers(client_ip: Optional[str]) -> Dict[str, str]:
    if not client_ip:
        return {}
    ip = str(client_ip)
    return {"X-Forwarded-For": ip, "X-Real-IP": ip, "Client-IP": ip}


def _headers_f(
    token: str,
    server_url: Optional[str],
    release: Optional[str],
    content_type: str,
    client_ip: Optional[str] = None,
    unity: str = "2022.3.47f1",
) -> Dict[str, str]:
    """Exact L.f headers."""
    uv = str(unity or "2022.3.47f1")
    tokn = str(token or "")
    hdrs: Dict[str, str] = {
        "User-Agent": _unity_ua(uv),
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "X-GA-SV": str(int(time.time())),
        "Authorization": f"Bearer {tokn}" if tokn else "Bearer",
        "X-GA": "v1 1",
        "ReleaseVersion": str(release or "OB56"),
        "Content-Type": content_type,
        "X-Unity-Version": uv,
    }
    host = _host_from_url(server_url)
    if host:
        hdrs["Host"] = host
    hdrs.update(_client_ip_headers(client_ip))
    return hdrs


def _headers_g(
    token: str,
    server_url: Optional[str],
    release: Optional[str],
    unity: str = "2022.3.47f1",
) -> Dict[str, str]:
    """Exact L.g headers."""
    uv = str(unity or "2022.3.47f1")
    tokn = str(token or "")
    hdrs: Dict[str, str] = {
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {tokn}" if tokn else "Bearer",
        "Content-Type": "application/x-www-form-urlencoded",
        "ReleaseVersion": str(release or "OB56"),
        "User-Agent": _unity_ua(uv),
        "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())),
        "X-Unity-Version": uv,
    }
    host = _host_from_url(server_url)
    if host:
        hdrs["Host"] = host
    return hdrs


def _prefix_https(url: Any) -> str:
    s = str(url or "").strip()
    if not s:
        return ""
    if s.startswith("http://") or s.startswith("https://"):
        return s
    return "https://" + s


def _pd_get(d: Any, fn: int, default: Any = None) -> Any:
    if not isinstance(d, dict):
        return default
    v = d.get(str(fn))
    if v is None:
        v = d.get(fn)
    if isinstance(v, dict):
        return v.get("data", default)
    return v if v is not None else default


def _decode_raw_fields(buf: bytes) -> Dict[int, Any]:
    """Decode protobuf raw field values (last value per field number)."""
    out: Dict[int, Any] = {}
    pos = 0
    n = len(buf)
    while pos < n:
        tag, pos = decode_varint(buf, pos)
        if tag is None:
            break
        fn = tag >> 3
        wt = tag & 7
        if wt == 0:
            val, pos = decode_varint(buf, pos)
            if val is None:
                break
            out[fn] = val
        elif wt == 2:
            ln, pos = decode_varint(buf, pos)
            if ln is None or pos + ln > n:
                break
            out[fn] = buf[pos:pos + ln]
            pos += ln
        elif wt == 1:
            if pos + 8 > n:
                break
            out[fn] = buf[pos:pos + 8]
            pos += 8
        elif wt == 5:
            if pos + 4 > n:
                break
            out[fn] = buf[pos:pos + 4]
            pos += 4
        else:
            break
    return out


def _decode_jwt_payload(jwt: str) -> Dict[str, Any]:
    try:
        parts = str(jwt or "").split(".")
        if len(parts) < 2:
            return {}
        seg = parts[1] + "=" * (-len(parts[1]) % 4)
        raw = base64.urlsafe_b64decode(seg.encode("ascii"))
        val = json.loads(raw.decode("utf-8"))
        return val if isinstance(val, dict) else {}
    except Exception:
        return {}


def _jwt_account_id(jwt: str) -> str:
    p = _decode_jwt_payload(jwt)
    v = p.get("account_id")
    if v is None:
        v = p.get("uid")
    return str(v) if v is not None and str(v) != "" else ""


def _raw_key_iv_from_fields(raw: Dict[int, Any]) -> Tuple[Optional[bytes], Optional[bytes]]:
    for kf, vf in ((22, 23), (24, 25)):
        k = raw.get(kf)
        v = raw.get(vf)
        if isinstance(k, (bytes, bytearray)) and len(k) == 16 and isinstance(v, (bytes, bytearray)) and len(v) == 16:
            return bytes(k), bytes(v)
    return None, None


_PROTO_SCAN_OFFSETS = (0, 64, 48, 32, 80, 16, 128, 8, 96, 60, 56, 40, 24, 20, 12, 4)


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def encode_varint(n: int) -> bytes:
    if n < 0:
        return b""
    res = bytearray()
    while True:
        towrite = n & 0x7F
        n >>= 7
        if n:
            res.append(towrite | 0x80)
        else:
            res.append(towrite)
            break
    return bytes(res)


def decode_varint(data: bytes, offset: int) -> Tuple[Optional[int], int]:
    result = 0
    shift = 0
    while offset < len(data):
        b = data[offset]
        offset += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, offset
        shift += 7
        if shift > 64:
            return None, offset
    return None, offset


def decode_protobuf_dict(data: bytes) -> dict:
    result: Dict[str, Any] = {}
    offset = 0
    while offset < len(data):
        tag, offset = decode_varint(data, offset)
        if tag is None:
            break
        wire_type = tag & 0x07
        field_num = str(tag >> 3)
        if wire_type == 0:
            val, offset = decode_varint(data, offset)
            result[field_num] = {"type": "int", "data": val}
        elif wire_type == 2:
            length, offset = decode_varint(data, offset)
            if length is None or offset + length > len(data):
                break
            val_bytes = data[offset:offset + length]
            offset += length
            try:
                result[field_num] = {"type": "str", "data": val_bytes.decode("utf-8")}
            except Exception:
                result[field_num] = {"type": "bytes", "data": val_bytes}
        elif wire_type == 1:
            offset += 8
        elif wire_type == 5:
            offset += 4
        else:
            break
    return result


def create_proto(fields: Dict[Any, Any]) -> bytes:
    buf = bytearray()
    for fn in sorted(int(k) for k in fields.keys()):
        value = fields[fn] if fn in fields else fields.get(str(fn))
        if value is None:
            continue
        if isinstance(value, bool):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(int(value)))
        elif isinstance(value, int):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(value))
        elif isinstance(value, str):
            enc = value.encode("utf-8")
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(enc)))
            buf.extend(enc)
        elif isinstance(value, (bytes, bytearray)):
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(value)))
            buf.extend(value)
        elif isinstance(value, dict):
            sub = create_proto(value)
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(sub)))
            buf.extend(sub)
    return bytes(buf)


_FIELD_102_BYTES = create_proto({8: 3602980918476556118})

# Global Free Fire client profile (com.dts.freefireth) used by BD/global regions.
# The native FFI profile below is Free Fire India and causes MajorLogin to lock
# every account to IND/freefireind even when another region is requested.
_GLOBAL_CLIENT_PROFILE = {
    8:   "Android OS 10 / API-29 (QQ3A.200805.001/135998ea76)",
    9:   "Handheld",
    12:  1666,
    13:  750,
    14:  "400",
    15:  "ARM64 FP ASIMD AES | 2304 | 8",
    16:  5602,
    17:  "Adreno (TM) 618",
    18:  "OpenGL ES 3.2 V@415.0 (GIT@29668c6, I386ada412e, 1599643163) (Date:09/09/20)",
    24:  "Handheld",
    25:  "Xiaomi POCO X3",
    57:  "7428b253defc164018c604a1ebbfebdf",
    60:  107339,
    61:  98183,
    62:  2477,
    63:  673,
    64:  98311,
    65:  107339,
    66:  98311,
    67:  107339,
    74:  "/data/app/com.dts.freefireth-cXks8_q21Wm61sLpm1Mwkw==/lib/arm64",
    77:  "b8e0cd5e295eee42f5860d3c86e483dd|/data/app/com.dts.freefireth-cXks8_q21Wm61sLpm1Mwkw==/base.apk",
    94:  "KqsHTwUcsotzm7T5wpHoa7zprR/0nb96MPMDflVhet3xaqMVtM9nR8cyff0bn0DL/AqN+M57YFwW+60+kUocBgoAwICMqslgRX9NHghmHqoVcF9O",
    96:  '{"cur_rate":[50,30,60,90,120],"support_etc2":false}',
    104: 25589,
    105: 1,
    106: "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|a4332cb1c1a84e51dd77441e4856ed5a",
    107: Config.DEFAULT_VERCFG_SIGN,
}


def _build_device_profile(dev_tuple: Optional[Tuple[str, str, str, str]] = None) -> Dict[str, Any]:
    """Full L.e/C0044z device profile so register, login, and stored device share identical fields."""
    model, sys_sw, gpu_r, gpu_v = dev_tuple or random.choice(DEVICES)
    brand = model.split()[0] if model else "OPPO"
    ua_model = model
    if brand and ua_model.startswith(brand + " "):
        ua_model = ua_model[len(brand) + 1:]
    m_av = re.search(r"Android OS\s+([0-9]+)", str(sys_sw or ""))
    android_ver = m_av.group(1) if m_av else "16"
    return {
        "brand": brand,
        "model": model,
        "ua_model": ua_model,
        "android_ver": android_ver,
        "device_model_full": model,
        "system_software": sys_sw,
        "gpu_renderer": gpu_r,
        "gpu_version": gpu_v,
        "screen_width": 2412,
        "screen_height": 1080,
        "screen_dpi": "480",
        "processor_details": "ARM64 FP ASIMD AES | 2600 | 8",
        "memory": 7538,
        "storage_total": 106805,
        "storage_avail": 28887,
        "storage_free": 29411,
        "carrier": "airtel",
        "network_type": "WIFI",
        "metric_62": 851,
        "gl_mode": "OpenGLES2",
        "metric_92": 7996,
        "metric_95": 62000000,
        "cur_rate": '{"cur_rate":[60,90,120],"support_etc2":false}',
        "metric_104": 45586,
        "install_dir_prefix": "~~AQRclkSvUtZzKYfkOEv3TQ==",
        "install_dir_suffix": "ZIjFIh7IC8dQE5ZWXuRsLg==",
        "oauth_device_id": f"02-{uuid.uuid4()}",
    }


def _save_device_entries(
    uid_keys: List[str], device_id: str, client_ip: str,
    dev_tuple: Optional[Tuple[str, str, str, str]] = None,
    device_profile: Optional[Dict[str, Any]] = None,
) -> None:
    if isinstance(device_profile, dict) and device_profile:
        entry = dict(device_profile)
        model = str(entry.get("model") or "OPPO CPH2643")
        entry["unique_device_id"] = device_id
        entry["client_ip"] = client_ip
        entry.setdefault("brand", model.split()[0] if model else "OPPO")
        entry.setdefault("model", model)
        entry.setdefault("system_software", "Android OS 16 / API-36 (BP2A.250605.015/U.R4T2.10f5e63_15d6fa7)")
        entry.setdefault("gpu_renderer", "Mali-G68 MC4")
        entry.setdefault("gpu_version", "OpenGL ES 3.2 v1.r49p1-03bet0")
        if not entry.get("ua_model"):
            entry["ua_model"] = model
        if not entry.get("android_ver"):
            m_av = re.search(r"Android OS\s+([0-9]+)", str(entry.get("system_software") or ""))
            entry["android_ver"] = m_av.group(1) if m_av else "16"
        if not entry.get("device_model_full"):
            entry["device_model_full"] = model
    else:
        model, sys_sw, gpu_r, gpu_v = dev_tuple or random.choice(DEVICES)
        brand = model.split()[0] if model else "Xiaomi"
        m_av = re.search(r"Android OS\s+([0-9]+)", str(sys_sw or ""))
        android_ver = m_av.group(1) if m_av else "16"
        ua_model = model
        if brand and ua_model.startswith(brand + " "):
            ua_model = ua_model[len(brand) + 1:]
        entry = {
            "unique_device_id": device_id,
            "client_ip": client_ip,
            "brand": brand,
            "model": model,
            "ua_model": ua_model,
            "android_ver": android_ver,
            "device_model_full": model,
            "gpu_renderer": gpu_r,
            "gpu_version": gpu_v,
            "system_software": sys_sw,
        }
    if db is not None and hasattr(db, "db_device_set"):
        for k in uid_keys:
            if k:
                try:
                    db.db_device_set(str(k), entry)
                except Exception:
                    pass
    with _FILE_LOCK:
        try:
            devs = {}
            if os.path.exists(DEVICES_FILE):
                try:
                    with open(DEVICES_FILE, "r", encoding="utf-8") as f:
                        d = json.load(f)
                        if isinstance(d, dict):
                            devs = d
                except Exception:
                    devs = {}
            for k in uid_keys:
                if k:
                    devs[str(k)] = dict(entry)
            if len(devs) > 2000:
                keys_keep = list(devs.keys())[-2000:]
                devs = {k: devs[k] for k in keys_keep}
            tmp = DEVICES_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(devs, f, indent=2)
            os.replace(tmp, DEVICES_FILE)
        except Exception:
            pass


def _save_device_entry(
    uid_key: str, device_id: str, client_ip: str,
    dev_tuple: Optional[Tuple[str, str, str, str]] = None,
    device_profile: Optional[Dict[str, Any]] = None,
) -> None:
    _save_device_entries([uid_key], device_id, client_ip, dev_tuple=dev_tuple, device_profile=device_profile)


SUPERSCRIPT_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
BOT_NAME_PREFIX = Config.NICK_PREFIX


def normalize_name_prefix(prefix: Optional[str]) -> str:
    cleaned = str(prefix or "").replace(" ", "").strip()[:6]
    return cleaned if cleaned else BOT_NAME_PREFIX


def generate_random_name(prefix: Optional[str] = None) -> str:
    base = normalize_name_prefix(prefix)
    digits = random.choice((6, 7, 8))
    suffix = str(random.randint(10 ** (digits - 1), (10 ** digits) - 1))
    return f"{base}{suffix}"


PASSWORD_BASE = "PG_OFFICIAL_"


def generate_password() -> str:
    chars = string.digits + string.ascii_uppercase
    return PASSWORD_BASE + "".join(secrets.choice(chars) for _ in range(10))


def fetch_version_config(region: str = "BD", session: Optional[requests.Session] = None) -> Tuple[str, str, str, str, str]:
    reg = str(region or "BD").upper()
    now = time.time()
    with _CACHE_LOCK:
        cached = _VERSION_CONFIG_CACHE.get(reg)
        if cached and (now - cached[0]) < _VERSION_CACHE_TTL:
            return cached[1]

    with _VER_FETCH_LOCK:
        now = time.time()
        with _CACHE_LOCK:
            cached = _VERSION_CONFIG_CACHE.get(reg)
            if cached and (now - cached[0]) < _VERSION_CACHE_TTL:
                return cached[1]

        app_version = "1.134.1"
        s = session or _build_session()
        own_session = session is None
        try:
            try:
                ps = s.get(
                    "https://play.google.com/store/apps/details?id=com.dts.freefireth&hl=en&gl=US",
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=(2.0, 2.5),
                    verify=False,
                )
                if ps.status_code == 200:
                    matches = re.findall(r'\[\[\["(\d+\.\d+\.\d+)"\]\]', ps.text)
                    if matches:
                        best = max(matches, key=lambda v: tuple(int(x) for x in v.split(".")))
                        if tuple(int(x) for x in best.split(".")) >= (1, 134, 1):
                            app_version = best
            except Exception:
                pass

            lang = Config.REGION_LANG.get(reg, "en")
            url = (
                f"https://version.ggwhitehawk.com/live/ver.php?version={app_version}"
                f"&lang={lang}&device=android&channel=android&appstore=googleplay"
                f"&region={reg}&whitelist_version=1.3.0&whitelist_sp_version=1.0.0"
            )
            res = (Config.RELEASE_VER, Config.GAME_VERSION, "https://loginbp.ppmainecoonghj.com/", "https://100067.connect.garena.com", app_version)
            fetched_ok = False
            for _ in range(2):
                try:
                    r = s.get(url, timeout=(3.5, 5.0), verify=False)
                    if r.status_code == 200:
                        j = r.json()
                        server_url = j.get("server_url") or "https://loginbp.ppmainecoonghj.com/"
                        if not str(server_url).startswith(("http://", "https://")):
                            server_url = "https://" + str(server_url)
                        remote_version = j.get("remote_version") or Config.GAME_VERSION
                        latest_release = j.get("latest_release_version") or Config.RELEASE_VER
                        gops = [u.strip() for u in str(j.get("gop_url", "")).split(";") if u.strip()]
                        gop_1 = gops[0] if gops else "https://100067.connect.garena.com"
                        if not str(gop_1).startswith(("http://", "https://")):
                            gop_1 = "https://" + str(gop_1)
                        if j.get("vercfg_sign"):
                            _VERCFG_SIGN_CACHE[reg] = str(j["vercfg_sign"])
                        # Native APK payloads use fixed built-in cfg values; do not mutate Config.*.
                        res = (str(latest_release), str(remote_version), str(server_url), str(gop_1), app_version)
                        fetched_ok = True
                        break
                except Exception:
                    time.sleep(0.2)

            with _CACHE_LOCK:
                ts_store = now if fetched_ok else (now - _VERSION_CACHE_TTL + 120.0)
                _VERSION_CONFIG_CACHE[reg] = (ts_store, res)
            return res
        finally:
            if own_session:
                try:
                    s.close()
                except Exception:
                    pass


def build_login_and_data_payloads(
    access_token: str, open_id: str, platform: Any, game_version: str,
    lang_code: str = "en", region: str = "BD", client_ip: Optional[str] = None,
    device_id: Optional[str] = None, device_profile: Optional[Dict[str, Any]] = None
) -> Tuple[bytes, bytes]:
    """Exact L.e plaintext protos: returns (MajorLogin, GetLoginData)."""
    device_id = device_id or f"Google|{uuid.uuid4()}"
    now_str_val = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    region_raw = str(region or "BD").strip().upper() or "BD"
    reg_x = normalize_region(region_raw)
    reg_server = normalize_server_region(region_raw)
    if not client_ip or client_ip == "direct":
        ip_pool = (
            REGIONAL_IPS.get(reg_server)
            or REGIONAL_IPS.get(reg_x)
            or REGIONAL_IPS.get(region_raw)
            or REGIONAL_IPS["BD"]
        )
        client_ip = random.choice(ip_pool)

    prof = device_profile if isinstance(device_profile, dict) else {}
    # Exact L.e: field 21 language is L.s(L.u(raw)), not L.s(L.x(raw)).
    lang_code = lang_code or Config.REGION_LANG.get(reg_server, "en")

    # BD/global regions use the global Free Fire client profile. Only India uses
    # the FFI native profile below; sending FFI for BD makes MajorLogin return
    # lock_region IND and clientbp.freefireind.in.
    if reg_x != "IND":
        plat_str = str(platform)
        plat_int = int(platform) if str(platform).isdigit() else 4
        areas = REGIONAL_AREAS.get(reg_server) or REGIONAL_AREAS.get(reg_x) or REGIONAL_AREAS["BD"]
        area_city, area_state = random.choice(areas)
        sign = (
            _VERCFG_SIGN_CACHE.get(region_raw)
            or _VERCFG_SIGN_CACHE.get(reg_server)
            or _VERCFG_SIGN_CACHE.get(reg_x)
            or Config.DEFAULT_VERCFG_SIGN
        )
        base = dict(_GLOBAL_CLIENT_PROFILE)
        if prof:
            if prof.get("system_software"):
                base[8] = str(prof["system_software"])
            if prof.get("gpu_renderer"):
                base[17] = str(prof["gpu_renderer"])
            if prof.get("gpu_version"):
                base[18] = str(prof["gpu_version"])
            if prof.get("model"):
                base[25] = str(prof["model"])
        base.update({
            3:   datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            4:   "free fire",
            5:   1 if plat_str in ("1", "4") else plat_int,
            7:   str(game_version or Config.GAME_VERSION),
            11:  "WIFI",
            19:  str(device_id),
            20:  str(client_ip),
            21:  str(lang_code),
            22:  str(open_id),
            23:  plat_str,
            26:  region_raw,
            29:  str(access_token),
            30:  1,
            42:  "WIFI",
            73:  2,
            76:  1,
            78:  3,
            79:  2,
            81:  "64",
            83:  Config.GAME_VERSION_CODE,
            85:  3,
            86:  "OpenGLES2",
            87:  4095,
            88:  plat_int,
            90:  area_city,
            91:  area_state,
            92:  random.randint(5000, 9000),
            93:  "android",
            95:  111207,
            97:  1,
            98:  0,
            99:  plat_str,
            100: plat_str,
            102: _FIELD_102_BYTES,
            107: sign,
        })
        get_login_data = dict(base)
        get_login_data[99] = "0"
        get_login_data[103] = 1
        return create_proto(base), create_proto(get_login_data)

    install_prefix = str(prof.get("install_dir_prefix") or "~~AQRclkSvUtZzKYfkOEv3TQ==")
    install_suffix = str(prof.get("install_dir_suffix") or "ZIjFIh7IC8dQE5ZWXuRsLg==")
    carrier = str(prof.get("carrier") or "airtel")
    network_type = str(prof.get("network_type") or "WIFI")
    storage_total = int(prof.get("storage_total", 106805) or 106805)
    storage_avail = int(prof.get("storage_avail", 28887) or 28887)
    storage_free = int(prof.get("storage_free", 29411) or 29411)
    device_model_full = str(prof.get("device_model_full") or prof.get("model") or "OPPO CPH2643")
    sys_sw = str(prof.get("system_software") or "Android OS 16 / API-36 (BP2A.250605.015/U.R4T2.10f5e63_15d6fa7)")
    gpu_renderer = str(prof.get("gpu_renderer") or "Mali-G68 MC4")
    gpu_version = str(prof.get("gpu_version") or "OpenGL ES 3.2 v1.r49p1-03bet0")

    base = {
        3:   now_str_val,
        4:   "free fire",
        5:   4,
        7:   Config.GAME_VERSION,
        8:   sys_sw,
        9:   "Handheld",
        10:  carrier,
        11:  network_type,
        12:  int(prof.get("screen_width", 2412) or 2412),
        13:  int(prof.get("screen_height", 1080) or 1080),
        14:  str(prof.get("screen_dpi") or "480"),
        15:  str(prof.get("processor_details") or "ARM64 FP ASIMD AES | 2600 | 8"),
        16:  int(prof.get("memory", 7538) or 7538),
        17:  gpu_renderer,
        18:  gpu_version,
        19:  str(device_id),
        20:  str(client_ip),
        21:  str(lang_code),
        22:  str(open_id),
        23:  "4",
        24:  "Handheld",
        25:  device_model_full,
        26:  reg_server,
        29:  str(access_token),
        30:  1,
        41:  carrier,
        42:  network_type,
        57:  "1ac4b80ecf0478a44203bf8fac6120f5",
        60:  storage_total,
        61:  storage_avail,
        62:  int(prof.get("metric_62", 851) or 851),
        64:  storage_free,
        65:  storage_total,
        66:  storage_free,
        67:  storage_total,
        73:  3,
        74:  f"/data/app/{install_prefix}/com.garena.game.ffi-{install_suffix}/lib/arm64",
        76:  3,
        77:  f"8f5243298552d35a99f44ee9a6bb3b6f|/data/app/{install_prefix}/com.garena.game.ffi-{install_suffix}/base.apk",
        78:  3,
        79:  2,
        81:  "64",
        83:  Config.GAME_VERSION_CODE,
        85:  3,
        86:  str(prof.get("gl_mode") or "OpenGLES2"),
        87:  8191,
        88:  4,
        92:  int(prof.get("metric_92", 7996) or 7996),
        93:  "android",
        94:  Config.NATIVE_94_LOGIN,
        95:  int(prof.get("metric_95", 62000000) or 62000000),
        96:  str(prof.get("cur_rate") or '{"cur_rate":[60,90,120],"support_etc2":false}'),
        98:  1,
        99:  "4",
        100: "4",
        102: "",
        104: int(prof.get("metric_104", 45586) or 45586),
        105: 1,
        106: Config.NATIVE_106,
        107: Config.DEFAULT_VERCFG_SIGN,
    }

    get_login_data = dict(base)
    get_login_data[94] = Config.NATIVE_94_LOGIN_DATA
    get_login_data[99] = "0"

    return create_proto(base), create_proto(get_login_data)


def apply_account_bio(jwt_token: str, server_url: str, bio_text: str, release_ver: str = Config.RELEASE_VER, session: Optional[requests.Session] = None) -> bool:
    cli = GarenaClient(session=session)
    try:
        return cli.update_bio(bio_text, jwt_token, server_url, release_version=release_ver)
    finally:
        if session is None:
            try:
                cli.session.close()
            except Exception:
                pass


class GarenaClient:
    def __init__(self, session: Optional[requests.Session] = None, proxy_url: Optional[str] = None):
        self.proxy_url = proxy_url
        self.session = session or _build_session(proxy_url=proxy_url)
        self.last_error: str = ""
        self.last_rate_limited: bool = False
        self._grant_banned: bool = False
        self.last_registered_name: str = ""

    def switch_proxy(self, new_proxy: Optional[str]) -> None:
        self.proxy_url = new_proxy
        if new_proxy:
            self.session.proxies.update({"http": new_proxy, "https": new_proxy})
        else:
            self.session.proxies.clear()

    def _post_rotating(
        self,
        url: str,
        headers: Dict[str, str],
        raw_proto: bytes,
        timeout: Any = (5, 8),
    ) -> requests.Response:
        """Exact L.z: encrypt plaintext proto with AES key idx 0,1,2; next key only on HTTP 500."""
        last_resp: Optional[requests.Response] = None
        for idx in range(len(AES_KEYS)):
            cipher = AES.new(AES_KEYS[idx], AES.MODE_CBC, AES_IVS[idx])
            payload = cipher.encrypt(pad(raw_proto, AES.block_size))
            resp = self.session.post(url, headers=headers, data=payload, verify=False, timeout=timeout)
            last_resp = resp
            if resp.status_code != 500 or idx == len(AES_KEYS) - 1:
                return resp
        return last_resp

    def _datadome_cookie(self, device_profile: Optional[Dict[str, Any]], request_url: str) -> Optional[str]:
        try:
            prof = device_profile if isinstance(device_profile, dict) else {}
            brand = str(prof.get("brand") or (str(prof.get("model") or "OPPO").split()[0] or "OPPO"))
            model = str(prof.get("ua_model") or prof.get("model") or "CPH2643")
            android_ver = str(prof.get("android_ver") or "16")
            screen_width = int(prof.get("screen_width", 2412) or 2412)
            screen_height = int(prof.get("screen_height", 1080) or 1080)
            screen_dpi = str(prof.get("screen_dpi") or "480")
            model_u = model.replace(" ", "_")
            fgp = f"{brand}/{model_u}/{model_u}:{android_ver}/AP3A.240617.008/release:user/release-keys"
            events = '[{"id":1, "message":"response validation", "source":"sdk", "date":%d}]' % int(time.time() * 1000)
            q = [
                ("cid", ""), ("ddv", "1.13.9"), ("ddvc", "4.0.42"), ("ddk", Config.DATADOME_KEY),
                ("request", request_url), ("os", "Android"), ("osr", android_ver),
                ("osn", model), ("osv", android_ver), ("ua", "okhttp/4.12.0"),
                ("screen_x", str(screen_width)), ("screen_y", str(screen_height)), ("screen_d", screen_dpi),
                ("events", events), ("camera", '{"auth":"false", "info":"{}"}'),
                ("mdl", model), ("prd", model_u), ("mnf", brand), ("dev", model_u), ("hrd", model_u),
                ("fgp", fgp), ("tgs", "release-keys"), ("inte", "android-java-okhttp"),
            ]
            body = urlencode(q)
            hdrs = {
                "Host": "api-sdk.datadome.co",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept-Encoding": "gzip",
                "User-Agent": "okhttp/4.12.0",
            }
            r = self.session.post(Config.URL_DATADOME_SDK, headers=hdrs, data=body, verify=False, timeout=(8, 10))
            if r.status_code == 200:
                rj = r.json()
                if rj.get("status") == 200:
                    cookie = str(rj.get("cookie") or "")
                    if cookie:
                        tok = cookie.split(";")[0]
                        if not tok.startswith("datadome="):
                            tok = "datadome=" + tok
                        return tok
        except Exception:
            pass
        return None

    def register_account(
        self,
        password: str,
        gop_url: str,
        app_version: str,
        release_version: str = Config.RELEASE_VER,
        game_version: str = Config.GAME_VERSION,
        lang: Optional[str] = None,
        region: str = "BD",
        retries: Optional[int] = None,
        device_profile: Optional[Dict[str, Any]] = None,
    ) -> Optional[int]:
        global _LAST_REG_AT, _REG_COOLDOWN_UNTIL
        urls = [Config.URL_GUEST_REGISTER]
        if gop_url and "connect.garena.com" in str(gop_url):
            alt = f"{str(gop_url).rstrip('/')}/api/v2/oauth/guest:register"
            if alt not in urls:
                urls.append(alt)

        # Exact P.j compact body order: {"app_id":100067,"client_type":2,"password":"...","source":2}
        data_str = (
            '{"app_id":100067,"client_type":2,"password":' + json.dumps(str(password))
            + ',"source":2}'
        )
        sig = hmac.new(Config.API_SECRET_KEY.encode(), data_str.encode(), hashlib.sha256).hexdigest()

        if retries is None:
            retries = 3

        bad_proxies = set()
        self.last_rate_limited = False
        self.last_error = ""

        for attempt in range(retries):
            if _gen_cancelled():
                return None
            # Serialize and space out guest:register requests across all workers.
            with _REG_LOCK:
                while True:
                    if _gen_cancelled():
                        return None
                    now = time.time()
                    wait_until = max(
                        _LAST_REG_AT + _REG_MIN_GAP + random.uniform(0.1, 0.5),
                        _REG_COOLDOWN_UNTIL,
                    )
                    gap = wait_until - now
                    if gap <= 0:
                        break
                    if _gen_sleep(min(gap, 1.0)):
                        return None
                _LAST_REG_AT = time.time()

            res_uid, retry_after = self._send_register_once(
                urls[attempt % len(urls)], data_str, sig, lang, region,
                device_profile=device_profile,
            )

            if isinstance(res_uid, int):
                return res_uid

            err_low = self.last_error.lower()
            is_rate = ("429" in err_low or "1006" in err_low or "too_many_requests" in err_low)
            is_proxy_fail = ("proxy" in err_low or "timed out" in err_low or "connection" in err_low)
            is_5xx = any(code in err_low for code in ("http 500", "http 502", "http 503", "http 504"))

            if self.proxy_url and (is_rate or is_proxy_fail or is_5xx):
                bad_proxies.add(self.proxy_url)
                nxt = _pick_egress_proxy(exclude=bad_proxies)
                if nxt and nxt not in bad_proxies:
                    self.switch_proxy(nxt)
                    continue
                self.switch_proxy(None)
                continue

            if is_rate:
                self.last_rate_limited = True
                try:
                    wait_s = max(6.0, min(60.0, float(retry_after))) if retry_after else min(22.0, 6.0 * (attempt + 1))
                except Exception:
                    wait_s = min(22.0, 6.0 * (attempt + 1))
                with _REG_LOCK:
                    _REG_COOLDOWN_UNTIL = max(_REG_COOLDOWN_UNTIL, time.time() + wait_s)
                retry_note = f" (Retry-After: {retry_after})" if retry_after else ""
                self.last_error = f"Rate-limited (429){retry_note} — backing off {wait_s:.0f}s: {self.last_error}"
                if attempt + 1 < retries:
                    if _gen_sleep(wait_s):
                        return None
                    continue
                return None

            if is_5xx:
                with _REG_LOCK:
                    _REG_COOLDOWN_UNTIL = max(_REG_COOLDOWN_UNTIL, time.time() + 2.0 + attempt)
            if attempt + 1 < retries:
                if _gen_sleep(0.5 * (attempt + 1)):
                    return None

        return None

    def _send_register_once(
        self, url: str, data_str: str, sig: str, lang: Optional[str], region: str,
        device_profile: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Optional[int], Optional[str]]:
        headers = {
            "Connection": "Keep-Alive",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Content-Type": "application/json; charset=utf-8",
            "Host": "100067.connect.garena.com",
            "User-Agent": _make_msdk_ua(lang=lang, region=region, device_profile=device_profile),
            "Authorization": f"Signature {sig}",
        }
        try:
            resp = self.session.post(url, headers=headers, data=data_str, verify=False, timeout=(12, 15))
            if resp.status_code == 403:
                cookie = self._datadome_cookie(device_profile, url)
                if cookie:
                    headers = dict(headers)
                    headers["Cookie"] = cookie
                    if _gen_sleep(0.3):
                        return None, None
                    resp = self.session.post(url, headers=headers, data=data_str, verify=False, timeout=(12, 15))
            if resp.status_code == 200:
                rj = resp.json()
                data = rj.get("data") if isinstance(rj.get("data"), dict) else {}
                uid = data.get("uid") or rj.get("uid")
                if uid:
                    return int(uid), None
                err_c = rj.get("error") or rj.get("error_code") or rj.get("code") or ""
                self.last_error = f"guest:register missing uid ({err_c}): {str(rj)[:120]}"
                return None, None
            ra = resp.headers.get("Retry-After")
            if resp.status_code == 429:
                self.last_error = f"guest:register HTTP 429: {resp.text[:120]}"
                return None, ra
            self.last_error = f"guest:register HTTP {resp.status_code}: {resp.text[:120]}"
            return None, ra
        except Exception as exc:
            self.last_error = f"guest:register exc: {str(exc)[:120]}"
            return None, None

    def _parse_token_grant_response(self, rj: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(rj, dict):
            return None
        data = rj.get("data") if isinstance(rj.get("data"), dict) else rj
        open_id = data.get("open_id") or rj.get("open_id")
        access_token = data.get("access_token") or rj.get("access_token")
        if open_id and access_token:
            try:
                platform = int(data.get("platform", rj.get("platform", 4)) or 4)
            except Exception:
                platform = 4
            return {"open_id": str(open_id), "access_token": str(access_token), "platform": platform}
        return None

    def _token_grant_is_banned(self, rj: Any) -> bool:
        try:
            if not isinstance(rj, dict):
                return False
            data = rj.get("data") if isinstance(rj.get("data"), dict) else {}
            ec = rj.get("error_code", rj.get("code", rj.get("errno", data.get("error_code", 0))))
            try:
                ec_i = int(ec or 0)
            except Exception:
                ec_i = 0
            if ec_i in (1013, 1014, 1015, 10013, 10014, 10015, 4026531857):
                return True
            msg = str(rj.get("error_message") or rj.get("message") or rj.get("error") or "").lower()
            return any(w in msg for w in ("ban", "suspend", "frozen", "terminated", "protection bypass"))
        except Exception:
            return False

    def _grant_token_form(
        self, uid: Any, password: str, oauth_device_id: str, lang: Optional[str], region: str,
        device_profile: Optional[Dict[str, Any]], retries: int = 3,
    ) -> Optional[Dict[str, Any]]:
        """Exact L.p step 1: form flow against ep[7] (/oauth/guest/token/grant)."""
        device_id = str(oauth_device_id or "").strip() or f"02-{uuid.uuid4()}"
        uid_s = str(uid)
        body = urlencode([
            ("uid", uid_s),
            ("password", str(password)),
            ("response_type", "token"),
            ("client_type", "2"),
            ("device_id", device_id),
            ("client_secret", Config.CLIENT_SECRET),
            ("client_id", str(Config.APP_ID)),
        ])
        headers = {
            "Host": "100067.connect.garena.com",
            "User-Agent": _make_msdk_ua(lang=lang, region=region, device_profile=device_profile),
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Connection": "Keep-Alive",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        for attempt in range(retries):
            try:
                resp = self.session.post(Config.URL_TOKEN_GRANT_FORM, headers=headers, data=body, verify=False, timeout=(12, 18))
                if resp.status_code == 403:
                    self._grant_banned = True
                    self.last_error = "token:grant form HTTP 403"
                    return None
                if resp.status_code == 200:
                    try:
                        rj = resp.json()
                    except Exception:
                        rj = None
                    if self._token_grant_is_banned(rj):
                        self._grant_banned = True
                        self.last_error = "token:grant banned"
                        return None
                    tok = self._parse_token_grant_response(rj)
                    if tok:
                        return tok
                    self.last_error = f"token:grant form missing fields: {str(rj)[:120]}"
                elif resp.status_code == 429:
                    self.last_rate_limited = True
                    self.last_error = f"token:grant form HTTP 429: {resp.text[:120]}"
                    time.sleep(2.0)
                else:
                    self.last_error = f"token:grant form HTTP {resp.status_code}: {resp.text[:120]}"
            except Exception as exc:
                self.last_error = f"token:grant form exc: {str(exc)[:120]}"
            if attempt + 1 < retries:
                time.sleep(0.35 * (attempt + 1))
        return None

    def grant_token(
        self,
        uid: int,
        password: str,
        gop_url: str,
        app_version: str,
        release_version: str = Config.RELEASE_VER,
        game_version: str = Config.GAME_VERSION,
        lang: Optional[str] = None,
        region: str = "BD",
        retries: int = 3,
        oauth_device_id: Optional[str] = None,
        device_profile: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Exact L.p: form flow first (3 tries), then signed JSON (3 tries)."""
        self._grant_banned = False
        dev_id = str(oauth_device_id or "").strip() or f"02-{uuid.uuid4()}"

        tok = self._grant_token_form(uid, password, dev_id, lang, region, device_profile, retries=retries)
        if tok:
            return tok
        if self._grant_banned:
            return None

        urls = [Config.URL_TOKEN_GRANT]
        if gop_url and "connect.garena.com" in str(gop_url):
            alt = f"{str(gop_url).rstrip('/')}/api/v2/oauth/guest/token:grant"
            if alt not in urls:
                urls.append(alt)

        uid_txt = str(uid).strip()
        uid_json = str(int(uid_txt)) if uid_txt.isdigit() else json.dumps(uid_txt)
        # Exact L.p signed JSON order (compact, uid numeric).
        signed_body = (
            '{"client_id":100067,"client_secret":' + json.dumps(Config.CLIENT_SECRET)
            + ',"client_type":2,"device_id":' + json.dumps(dev_id)
            + ',"password":' + json.dumps(str(password))
            + ',"response_type":"token","uid":' + uid_json + '}'
        )
        sig = hmac.new(Config.API_SECRET_KEY.encode(), signed_body.encode(), hashlib.sha256).hexdigest()

        bad_proxies = set()
        ra_hdr = None
        for attempt in range(retries):
            url = urls[attempt % len(urls)]
            headers = {
                "Connection": "Keep-Alive",
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
                "Content-Type": "application/json; charset=utf-8",
                "Host": "100067.connect.garena.com",
                "User-Agent": _make_msdk_ua(lang=lang, region=region, device_profile=device_profile),
                "Authorization": f"Signature {sig}",
            }
            try:
                resp = self.session.post(url, headers=headers, data=signed_body, verify=False, timeout=(12, 18))
                if resp.status_code == 403:
                    self._grant_banned = True
                    self.last_error = "token:grant HTTP 403"
                    return None
                if resp.status_code == 200:
                    try:
                        rj = resp.json()
                    except Exception:
                        rj = None
                    if self._token_grant_is_banned(rj):
                        self._grant_banned = True
                        self.last_error = "token:grant banned"
                        return None
                    tok = self._parse_token_grant_response(rj)
                    if tok:
                        return tok
                    self.last_error = f"token:grant missing fields: {str(rj)[:120]}"
                else:
                    ra_hdr = resp.headers.get("Retry-After")
                    self.last_error = f"token:grant HTTP {resp.status_code}: {resp.text[:120]}"
            except Exception as exc:
                self.last_error = f"token:grant exc: {str(exc)[:120]}"

            err_low = self.last_error.lower()
            is_rate = ("429" in err_low or "1006" in err_low or "too_many_requests" in err_low)
            if self.proxy_url and (is_rate or "proxy" in err_low or "timed out" in err_low):
                bad_proxies.add(self.proxy_url)
                nxt = _pick_egress_proxy(exclude=bad_proxies)
                if nxt and nxt not in bad_proxies:
                    self.switch_proxy(nxt)
                    continue
                if "proxy" in err_low or "timed out" in err_low:
                    self.switch_proxy(None)
                    continue
            if is_rate:
                self.last_rate_limited = True
                retry_note = f" (Retry-After: {ra_hdr})" if ra_hdr else ""
                self.last_error = f"Rate-limited (429){retry_note}: {self.last_error}"
                time.sleep(2.5)
                continue
            if attempt + 1 < retries:
                time.sleep(0.4 * (attempt + 1))
        return None

    def major_register(
        self, release_v: str, access_token: str, open_id: str, name: str,
        game_version: str, login_url: str, lang: str = "en", retries: int = 3
    ) -> bool:
        base = str(login_url or "").rstrip("/")
        url = f"{base}/MajorRegister"
        # Exact P.j field 14: NativeBridge.h(open_id) repeats 8-byte keystream.
        oid_b = str(open_id or "").encode("utf-8")
        field14 = bytes(b ^ KEYSTREAM[i % len(KEYSTREAM)] for i, b in enumerate(oid_b))
        current_name = str(name)
        self.last_registered_name = ""

        def _build(name_val: str) -> bytes:
            fields = {
                1: name_val,
                2: access_token,
                3: open_id,
                5: 102000007,
                6: 4,
                7: 1,
                13: 1,
                14: field14,
                15: lang,
                16: 1,
                22: FIELD_22,
            }
            return create_proto(fields)

        hdrs = _headers_f(access_token, base, "OB56", "application/octet-stream", None, "2022.3.47f1")
        for i2 in range(3):
            proto = _build(current_name)
            try:
                resp = self._post_rotating(url, hdrs, proto, timeout=(15, 15))
            except Exception as exc:
                self.last_error = f"MajorRegister exc: {str(exc)[:100]}"
                return False
            if resp.status_code == 200:
                body = resp.content
                suggested = None
                if len(body) >= 2 and (body[0] & 0xFF) == 74:  # 0x4A
                    ln = body[1] & 0xFF
                    if ln + 2 <= len(body):
                        try:
                            suggested = body[2:2 + ln].decode("utf-8")
                        except Exception:
                            suggested = None
                if suggested:
                    if suggested == current_name:
                        self.last_registered_name = current_name
                        return True
                    confirm_proto = _build(suggested)
                    try:
                        resp2 = self._post_rotating(url, hdrs, confirm_proto, timeout=(15, 15))
                    except Exception as exc:
                        self.last_error = f"MajorRegister exc: {str(exc)[:100]}"
                        return False
                    if resp2.status_code == 200:
                        self.last_registered_name = suggested
                        return True
                    self.last_error = f"MajorRegister confirm HTTP {resp2.status_code}"
                    return False
                self.last_registered_name = current_name
                return True
            body_txt = ""
            try:
                body_txt = resp.content.decode("utf-8", errors="ignore")
            except Exception:
                pass
            if "dirty" not in body_txt.lower():
                self.last_error = f"MajorRegister HTTP {resp.status_code}"
                return False
            current_name = generate_random_name(None)
            if i2 + 1 < 3:
                time.sleep(0.25 * (i2 + 1))
        self.last_registered_name = current_name
        return True

    def major_login(
        self, payload: bytes, login_url: str, release_version: str, retries: int = 3,
        access_token: Optional[str] = None, client_ip: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        url = f"{str(login_url or '').rstrip('/')}/MajorLogin"
        for attempt in range(retries):
            hdrs = _headers_f(
                access_token or "", login_url, release_version,
                "application/x-www-form-urlencoded", client_ip, "2018.4.12f1",
            )
            try:
                resp = self._post_rotating(url, hdrs, payload, timeout=(15, 20))
            except Exception as exc:
                self.last_error = f"MajorLogin exc: {str(exc)[:100]}"
                if attempt + 1 < retries:
                    time.sleep(0.25 * (attempt + 1))
                continue

            content = resp.content
            text_u = content.decode("utf-8", errors="ignore")
            text_low = text_u.lower()
            if any(w in text_low for w in (
                "account banned", "account_ban", "err_ban", "protection bypass", "suspended", "frozen"
            )):
                self.last_error = "MajorLogin blocked/banned response"
                return None

            code = resp.status_code
            if code != 200 or len(content) < 40:
                self.last_error = f"MajorLogin HTTP {code} len={len(content)}"
                if attempt + 1 < retries:
                    time.sleep(2.5 if code == 429 else 0.25 * (attempt + 1))
                continue

            # Exact L.v parse order: offset 64 first, then 0, then scan around 8/10, then JWT regex.
            selected_map: Dict[str, Any] = {}
            selected_off = 0
            f8: Any = None
            if len(content) > 64:
                m64 = decode_protobuf_dict(content[64:])
                if m64:
                    selected_map = m64
                    selected_off = 64
                    f8 = _pd_get(m64, 8)
            if not (isinstance(f8, str) and f8.startswith("eyJ")):
                m0 = decode_protobuf_dict(content)
                r0 = _decode_raw_fields(content)
                f8_0 = _pd_get(m0, 8)
                if (isinstance(f8_0, str) and f8_0.startswith("eyJ")) or (22 in r0 and 23 in r0):
                    selected_map = m0
                    selected_off = 0
                    f8 = f8_0
            if not (isinstance(f8, str) and f8.startswith("eyJ")):
                best = None
                best_score = -1
                best_off = 0
                for off in _PROTO_SCAN_OFFSETS:
                    if off >= len(content):
                        continue
                    m = decode_protobuf_dict(content[off:])
                    if not m:
                        continue
                    v8 = _pd_get(m, 8)
                    if not (isinstance(v8, str) and v8.startswith("eyJ")):
                        continue
                    score = len(m) + 100 + (50 if _pd_get(m, 10) is not None else 0)
                    if score > best_score:
                        best = m
                        best_score = score
                        best_off = off
                if best is not None:
                    selected_map = best
                    selected_off = best_off
                    f8 = _pd_get(best, 8)
            if not (isinstance(f8, str) and f8.startswith("eyJ")):
                m = re.search(r"eyJ[A-Za-z0-9_\-.=]+", text_u)
                if not m:
                    m = re.search(r"eyJ[A-Za-z0-9_\-.=]+", content.decode("latin1", errors="ignore"))
                if m:
                    f8 = m.group(0)
                    selected_map = dict(selected_map)
                    selected_map["8"] = {"type": "str", "data": f8}
            if not (isinstance(f8, str) and f8.startswith("eyJ") and len(f8) > 10):
                self.last_error = "MajorLogin protobuf missing JWT"
                if attempt + 1 < retries:
                    time.sleep(0.15)
                continue

            jwt = f8
            jwt_payload = _decode_jwt_payload(jwt)
            raw = _decode_raw_fields(content[selected_off:])
            ak, iv = _raw_key_iv_from_fields(raw)
            if ak is None or iv is None:
                for off in _PROTO_SCAN_OFFSETS:
                    if off >= len(content):
                        continue
                    raw2 = _decode_raw_fields(content[off:])
                    ak, iv = _raw_key_iv_from_fields(raw2)
                    if ak is not None and iv is not None:
                        break
            server_url_raw = _prefix_https(_pd_get(selected_map, 10))
            server_time = _pd_get(selected_map, 21)
            try:
                server_time_i = int(server_time or 0)
            except Exception:
                server_time_i = 0
            if server_time_i <= 0:
                server_time_i = int(time.time())
            account_id = jwt_payload.get("account_id")
            if account_id is None or str(account_id) == "":
                account_id = _pd_get(selected_map, 1) or ""
            lock_region = str(jwt_payload.get("lock_region") or jwt_payload.get("noti_region") or "")

            best = selected_map
            best["__RAW_HEX__"] = content.hex()
            best["__OFFSET__"] = selected_off
            best["__JWT__"] = jwt
            best["__ACCOUNT_ID__"] = str(account_id)
            best["__LOCK_REGION__"] = lock_region
            best["__SERVER_URL__"] = server_url_raw
            best["__SERVER_TIME__"] = server_time_i
            if ak is not None and iv is not None:
                best["__AES_AK__"] = ak
                best["__IV_I__"] = iv
            if server_url_raw:
                best["10"] = {"type": "str", "data": server_url_raw}
            return best

            # unreachable
        return None

    def choose_region(
        self, region: str, jwt_token: str, login_url: str, release_version: str,
        client_ip: Optional[str] = None, retries: int = 1,
    ) -> bool:
        region_code = str(region or "").upper()
        base = _prefix_https(login_url).rstrip("/")
        url = f"{base}/ChooseRegion"
        proto = create_proto({1: region_code})
        hdrs = _headers_f(
            jwt_token, base, release_version,
            "application/x-www-form-urlencoded", client_ip, "2022.3.47f1",
        )
        hdrs["Expect"] = "100-continue"
        for attempt in range(retries):
            try:
                r = self._post_rotating(url, hdrs, proto, timeout=(12, 15))
                if r.status_code == 200:
                    return True
                self.last_error = f"ChooseRegion HTTP {r.status_code}"
            except Exception as exc:
                self.last_error = f"ChooseRegion exc: {str(exc)[:100]}"
            if attempt + 1 < retries:
                time.sleep(0.2 * (attempt + 1))
        return False

    def choose_newbie_choice(
        self, access_token: str, jwt_token: str, login_url: str, release_version: str,
        account_id: Any = None, client_ip: Optional[str] = None, region: str = "BD",
    ) -> bool:
        auth_token = jwt_token or access_token
        acc_val = account_id
        if acc_val is None or str(acc_val).strip() == "":
            acc_val = _jwt_account_id(jwt_token)
        try:
            acc_int = int(str(acc_val).strip()) if str(acc_val).strip().isdigit() else 1
        except Exception:
            acc_int = 1
        if acc_int <= 0:
            acc_int = 1
        proto = create_proto({1: acc_int, 2: 1, 3: 1})
        base = _prefix_https(login_url).rstrip("/")
        url = f"{base}/ChooseNewbieChoice"
        hdrs = _headers_g(auth_token, base, release_version, "2022.3.47f1")
        hdrs.update(_client_ip_headers(client_ip))
        try:
            r = self._post_rotating(url, hdrs, proto, timeout=(12, 15))
            return r.status_code == 200
        except Exception as exc:
            self.last_error = f"ChooseNewbieChoice exc: {str(exc)[:100]}"
            return False

    def update_bio(
        self, bio_text: str, jwt_token: str, server_url: str,
        release_version: str = Config.RELEASE_VER, client_ip: Optional[str] = None,
    ) -> bool:
        clean_bio = str(bio_text or "").strip()[:60]
        if not clean_bio or not jwt_token or not server_url:
            return False
        base = _prefix_https(server_url).rstrip("/")
        url = f"{base}/UpdateSocialBasicInfo"
        proto = create_proto({2: 17, 8: clean_bio, 9: 1})
        hdrs = _headers_g(jwt_token, base, release_version, "2022.3.47f1")
        hdrs.update(_client_ip_headers(client_ip))
        try:
            r = self._post_rotating(url, hdrs, proto, timeout=(10, 10))
            return r.status_code == 200
        except Exception as exc:
            self.last_error = f"UpdateSocialBasicInfo exc: {str(exc)[:100]}"
            return False

    def _clan_error_from_response(self, resp: requests.Response) -> Optional[str]:
        """Exact C0042x.a error extraction."""
        try:
            raw = resp.content or b""
            if not raw:
                return None
            text = raw.decode("utf-8", errors="replace")
            if text.startswith("{"):
                try:
                    j = json.loads(text)
                    if isinstance(j, dict):
                        if "ok" in j and not bool(j.get("ok")):
                            return str(j.get("error") or j.get("message") or "ok=false")
                        if "code" in j:
                            try:
                                if int(j.get("code") or 0) != 0:
                                    return f"code={j.get('code')} {j.get('message', '')}".strip()
                            except Exception:
                                pass
                except Exception:
                    pass
            up = text.upper()
            if "ALREADY_IN_CLAN" in up:
                return None
            if "APPLY_FULL" in up or "CLAN_APPLY_LIST_FULL" in up:
                return "APPLY_FULL (Pending request queue is full on Approval guild)"
            if "CLAN_FULL" in up:
                return "CLAN_FULL (Guild member slots are full)"
            if "CLAN_LEVEL_LIMIT" in up:
                return "CLAN_LEVEL_LIMIT (Bot level too low for guild)"
            if "CLAN_NOT_FOUND" in up:
                return "CLAN_NOT_FOUND (Guild ID does not exist)"
            if "INVALID_CLAN" in up:
                return "INVALID_CLAN (Invalid Guild ID)"
            if "PERMISSION_DENIED" in up:
                return "PERMISSION_DENIED (Join restricted by guild settings)"
            if "ERR_CLAN" in up or "ERR_APPLY" in up:
                return text.strip()[:160] or "ERR_CLAN"
        except Exception:
            pass
        return None

    def _clan_is_member(
        self, clan_id: int, jwt_token: str, base: str,
        release_version: Optional[str], account_id: Any,
    ) -> bool:
        """Exact C0042x.h fallback: GetPlayerPersonalShow(1=account_id) -> field6 -> field1 == clan_id."""
        try:
            acct = int(str(account_id or "0").strip())
            cid = int(clan_id)
        except Exception:
            return False
        if acct <= 0 or cid <= 0:
            return False
        try:
            proto = create_proto({1: acct})
            hdrs = _headers_g(jwt_token, base, "OB56", "2022.3.47f1")
            hdrs["Content-Type"] = "application/octet-stream"
            r = self._post_rotating(f"{base}/GetPlayerPersonalShow", hdrs, proto, timeout=(8, 8))
            if r.status_code != 200 or len(r.content) < 10:
                return False
            raw = _decode_raw_fields(r.content)
            f6 = raw.get(6)
            if isinstance(f6, (bytes, bytearray)) and len(f6) > 0:
                inner = _decode_raw_fields(bytes(f6))
                v = inner.get(1)
                if isinstance(v, int) and v == cid:
                    return True
        except Exception:
            pass
        return False

    def _clan_is_pending(self, clan_id: int, jwt_token: str, base: str) -> bool:
        """Exact C0042x.d: GetClanMainPageInfo {1: clan_id, 2: 1} -> field1 -> field9 == 2."""
        try:
            proto = create_proto({1: int(clan_id), 2: 1})
            hdrs = _headers_g(jwt_token, base, "OB56", "2022.3.47f1")
            hdrs["Content-Type"] = "application/octet-stream"
            r = self._post_rotating(f"{base}/GetClanMainPageInfo", hdrs, proto, timeout=(8, 8))
            if r.status_code != 200 or len(r.content) < 10:
                return False
            raw = _decode_raw_fields(r.content)
            f1 = raw.get(1)
            if isinstance(f1, (bytes, bytearray)) and len(f1) > 0:
                inner = _decode_raw_fields(bytes(f1))
                return inner.get(9) == 2
        except Exception:
            pass
        return False

    def _external_join(
        self, cid: int, clan_id: str, region: str, uid: Any, password: Any,
        jwt_token: str, base: str, release_version: Optional[str], account_id: Any,
    ) -> Tuple[bool, str]:
        """Exact C0042x.e external fallback via ep[1]."""
        try:
            reg = str(region or "IND").upper() or "IND"
            q = urlencode([
                ("uid", str(uid)),
                ("pass", str(password)),
                ("clan_id", str(clan_id)),
                ("region", reg),
            ])
            ext_url = str(getattr(Config, "EXTERNAL_JOIN_URL", "") or "").strip()
            if not ext_url:
                return False, "External join disabled"
            url = f"{ext_url}?{q}"
            r = self.session.get(url, verify=False, timeout=(12, 12))
            if r.status_code != 200:
                return False, f"External join HTTP {r.status_code}"
            body_txt = str(getattr(r, "text", "") or "")
            if body_txt.startswith("{"):
                try:
                    j = json.loads(body_txt)
                    ok_val = j.get("ok", j.get("success", True))
                    if not bool(ok_val):
                        err = j.get("error") or j.get("message") or "External API rejected"
                        return False, f"External join failed: {err}"
                except Exception:
                    pass
            if self._clan_is_member(cid, jwt_token, base, release_version, account_id):
                return True, f"External API joined Guild {clan_id} (verified)"
            return True, f"External join request sent for Guild {clan_id} (Pending Approval)"
        except Exception as exc:
            return False, f"Join error: {str(exc)[:120]}"

    def join_clan_detailed(
        self, clan_id: Any, jwt_token: str, server_url: str,
        release_version: str = Config.RELEASE_VER, uid: Any = None, password: Any = None,
        region: Optional[str] = None, client_ip: Optional[str] = None,
        account_id: Any = None, allow_external: bool = True,
    ) -> Tuple[bool, str]:
        cid_str = str(clan_id or "").strip()
        if not cid_str.isdigit():
            return False, f"Invalid Guild ID: {cid_str}"
        try:
            cid_int = int(cid_str)
        except Exception:
            return False, f"Invalid numeric Guild ID: {cid_str}"
        if cid_int <= 0:
            return False, f"Invalid Guild ID: {cid_str}"

        reg_upper = str(region or "IND").strip().upper() or "IND"
        reg_x = normalize_region(reg_upper)
        default_base = "https://clientbp.freefireind.in" if reg_x == "IND" else "https://clientbp.ppmainecoonghj.com"
        base = default_base
        srv = _prefix_https(server_url)
        if srv:
            if not (reg_x == "IND" and "ppmainecoonghj.com" in srv):
                base = srv
        base = base.rstrip("/")
        rel = str(release_version or "OB56")
        acct_id = account_id if (account_id is not None and str(account_id) != "") else _jwt_account_id(jwt_token)

        direct_msg = "Guild join request failed"
        if jwt_token and base:
            try:
                proto = create_proto({1: cid_int})
                hdrs = _headers_g(jwt_token, base, rel, "2018.4.12f1")
                hdrs["Content-Type"] = "application/octet-stream"
                r = self._post_rotating(f"{base}/RequestJoinClan", hdrs, proto, timeout=(12, 12))
                if r.status_code == 200:
                    err = self._clan_error_from_response(r)
                    if err is not None:
                        direct_msg = f"Server rejected join: {err}"
                        up_err = str(err).upper()
                        if "ALREADY_IN" in up_err or "SAME_CLAN" in up_err:
                            if self._clan_is_member(cid_int, jwt_token, base, rel, acct_id):
                                return True, f"Already in Guild {cid_str} (verified member)"
                            if self._clan_is_pending(cid_int, jwt_token, base):
                                return True, f"Join request already pending for Guild {cid_str} (Pending Approval)"
                    else:
                        if self._clan_is_member(cid_int, jwt_token, base, rel, acct_id):
                            return True, f"Joined Guild {cid_str} (verified member)"
                        if self._clan_is_pending(cid_int, jwt_token, base):
                            return True, f"Join request sent to Guild {cid_str} (Pending Approval)"
                        direct_msg = f"Join did not complete on Open Guild {cid_str} (not a member)"
                else:
                    try:
                        msg_txt = (r.content or b"").decode("utf-8", errors="replace").strip()[:120]
                    except Exception:
                        msg_txt = ""
                    direct_msg = f"Direct join HTTP {r.status_code}" + (f" ({msg_txt})" if msg_txt else "")
                    up_txt = msg_txt.upper()
                    if ("ALREADY_IN" in up_txt or "SAME_CLAN" in up_txt) and jwt_token and base:
                        if self._clan_is_member(cid_int, jwt_token, base, rel, acct_id):
                            return True, f"Already in Guild {cid_str} (verified member)"
                        if self._clan_is_pending(cid_int, jwt_token, base):
                            return True, f"Join request already pending for Guild {cid_str} (Pending Approval)"
            except Exception as exc:
                direct_msg = f"Direct join error: {str(exc)[:100]}"

        ext_url = str(getattr(Config, "EXTERNAL_JOIN_URL", "") or "").strip()
        if allow_external and uid and password and ext_url:
            ext_ok, ext_msg = self._external_join(
                cid_int, cid_str, reg_upper, uid, password, jwt_token, base, rel, acct_id,
            )
            if ext_ok:
                return True, ext_msg
            if direct_msg and direct_msg not in ext_msg:
                return False, f"{ext_msg} (direct: {direct_msg})"
            return False, ext_msg
        return False, direct_msg

    def join_clan(self, clan_id: Any, jwt_token: str, server_url: str, release_version: str = Config.RELEASE_VER) -> bool:
        ok, _ = self.join_clan_detailed(clan_id, jwt_token, server_url, release_version)
        return ok

    def get_login_data(
        self, payload: bytes, jwt_token: str, server_url: str, release_version: str,
        client_ip: Optional[str] = None, retries: int = 2,
    ) -> Optional[Dict[str, Any]]:
        base = _prefix_https(server_url).rstrip("/")
        url = f"{base}/GetLoginData"
        for attempt in range(retries):
            hdrs = _headers_f(
                jwt_token, base, release_version,
                "application/x-www-form-urlencoded", client_ip, "2018.4.12f1",
            )
            try:
                resp = self._post_rotating(url, hdrs, payload, timeout=(15, 20))
                if resp.status_code == 200 and len(resp.content) >= 40:
                    content = resp.content
                    selected = decode_protobuf_dict(content)
                    if selected and ("14" not in selected and "16" not in selected) and len(content) > 64:
                        m64 = decode_protobuf_dict(content[64:])
                        if m64 and ("14" in m64 or "16" in m64):
                            selected = m64
                    if selected and "14" not in selected and "16" not in selected:
                        best = None
                        best_score = -1
                        for off in _PROTO_SCAN_OFFSETS:
                            if off >= len(content):
                                continue
                            cand = decode_protobuf_dict(content[off:])
                            if not cand:
                                continue
                            score = len(cand) + (100 if ("14" in cand or 14 in cand) else 0) + (50 if ("6" in cand or 6 in cand) else 0)
                            if score > best_score:
                                best = cand
                                best_score = score
                        if best:
                            selected = best
                    if selected:
                        s32 = _pd_get(selected, 32)
                        s16 = _pd_get(selected, 16)
                        if not (isinstance(s32, str) and ":" in s32) and isinstance(s16, str) and ":" in s16:
                            selected["32"] = {"type": "str", "data": s16}
                        return selected
            except Exception as exc:
                self.last_error = f"GetLoginData exc: {str(exc)[:100]}"
            if attempt + 1 < retries:
                time.sleep(0.35)
        return None


def _save_account_record(data: Dict[str, Any], output_filename: Optional[str] = None) -> None:
    if db is not None and hasattr(db, "upsert_generated_account"):
        try:
            db.upsert_generated_account(data)
        except Exception:
            pass
    filename = output_filename or Config.ACCOUNTS_FILE
    with _FILE_LOCK:
        existing = []
        if os.path.exists(filename):
            try:
                with open(filename, "r", encoding="utf-8") as f:
                    content = json.load(f)
                    if isinstance(content, list):
                        existing = content
            except Exception:
                existing = []
        for acc in existing:
            if str(acc.get("uid")) == str(data.get("uid")):
                return
        existing.append(data)
        if len(existing) > 2000:
            existing = existing[-2000:]
        try:
            tmp = filename + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(existing, f, indent=2)
            os.replace(tmp, filename)
        except Exception:
            pass


class AccountGenerator:
    last_rate_limited: bool = False
    last_error: str = ""

    @classmethod
    def create_one(
        cls,
        region: str = "BD",
        prefix: Optional[str] = None,
        session: Optional[requests.Session] = None,
        custom_password: Optional[str] = None,
        output_filename: Optional[str] = None,
        active_mode: bool = True,
        bio: Optional[str] = None,
        clan_id: Optional[str] = None,
        error_out: Optional[List[str]] = None,
        proxy_url: Optional[str] = None,
        owner_username: str = "",
        group_id: str = "",
    ) -> Optional[Dict[str, Any]]:
        chosen_proxy = proxy_url if proxy_url is not None else _pick_egress_proxy()
        own_session = session is None
        sess = session or _build_session(proxy_url=chosen_proxy)
        api = GarenaClient(sess, proxy_url=chosen_proxy)

        def _gd(rj, k):
            if not rj:
                return None
            v = rj.get(str(k))
            if isinstance(v, dict) and "data" in v:
                return v["data"]
            if k in rj and not isinstance(rj[k], dict):
                return rj[k]
            if isinstance(v, dict):
                return v.get("data")
            return None

        try:
            reg_upper = str(region or "BD").strip().upper() or "BD"
            if reg_upper == "ALL":
                reg_upper = "IND"
            reg_x = normalize_region(reg_upper)
            reg_server = normalize_server_region(reg_upper)
            release_v, game_version, login_url, gop_url, app_version = fetch_version_config(reg_upper, api.session)
            # Exact P.j: L.w / L.p / MajorRegister use L.u(raw) and L.s(L.u(raw)).
            lang = Config.REGION_LANG.get(reg_server, "en")
            clean_prefix = normalize_name_prefix(prefix)
            clean_bio = str(bio or "").strip()[:60] or None
            ip_pool = (
                REGIONAL_IPS.get(reg_server)
                or REGIONAL_IPS.get(reg_x)
                or REGIONAL_IPS.get(reg_upper)
                or REGIONAL_IPS["BD"]
            )

            for _attempt in range(2):
                try:
                    password = custom_password or generate_password()
                    client_ip = random.choice(ip_pool)
                    device_id = f"Google|{uuid.uuid4()}"
                    dev_tuple = random.choice(DEVICES)
                    dev_prof = _build_device_profile(dev_tuple)
                    oauth_device_id = str(dev_prof.get("oauth_device_id") or f"02-{uuid.uuid4()}")

                    uid = api.register_account(
                        password, gop_url, app_version,
                        release_version=release_v, game_version=game_version, lang=lang,
                        region=reg_server, device_profile=dev_prof,
                    )
                    if api.last_rate_limited:
                        cls.last_rate_limited = True
                    if not uid:
                        if api.last_error:
                            cls.last_error = api.last_error
                            if error_out is not None:
                                error_out.append(api.last_error)
                        if api.last_rate_limited:
                            return None
                        continue
                    _save_device_entries([str(uid)], device_id, client_ip, device_profile=dev_prof)

                    tok = api.grant_token(
                        uid, password, gop_url, app_version,
                        release_version=release_v, game_version=game_version, lang=lang,
                        region=reg_server, oauth_device_id=oauth_device_id, device_profile=dev_prof,
                    )
                    if not tok:
                        if api.last_rate_limited:
                            cls.last_rate_limited = True
                        if api.last_error:
                            cls.last_error = api.last_error
                            if error_out is not None:
                                error_out.append(api.last_error)
                        if api.last_rate_limited:
                            return None
                        continue

                    open_id = tok["open_id"]
                    access_token = tok["access_token"]
                    platform = tok.get("platform", 4)
                    _save_device_entries(
                        [str(uid), str(open_id)], device_id, client_ip, device_profile=dev_prof,
                    )

                    nick = generate_random_name(clean_prefix)
                    mreg_ok = False
                    for _nick_try in range(3):
                        if api.major_register(release_v, access_token, open_id, nick, game_version, login_url, lang):
                            mreg_ok = True
                            nick = api.last_registered_name or nick
                            break
                        nick = generate_random_name(clean_prefix)
                        time.sleep(0.2)
                    if not mreg_ok:
                        if api.last_error:
                            cls.last_error = api.last_error
                            if error_out is not None:
                                error_out.append(api.last_error)
                        continue

                    res_json = None
                    login_payload = b""
                    for _login_att in range(3):
                        mp, lp = build_login_and_data_payloads(
                            access_token, open_id, platform, game_version, None, reg_upper, client_ip,
                            device_id=device_id, device_profile=dev_prof,
                        )
                        res_json = api.major_login(
                            mp, login_url, release_v, access_token=access_token, client_ip=client_ip,
                        )
                        if res_json and (res_json.get("__JWT__") or ("8" in res_json) or (8 in res_json)):
                            login_payload = lp
                            break
                        time.sleep(0.2)

                    if not res_json:
                        cls.last_error = api.last_error or "MajorLogin failed"
                        if error_out is not None and api.last_error:
                            error_out.append(api.last_error)
                        continue

                    jwt_token = res_json.get("__JWT__") or _gd(res_json, 8)
                    server_url_raw = res_json.get("__SERVER_URL__") or _gd(res_json, 10)
                    account_id = res_json.get("__ACCOUNT_ID__") or _gd(res_json, 1)
                    lock_region = res_json.get("__LOCK_REGION__") or _gd(res_json, 2)

                    if not jwt_token:
                        cls.last_error = "Missing JWT token in MajorLoginRes"
                        if error_out is not None:
                            error_out.append(cls.last_error)
                        continue

                    # Exact P.a: if JWT lock_region != requested region, ChooseRegion then MajorLogin again.
                    region_ok = region_matches(lock_region, reg_upper)
                    if not region_ok or not server_url_raw:
                        if not region_ok:
                            chose = api.choose_region(
                                reg_upper, jwt_token, login_url, release_v, client_ip=client_ip,
                            )
                            if not chose and reg_x == "IND":
                                api.choose_region(
                                    "IN", jwt_token, login_url, release_v, client_ip=client_ip,
                                )
                        else:
                            api.choose_region(
                                reg_upper, jwt_token, login_url, release_v, client_ip=client_ip,
                            )
                        time.sleep(0.15)
                        for _login_att2 in range(3):
                            mp2, lp2 = build_login_and_data_payloads(
                                access_token, open_id, platform, game_version, None, reg_upper, client_ip,
                                device_id=device_id, device_profile=dev_prof,
                            )
                            res_json2 = api.major_login(
                                mp2, login_url, release_v, access_token=access_token, client_ip=client_ip,
                            )
                            if res_json2 and (res_json2.get("__JWT__") or ("8" in res_json2) or (8 in res_json2)):
                                res_json = res_json2
                                login_payload = lp2
                                break
                            time.sleep(0.2)

                        jwt_token = res_json.get("__JWT__") or _gd(res_json, 8) or jwt_token
                        server_url_raw = res_json.get("__SERVER_URL__") or _gd(res_json, 10)
                        account_id = res_json.get("__ACCOUNT_ID__") or _gd(res_json, 1) or account_id
                        lock_region = res_json.get("__LOCK_REGION__") or _gd(res_json, 2) or lock_region

                    if not server_url_raw:
                        cls.last_error = "Missing server_url after ChooseRegion"
                        if error_out is not None:
                            error_out.append(cls.last_error)
                        continue
                    if reg_x == "IND" and ("client.ind.freefiremobile.com" in str(server_url_raw) or "ppmainecoonghj.com" in str(server_url_raw)):
                        server_url_raw = "https://clientbp.freefireind.in"

                    server_time = res_json.get("__SERVER_TIME__") or _gd(res_json, 21)
                    aes_ak = res_json.get("__AES_AK__") or _gd(res_json, 22) or _gd(res_json, 24)
                    iv_i = res_json.get("__IV_I__") or _gd(res_json, 23) or _gd(res_json, 25)
                    ak_hex = (aes_ak.hex() if isinstance(aes_ak, (bytes, bytearray)) else (str(aes_ak).encode("latin1").hex() if isinstance(aes_ak, str) and len(aes_ak) == 16 else (str(aes_ak) if aes_ak else "")))
                    iv_hex = (iv_i.hex() if isinstance(iv_i, (bytes, bytearray)) else (str(iv_i).encode("latin1").hex() if isinstance(iv_i, str) and len(iv_i) == 16 else (str(iv_i) if iv_i else "")))
                    st_val = int(server_time) if (server_time and str(server_time).isdigit()) else int(time.time())

                    level = 1
                    exp = 0
                    func_addrs = "" if reg_x == "IND" else "202.81.106.94:39699"
                    info_addrs = "" if reg_x == "IND" else "202.81.106.13:39801"
                    bio_ok = False
                    clan_joined = False
                    clan_join_msg = ""

                    if active_mode:
                        try:
                            ld_data = api.get_login_data(
                                login_payload, jwt_token, server_url_raw, release_v,
                                client_ip=client_ip, retries=2,
                            )
                            if ld_data:
                                def _gf(f, d=None):
                                    v = ld_data.get(str(f), {}).get("data")
                                    return v if v is not None else d
                                level = int(_gf(6, 2) or 2)
                                exp = int(_gf(7, 48) or 48)
                                nick = _gf(4, nick) or nick
                                func_addrs = _gf(14, func_addrs) or func_addrs
                                info_addrs = _gf(32, info_addrs) or info_addrs
                                acc_id_ld = _gf(1)
                                if acc_id_ld:
                                    account_id = acc_id_ld
                            else:
                                level = 2
                                exp = 48
                        except Exception:
                            level = 2
                            exp = 48

                        try:
                            api.choose_newbie_choice(
                                access_token, jwt_token, login_url, release_v,
                                account_id=account_id, client_ip=client_ip, region=reg_upper,
                            )
                        except Exception:
                            pass

                        if clean_bio:
                            try:
                                bio_ok = api.update_bio(
                                    clean_bio, jwt_token, server_url_raw, release_v, client_ip=client_ip,
                                )
                            except Exception:
                                bio_ok = False

                        if clan_id and str(clan_id).strip().isdigit():
                            for _jc in range(2):
                                try:
                                    clan_joined, clan_join_msg = api.join_clan_detailed(
                                        clan_id, jwt_token, server_url_raw, release_v,
                                        uid=uid, password=password, region=reg_upper,
                                        client_ip=client_ip, account_id=account_id,
                                    )
                                    if clan_joined:
                                        break
                                except Exception as je:
                                    clan_joined = False
                                    clan_join_msg = str(je)[:60]
                                time.sleep(0.3)

                        record = {
                            "uid": str(uid),
                            "password": password,
                            "account_id": str(account_id or ""),
                            "name": nick,
                            "region": reg_upper,
                            "date_created": now_str(),
                            "jwt_token": jwt_token,
                            "server_url": server_url_raw,
                            "functional_addrs": func_addrs,
                            "informational_addrs": info_addrs,
                            "access_token": access_token,
                            "server_time": st_val,
                            "release_version": release_v,
                            "client_version": game_version,
                            "aes_ak": ak_hex,
                            "iv_i": iv_hex,
                            "activation": True,
                            "activated": True,
                            "status": "ACTIVE",
                            "password_source": "custom" if custom_password else "generated",
                            "level": level,
                            "exp": exp,
                            "bio": clean_bio,
                            "bio_status": bio_ok,
                            "clan_joined": clan_joined,
                            "clan_join_msg": clan_join_msg,
                            "owner_username": owner_username,
                            "clan_id": str(clan_id or ""),
                            "group_id": str(group_id or ""),
                        }
                    else:
                        record = {
                            "uid": str(uid),
                            "password": password,
                            "account_id": str(account_id or ""),
                            "name": nick,
                            "region": reg_upper,
                            "date_created": now_str(),
                            "jwt_token": jwt_token,
                            "server_url": server_url_raw,
                            "functional_addrs": "202.81.106.94:39699",
                            "informational_addrs": "202.81.106.13:39801",
                            "access_token": access_token,
                            "server_time": st_val,
                            "release_version": release_v,
                            "client_version": game_version,
                            "aes_ak": ak_hex,
                            "iv_i": iv_hex,
                            "activation": False,
                            "activated": False,
                            "status": "NON-ACTIVE",
                            "password_source": "custom" if custom_password else "generated",
                            "level": 1,
                            "exp": 0,
                            "bio": clean_bio,
                            "bio_status": False,
                            "clan_joined": False,
                            "clan_join_msg": "",
                            "owner_username": owner_username,
                            "clan_id": str(clan_id or ""),
                            "group_id": str(group_id or ""),
                        }

                    _save_account_record(record, output_filename)
                    cls.last_error = ""
                    return record

                except Exception as exc:
                    cls.last_error = str(exc)[:120]
                    if error_out is not None:
                        error_out.append(cls.last_error)
                    time.sleep(0.25)

            return None
        finally:
            if own_session:
                try:
                    sess.close()
                except Exception:
                    pass

    @classmethod
    def generate_batch(
        cls,
        count: int = 4,
        region: str = "BD",
        prefix: Optional[str] = None,
        active_mode: bool = True,
        callback=None,
        bio: Optional[str] = None,
        clan_id: Optional[str] = None,
        owner_username: str = "",
        group_id: str = "",
        workers: int = GEN_MAX_WORKERS,
    ) -> List[Dict[str, Any]]:
        global _GEN_ACTIVE_EVENT
        cls.last_rate_limited = False
        cls.last_error = ""
        if not _GEN_RUN_LOCK.acquire(blocking=False):
            cls.last_error = "Generation already in progress"
            return []
        cancel_ev = threading.Event()
        _GEN_ACTIVE_EVENT = cancel_ev
        try:
            results: List[Dict[str, Any]] = []
            errs: List[str] = []
            cb_lock = threading.Lock()
            done_lock = threading.Lock()
            done_counter = [0]
            clean_prefix = normalize_name_prefix(prefix)
            target_count = max(1, int(count or 4))
            with _IP_LOCK:
                _proxy_snapshot = list(_PROXY_LIST_CACHE)
            proxy_cnt = sum(1 for _p in _proxy_snapshot if _proxy_is_usable(_p))

            def _emit(msg: str):
                if callback:
                    with cb_lock:
                        callback(msg)

            # Pre-warm version config once before workers start
            try:
                fetch_version_config(region)
            except Exception:
                pass

            mode_label = "Active" if active_mode else "Non-Active"
            egress_desc = f"{proxy_cnt} proxies" if proxy_cnt > 0 else "Parallel Direct-IP"
            _emit(f"Initializing {mode_label} Generator ({target_count} bots, {egress_desc}, Region: {region})...")

            def _worker(slot_num: int) -> Optional[Dict[str, Any]]:
                _GEN_LOCAL.cancel_event = cancel_ev
                p_url = _pick_egress_proxy()
                sess = _build_session(proxy_url=p_url)
                local_errs: List[str] = []
                start_time = time.time()
                try:
                    if _gen_cancelled():
                        return None
                    _emit(f"Generating bot #{slot_num} ({clean_prefix}<random>)...")
                    acc = cls.create_one(
                        region=region, prefix=clean_prefix, session=sess, active_mode=active_mode,
                        bio=bio, clan_id=clan_id, error_out=local_errs, proxy_url=p_url,
                        owner_username=owner_username, group_id=group_id,
                    )
                    if acc:
                        latency_ms = int((time.time() - start_time) * 1000)
                        if p_url:
                            _record_proxy_success(p_url, latency_ms)
                        with done_lock:
                            done_counter[0] += 1
                            cur_done = done_counter[0]
                        j_tag = " | Clan Join Sent" if acc.get("clan_joined") else (f" | Clan Warn: {acc.get('clan_join_msg')}" if acc.get("clan_join_msg") else "")
                        _emit(f"[CREATED_OK] {cur_done}/{target_count} Created: {acc.get('name')} | UID: {acc.get('uid')}{j_tag}")
                        return acc

                    reason = local_errs[-1] if local_errs else (cls.last_error or "unknown error")
                    if "429" in reason or cls.last_rate_limited:
                        cls.last_rate_limited = True
                        _emit(f"[RATE-LIMIT] Bot #{slot_num} rejected upstream — retrying reactively...")

                    if p_url:
                        _record_proxy_failure(p_url, reason)
                    if _gen_cancelled():
                        return None
                    _emit(f"[WARN] Retrying bot #{slot_num} ({reason})...")
                    p_url2 = _pick_egress_proxy(exclude={p_url} if p_url else None)
                    sess2 = _build_session(proxy_url=p_url2)
                    retry_start = time.time()
                    try:
                        retry_acc = cls.create_one(
                            region=region, prefix=clean_prefix, session=sess2, active_mode=active_mode,
                            bio=bio, clan_id=clan_id, error_out=local_errs, proxy_url=p_url2,
                            owner_username=owner_username, group_id=group_id,
                        )
                    finally:
                        try:
                            sess2.close()
                        except Exception:
                            pass
                    if retry_acc:
                        latency_ms = int((time.time() - retry_start) * 1000)
                        if p_url2:
                            _record_proxy_success(p_url2, latency_ms)
                        with done_lock:
                            done_counter[0] += 1
                            cur_done = done_counter[0]
                        j_tag = " | Clan Join Sent" if retry_acc.get("clan_joined") else ""
                        _emit(f"[CREATED_OK] {cur_done}/{target_count} Created: {retry_acc.get('name')} | UID: {retry_acc.get('uid')}{j_tag}")
                        return retry_acc
                    if p_url2:
                        _record_proxy_failure(p_url2, local_errs[-1] if local_errs else "retry failed")
                    if local_errs:
                        errs.append(local_errs[-1])
                    if "429" in (local_errs[-1] if local_errs else ""):
                        cls.last_rate_limited = True
                    return None
                finally:
                    _GEN_LOCAL.cancel_event = None
                    try:
                        sess.close()
                    except Exception:
                        pass

            # Always deploy in parallel — direct-IP and proxied squads use the same fast path.
            pool = get_shared_generator_pool()
            futures = [pool.submit(_worker, idx) for idx in range(1, target_count + 1)]
            for fut in as_completed(futures):
                try:
                    acc = fut.result()
                    if acc:
                        results.append(acc)
                except Exception as exc:
                    errs.append(str(exc)[:120])

            # Top-up pass for any slot that failed due to a transient upstream error.
            missing = target_count - len(results)
            if missing > 0 and not _gen_cancelled():
                _emit(f"[RETRY] Topping up {missing} remaining bot(s)...")
                topup_futs = [pool.submit(_worker, len(results) + i + 1) for i in range(missing)]
                for fut in as_completed(topup_futs):
                    try:
                        acc = fut.result()
                        if acc and len(results) < target_count:
                            results.append(acc)
                    except Exception:
                        pass

            if not results and errs:
                cls.last_error = errs[-1]
                _emit(f"[DIAG] Upstream reason: {errs[-1]}")
            msg_done = f"Generated {len(results)}/{target_count} ◤PG◢ E-SPORTS accounts successfully."
            _emit(msg_done)
            return results
        finally:
            if _GEN_ACTIVE_EVENT is cancel_ev:
                _GEN_ACTIVE_EVENT = None
            try:
                _GEN_RUN_LOCK.release()
            except RuntimeError:
                pass
