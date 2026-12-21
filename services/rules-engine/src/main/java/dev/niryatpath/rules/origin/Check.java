package dev.niryatpath.rules.origin;

import com.fasterxml.jackson.annotation.JsonIgnore;
import java.math.BigDecimal;
import java.util.List;

/**
 * One requirement tested against one production.
 *
 * @param actual measured percentage, if the test is about a number
 * @param limit the percentage in the rule
 * @param offending foreign materials that break the test, used by the tolerance
 */
public record Check(
        String kind,
        Outcome outcome,
        String requirement,
        String explanation,
        BigDecimal actual,
        BigDecimal limit,
        @JsonIgnore List<Material> offending) {

    static Check of(Requirement requirement, Outcome outcome, String explanation) {
        return new Check(
                requirement.kind(),
                outcome,
                requirement.text(),
                explanation,
                null,
                null,
                List.of());
    }

    Check withNumbers(BigDecimal actual, BigDecimal limit) {
        return new Check(kind, outcome, requirement, explanation, actual, limit, offending);
    }

    Check withOffending(List<Material> materials) {
        return new Check(kind, outcome, requirement, explanation, actual, limit, materials);
    }

    Check withOutcome(Outcome newOutcome, String extra) {
        return new Check(
                kind, newOutcome, requirement, explanation + " " + extra, actual, limit, offending);
    }

    /** Names of the materials to replace, for the user interface. */
    public List<String> materials() {
        return offending.stream().map(Material::name).toList();
    }
}
