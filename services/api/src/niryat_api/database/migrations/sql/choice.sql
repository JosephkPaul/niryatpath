-- Whether we may read the chats of a person, to repair and to train NiryatPath. It is on as soon as the person has seen the
-- notice about it, and everybody can switch it off. A missing row means that the person has not seen the notice, so it is off.
CREATE TABLE chat_choices (
    owner_id uuid PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    may_read boolean NOT NULL,
    -- The day of the privacy text that the person saw.
    version varchar(10) NOT NULL,
    chosen_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE chat_choices ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON chat_choices USING (owner_id = me());
GRANT SELECT, INSERT, UPDATE ON chat_choices TO niryat_edge;

-- True only for an answer after the notice, while reading is on, and only while no PDF of the person had a part in its conversation. Older answers stay out.
ALTER TABLE file_answers ADD COLUMN readable boolean NOT NULL DEFAULT false;

-- The only place from which chats may be read. It has no name, no email and no id of a person.
CREATE VIEW readable_chats AS
    SELECT conversation_id, created_at, question, text, outcome, removed FROM file_answers WHERE readable;
