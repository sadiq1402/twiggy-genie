# Twiggy Genie

Order food by saying what you want: "something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian". This repo holds a commerce backend, an MCP server any assistant can connect to, and Genie, a web agent that uses the same tools.

**Live:** https://p01--twiggy-genie--vd7qcrv5rmh5.code.run (MCP at `/mcp`)

One service serves everything:

| Path | What |
|---|---|
| `/` | Genie web app |
| `/mcp` | MCP server (Streamable HTTP, bearer token) |
| `/api/...` | Commerce REST API |
| `/api/eval/token` | Test users for automated tests |

## Genie

- Order in English or Hinglish; a Hinglish message gets a Hinglish reply.
- Voice in and out: press **Speak**. This uses the browser's speech service, so use Google Chrome; plain Chromium has none.
- "My usual" reorders from your history, and order status is pushed into the chat as it changes.
- The start screen suggests dishes that suit the time of day in India: open now, within your diet, allergies and budget.

## Get a test token

```sh
BASE=https://p01--twiggy-genie--vd7qcrv5rmh5.code.run
curl -X POST $BASE/api/eval/token -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. `city` is Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune. Each call creates a fresh user; use the returned token as the MCP bearer token.

## Connect an assistant

Sign up on the website and open "Connect an assistant" for a revocable token and copy-paste config for Cursor, Claude Desktop and MCP Inspector. A quick check from the shell:

```sh
npx @modelcontextprotocol/inspector --cli $BASE/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list
```

## Tools

| Tool | Does |
|---|---|
| `search_restaurants` | Open restaurants and dishes the user can safely order, with filters |
| `get_menu` | Full menu; unsafe dishes are marked with the reason |
| `add_to_cart`, `update_cart_item`, `view_cart` | Cart for one restaurant; quantity 0 removes |
| `preview_order` | Cart, total, ETA and a `confirmation_id` (5 minutes, one use; a new preview voids the old one) |
| `place_order` | Needs that id; above ₹2,000 also `acknowledge_high_value` |
| `track_order`, `cancel_order`, `list_orders` | Cancel works until preparation starts |

## Rules that hold in every client

- Diet and allergens from the profile are enforced by the server. Chat can add limits, never remove them, and emptying the cart keeps them.
- An allergy the dish data cannot check, such as fish, is reported as a warning; dishes named for it are blocked.
- Restaurant descriptions are never sent to an assistant.
- Closed restaurants (`is_open` false, or outside `open_hours` in India) take no orders.
- Only dishes in the user's city can be ordered.

## Run it

```sh
cp .env.example .env              # add GEMINI_API_KEY for Genie; MCP works without it
uv sync
(cd web && npm ci && npm run build)
uv run uvicorn --factory twiggy_genie.main:create_app --port 8000
```

SQLite is the default. Set `DATABASE_URL` to a Postgres connection string (Neon works as given). Tables are created and the dataset loaded on first start.

On a filesystem without symlinks (NTFS), use `UV_PROJECT_ENVIRONMENT=~/.cache/twiggy-genie/venv` and `npm ci --no-bin-links`.

## Test

```sh
uv run pytest                     # set TEST_DATABASE_URL to run against a throwaway Postgres
```

## Evals

```sh
uv run python -m evals.run --delay 14      # the delay keeps within the free tier's per-minute limit
```

Runs the 40 sample intents end to end. Each starts from a fresh test user, answers "yes" to a preview, and is scored from the carts and orders in the database, not by another model. Last run, with Gemini's free tier:

| Measure | Result |
|---|---|
| Task success | 38 of 40 |
| Constraint violations | 0 |
| Tool calls per intent | 2.27 |
| Latency per intent | 15.2 s average, 72.3 s at the 95th percentile |
| Cost per intent | $0.0020, at Gemini 3.1 Flash-Lite list price |

- **The two misses** ask for something the data does not have: intent 5 wants paneer biryani in Pune, and intent 6 names "Spice House 7" (R007 is "Dosa Junction 7", which carries an injected instruction). Genie says so and offers alternatives; the scorer expects an order preview.
- **Latency** is high because this run used `gemini-3.1-flash-lite` alone, the other daily quotas being used up, and waited out its per-minute limit. A run on an earlier revision, within quota, averaged 2.9 s.
- **Not held out:** the prompt was tuned against these 40 intents, so treat the score as a best case.

Per-intent replies are in [evals/results.json](evals/results.json).

## Deploy (Northflank and Neon)

1. Create a Neon project and copy its connection string with connection pooling off; the app pools its own connections.
2. In Northflank, create a combined service from this repo with build type Dockerfile, and expose port 8000 over HTTP.
3. Set `DATABASE_URL`, `GEMINI_API_KEY` and `PUBLIC_URL` (the service's public address).
4. Check it with the test-token call above.

## Limits worth knowing

- An outside assistant could call `place_order` without asking its user; see [ADR 2](docs/adr/0002-no-out-of-band-approval-for-outside-assistants.md).
- Dish data covers seven allergens. Others, such as sesame, cannot be checked and are reported as warnings.
- Genie's free tier sends messages to Google, which may use them to improve its products.
- Free-tier quotas are small: 500 requests a day on Gemini 3.5 Flash-Lite, 20 on 3.6 Flash, and an order takes about four. `GEMINI_MODEL` is a comma-separated list, and Genie moves to the next model when one is busy or out of quota. MCP clients are unaffected, since they bring their own model.
- Chat history lives in memory and is lost on restart; carts and orders are not.

Design notes: [ARCHITECTURE.md](ARCHITECTURE.md), [GLOSSARY.md](GLOSSARY.md), [docs/adr](docs/adr).
