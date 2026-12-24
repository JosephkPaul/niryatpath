import { useQuery } from "@tanstack/react-query";
import { Link, Outlet, ScrollRestoration, useLocation } from "react-router";
import { queries } from "~/api/queries";
import { LANGUAGES, type Language, useLanguage } from "~/i18n";
import { day } from "~/lib/format";
import { Icon, Logo } from "./icons";

export function AgreementStatus() {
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

/** Each language stands under its own name, so people find it also in a page that they cannot read. */
export function LanguageSwitch() {
  const { t, language, setLanguage } = useLanguage();
  return (
    <select
      className="language"
      aria-label={t.language}
      value={language}
      onChange={(event) => setLanguage(event.target.value as Language)}
    >
      {Object.entries(LANGUAGES).map(([code, name]) => (
        <option key={code} value={code} lang={code}>
          {name}
        </option>
      ))}
    </select>
  );
}

function AccountLink() {
  const { t } = useLanguage();
  const { data: account } = useQuery(queries.account());
  const { pathname, search } = useLocation();
  if (!account) return <Link to="/sign-in">{t.signIn}</Link>;
  // A guest already has an account. An email and a password make it last.
  if (account.is_guest) {
    return <Link to={`/sign-in?next=${encodeURIComponent(pathname + search)}`}>{t.keep}</Link>;
  }
  return (
    <Link to="/my/profile" className="account">
      {account.name}
    </Link>
  );
}

export function Layout() {
  const { t } = useLanguage();
  const { pathname } = useLocation();
  return (
    <>
      <a className="skip" href="#content">
        {t.skip}
      </a>
      <header className="top no-print">
        <div className="wrap top-row">
          <Link to="/" className="brand">
            <Logo /> <span>NiryatPath</span>
          </Link>
          {/* The assistant uses every tool itself, so the way to the single tools is short and quiet. */}
          <nav className="top-tools" aria-label="NiryatPath">
            {pathname === "/" ? (
              <Link to="/tools">{t.nav.tools}</Link>
            ) : (
              <Link to="/">
                <Icon name="chat" /> {t.nav.assistant}
              </Link>
            )}
            <LanguageSwitch />
            <AccountLink />
          </nav>
        </div>
      </header>
      <AgreementStatus />
      <main id="content" className="wrap">
        <Outlet />
      </main>
      {/* The conversation says the same in one short line at its input. */}
      {pathname !== "/" && (
        <footer className="wrap no-print">
          <p>{t.footer}</p>
        </footer>
      )}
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
