import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  type Cart,
  chat,
  type ChatEvent,
  type Me,
  type Order,
  type Preview,
  rupees,
  type Suggestions,
} from "./api";
import FoodMark from "./FoodMark";
import { canListen, listen, speak } from "./speech";
import Ticket, { STATUS_LABELS, Tracking } from "./Ticket";
import { describe, type ToolItem } from "./trace";

type Item =
  | { kind: "user" | "genie" | "notice"; text: string }
  | ({ kind: "tool" } & ToolItem)
  | { kind: "preview"; preview: Preview };

const EXAMPLES = [
  "Something spicy under ₹300 in 30 minutes",
  "A light lunch",
  "Chicken biryani for two",
  "Mera usual mangwa do",
];

export default function Chat({ me }: { me: Me }) {
  const [items, setItems] = useState<Item[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [openPreview, setOpenPreview] = useState<string | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [order, setOrder] = useState<Order | null>(null);
  const [listening, setListening] = useState(false);
  const [aloud, setAloud] = useState(false);
  const [now, setNow] = useState<Suggestions | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const stopListening = useRef<() => void>(() => {});

  const refreshCart = useCallback(() => api<Cart>("/api/cart").then(setCart).catch(() => {}), []);

  useEffect(() => {
    void refreshCart();
    void api<Order[]>("/api/orders").then((orders) => setOrder(orders[0] ?? null));
    const events = new EventSource("/api/events");
    events.onmessage = (message) => {
      const update = JSON.parse(message.data) as { order_id: string; status: string };
      setOrder((o) => (o?.id === update.order_id ? { ...o, status: update.status } : o));
      setItems((list) => [...list, { kind: "notice", text: STATUS_LABELS[update.status] }]);
    };
    return () => events.close();
  }, [refreshCart]);

  // the profile decides what is blocked, so re-read the cart when it changes
  useEffect(() => void refreshCart(), [me, refreshCart]);

  useEffect(() => {
    // newer browsers return a promise here, which React would try to call as a cleanup
    end.current?.scrollIntoView({ block: "nearest" });
  }, [items]);

  // fetched each time the chat is empty, so the meal and opening hours are current
  const fresh = items.length === 0;
  useEffect(() => {
    if (fresh) void api<Suggestions>("/api/suggestions").then(setNow).catch(() => setNow(null));
  }, [fresh, me]);

  const send = async (text: string, approving = false) => {
    if (!text.trim() || busy) return;
    setDraft("");
    setBusy(true);
    if (!approving) setOpenPreview(null);
    setItems((list) => [...list, { kind: "user", text }]);
    let reply = "";

    const onEvent = (event: ChatEvent) => {
      if (event.type === "text") {
        reply += event.delta;
        setItems((list) => {
          const last = list.at(-1);
          return last?.kind === "genie"
            ? [...list.slice(0, -1), { kind: "genie", text: last.text + event.delta }]
            : [...list, { kind: "genie", text: event.delta.trimStart() }];
        });
      } else if (event.type === "tool_call") {
        setItems((list) => [...list, { kind: "tool", id: event.id, name: event.name, args: event.args }]);
      } else if (event.type === "tool_result") {
        setItems((list) => {
          const at = list.findLastIndex((i) => i.kind === "tool" && i.name === event.name && i.ok === undefined);
          return list.map((i, n) => (n === at ? { ...i, ok: event.ok, result: event.result } : i));
        });
        void refreshCart();
      } else if (event.type === "preview") {
        setOpenPreview(event.preview.confirmation_id);
        setItems((list) => [...list, { kind: "preview", preview: event.preview }]);
      } else if (event.type === "order") {
        setOpenPreview(null);
        setOrder(event.order);
      } else if (event.type === "error") {
        setItems((list) => [...list, { kind: "notice", text: event.message }]);
      }
    };

    try {
      await chat(text, onEvent);
      if (aloud && reply) speak(reply);
    } catch (e) {
      setItems((list) => [...list, { kind: "notice", text: (e as Error).message }]);
    } finally {
      setBusy(false);
      void refreshCart();
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void send(draft);
  };

  const microphone = () => {
    if (listening) return stopListening.current();
    setListening(true);
    setAloud(true);
    stopListening.current = listen(
      (text) => void send(text),
      () => setListening(false),
      (problem) => setItems((list) => [...list, { kind: "notice", text: problem }]),
    );
  };

  const reset = async () => {
    await api("/api/chat/reset", "POST");
    setItems([]);
    setOpenPreview(null);
    await refreshCart();
  };

  return (
    <div className="desk">
      <section className="talk" aria-label="Chat with Genie">
        <div className="scroll">
          {items.length === 0 && (
            <div className="start">
              <h1>What are you hungry for{me.name ? `, ${me.name.split(" ")[0]}` : ""}?</h1>
              <p>Say the dish, the mood or the limit. Nothing is ordered until you say yes.</p>
              {now && now.dishes.length > 0 && (
                <>
                  <h2>{now.label}. Open now and within your profile:</h2>
                  {now.warnings.map((w) => (
                    <p key={w} className="warning">
                      {w}
                    </p>
                  ))}
                  <div className="examples">
                    {now.dishes.map((d) => (
                      <button key={d.dish_id} onClick={() => send(`Order ${d.name} from ${d.restaurant_name}`)}>
                        {d.name} from {d.restaurant_name}, {rupees(d.price)}
                      </button>
                    ))}
                  </div>
                  <h2>Or just say it:</h2>
                </>
              )}
              <div className="examples">
                {EXAMPLES.map((e) => (
                  <button key={e} onClick={() => send(e)}>
                    {e}
                  </button>
                ))}
              </div>
            </div>
          )}
          {items.map((item, n) => {
            if (item.kind === "tool") return <Trace key={n} item={item} />;
            if (item.kind === "preview") {
              const open = openPreview === item.preview.confirmation_id;
              return (
                <PreviewCard
                  key={n}
                  preview={item.preview}
                  open={open && !busy}
                  onPlace={() => send("yes", true)}
                  onChange={() => input.current?.focus()}
                />
              );
            }
            return (
              <p key={n} className={item.kind}>
                {item.kind === "genie" ? formatted(item.text) : item.text}
              </p>
            );
          })}
          {busy && <p className="working">Genie is working</p>}
          <div ref={end} />
        </div>
        <form className="compose" onSubmit={submit}>
          <input
            ref={input}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Order in English or Hinglish"
            aria-label="Message"
          />
          {canListen && (
            <button type="button" onClick={microphone} aria-pressed={listening}>
              {listening ? "Listening" : "Speak"}
            </button>
          )}
          <button className="primary" disabled={busy || !draft.trim()}>
            Send
          </button>
        </form>
        <div className="under">
          <label className="check">
            <input type="checkbox" checked={aloud} onChange={(e) => setAloud(e.target.checked)} />
            Read replies aloud
          </label>
          <button className="link" onClick={reset}>
            New chat
          </button>
        </div>
      </section>
      <aside>
        <Ticket cart={cart} onChange={setCart} />
        {order && <Tracking order={order} onChange={setOrder} />}
      </aside>
    </div>
  );
}

// the model writes a little markdown: bold names and bulleted lists
function formatted(text: string) {
  return text
    .replace(/^[ \t]*[*-][ \t]+/gm, "• ")
    .split(/\*\*([^*\n]+)\*\*/)
    .map((part, n) => (n % 2 ? <strong key={n}>{part}</strong> : part));
}

function Trace({ item }: { item: ToolItem }) {
  return (
    <details className={`trace ${item.ok === false ? "failed" : ""}`}>
      <summary>{describe(item)}</summary>
      <pre>{JSON.stringify({ tool: item.name, args: item.args, result: item.result }, null, 2)}</pre>
    </details>
  );
}

type CardProps = { preview: Preview; open: boolean; onPlace: () => void; onChange: () => void };

function PreviewCard({ preview, open, onPlace, onChange }: CardProps) {
  return (
    <div className="preview">
      <h3>{preview.cart.restaurant_name}</h3>
      <ul>
        {preview.cart.items.map((line) => (
          <li key={line.dish_id}>
            <span>
              <FoodMark type={line.veg_type!} /> {line.quantity} × {line.name}
            </span>
            <span>{rupees(line.unit_price * line.quantity)}</span>
          </li>
        ))}
      </ul>
      <p className="total">
        <span>Total</span>
        <span>{rupees(preview.total)}</span>
      </p>
      <p>
        About {preview.eta_minutes} minutes to {preview.address}
      </p>
      {preview.warnings.map((w) => (
        <p key={w} className="warning">
          {w}
        </p>
      ))}
      {preview.high_value && <p className="warning">Above ₹2,000, so Genie will ask you twice.</p>}
      {open && (
        <div className="row">
          <button className="primary" onClick={onPlace}>
            Place order
          </button>
          <button onClick={onChange}>Change something</button>
        </div>
      )}
    </div>
  );
}

