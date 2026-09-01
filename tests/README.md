# Tests

## `test_parser.py`

Feeds the journal parser the exact strings the snowflake proxy emits, taken
from its source:

| line | source |
|---|---|
| `Data Channel %s-%d open` / `close` | `proxy/lib/snowflake.go` |
| `snowflake-` + random hex label | `client/lib/webrtc.go` |
| `NAT type: %v` and the summary line | `common/event/interface.go` |

Covers three concurrent clients sharing one `dc.ID()`, hex labels ending in
digits, duplicate opens, unmatched closes, a proxy restart, both NAT line
formats, and MB/GB to KB conversion.

```sh
python3 tests/test_parser.py
```

## `test_sockets.py`

Checks the `/proc` socket counting against real UDP sockets it opens itself,
inside and outside a port range, IPv4 and IPv6.

```sh
python3 tests/test_sockets.py
```

## `webrtc_loopback.py`

The end-to-end one. Stands up a fake broker, a fake websocket relay and real
`aiortc` clients, so a real proxy serves real WebRTC connections and logs real
`Data Channel` lines. Needs `aiortc`, `aiohttp` and `websockets`:

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python aiortc aiohttp websockets
N_CLIENTS=3 .venv/bin/python tests/webrtc_loopback.py > harness.log 2>&1 &

podman run --rm --name sf-test --network host \
  --entrypoint /bin/proxy docker.io/thetorproject/snowflake-proxy:latest \
  -verbose -capacity 5 -poll-interval 2s -nat-retest-interval 0s \
  -keep-local-addresses -allow-non-tls-relay -summary-interval 0s \
  -broker http://localhost:18080/ -relay ws://localhost:18081/ \
  -allowed-relay-hostname-pattern '^localhost$' > proxy.log 2>&1
```

Then compare `proxy.log` against the ground-truth timeline in `harness.log`.

Two things this run established that are not in any documentation:

- The proxy drops a data channel after about 30s with no traffic, so idle test
  clients close themselves. Both the open and the close are logged.
- `dc.ID()` is a large opaque number, and the channel label already carries a
  per-client random hex, so concurrent clients never collide in the log.
