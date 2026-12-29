import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "~/api/client";
import { queries } from "~/api/queries";
import { ErrorNote, Field, Loaded } from "~/components/common";
import { fileQueries, people } from "./api";
import type { Person } from "./contract";
import { Confirm } from "./dialog";
import { ChatChoiceSection } from "./privacy";
import { texts } from "./texts";

/** Signing out, deleting the account, and for the operator the list of people. */
export function AccountPage() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const { data: account } = useQuery(queries.account());
  const [asks, setAsks] = useState(false);
  const leave = async () => {
    await navigate("/");
    client.setQueryData(queries.account().queryKey, null);
  };
  const signOut = useMutation({ mutationFn: people.signOut, onSuccess: leave });
  const remove = useMutation({ mutationFn: () => api.delete("/api/v1/auth/me"), onSuccess: leave });
  if (!account) return null;
  return (
    <>
      <title>{`${texts.account.title} – NiryatPath`}</title>
      <h1>{account.name}</h1>
      <p className="muted">{account.email}</p>
      <button type="button" onClick={() => signOut.mutate()}>
        {texts.account.signOut}
      </button>
      <ChatChoiceSection />
      {account.is_staff && <People own={account.id} />}
      {account.is_staff && (
        <section>
          <h2>{texts.nav.services}</h2>
          <p>
            <Link to="/services">{texts.account.services}</Link>
          </p>
        </section>
      )}
      <section>
        <h2>{texts.account.delete}</h2>
        <p>{texts.account.deleteText}</p>
        <button type="button" className="danger" onClick={() => setAsks(true)}>
          {texts.account.delete}
        </button>
        {(remove.error ?? signOut.error) && <ErrorNote error={(remove.error ?? signOut.error) as Error} />}
      </section>
      {asks && (
        <Confirm
          title={`${texts.account.delete}?`}
          text={texts.account.deleteText}
          button={texts.account.delete}
          onConfirm={() => remove.mutate()}
          onClose={() => setAsks(false)}
        />
      )}
    </>
  );
}

function People({ own }: { own: string }) {
  const client = useQueryClient();
  const list = useQuery(fileQueries.people());
  const [leaving, setLeaving] = useState<Person | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: fileQueries.people().queryKey });
  const send = useMutation({
    mutationFn: (person: Person) => people.sendInvitation(person.id).then(() => person),
  });
  const invite = useMutation({
    mutationFn: ({ email, name }: { email: string; name: string }) => people.invite(email, name),
    onSuccess: (person) => {
      send.mutate(person);
      return refresh();
    },
  });
  const remove = useMutation({
    mutationFn: (person: Person) => people.remove(person.id),
    onSettled: refresh,
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const text = (key: string) => String(new FormData(form).get(key) ?? "").trim();
    invite.mutate({ email: text("email"), name: text("name") }, { onSuccess: () => form.reset() });
  };
  return (
    <section>
      <h2>{texts.account.people}</h2>
      <p className="lead">{texts.account.peopleLead}</p>
      <form className="panel stack" onSubmit={submit}>
        <div className="fields">
          <Field label={texts.account.name} name="name" required maxLength={200} />
          <Field label={texts.signIn.email} name="email" type="email" required />
        </div>
        {(invite.error ?? send.error) && <ErrorNote error={(invite.error ?? send.error) as Error} />}
        <button type="submit" className="primary" disabled={invite.isPending || send.isPending}>
          {texts.account.invite}
        </button>
        {send.data && <p role="status">{texts.account.invited(send.data.name)}</p>}
      </form>
      {remove.error && <ErrorNote error={remove.error} />}
      <Loaded query={list}>
        {(persons) => (
          <ul className="list">
            {persons.map((person) => (
              <li key={person.id}>
                <div>
                  <strong>{person.name}</strong>{" "}
                  {person.is_staff && <span className="tag">{texts.account.operator}</span>}
                  <br />
                  <small>{person.email}</small>
                </div>
                {person.id !== own && (
                  <div className="buttons">
                    <button type="button" disabled={send.isPending} onClick={() => send.mutate(person)}>
                      {texts.account.sendAgain}
                      <span className="visually-hidden">: {person.name}</span>
                    </button>
                    <button type="button" onClick={() => setLeaving(person)}>
                      {texts.account.removeButton}
                      <span className="visually-hidden">: {person.name}</span>
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      {leaving && (
        <Confirm
          title={texts.account.removeTitle(leaving.name)}
          text={texts.account.removeText}
          button={texts.account.removeButton}
          onConfirm={() => remove.mutate(leaving)}
          onClose={() => setLeaving(null)}
        />
      )}
    </section>
  );
}
