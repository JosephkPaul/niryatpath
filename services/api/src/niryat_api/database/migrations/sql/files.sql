-- PDFs of the users, for the live version (folder "edge"). PostgreSQL only.
--
-- The service at the edge signs in as "niryat_edge". Row-level security shows this role only the rows of the person
-- that the transaction names, so a forgotten filter in a query cannot show a file to somebody else.

CREATE EXTENSION IF NOT EXISTS vector;

-- Roles belong to the whole server and not to one database, so it may exist already.
DO $$ BEGIN
    CREATE ROLE niryat_edge NOLOGIN;
EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
END $$;

CREATE FUNCTION me() RETURNS uuid LANGUAGE sql STABLE
    AS $$ SELECT nullif(current_setting('niryat.user', true), '')::uuid $$;

CREATE TABLE files (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    -- NULL is an official text, which everybody may search.
    owner_id uuid REFERENCES users (id) ON DELETE CASCADE,
    name varchar(200) NOT NULL,
    bytes bigint NOT NULL,
    pages integer NOT NULL,
    status varchar(10) NOT NULL DEFAULT 'reading' CHECK (status IN ('reading', 'ready')),
    -- Official texts open at their publisher.
    url text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_files_owner ON files (owner_id, created_at);

CREATE TABLE file_passages (
    file_id uuid NOT NULL REFERENCES files (id) ON DELETE CASCADE,
    position integer NOT NULL,
    -- The same as in "files". Kept here too, so that the search needs no join to know what it may see.
    owner_id uuid,
    -- 0 in an official text that is a web page.
    page integer NOT NULL,
    -- What follows the address of an official text, such as "#page=64" or "#art_5".
    place varchar(120) NOT NULL DEFAULT '',
    heading varchar(200) NOT NULL DEFAULT '',
    text text NOT NULL,
    boxes jsonb NOT NULL DEFAULT '[]',
    scanned boolean NOT NULL DEFAULT false,
    words tsvector GENERATED ALWAYS AS (to_tsvector('english', heading || ' ' || text)) STORED,
    -- No index: a person has thousands of passages and not millions, and comparing all of them misses none.
    meaning halfvec NOT NULL,
    PRIMARY KEY (file_id, position)
);
CREATE INDEX ix_file_passages_owner ON file_passages (owner_id);
CREATE INDEX ix_file_passages_words ON file_passages USING gin (words);

CREATE TABLE file_answers (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    conversation_id uuid NOT NULL,
    question text NOT NULL,
    text text NOT NULL,
    outcome varchar(20) NOT NULL,
    sources jsonb NOT NULL DEFAULT '[]',
    removed integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_file_answers_conversation ON file_answers (owner_id, conversation_id, created_at);

-- A deleted file must not live on as a quote. The answer keeps its own words, and loses the passages of the file.
CREATE FUNCTION forget_quotes() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
    UPDATE file_answers SET sources = (
        SELECT coalesce(jsonb_agg(source), '[]') FROM jsonb_array_elements(sources) AS source
        WHERE source ->> 'file_id' <> old.id::text
    ) WHERE owner_id = old.owner_id AND sources @> jsonb_build_array(jsonb_build_object('file_id', old.id::text));
    RETURN old;
END $$;
CREATE TRIGGER files_forget_quotes BEFORE DELETE ON files FOR EACH ROW EXECUTE FUNCTION forget_quotes();

CREATE TABLE sign_in_codes (
    email varchar(320) PRIMARY KEY,
    code_hash varchar(64) NOT NULL,
    expires_at timestamptz NOT NULL,
    tries integer NOT NULL DEFAULT 0
);

-- How much of a free limit is used. The name says what is counted, and "since" when the counting began.
CREATE TABLE counters (
    name varchar(80) NOT NULL,
    since timestamptz NOT NULL,
    value numeric NOT NULL,
    PRIMARY KEY (name, since)
);

ALTER TABLE files ENABLE ROW LEVEL SECURITY;
ALTER TABLE file_passages ENABLE ROW LEVEL SECURITY;
ALTER TABLE file_answers ENABLE ROW LEVEL SECURITY;
CREATE POLICY readable ON files FOR SELECT USING (owner_id IS NULL OR owner_id = me());
CREATE POLICY own ON files USING (owner_id = me());
CREATE POLICY readable ON file_passages FOR SELECT USING (owner_id IS NULL OR owner_id = me());
CREATE POLICY own ON file_passages USING (owner_id = me());
CREATE POLICY own ON file_answers USING (owner_id = me());
-- The Python API owns its tables, and the owner is not bound by these rules.
ALTER TABLE businesses ENABLE ROW LEVEL SECURITY;
CREATE POLICY own ON businesses FOR SELECT USING (owner_id = me());

-- The search by words. Under the rules above, PostgreSQL may not use the index for words, because it would look at a row before
-- it knows whether the person may see it. So this function runs with the rights of the owner, and keeps the rule itself: every
-- access to a passage goes through "mine".
CREATE FUNCTION search_words(asked text, in_files uuid[], most integer)
RETURNS TABLE (file_id uuid, "position" integer, place bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
AS $$
    WITH mine AS NOT MATERIALIZED (
        SELECT p.file_id, p.position, p.words FROM file_passages p
        WHERE p.file_id = ANY (in_files) AND (p.owner_id IS NULL OR p.owner_id = (SELECT me()))
    ), counted AS MATERIALIZED (
        SELECT term, (SELECT count(*) FROM mine WHERE words @@ term) AS passages
        FROM (SELECT quote_literal(lexeme)::tsquery AS term FROM unnest(to_tsvector('english', asked))) AS quoted
    ), terms AS MATERIALIZED (
        -- A word that few passages have says more than one that many have: "3.18" more than "article". So the twelve rarest
        -- are enough, and the search stays fast.
        SELECT term, ln(1 + (SELECT count(*) FROM mine)::float / passages) AS weight
        FROM counted WHERE passages > 0 ORDER BY passages, term::text LIMIT 12
    )
    SELECT m.file_id, m.position, row_number() OVER (
        ORDER BY sum(ts_rank(m.words, terms.term, 1) * terms.weight) DESC, m.file_id, m.position) AS place
    FROM terms JOIN mine m ON m.words @@ terms.term
    GROUP BY m.file_id, m.position ORDER BY place LIMIT most
$$;
REVOKE EXECUTE ON FUNCTION search_words FROM public;

-- Removes a person with everything that belongs to them. Everybody can remove themselves, and staff can remove others.
-- The states of the assistant's conversations have no link to a person, so they go first.
CREATE FUNCTION forget_person(person uuid) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = public
AS $$
DECLARE part text;
BEGIN
    IF person IS DISTINCT FROM me() AND NOT EXISTS (SELECT FROM users WHERE id = me() AND is_staff AND is_active) THEN
        RETURN false;
    END IF;
    FOREACH part IN ARRAY ARRAY['checkpoint_writes', 'checkpoint_blobs', 'checkpoints'] LOOP
        IF to_regclass(part) IS NOT NULL THEN
            EXECUTE format(
                'DELETE FROM %I WHERE thread_id IN (SELECT id::text FROM conversations WHERE user_id = $1)', part
            ) USING person;
        END IF;
    END LOOP;
    DELETE FROM users WHERE id = person;
    RETURN found;
END $$;
REVOKE EXECUTE ON FUNCTION forget_person FROM public;

GRANT USAGE ON SCHEMA public TO niryat_edge;
GRANT SELECT, INSERT, UPDATE, DELETE ON files, file_passages, file_answers, sign_in_codes, counters TO niryat_edge;
GRANT SELECT (id, email, name, locale, is_active, is_staff), INSERT ON users TO niryat_edge;
GRANT SELECT ON businesses TO niryat_edge;
GRANT EXECUTE ON FUNCTION forget_person, search_words TO niryat_edge;
