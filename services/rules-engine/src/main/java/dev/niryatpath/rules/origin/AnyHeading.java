package dev.niryatpath.rules.origin;

/** "Production from non-originating materials of any heading." */
record AnyHeading(String kind, String text, String relief) implements Requirement {

    @Override
    public Check check(Production production) {
        return Check.of(this, Outcome.PASS, "The rule accepts foreign materials of every heading.");
    }
}
