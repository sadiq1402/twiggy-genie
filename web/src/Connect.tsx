import { type FormEvent, useEffect, useState } from "react";
import { api } from "./api";

type Token = { id: string; label: string; created_at: number };

export default function Connect() {
  const [tokens, setTokens] = useState<Token[]>([]);
  const [label, setLabel] = useState("Cursor");
  const [created, setCreated] = useState("");
  const [error, setError] = useState("");
  const url = `${location.origin}/mcp`;
  const shown = created || "YOUR_TOKEN";

  const load = () => api<Token[]>("/api/tokens").then(setTokens).catch((e) => setError(e.message));
  useEffect(() => void load(), []);

  const create = async (event: FormEvent) => {
    event.preventDefault();
    try {
      setCreated((await api<{ token: string }>("/api/tokens", "POST", { label })).token);
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const revoke = async (id: string) => {
    await api(`/api/tokens/${id}`, "DELETE");
    setCreated("");
    await load();
  };

  return (
    <main className="page">
      <h1>Connect an assistant</h1>
      <p>Any assistant that speaks MCP can order for you. It follows your profile and cannot change it.</p>
      <form className="row" onSubmit={create}>
        <input aria-label="Token name" value={label} onChange={(e) => setLabel(e.target.value)} required />
        <button className="primary">Create token</button>
      </form>
      {error && <p className="error">{error}</p>}
      {created && (
        <p>
          Copy this token now. It is not shown again.
          <code className="secret">{created}</code>
        </p>
      )}
      <ul className="tokens">
        {tokens.map((t) => (
          <li key={t.id}>
            {t.label}
            <span>created {new Date(t.created_at * 1000).toLocaleDateString()}</span>
            <button onClick={() => revoke(t.id)}>Revoke</button>
          </li>
        ))}
      </ul>
      <h2>Cursor</h2>
      <pre>{`{
  "mcpServers": {
    "twiggy": { "url": "${url}", "headers": { "Authorization": "Bearer ${shown}" } }
  }
}`}</pre>
      <h2>Claude Desktop</h2>
      <pre>{`{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "${url}", "--header", "Authorization:\${AUTH}"],
      "env": { "AUTH": "Bearer ${shown}" }
    }
  }
}`}</pre>
      <h2>MCP Inspector</h2>
      <pre>{`npx @modelcontextprotocol/inspector`}</pre>
      <p>
        Choose Streamable HTTP, enter <code>{url}</code>, and add the header{" "}
        <code>Authorization: Bearer {shown}</code>.
      </p>
    </main>
  );
}
