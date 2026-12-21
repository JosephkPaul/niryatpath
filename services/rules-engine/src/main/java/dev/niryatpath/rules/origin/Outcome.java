package dev.niryatpath.rules.origin;

import java.util.Comparator;
import java.util.stream.Stream;

/** Result of one test. The order matters: from worst to best. */
public enum Outcome {
    FAIL,
    /** We cannot decide from the data, so a person has to look at it. */
    REVIEW,
    PASS;

    /** "And": one failure fails the group, one open question leaves it open. */
    static Outcome allOf(Stream<Outcome> outcomes) {
        return outcomes.min(Comparator.naturalOrder()).orElse(REVIEW);
    }

    /** "Or": the best result counts. */
    static Outcome anyOf(Stream<Outcome> outcomes) {
        return outcomes.max(Comparator.naturalOrder()).orElse(REVIEW);
    }

    Verdict toVerdict() {
        return switch (this) {
            case PASS -> Verdict.QUALIFIES;
            case REVIEW -> Verdict.NEEDS_REVIEW;
            case FAIL -> Verdict.DOES_NOT_QUALIFY;
        };
    }
}
