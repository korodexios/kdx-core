# n8n step by step

A chassis project and [n8n](https://n8n.io) talk over plain HTTP and JSON. Every part of this
page was run against **n8n 1.123.104** and a live `kdx run` daemon on 2026-12-08: the two
example workflows in [examples/n8n/](examples/n8n/) were imported, run, and checked from both
ends (n8n's executions and `kdx audit`). The reference for every route is
[INTEGRATIONS.md](INTEGRATIONS.md).

| Direction | How | Example workflow |
| --- | --- | --- |
| the project tells n8n that something happened | signed outbound webhook -> n8n *Webhook* node | `kdx-events-to-n8n.json` |
| n8n reads the project, sends it an event, runs a command | n8n *HTTP Request* node -> `/api/v1/*` | `n8n-calls-kdx.json` |

## 1. Give n8n its own token

```bash
kdx users add n8n-ops --role operator        # runs commands (RPC) and may send events
kdx users add n8n-inbound --role contributor # optional: may only send events
```

The token is printed once. A named token shows up in `kdx audit` as `n8n-ops`, and
`kdx users rotate n8n-ops` replaces it without touching anyone else. Pick the least role a
workflow needs: `viewer` reads, `contributor` sends events, `operator` runs commands.

## 2. Create the credential in n8n

*Credentials -> Add credential -> Header Auth*:

| Field | Value |
| --- | --- |
| Name | `Authorization` |
| Value | `Bearer <the token from step 1>` |

Call it `kdx operator token`: the example workflow refers to that name, and after an import
you pick it once in each *HTTP Request* node.

## 3. Let n8n reach the daemon

On one machine nothing is needed: the examples call `http://127.0.0.1:18123`. When n8n runs
elsewhere (another host, a container), bind the daemon to the network and list the name n8n
dials:

```yaml
# kdx.local.yml
core:
  ipc:
    host: 0.0.0.0
    allowed_hosts: [kdx-box.lan]   # list every name and IP address clients dial
    tls: true                      # 'kdx tls init'; then use https:// in n8n
```

n8n in Docker on the same host reaches the daemon as `host.docker.internal` (add
`--add-host=host.docker.internal:host-gateway` on Linux) and that name goes in
`allowed_hosts`. n8n calls from its server, not from a browser, so CORS plays no part.

## 4. n8n calls the project (`n8n-calls-kdx.json`)

*Workflows -> Import from file*, then pick the credential in the three *HTTP Request* nodes
and change `127.0.0.1:18123` if the daemon lives elsewhere. The workflow:

1. *Run by hand* / *Every 5 minutes* -> **kdx status**: `GET /api/v1/status`.
2. **Running?** checks `app.state == "running"`.
3. **Send event to kdx**: `POST /api/v1/webhooks/inbound?event=n8n.checked` with
   `{"modules": ..., "uptime": ...}`. The daemon answers
   `{"accepted": true, "event": "inbound.n8n.checked", "handlers": 1}` and a module reacts
   with `self.bus.subscribe("inbound.n8n.**", ...)`.
4. **Run kdx command**: `POST /api/v1/rpc` with
   `{"command": "heartbeat status", "args": {"argv": ["--json"]}}`; the answer is
   `{"ok": true, "result": {"exit_code": 0, "output": "..."}}`. `kdx audit --user n8n-ops`
   lists it. A long command goes in the background with `"background": true` (202 and a job
   id to poll at `GET /api/v1/jobs?id=...`).

## 5. The project tells n8n (`kdx-events-to-n8n.json`)

1. Import the workflow. In the **Verify signature** node replace
   `CHANGE-ME-to-modules.webhooks.secret` with the secret of step 2 below.
2. Point the daemon at the n8n *production* URL and sign the deliveries:

   ```yaml
   # kdx.local.yml - the URL and the secret stay out of kdx.yml
   modules:
     webhooks:
       secret: "a-long-random-string"
       targets:
         - "core.job.** https://n8n.example.com/webhook/kdx-events"   # only what you need
   ```

   A target without a pattern receives every bus event, heartbeats included (35 deliveries
   in the first minute of the test), so give it a pattern.
3. Start n8n with `NODE_FUNCTION_ALLOW_BUILTIN=crypto`: the *Code* node needs Node's
   `crypto` for the HMAC, and without the variable it fails with
   `Cannot find module 'crypto'` (seen in the test).
4. Activate the workflow, then `kdx webhooks test` sends one signed event:
   `[✓] https://n8n.example.com/... -> 200`.

The **Verify signature** node accepts a delivery only when the HMAC of
`<X-Kdx-Timestamp>.<raw body>` matches `X-Kdx-Signature` (compared in constant time), the
timestamp is within five minutes, and the `delivery` id was not seen before. In the test a
genuine delivery passed, and the same delivery sent again, a forged signature and a
15-minute-old timestamp each stopped the workflow with an error. **Summary** then holds
`event`, `source` and `payload` for the rest of your flow.

## Reliability notes

- The daemon retries a delivery on a network error, a 5xx, 408 and 429 (backoff 1 s, 2 s,
  4 s ...). Any other 4xx is final. n8n answers **404** while the workflow is not active
  (or n8n is still starting), so events sent in that window are dropped. Activate the
  workflow before you rely on it, and let a scheduled n8n flow read `GET /api/v1/status` or
  the queue to catch up on anything that matters.
- With *Respond: Immediately* (the example) n8n answers 200 before it checks the signature,
  so a rejected delivery is visible in n8n's executions, not in the daemon. If the sender
  must see the failure, set the Webhook node to respond when the last node finishes.
- Use the *production* webhook URL (`/webhook/...`), not the test URL (`/webhook-test/...`),
  which works only while the editor listens.
- Keep one token per workflow or per purpose; rotate it with `kdx users rotate NAME`.

## When something does not work

| Answer | Meaning | Fix |
| --- | --- | --- |
| `401` | no token, or a wrong one | check the Header Auth credential: `Authorization` / `Bearer <token>` |
| `403 ... needs the operator role` | the token's role is too low | `kdx users role n8n-ops operator`, or use the right token |
| `403 Host ... is not in core.ipc.allowed_hosts` | n8n dials a name the daemon does not know | `kdx ui domain NAME` on the server |
| connection refused | the daemon listens on 127.0.0.1 only | `core.ipc.host: 0.0.0.0` (with `allowed_hosts` and TLS) |
| n8n: `webhook "POST kdx-events" is not registered` | the workflow is not active | activate it; use the production URL |
| n8n: `Cannot find module 'crypto'` | the Code node may not load `crypto` | start n8n with `NODE_FUNCTION_ALLOW_BUILTIN=crypto` |
| n8n: `not a genuine kdx delivery` | the secret differs, or the clocks are more than 5 min apart | copy `modules.webhooks.secret` again; sync the clocks (NTP) |

Make, Zapier, Node-RED and Home Assistant use the same routes: an HTTP request with the
token in the `Authorization` header, JSON in and out.
