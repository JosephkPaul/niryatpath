"""A real sorting model for "npm run dev" and dev/evaluate.ts, because Ollama has none. Needs the Python environment of the API.

uv run --package niryat-api python edge/dev/sorter.py           then set SORTER=http://127.0.0.1:8798
"""

import asyncio
import json
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from niryat_api.search.rerank import INT8, CrossEncoderReranker
from niryat_api.settings import get_settings

#: Smaller than the model at Cloudflare. A larger relative needs half a second for each passage on a laptop.
model = CrossEncoderReranker(INT8, get_settings().model_folder)


@lru_cache(maxsize=20_000)
def score(question: str, text: str) -> float:
    return asyncio.run(model.scores(question, [text]))[0]


class Sorter(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        scores = [score(body["question"], text) for text in body["texts"]]
        answer = json.dumps(scores).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *_: object) -> None:
        pass


ThreadingHTTPServer(("127.0.0.1", 8798), Sorter).serve_forever()
