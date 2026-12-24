-- For the clean-up at night, which belongs to nobody and so sees no rows of anybody. Both functions run with the rights of the
-- owner, and tell or change no more than they have to.

-- Uploads that nobody finished within a week.
CREATE FUNCTION forget_old_uploads() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
    DELETE FROM files WHERE owner_id IS NOT NULL AND status = 'reading' AND created_at < now() - interval '7 days'
$$;

-- Which of these files still exist. The PDFs of the others may be deleted.
CREATE FUNCTION known_files(ids uuid[]) RETURNS TABLE (id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT f.id FROM files f WHERE f.id = ANY (ids)
$$;

REVOKE EXECUTE ON FUNCTION forget_old_uploads, known_files FROM public;
GRANT EXECUTE ON FUNCTION forget_old_uploads, known_files TO niryat_edge;
