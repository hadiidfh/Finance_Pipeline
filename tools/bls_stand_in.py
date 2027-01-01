"""A small server that answers like the BLS Public Data API, version 2, with made-up values. No test calls the real API.

    python tools/bls_stand_in.py --port 8099
    CRP_BLS_URL=http://127.0.0.1:8099/ BLS_API_KEY=any-made-up-key python -m crp fetch-bls --env dev --source files

In a test:

    with BlsStandIn() as bls:
        ...            # use bls.url as the address of the API
        assert len(bls.requests) == 2

The values are those of tools/make_fixture.py, so the expected results of the fixture hold for them too.
"""

import argparse
import json
import re
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Self

import make_fixture

MAX_SERIES = 50
_SERIES_ID = re.compile(r"LASST(\d{2})0000000000003")

# Takes the request, returns the HTTP status and the body.
Answer = Callable[[dict], tuple[int, bytes]]


def good_answer(request: dict) -> tuple[int, bytes]:
    """Answer with one made-up value per series and month, or with the refusal of the real API."""
    series, first, last = request["seriesid"], int(request["startyear"]), int(request["endyear"])
    if not request.get("registrationkey"):
        return refused_answer("No registration key was given.")
    if len(series) > MAX_SERIES:
        return refused_answer(f"More than {MAX_SERIES} series were requested.")
    messages, found = [], []
    for series_id in series:
        match = _SERIES_ID.fullmatch(series_id)
        if match and int(match.group(1)) in make_fixture.STATE_FIPS:
            entry = make_fixture.unemployment_series(int(match.group(1)))
            entry["data"] = [row for row in entry["data"] if first <= int(row["year"]) <= last]
        else:
            messages.append(f"Series does not exist for Series {series_id}")
            entry = {"seriesID": series_id, "data": []}
        found.append(entry)
    return 200, answer_text(found, messages)


def answer_text(series: list[dict], messages: list[str] | None = None, status: str = "REQUEST_SUCCEEDED") -> bytes:
    content = {"status": status, "responseTime": 100, "message": messages or [], "Results": {"series": series}}
    return json.dumps(content, separators=(",", ":")).encode()


def refused_answer(reason: str) -> tuple[int, bytes]:
    """The API refuses with HTTP 200 and a different status field."""
    content = {"status": "REQUEST_NOT_PROCESSED", "responseTime": 1, "message": [reason], "Results": {}}
    return 200, json.dumps(content).encode()


class BlsStandIn:
    """The server runs in a thread. `requests` holds every request, without the key."""

    def __init__(self, answer: Answer = good_answer, port: int = 0) -> None:
        self.answer = answer
        self.requests: list[dict] = []
        self._server = ThreadingHTTPServer(("127.0.0.1", port), _handler(self))
        self.url = f"http://127.0.0.1:{self._server.server_port}/publicAPI/v2/timeseries/data/"

    def __enter__(self) -> Self:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()


def _handler(stand_in: BlsStandIn) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            stand_in.requests.append({name: value for name, value in request.items() if name != "registrationkey"})
            status, body = stand_in.answer(request)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None:
            """Print nothing. The command below reports the number of requests itself."""

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Answer like the BLS API with made-up values. Stop it with Ctrl+C.")
    parser.add_argument("--port", type=int, default=8099)
    options = parser.parse_args()
    with BlsStandIn(port=options.port) as bls:
        print(f"Made-up BLS API at {bls.url}", flush=True)
        reported = 0
        try:
            while True:
                time.sleep(0.2)
                for request in bls.requests[reported:]:
                    reported += 1
                    print(f"request {reported}: {len(request['seriesid'])} series", flush=True)
        except KeyboardInterrupt:
            print(f"{len(bls.requests)} requests")


if __name__ == "__main__":
    main()
