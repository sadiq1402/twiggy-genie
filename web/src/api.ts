export type Me = {
  email: string | null;
  name: string;
  diet: string;
  allergens: string[];
  city: string;
  budget: number;
  address: string;
};

export type Meta = { diets: string[]; allergens: string[]; localities: Record<string, string[]> };

export type Limits = { diets: string[]; exclude_allergens: string[]; max_total: number | null };

export type CartLine = {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total?: number;
  veg_type?: string;
  blocked_reason?: string | null;
};

export type Cart = {
  restaurant_name: string | null;
  items: CartLine[];
  total: number;
  eta_minutes: number | null;
  limits: Limits;
  warnings: string[];
};

export type Suggestions = {
  label: string;
  dishes: { dish_id: string; name: string; restaurant_name: string; price: number; eta_minutes: number }[];
  warnings: string[];
};

export type Preview = {
  confirmation_id: string;
  total: number;
  eta_minutes: number;
  address: string;
  high_value: boolean;
  warnings: string[];
  cart: Cart;
};

export type Order = {
  id: string;
  restaurant_name: string;
  items: CartLine[];
  total: number;
  status: string;
  eta_minutes: number;
  address: string;
};

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

export async function api<T = void>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new ApiError(await errorText(response), response.status);
  return response.status === 204 ? (undefined as T) : response.json();
}

async function errorText(response: Response): Promise<string> {
  const data = await response.json().catch(() => null);
  if (typeof data?.detail === "string") return data.detail;
  if (Array.isArray(data?.detail)) {
    return data.detail.map((d: { loc: string[]; msg: string }) => `${d.loc.at(-1)}: ${d.msg}`).join(". ");
  }
  return data?.message ?? `Request failed (${response.status})`;
}

export type ChatEvent =
  | { type: "text"; delta: string }
  | { type: "tool_call"; id: string; name: string; args: Record<string, unknown> }
  | { type: "tool_result"; id: string; name: string; ok: boolean; result: unknown }
  | { type: "preview"; preview: Preview }
  | { type: "order"; order: Order }
  | { type: "error"; message: string }
  | { type: "done" };

export async function chat(message: string, onEvent: (event: ChatEvent) => void): Promise<void> {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
  });
  if (!response.ok || !response.body) throw new ApiError(await errorText(response), response.status);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const frames = buffer.split("\n\n");
    buffer = frames.pop()!;
    for (const frame of frames) {
      if (frame.startsWith("data: ")) onEvent(JSON.parse(frame.slice(6)));
    }
  }
}

export const rupees = (n: number) => `₹${n.toLocaleString("en-IN")}`;

export const words = (value: string) => value.replace(/_/g, " ");
