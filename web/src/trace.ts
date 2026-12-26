import { rupees, words } from "./api";

export type ToolItem = {
  id: string;
  name: string;
  args: Record<string, unknown>;
  ok?: boolean;
  result?: any;
};

const VERBS: Record<string, string> = {
  search_restaurants: "Searching restaurants",
  get_menu: "Reading a menu",
  add_to_cart: "Adding to the cart",
  update_cart_item: "Changing the cart",
  view_cart: "Checking the cart",
  preview_order: "Preparing your order",
  place_order: "Placing the order",
  track_order: "Checking the order",
  cancel_order: "Cancelling the order",
  list_orders: "Looking at past orders",
};

export function describe({ name, args, ok, result }: ToolItem): string {
  const detail = Object.entries(args)
    .filter(([key, value]) => value !== null && key !== "confirmation_id" && key !== "acknowledge_high_value")
    .map(([key, value]) => `${words(key)} ${Array.isArray(value) ? value.join(" ") : value}`)
    .join(", ");
  const base = `${VERBS[name] ?? name}${detail ? ` (${detail})` : ""}`;
  if (ok === undefined) return base;
  if (!ok) return `${base}: ${String(result).replace(/^Error executing tool \w+: (\w+: )?/, "")}`;
  if (name === "search_restaurants") return `${base}: ${result.restaurants.length} found`;
  if (result?.total !== undefined) return `${base}: total ${rupees(result.total)}`;
  return `${base}: done`;
}
