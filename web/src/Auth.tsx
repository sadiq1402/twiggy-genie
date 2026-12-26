import { type FormEvent, useState } from "react";
import { api, type Me, type Meta } from "./api";
import ProfileForm from "./ProfileForm";

export default function Auth({ meta, onSignedIn }: { meta: Meta; onSignedIn: (me: Me) => void }) {
  const [creating, setCreating] = useState(true);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  const logIn = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    try {
      onSignedIn(await api<Me>("/api/auth/login", "POST", { email, password }));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const credentials = (
    <>
      <label>
        Email
        <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
      </label>
      <label>
        Password
        <input
          type="password"
          required
          minLength={8}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete={creating ? "new-password" : "current-password"}
        />
      </label>
    </>
  );

  return (
    <main className="welcome">
      <section>
        <h1>Twiggy Genie</h1>
        <p className="ask">“Something spicy under ₹300, no peanuts, here in 30 minutes. I’m vegetarian.”</p>
        <p>Say it like that. Genie finds it, shows you the order, and waits for your yes.</p>
      </section>
      <section>
        <h2>{creating ? "Create your account" : "Log in"}</h2>
        {creating ? (
          <ProfileForm
            meta={meta}
            submitLabel="Create account"
            onSubmit={async (profile) =>
              onSignedIn(await api<Me>("/api/auth/signup", "POST", { email, password, ...profile }))
            }
          >
            {credentials}
          </ProfileForm>
        ) : (
          <form className="form" onSubmit={logIn}>
            {credentials}
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <button className="primary">Log in</button>
          </form>
        )}
        <button className="link" onClick={() => setCreating(!creating)}>
          {creating ? "I already have an account" : "Create a new account"}
        </button>
      </section>
    </main>
  );
}
