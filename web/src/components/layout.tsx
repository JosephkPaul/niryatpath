import { useQuery } from "@tanstack/react-query";
import { Link, Outlet, ScrollRestoration, useLocation } from "react-router";
import { queries } from "~/api/queries";
import { useLanguage } from "~/i18n";
import { day } from "~/lib/format";
import { Icon, type IconName, Logo } from "./icons";

const LINKS = [
  { to: "/", key: "duty", icon: "search", area: /^\/(products\/|$)/ },
  { to: "/origin", key: "origin", icon: "check", area: /^\/origin/ },
  { to: "/landed-cost", key: "cost", icon: "coins", area: /^\/landed-cost/ },
  { to: "/opportunities", key: "markets", icon: "chart", area: /^\/opportunities/ },
  { to: "/assistant", key: "assistant", icon: "chat", area: /^\/assistant/ },
  { to: "/my/products", key: "mine", icon: "folder", area: /^\/my\// },
] as const satisfies readonly { to: string; key: string; icon: IconName; area: RegExp }[];

function AgreementStatus() {
  const { t, language } = useLanguage();
  const { data } = useQuery(queries.agreement());
  if (!data) return null;
  const start = day(data.start, language);
  return (
    <aside className="status no-print" aria-label={t.status.label}>
      {data.in_force ? t.status.active(start) : t.status.waiting(start)}
    </aside>
  );
}

export function Layout() {
  const { t, language, setLanguage } = useLanguage();
  const { data: account } = useQuery(queries.account());
  const { pathname } = useLocation();
  return (
    <>
      <a className="skip" href="#content">
        {t.skip}
      </a>
      <header className="top no-print">
        <div className="wrap top-row">
          <Link to="/" className="brand">
            <Logo /> NiryatPath
          </Link>
          <nav aria-label="NiryatPath">
            {LINKS.map(({ to, key, icon, area }) => (
              <Link key={to} to={to} aria-current={area.test(pathname) ? "page" : undefined}>
                <Icon name={icon} />
                <span>{t.nav[key]}</span>
              </Link>
            ))}
          </nav>
          <div className="top-tools">
            <button
              type="button"
              className="quiet"
              lang={language === "en" ? "hi" : "en"}
              onClick={() => setLanguage(language === "en" ? "hi" : "en")}
            >
              {t.otherLanguage}
            </button>
            {account ? (
              <Link to="/my/profile" className="account">
                {account.name}
              </Link>
            ) : (
              <Link to="/sign-in">{t.signIn}</Link>
            )}
          </div>
        </div>
      </header>
      <AgreementStatus />
      <main id="content" className="wrap">
        <Outlet />
      </main>
      <footer className="wrap no-print">
        <p>{t.footer}</p>
      </footer>
      <ScrollRestoration />
    </>
  );
}

export function ErrorPage() {
  const { t } = useLanguage();
  return (
    <div className="wrap page">
      <title>NiryatPath</title>
      <h1>{t.notFound.title}</h1>
      <Link to="/">{t.notFound.back}</Link>
    </div>
  );
}
