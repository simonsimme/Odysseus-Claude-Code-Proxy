#!/usr/bin/env python3
"""Odysseus → Claude proxy using Anthropic API with native tool support."""

import json, time, uuid, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT          = 11436
DEFAULT_MODEL = "claude-sonnet-4-6"
API_BASE      = "https://api.anthropic.com/v1"

CLAUDE_MODELS = [
    {"id": "claude-opus-4-8"},
    {"id": "claude-sonnet-4-6"},
    {"id": "claude-haiku-4-5-20251001"},
    {"id": "claude-3-7-sonnet-20250219"},
    {"id": "claude-3-5-sonnet-20241022"},
    {"id": "claude-3-5-haiku-20241022"},
    {"id": "claude-3-opus-20240229"},
]

_KNOWN = {m["id"] for m in CLAUDE_MODELS}
_model = lambda r: r if r in _KNOWN else DEFAULT_MODEL


def _token():
    creds = Path.home() / ".claude" / ".credentials.json"
    return json.loads(creds.read_text())["claudeAiOauth"]["accessToken"]


def _headers():
    return {
        "Authorization": f"Bearer {_token()}",
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }


def _to_anthropic_tools(tools):
    return [{"name": t["function"]["name"],
             "description": t["function"].get("description", ""),
             "input_schema": t["function"].get("parameters", {"type":"object","properties":{}})}
            for t in tools]


def _to_anthropic_messages(messages):
    system, out, pending_results = None, [], []

    for m in messages:
        role, content = m.get("role"), m.get("content", "")
        if isinstance(content, list):
            content = " ".join(p.get("text","") for p in content if p.get("type")=="text")

        if role == "system":
            system = content
        elif role == "user":
            if pending_results:
                out.append({"role": "user", "content": pending_results})
                pending_results = []
            out.append({"role": "user", "content": content})
        elif role == "assistant":
            if pending_results:
                out.append({"role": "user", "content": pending_results})
                pending_results = []
            tool_calls = m.get("tool_calls")
            if tool_calls:
                blocks = ([{"type":"text","text":content}] if content else []) + [
                    {"type":"tool_use", "id":tc["id"], "name":tc["function"]["name"],
                     "input": json.loads(tc["function"]["arguments"]) if isinstance(tc["function"]["arguments"], str) else tc["function"]["arguments"]}
                    for tc in tool_calls
                ]
                out.append({"role": "assistant", "content": blocks})
            else:
                out.append({"role": "assistant", "content": content or ""})
        elif role == "tool":
            pending_results.append({"type":"tool_result", "tool_use_id":m.get("tool_call_id",""), "content":content})

    if pending_results:
        out.append({"role": "user", "content": pending_results})
    return system, out


def _to_oai_response(resp, model):
    content_text, tool_calls = None, []
    for block in resp.get("content", []):
        if block["type"] == "text":
            content_text = (content_text or "") + block["text"]
        elif block["type"] == "tool_use":
            tool_calls.append({"id": block["id"], "type": "function",
                               "function": {"name": block["name"], "arguments": json.dumps(block.get("input", {}))}})
    finish = "tool_calls" if resp.get("stop_reason") == "tool_use" else "stop"
    msg = {"role": "assistant", "content": content_text}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    u = resp.get("usage", {})
    return {"id": f"chatcmpl-{uuid.uuid4().hex[:12]}", "object": "chat.completion",
            "created": int(time.time()), "model": model,
            "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
            "usage": {"prompt_tokens": u.get("input_tokens",0), "completion_tokens": u.get("output_tokens",0),
                      "total_tokens": u.get("input_tokens",0)+u.get("output_tokens",0)}}


class ProxyHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"[proxy] {self.command} {self.path} {args[1] if len(args)>1 else ''}", flush=True)

    def log_error(self, fmt, *args):
        pass

    def do_GET(self):
        p = self.path.rstrip("/")
        if p == "/v1/models":
            self._send_json(200, {"object":"list","data":[
                {"id":m["id"],"object":"model","created":int(time.time()),"owned_by":"anthropic"}
                for m in CLAUDE_MODELS]})
        elif p == "/v1/slots":
            self._send_json(200, [{"id":0,"model":DEFAULT_MODEL,"state":"idle"}])
        else:
            self._send_json(200, {"object":"list","data":[]})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path.rstrip("/") == "/v1/chat/completions":
            self._chat(body)
        else:
            self._send_json(200, {})

    def _chat(self, body):
        try:
            req    = json.loads(body)
            model  = _model(req.get("model", DEFAULT_MODEL))
            stream = req.get("stream", False)
            tools  = req.get("tools", [])
            print(f"[proxy] model={model!r} stream={stream} tools={len(tools)}", flush=True)

            system, messages = _to_anthropic_messages(req.get("messages", []))
            api_body = {"model": model, "max_tokens": req.get("max_tokens", 8096), "messages": messages}
            if system:
                api_body["system"] = system
            if tools:
                api_body["tools"] = _to_anthropic_tools(tools)
            if stream:
                api_body["stream"] = True

            api_req = urllib.request.Request(f"{API_BASE}/messages",
                                             data=json.dumps(api_body).encode(),
                                             method="POST", headers=_headers())
            if stream:
                self._stream(api_req, model)
            else:
                with urllib.request.urlopen(api_req, timeout=300) as r:
                    self._send_json(200, _to_oai_response(json.loads(r.read()), model))

        except urllib.error.HTTPError as e:
            err = e.read().decode()
            print(f"[proxy] API {e.code}: {err[:200]}", flush=True)
            self._send_json(e.code, {"error": {"message": err}})
        except Exception as e:
            import traceback; traceback.print_exc()
            self._send_json(500, {"error": {"message": str(e)}})

    def _stream(self, api_req, model):
        # Open connection BEFORE sending headers so 429/5xx can be returned properly
        resp = urllib.request.urlopen(api_req, timeout=300)

        cid, now = f"chatcmpl-{uuid.uuid4().hex[:12]}", int(time.time())
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def emit(delta, finish=None):
            line = f"data: {json.dumps({'id':cid,'object':'chat.completion.chunk','created':now,'model':model,'choices':[{'index':0,'delta':delta,'finish_reason':finish}]})}\n\n".encode()
            try:
                self.wfile.write(f"{len(line):x}\r\n".encode() + line + b"\r\n")
                self.wfile.flush()
            except BrokenPipeError:
                pass

        def done():
            d = b"data: [DONE]\n\n"
            try:
                self.wfile.write(f"{len(d):x}\r\n".encode() + d + b"\r\n0\r\n\r\n")
                self.wfile.flush()
            except BrokenPipeError:
                pass

        try:
            with resp:
                tool_idx = -1
                for raw in resp:
                    line = raw.decode().rstrip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        ev = json.loads(data)
                    except Exception:
                        continue

                    t = ev.get("type")
                    if t == "message_start":
                        emit({"role": "assistant", "content": None})
                    elif t == "content_block_start":
                        b = ev.get("content_block", {})
                        if b.get("type") == "text":
                            emit({"content": ""})
                        elif b.get("type") == "tool_use":
                            tool_idx += 1
                            emit({"tool_calls": [{"index": tool_idx, "id": b.get("id",""), "type": "function",
                                                  "function": {"name": b.get("name",""), "arguments": ""}}]})
                    elif t == "content_block_delta":
                        d = ev.get("delta", {})
                        if d.get("type") == "text_delta":
                            emit({"content": d.get("text", "")})
                        elif d.get("type") == "input_json_delta":
                            emit({"tool_calls": [{"index": tool_idx, "function": {"arguments": d.get("partial_json","")}}]})
                    elif t == "message_delta":
                        stop = ev.get("delta", {}).get("stop_reason")
                        emit({}, "tool_calls" if stop == "tool_use" else "stop")
        except Exception as e:
            print(f"[proxy] stream error: {e}", flush=True)

        done()

    def _send_json(self, status, obj):
        data = json.dumps(obj).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except BrokenPipeError:
            pass


if __name__ == "__main__":
    print(f"[proxy] http://localhost:{PORT}  model={DEFAULT_MODEL}")
    HTTPServer(("0.0.0.0", PORT), ProxyHandler).serve_forever()
