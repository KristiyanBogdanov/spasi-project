"""Human-readable API reference at /api/docs, rendered on the server as plain HTML.

No script and no asset from another origin is used (the default Swagger UI loads its code from a CDN,
which this application never does).
"""

from __future__ import annotations

from html import escape
from typing import Any

STYLE = """
body{font:15px/1.5 system-ui,-apple-system,'Segoe UI',Roboto,Arial,sans-serif;color:#16232e;background:#f5f6f4;margin:0}
main{max-width:1000px;margin:0 auto;padding:24px 16px}
h1{font-size:26px}h2{font-size:20px;margin-top:32px}h3{font-size:16px;margin:0}
section{background:#ffffff;border:1px solid #d7dce1;border-radius:8px;padding:14px 16px;margin:12px 0}
code{font:13px ui-monospace,Menlo,Consolas,monospace;background:#ecfafa;padding:1px 4px;border-radius:3px}
table{border-collapse:collapse;width:100%;font-size:14px;margin-top:6px}
th,td{text-align:left;padding:5px 8px;border-bottom:1px solid #e6e9ec;vertical-align:top}
.m{display:inline-block;background:#0a6565;color:#ffffff;border-radius:4px;padding:1px 7px;font-size:12px;font-weight:600;margin-right:6px}
.muted{color:#52606d}a{color:#0a6565}pre{white-space:pre-wrap;margin:0}
"""


def _schema_name(schema: dict[str, Any] | None) -> str:
    if not schema:
        return ""
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "anyOf" in schema:
        return " | ".join(filter(None, (_schema_name(s) or s.get("type", "") for s in schema["anyOf"])))
    if schema.get("type") == "array":
        return f"{_schema_name(schema.get('items')) or schema.get('items', {}).get('type', '')}[]"
    return str(schema.get("type", ""))


def render_docs(spec: dict[str, Any]) -> str:
    info = spec.get("info", {})
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>{escape(info.get('title', 'API'))}</title><style>{STYLE}</style></head><body><main>",
        f"<h1>{escape(info.get('title', 'API'))} <span class='muted'>v{escape(str(info.get('version', '')))}</span></h1>",
        "<p>Machine-readable description: <a href='/api/openapi.json'>/api/openapi.json</a> (OpenAPI 3).</p>",
    ]
    for para in str(info.get("description", "")).strip().split("\n\n"):
        text = (
            escape(para.strip()).replace("\n* ", "<br>• ").replace("* ", "• ", 1)
            if para.strip().startswith("*")
            else escape(para.strip())
        )
        parts.append(f"<p>{text}</p>")
    parts.append("<h2>Routes</h2>")
    for path, item in sorted(spec.get("paths", {}).items()):
        for method, op in item.items():
            if method not in ("get",):
                continue
            parts.append(f"<section><h3><span class='m'>{method.upper()}</span><code>{escape(path)}</code></h3>")
            parts.append(f"<p>{escape(op.get('summary', ''))}</p>")
            if op.get("description"):
                parts.append(f"<p class='muted'>{escape(op['description'])}</p>")
            params = op.get("parameters", [])
            if params:
                parts.append(
                    "<table><thead><tr><th>Parameter</th><th>In</th><th>Required</th><th>Description</th></tr></thead><tbody>"
                )
                for prm in params:
                    parts.append(
                        f"<tr><td><code>{escape(prm['name'])}</code></td><td>{escape(prm.get('in', ''))}</td>"
                        f"<td>{'yes' if prm.get('required') else 'no'}</td><td>{escape(prm.get('description', '') or '')}</td></tr>"
                    )
                parts.append("</tbody></table>")
            ok = op.get("responses", {}).get("200", {})
            for ctype, body in (ok.get("content") or {}).items():
                name = _schema_name(body.get("schema"))
                link = (
                    f" → <a href='#schema-{escape(name)}'><code>{escape(name)}</code></a>" if name and name[0].isupper() else ""
                )
                parts.append(f"<p class='muted'>200: <code>{escape(ctype)}</code>{link}</p>")
            parts.append("</section>")
    parts.append("<h2>Schemas</h2>")
    for name, schema in sorted(spec.get("components", {}).get("schemas", {}).items()):
        parts.append(f"<section id='schema-{escape(name)}'><h3><code>{escape(name)}</code></h3>")
        props = schema.get("properties", {})
        if props:
            required = set(schema.get("required", []))
            parts.append("<table><thead><tr><th>Field</th><th>Type</th><th>Required</th></tr></thead><tbody>")
            for field, fs in props.items():
                parts.append(
                    f"<tr><td><code>{escape(field)}</code></td><td>{escape(_schema_name(fs))}</td><td>{'yes' if field in required else 'no'}</td></tr>"
                )
            parts.append("</tbody></table>")
        parts.append("</section>")
    parts.append("</main></body></html>")
    return "".join(parts)
