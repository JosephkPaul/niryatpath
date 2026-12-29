-- When a person goes, their answers go too, so there is nothing to tidy up in them. Without this rule nobody could be deleted
-- who had an answer with quotes from two files: the trigger changed that answer once for each file, and PostgreSQL checks the
-- owner of a row that changes twice in one transaction. The owner was already gone.
CREATE OR REPLACE FUNCTION forget_quotes() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
    IF EXISTS (SELECT FROM users WHERE id = old.owner_id) THEN
        UPDATE file_answers SET sources = (
            SELECT coalesce(jsonb_agg(source), '[]') FROM jsonb_array_elements(sources) AS source
            WHERE source ->> 'file_id' <> old.id::text
        ) WHERE owner_id = old.owner_id AND sources @> jsonb_build_array(jsonb_build_object('file_id', old.id::text));
    END IF;
    RETURN old;
END $$;
