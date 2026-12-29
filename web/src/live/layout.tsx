/** The frame of the live version. Everything behind it needs an account, because every answer costs something. */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, NavLink, Outlet, ScrollRestoration, useLocation } from "react-router";
import { session } from "~/api/client";
import { queries } from "~/api/queries";
import { Loaded } from "~/components/common";
import { Logo } from "~/components/icons";
import { AgreementStatus, LanguageSwitch } from "~/components/layout";
import { fileQueries } from "~/files/api";
import { SignIn } from "~/files/sign-in";
import { texts } from "~/files/texts";
import { forgetUploads } from "~/files/uploads";
import { closeOpened } from "~/files/viewer";
import { useLanguage } from "~/i18n";

export function LiveLayout() {
  const { t } = useLanguage();
  const client = useQueryClient();
  const account = useQuery(queries.account());
  const isSignedOut = account.data === null;
  // Whoever is invited can read before the first sign-in what happens with their data.
  const isOpenToAll = useLocation().pathname === "/privacy";

  useEffect(() => {
    const leave = () => client.setQueryData(queries.account().queryKey, null);
    session.addEventListener("ended", leave);
    return () => session.removeEventListener("ended", leave);
  }, [client]);

  // After signing out, nothing of the person may stay in the memory of this page or on the device.
  useEffect(() => {
    if (!isSignedOut) return;
    client.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== "account" });
    void forgetUploads();
    closeOpened();
  }, [isSignedOut, client]);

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
          {account.data && (
            <nav className="top-tools" aria-label="NiryatPath">
              <NavLink to="/" end>
                {texts.nav.files}
              </NavLink>
              <NavLink to="/tools">{texts.nav.tools}</NavLink>
              {account.data.is_staff && (
                <NavLink to="/services" className="only-wide">
                  {texts.nav.services}
                </NavLink>
              )}
              <NavLink to="/account">{texts.nav.account}</NavLink>
            </nav>
          )}
        </div>
      </header>
      <main id="content" className="wrap">
        <Loaded query={account}>{(person) => (person || isOpenToAll ? <Outlet /> : <SignIn />)}</Loaded>
      </main>
      <ScrollRestoration />
    </>
  );
}

/** The programs for duties and origin sleep on free computers. Opening one of their pages wakes them up. */
export function ToolsLayout() {
  const { data } = useQuery(fileQueries.tools());
  if (!data?.ready) {
    return (
      <div className="narrow page" role="status">
        <title>{`${texts.tools.starting} – NiryatPath`}</title>
        <h1>{texts.tools.starting}</h1>
        <p>{texts.tools.startingText}</p>
        <progress aria-label={texts.tools.starting} />
        <p>
          <Link to="/">{texts.tools.meanwhile}</Link>
        </p>
      </div>
    );
  }
  return (
    <>
      <div className="tools-top no-print">
        <AgreementStatus />
        <LanguageSwitch />
      </div>
      <Outlet />
    </>
  );
}
