// the green and brown marks printed on Indian food packets
export default function FoodMark({ type }: { type: string }) {
  return <span className={`mark ${type}`} role="img" aria-label={type === "nonveg" ? "non-veg" : type} />;
}
