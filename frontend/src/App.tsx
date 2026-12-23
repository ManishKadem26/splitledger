import { useState } from "react";
import { Link, Route, Routes } from "react-router";
import { Loading } from "./components/ui";
import { type Me, session } from "./lib/api";
import { useResource } from "./lib/hooks";
import { AuthPage } from "./pages/AuthPage";
import { GroupPage } from "./pages/GroupPage";
import { GroupsPage } from "./pages/GroupsPage";
import { WalletPage } from "./pages/WalletPage";

export function App() {
  const [signedIn, setSignedIn] = useState(session.token() !== null);
  if (!signedIn) return <AuthPage onSignedIn={() => setSignedIn(true)} />;
  return (
    <SignedIn
      onLogOut={() => {
        session.end();
        setSignedIn(false);
      }}
    />
  );
}

function SignedIn({ onLogOut }: { onLogOut: () => void }) {
  const { data: me, error } = useResource<Me>("/me");
  return (
    <>
      <header className="bg-ink text-white">
        <nav className="mx-auto flex min-h-14 max-w-5xl flex-wrap items-center gap-x-5 px-4">
          <Link to="/" className="mr-auto py-3 text-lg font-bold outline-white">
            SplitLedger
          </Link>
          {me?.demo_wallet_enabled && (
            <Link to="/wallet" className="py-3 underline-offset-4 outline-white hover:underline">
              Wallet
            </Link>
          )}
          <button
            className="cursor-pointer py-3 underline-offset-4 outline-white hover:underline"
            onClick={onLogOut}
          >
            Log out
          </button>
        </nav>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-8">
        {me ? (
          <Routes>
            <Route path="/" element={<GroupsPage />} />
            <Route path="/groups/:groupId" element={<GroupPage me={me} />} />
            <Route path="/wallet" element={<WalletPage />} />
            <Route
              path="*"
              element={
                <p>
                  This page does not exist.{" "}
                  <Link to="/" className="underline">
                    Go to your groups
                  </Link>
                </p>
              }
            />
          </Routes>
        ) : (
          <Loading error={error} />
        )}
      </main>
    </>
  );
}
