import React from "react";
import ReactDOM from "react-dom/client";
import { ClerkProvider } from "@clerk/react";
import App from "./App";
import "./styles.css";

const publishableKey = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {publishableKey ? (
      <ClerkProvider publishableKey={publishableKey}>
        <App />
      </ClerkProvider>
    ) : (
      <main className="auth-setup">
        <section>
          <div className="brand-mark">r.</div>
          <h1>Authentication setup required</h1>
          <p>Set VITE_CLERK_PUBLISHABLE_KEY in frontend/web/.env.local, then restart the Vite server.</p>
        </section>
      </main>
    )}
  </React.StrictMode>,
);
