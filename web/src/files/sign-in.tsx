import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link } from "react-router";
import { queries } from "~/api/queries";
import { ErrorNote, Field } from "~/components/common";
import { people } from "./api";
import { texts } from "./texts";

/** First the email, then the code from it. Nobody needs a password. */
export function SignIn() {
  const client = useQueryClient();
  const [email, setEmail] = useState("");
  const send = useMutation({ mutationFn: people.sendCode, onSuccess: (_, address) => setEmail(address) });
  const enter = useMutation({
    mutationFn: (code: string) => people.signIn(email, code),
    onSuccess: () => client.invalidateQueries({ queryKey: queries.account().queryKey }),
  });
  const words = (event: FormEvent<HTMLFormElement>, name: string) => {
    event.preventDefault();
    return String(new FormData(event.currentTarget).get(name) ?? "").trim();
  };
  return (
    <div className="narrow page">
      <title>{`${texts.signIn.title} – NiryatPath`}</title>
      <h1>{texts.signIn.title}</h1>
      <p>{texts.signIn.lead}</p>
      {email === "" ? (
        <form className="panel stack" onSubmit={(event) => send.mutate(words(event, "email"))}>
          <Field label={texts.signIn.email} name="email" type="email" autoComplete="email" required />
          {send.error && <ErrorNote error={send.error} />}
          <button type="submit" className="primary" disabled={send.isPending}>
            {texts.signIn.send}
          </button>
        </form>
      ) : (
        <form className="panel stack" onSubmit={(event) => enter.mutate(words(event, "code"))}>
          <p role="status">{texts.signIn.sent(email)}</p>
          <Field
            label={texts.signIn.code}
            name="code"
            inputMode="numeric"
            // The phone offers the code from the email by itself.
            autoComplete="one-time-code"
            pattern="\s*(\d\s*){6}"
            required
            autoFocus
          />
          {enter.error && <ErrorNote error={enter.error} />}
          <button type="submit" className="primary" disabled={enter.isPending}>
            {texts.signIn.submit}
          </button>
          <button
            type="button"
            className="quiet"
            onClick={() => {
              setEmail("");
              enter.reset();
            }}
          >
            {texts.signIn.other}
          </button>
        </form>
      )}
      <p>
        <Link to="/privacy">{texts.privacy.more}</Link>
      </p>
    </div>
  );
}
