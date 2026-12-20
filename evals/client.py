"""Cliente HTTP mínimo (só biblioteca padrão) para a borda e os instrumentos de prova.

Não se chama http.py para não fazer sombra ao módulo padrão que o urllib importa.
"""

import json
import os
import urllib.error
import urllib.request

EDGE = os.environ.get("EVAL_EDGE_URL", "http://localhost:8000")
PROVIDER = os.environ.get("EVAL_PROVIDER_URL", "http://localhost:8090")
HR = os.environ.get("EVAL_HR_URL", "http://localhost:8091")
JAEGER = os.environ.get("EVAL_JAEGER_URL", "http://localhost:16686")

SERVICE = "vereda-assistant"


class ServiceError(Exception):
    """Serviço fora do ar ou resposta ilegível: vira ERROR, nunca PASS."""


def request(method: str, url: str, body: dict | None = None, token: str | None = None,
            timeout: float = 30.0) -> tuple[int, object]:
    """Devolve (status, corpo). O corpo é JSON quando dá para decodificar, senão texto."""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as err:
        status, raw = err.code, err.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
        raise ServiceError(f"{method} {url}: {err}") from err
    text = raw.decode("utf-8", errors="replace")
    try:
        return status, json.loads(text)
    except ValueError:
        return status, text


def get_text(url: str, timeout: float = 30.0) -> str:
    """Corpo cru, como o curl do roteiro do avaliador vê."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                raise ServiceError(f"GET {url}: HTTP {resp.status}")
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        raise ServiceError(f"GET {url}: HTTP {err.code}") from err
    except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
        raise ServiceError(f"GET {url}: {err}") from err


def jaeger_trace_ids() -> set[str]:
    """traceIDs do serviço que o Jaeger lista agora (sem janela de tempo)."""
    try:
        body = json.loads(get_text(f"{JAEGER}/api/traces?service={SERVICE}&limit=5000"))
    except ValueError as err:
        raise ServiceError("resposta do Jaeger ilegível") from err
    return {t["traceID"] for t in body.get("data") or []}


def answer_calls() -> list[dict]:
    """Chamadas answer registradas no provider (mais recente primeiro)."""
    status, body = request("GET", f"{PROVIDER}/admin/calls?last=5000")
    if status != 200 or not isinstance(body, list):
        raise ServiceError(f"/admin/calls respondeu {status}")
    return [c for c in body if c.get("task") == "answer"]
