"""Gemma 4 12B（llama-server）への問い合わせ。文章と、絵の確認の両方に使う。"""
import base64
import io
import json
import os
import urllib.request

URL = os.environ.get("LLAMA_URL", "http://127.0.0.1:8080")


def obj(**props):
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def ask(messages, schema, seed=0, temperature=0.8, max_tokens=1600):
    """決めた形のJSONだけを返させる。"""
    body = {"messages": messages, "temperature": temperature, "top_p": 0.95, "seed": seed, "max_tokens": max_tokens,
            "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}}
    req = urllib.request.Request(URL + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(json.load(r)["choices"][0]["message"]["content"])


def look(image, question, schema):
    """絵を見せて、決めた形で答えさせる。"""
    im = image.convert("RGB")
    im.thumbnail((768, 768))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    return ask([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": question}]}],
               schema, temperature=0, max_tokens=300)
