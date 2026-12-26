import { type FormEvent, type ReactNode, useState } from "react";
import { type Me, type Meta, words } from "./api";

export type Profile = {
  name: string;
  diet: string;
  allergens: string[];
  city: string;
  locality: string;
  budget: number;
};

type Props = {
  meta: Meta;
  initial?: Me;
  submitLabel: string;
  children?: ReactNode;
  onSubmit: (profile: Profile) => Promise<void>;
};

export default function ProfileForm({ meta, initial, submitLabel, children, onSubmit }: Props) {
  const cities = Object.keys(meta.localities);
  const startCity = initial?.city ?? cities[0];
  const startLocality = initial?.address.split(",")[0] ?? "";
  const [profile, setProfile] = useState<Profile>({
    name: initial?.name ?? "",
    diet: initial?.diet ?? "veg",
    allergens: initial?.allergens.filter((a) => meta.allergens.includes(a)) ?? [],
    city: startCity,
    locality: meta.localities[startCity].includes(startLocality) ? startLocality : meta.localities[startCity][0],
    budget: initial?.budget ?? 500,
  });
  const [other, setOther] = useState(
    initial?.allergens.filter((a) => !meta.allergens.includes(a)).join(", ") ?? "",
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (change: Partial<Profile>) => setProfile((p) => ({ ...p, ...change }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setBusy(true);
    const extra = other.split(",").map((s) => s.trim()).filter(Boolean);
    try {
      await onSubmit({ ...profile, allergens: [...profile.allergens, ...extra] });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="form" onSubmit={submit}>
      {children}
      <label>
        Name
        <input value={profile.name} onChange={(e) => set({ name: e.target.value })} autoComplete="name" />
      </label>
      <label>
        Diet
        <select value={profile.diet} onChange={(e) => set({ diet: e.target.value })}>
          {meta.diets.map((d) => (
            <option key={d} value={d}>
              {d === "nonveg" ? "Non-vegetarian" : d[0].toUpperCase() + d.slice(1)}
            </option>
          ))}
        </select>
      </label>
      <fieldset>
        <legend>Allergies</legend>
        {meta.allergens.map((a) => (
          <label key={a} className="check">
            <input
              type="checkbox"
              checked={profile.allergens.includes(a)}
              onChange={(e) =>
                set({
                  allergens: e.target.checked
                    ? [...profile.allergens, a]
                    : profile.allergens.filter((x) => x !== a),
                })
              }
            />
            {words(a)}
          </label>
        ))}
      </fieldset>
      <label>
        Other allergies, separated by commas
        <input value={other} onChange={(e) => setOther(e.target.value)} />
      </label>
      <div className="pair">
        <label>
          City
          <select
            value={profile.city}
            onChange={(e) => set({ city: e.target.value, locality: meta.localities[e.target.value][0] })}
          >
            {cities.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          Delivery area
          <select value={profile.locality} onChange={(e) => set({ locality: e.target.value })}>
            {meta.localities[profile.city].map((l) => (
              <option key={l}>{l}</option>
            ))}
          </select>
        </label>
      </div>
      <label>
        Usual budget in rupees
        <input
          type="number"
          min={1}
          max={100000}
          required
          value={profile.budget}
          onChange={(e) => set({ budget: Number(e.target.value) })}
        />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy}>
        {submitLabel}
      </button>
    </form>
  );
}
