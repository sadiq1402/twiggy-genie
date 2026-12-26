# Architecture

```mermaid
flowchart LR
  Web[Web app] -->|session cookie| API[REST API]
  Web -->|chat, SSE| Genie
  Genie -->|MCP over HTTP, short-lived token| MCP[/mcp/]
  Outside[Claude, Cursor, Inspector] -->|MCP, bearer token| MCP
  API --> Core[Commerce core]
  MCP --> Core
  Core --> DB[(Postgres)]
  Sim[Order simulator] --> DB
  Sim -->|status events, SSE| Web
  Genie --> LLM[Gemini]
```

## Layers

- `core/` holds every rule: search, cart, preview and placement, opening hours, ETA, diet and allergen checks. It knows nothing about HTTP or MCP.
- `api.py` and `mcp_server.py` are thin transports over the core, so both behave the same.
- `genie/` is an ordinary MCP client of `/mcp`. It gets a ten-minute token per turn, which is deleted afterwards.

## Safety, and where it is enforced

| Risk | Control | Where |
|---|---|---|
| Allergen or diet breach | Blocked dishes are hidden from search, marked in menus, rejected on add, rechecked at preview and place | `core/rules.py` |
| Limit said in chat | Stored on the cart, can only tighten. Genie also reads it from the message itself, so a forgetful model cannot drop it | `core/common.py`, `genie/limits_scan.py` |
| Order without consent | Genie's model has no `place_order` tool; code calls it only after an explicit yes to a preview, twice above ₹2,000 | `genie/agent.py` |
| Stale or replayed confirmation | Single use, five minutes, bound to a hash of items, prices and address; only the newest one is live | `core/orders.py` |
| Parallel tool calls losing a limit or ordering twice | One lock per user around every cart read, change and placement | `core/locks.py` |
| Injected restaurant text | Descriptions never leave the server; other names are labelled as data in the prompt, and no tool can change the address | `core/schemas.py` |
| Assistant loosening rules | Assistant tokens cannot edit the profile, clear limits or create tokens | `api.py` |

## Data

`users`, `tokens` (stored as SHA-256 hashes), `restaurants`, `dishes`, `carts` with `cart_items`, `confirmations`, `orders`. Every cart, confirmation and order carries its user id, and every read filters on it. Orders keep a snapshot of items and prices.

## Order lifecycle

`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, or `CANCELLED` from the first two. The simulator runs one timer per live order and resumes them at startup. It never polls, so an idle server leaves the database asleep.

ETA is the longest preparation time in the cart plus straight-line distance at 20 km/h.

## Choices

- One process for API, MCP, agent and web app: one deployment, one set of rules.
- A short hand-written tool loop instead of an agent framework, because the approval gate is the important part and should be readable.
- The model sits behind a small interface in `genie/llm.py`; tests use a scripted one. It takes a list of Gemini models and switches when one is busy or out of quota.

## Not done

- One server instance only: chat history, live events, rate limits and cart locks are in memory.
- No schema migrations; tables are created from the models.
- No OAuth, so web connectors that require it cannot connect yet.
- No group ordering.
