import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId } from "react";
import { Link } from "react-router";
import { api } from "~/api/client";
import { queries } from "~/api/queries";
import { Icon } from "~/components/icons";
import { useAssistantTexts } from "~/i18n/assistant";
import { ASSISTANT } from "~/lib/paths";

interface Props {
  conversationId: string;
  isEmpty: boolean;
  isBusy: boolean;
  onNew: () => void;
}

/** New conversation, earlier ones and delete. All of it is quiet, because most visits need none of it. */
export function History({ conversationId, isEmpty, isBusy, onNew }: Props) {
  const texts = useAssistantTexts();
  const id = useId();
  const client = useQueryClient();
  const account = useQuery(queries.account());
  const { data = [] } = useQuery({ ...queries.conversations(), enabled: Boolean(account.data) });

  async function remove() {
    await api.delete("/api/v1/assistant/conversations/{conversation_id}", {
      path: { conversation_id: conversationId },
    });
    client.removeQueries({ queryKey: queries.conversation(conversationId).queryKey });
    await client.invalidateQueries({ queryKey: ["conversations"] });
    onNew();
  }

  return (
    <div className="chat-tools">
      {!isEmpty && (
        <button type="button" className="quiet" onClick={onNew}>
          <Icon name="plus" /> {texts.newChat}
        </button>
      )}
      {data.length > 0 && (
        <button type="button" className="quiet" popoverTarget={id}>
          <Icon name="clock" /> {texts.history}
        </button>
      )}
      <div id={id} popover="auto" className="history">
        <ul>
          {data.map((item) => (
            <li key={item.id}>
              <Link
                to={`${ASSISTANT}?chat=${item.id}`}
                aria-current={item.id === conversationId ? "page" : undefined}
                onClick={(event) => event.currentTarget.closest<HTMLElement>("[popover]")?.hidePopover()}
              >
                {item.title || "…"}
              </Link>
            </li>
          ))}
        </ul>
        {conversationId && !isBusy && (
          <button
            type="button"
            className="quiet"
            popoverTarget={id}
            popoverTargetAction="hide"
            onClick={() => void remove()}
          >
            {texts.deleteChat}
          </button>
        )}
      </div>
    </div>
  );
}
