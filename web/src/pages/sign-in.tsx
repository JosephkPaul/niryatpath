import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { api } from "~/api/client";
import { queries } from "~/api/queries";
import { ErrorNote, Field } from "~/components/common";
import { useLanguage } from "~/i18n";

export function SignInPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  // Only paths of this app. "//evil.example" would leave it.
  const next = /^\/(?!\/)/.test(params.get("next") ?? "") ? (params.get("next") ?? "/") : "/my/products";
  return <SignInForm onDone={() => navigate(next, { replace: true })} />;
}

/** One form for both cases. The page that needs an account shows it in place, so people do not lose their way. */
export function SignInForm({ onDone }: { onDone?: () => void }) {
  const { t, language } = useLanguage();
  const client = useQueryClient();
  const [isNew, setIsNew] = useState(false);
  const submit = useMutation({
    mutationFn: (form: FormData) => {
      const text = (key: string) => String(form.get(key) ?? "");
      const login = { email: text("email"), password: text("password") };
      return isNew
        ? api.post("/api/v1/auth/register", {
            body: { ...login, name: text("name"), business_name: text("business"), locale: language },
          })
        : api.post("/api/v1/auth/login", { body: login });
    },
    onSuccess: async (account) => {
      client.setQueryData(queries.account().queryKey, account);
      await client.invalidateQueries({ queryKey: ["my"] });
      onDone?.();
    },
  });
  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    submit.mutate(new FormData(event.currentTarget));
  };
  return (
    <section className="narrow">
      <title>{`${t.signIn} – NiryatPath`}</title>
      <h1>{isNew ? t.account.registerTitle : t.account.signInTitle}</h1>
      <form className="panel stack" onSubmit={onSubmit}>
        {isNew && (
          <>
            <Field label={t.account.name} name="name" autoComplete="name" required />
            <Field label={t.account.business} name="business" autoComplete="organization" />
          </>
        )}
        <Field label={t.account.email} name="email" type="email" autoComplete="email" required />
        <Field
          label={t.account.password}
          name="password"
          type="password"
          autoComplete={isNew ? "new-password" : "current-password"}
          minLength={isNew ? 10 : undefined}
          hint={isNew ? t.account.passwordHint : undefined}
          required
        />
        {submit.error && <ErrorNote error={submit.error} />}
        <button type="submit" className="primary" disabled={submit.isPending}>
          {isNew ? t.account.registerTitle : t.signIn}
        </button>
        <button
          type="button"
          className="quiet"
          onClick={() => {
            submit.reset();
            setIsNew(!isNew);
          }}
        >
          {isNew ? t.account.toSignIn : t.account.toRegister}
        </button>
      </form>
    </section>
  );
}
