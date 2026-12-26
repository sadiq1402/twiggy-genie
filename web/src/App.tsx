import { useEffect, useState } from "react";
import { api, ApiError, type Me, type Meta, words } from "./api";
import Auth from "./Auth";
import Chat from "./Chat";
import Connect from "./Connect";
import ProfileForm from "./ProfileForm";

type View = "chat" | "profile" | "connect";

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [view, setView] = useState<View>("chat");
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([
      api<Meta>("/api/meta").then(setMeta),
      api<Me>("/api/me")
        .then(setMe)
        .catch((e) => {
          if (!(e instanceof ApiError && e.status === 401)) throw e;
        }),
    ])
      .catch((e) => setError(e.message))
      .finally(() => setReady(true));
  }, []);

  if (!ready) return <p className="boot">Opening the kitchen</p>;
  if (!meta) return <p className="boot">Could not reach the server. {error}</p>;
  if (!me) return <Auth meta={meta} onSignedIn={setMe} />;

  const signOut = async () => {
    await api("/api/auth/logout", "POST");
    setMe(null);
    setView("chat");
  };

  const rules = [me.diet, ...me.allergens.map((a) => `no ${words(a)}`)];

  return (
    <div className="shell">
      <header className="bar">
        <button className="brand" onClick={() => setView("chat")}>
          Twiggy Genie
        </button>
        <button className="rules" onClick={() => setView("profile")} title="Edit your profile">
          {rules.map((rule) => (
            <span key={rule} className="stamp">
              {rule}
            </span>
          ))}
          <span className="where">to {me.address}</span>
        </button>
        <nav>
          <button aria-current={view === "connect"} onClick={() => setView("connect")}>
            Connect an assistant
          </button>
          <button onClick={signOut}>Sign out</button>
        </nav>
      </header>
      {/* the chat stays mounted so switching views does not lose the conversation */}
      <div hidden={view !== "chat"} className="view">
        <Chat me={me} />
      </div>
      {view === "profile" && (
        <main className="page">
          <h1>Your profile</h1>
          <p>These rules apply to everything you order, from Genie or any other assistant.</p>
          <ProfileForm
            meta={meta}
            initial={me}
            submitLabel="Save profile"
            onSubmit={async (profile) => {
              setMe(await api<Me>("/api/profile", "PUT", profile));
              setView("chat");
            }}
          />
        </main>
      )}
      {view === "connect" && <Connect />}
    </div>
  );
}
