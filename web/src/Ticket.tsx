import { api, type Cart, type Order, rupees, words } from "./api";
import FoodMark from "./FoodMark";

export const STATUS_LABELS: Record<string, string> = {
  PLACED: "Order placed",
  ACCEPTED: "The restaurant accepted your order",
  PREPARING: "Your food is being prepared",
  OUT_FOR_DELIVERY: "Your order is out for delivery",
  DELIVERED: "Delivered. Enjoy your meal",
  CANCELLED: "Order cancelled",
};

const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

export default function Ticket({ cart, onChange }: { cart: Cart | null; onChange: (cart: Cart) => void }) {
  if (!cart) return null;
  const { limits } = cart;
  const stamps = [
    ...limits.diets,
    ...limits.exclude_allergens.map((a) => `no ${words(a)}`),
    ...(limits.max_total ? [`under ${rupees(limits.max_total)}`] : []),
  ];

  const setQuantity = async (dishId: string, quantity: number) => {
    onChange(
      await api<Cart>(`/api/cart/items/${dishId}`, "PUT", { quantity }).catch(async (e) => {
        const current = await api<Cart>("/api/cart");
        return { ...current, warnings: [e.message, ...current.warnings] };
      }),
    );
  };

  return (
    <section className="ticket" aria-label="Your cart">
      <h2>{cart.restaurant_name ?? "Your order ticket"}</h2>
      {stamps.length > 0 && (
        <div className="stamps">
          {stamps.map((s) => (
            <span key={s} className="stamp">
              {s}
            </span>
          ))}
          <button className="link" onClick={async () => onChange(await api<Cart>("/api/cart/limits", "DELETE"))}>
            Clear these limits
          </button>
        </div>
      )}
      {cart.items.length === 0 ? (
        <p className="empty">Nothing yet. Ask Genie for something.</p>
      ) : (
        <>
          <ul>
            {cart.items.map((line) => (
              <li key={line.dish_id} className={line.blocked_reason ? "blocked" : ""}>
                <span className="dish">
                  <FoodMark type={line.veg_type!} /> {line.name}
                </span>
                <span className="stepper">
                  <button aria-label={`One less ${line.name}`} onClick={() => setQuantity(line.dish_id, line.quantity - 1)}>
                    −
                  </button>
                  {line.quantity}
                  <button aria-label={`One more ${line.name}`} onClick={() => setQuantity(line.dish_id, line.quantity + 1)}>
                    +
                  </button>
                </span>
                <span>{rupees(line.unit_price * line.quantity)}</span>
              </li>
            ))}
          </ul>
          <p className="total">
            <span>Total</span>
            <span>{rupees(cart.total)}</span>
          </p>
          <p>About {cart.eta_minutes} minutes</p>
        </>
      )}
      {cart.warnings.map((w) => (
        <p key={w} className="warning">
          {w}
        </p>
      ))}
    </section>
  );
}

export function Tracking({ order, onChange }: { order: Order; onChange: (order: Order) => void }) {
  const at = STEPS.indexOf(order.status);
  return (
    <section className="tracking" aria-label="Latest order">
      <h2>{STATUS_LABELS[order.status]}</h2>
      <p>
        {order.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")} from {order.restaurant_name},{" "}
        {rupees(order.total)}
      </p>
      {at >= 0 && (
        <ol className="rail" aria-label={`Step ${at + 1} of ${STEPS.length}`}>
          {STEPS.map((step, n) => (
            <li key={step} className={n <= at ? "passed" : ""} title={STATUS_LABELS[step]} />
          ))}
        </ol>
      )}
      {(order.status === "PLACED" || order.status === "ACCEPTED") && (
        <button onClick={async () => onChange(await api<Order>(`/api/orders/${order.id}/cancel`, "POST"))}>
          Cancel order
        </button>
      )}
    </section>
  );
}
