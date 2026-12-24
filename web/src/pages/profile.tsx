import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import { api } from "~/api/client";
import { queries } from "~/api/queries";
import { ErrorNote, Field } from "~/components/common";
import { useLanguage } from "~/i18n";

export function Profile() {
  const { t } = useLanguage();
  const client = useQueryClient();
  const navigate = useNavigate();
  const { data: account } = useQuery(queries.account());
  const [asks, setAsks] = useState(false);
  const save = useMutation({
    mutationFn: (form: FormData) => {
      const text = (key: string) => String(form.get(key) ?? "").trim();
      const body = {
        name: text("name"),
        iec: text("iec"),
        address: text("address"),
        state: text("state"),
        sector: account?.business?.sector ?? "",
      };
      return api.put("/api/v1/auth/me/business", { body });
    },
    onSuccess: (updated) => client.setQueryData(queries.account().queryKey, updated),
  });
  /** After signing out, nothing of the account may stay in the memory of the page. */
  const leave = async () => {
    client.setQueryData(queries.account().queryKey, null);
    client.removeQueries({
      predicate: ({ queryKey }) => queryKey[0] === "my" || queryKey[0] === "conversations",
    });
    await navigate("/");
  };
  const signOut = useMutation({ mutationFn: () => api.post("/api/v1/auth/logout"), onSuccess: leave });
  const remove = useMutation({ mutationFn: () => api.delete("/api/v1/auth/me"), onSuccess: leave });
  if (!account) return null;
  const { business } = account;
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    save.mutate(new FormData(event.currentTarget));
  };
  return (
    <>
      <form className="panel stack" onSubmit={submit}>
        <h2>{t.account.profileTitle}</h2>
        <p className="muted">{t.account.profileHint}</p>
        <div className="fields">
          <Field
            label={t.account.business}
            name="name"
            required
            autoComplete="organization"
            defaultValue={business?.name ?? ""}
          />
          <Field
            label={t.account.iec}
            name="iec"
            pattern="[A-Za-z0-9]{10}"
            maxLength={10}
            defaultValue={business?.iec ?? ""}
          />
          <Field
            label={t.account.address}
            name="address"
            autoComplete="street-address"
            defaultValue={business?.address ?? ""}
          />
          <Field
            label={t.account.state}
            name="state"
            autoComplete="address-level1"
            defaultValue={business?.state ?? ""}
          />
        </div>
        {save.error && <ErrorNote error={save.error} />}
        <div className="buttons">
          <button type="submit" className="primary" disabled={save.isPending}>
            {t.save}
          </button>
          {save.isSuccess && <span role="status">{t.origin.saved}</span>}
        </div>
      </form>
      <button type="button" onClick={() => signOut.mutate()}>
        {t.signOut} ({account.email})
      </button>
      <section>
        <h2>{t.account.deleteTitle}</h2>
        <p>{t.account.deleteText}</p>
        {asks ? (
          <div className="buttons" role="alertdialog" aria-label={t.account.deleteConfirm}>
            <p>{t.account.deleteConfirm}</p>
            <button type="button" className="danger" onClick={() => remove.mutate()}>
              {t.account.deleteButton}
            </button>
            <button type="button" onClick={() => setAsks(false)}>
              {t.cancel}
            </button>
          </div>
        ) : (
          <button type="button" className="quiet" onClick={() => setAsks(true)}>
            {t.account.deleteButton}
          </button>
        )}
        {remove.error && <ErrorNote error={remove.error} />}
      </section>
    </>
  );
}
