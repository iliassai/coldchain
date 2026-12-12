import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { roleLabel } from "../lib";

const navClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-3 py-2 text-sm font-medium ${
    isActive ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-200"
  }`;

export function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-3 px-4 py-3">
          <span className="mr-4 text-lg font-bold tracking-tight">Cold Chain</span>
          <nav className="flex flex-1 gap-1">
            <NavLink to="/" end className={navClass}>
              Réfrigérateurs
            </NavLink>
            <NavLink to="/incidents" className={navClass}>
              Incidents
            </NavLink>
          </nav>
          {user && (
            <div className="flex items-center gap-3 text-sm">
              <span className="text-slate-600">
                {user.full_name || user.email} · {roleLabel(user.role)}
              </span>
              <button
                className="rounded-md border border-slate-300 px-3 py-1.5 font-medium hover:bg-slate-100"
                onClick={async () => {
                  await logout();
                  navigate("/login");
                }}
              >
                Déconnexion
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
