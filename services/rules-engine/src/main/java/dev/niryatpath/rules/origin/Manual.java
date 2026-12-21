package dev.niryatpath.rules.origin;

/** Wording we do not turn into a test. The honest answer is to ask a person. */
record Manual(String kind, String text, String relief) implements Requirement {

    @Override
    public Check check(Production production) {
        return Check.of(
                this,
                Outcome.REVIEW,
                "Read this condition with your customs broker: \"" + text + "\"");
    }
}
