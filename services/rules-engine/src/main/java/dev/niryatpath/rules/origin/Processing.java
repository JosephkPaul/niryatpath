package dev.niryatpath.rules.origin;

import java.util.List;
import java.util.Set;

/**
 * "Weaving combined with making-up": the exporter carries out one of the listed sets of steps here.
 *
 * <p>Ticking "weaving" is not enough if the main fabric is imported. So for textiles we also
 * compare the stage of every foreign material with the first step of the rule.
 */
record Processing(String kind, List<List<String>> anyOf, String text, String relief)
        implements Requirement {

    @Override
    public boolean allowsTolerance() {
        return true;
    }

    @Override
    public Check check(Production production) {
        List<Material> foreign = production.foreignInputs();
        if (foreign.isEmpty()) {
            return Check.of(
                    this,
                    Outcome.PASS,
                    "No foreign inputs are used, so the earlier steps were done here.");
        }
        boolean textileProduct = production.product().matches("50-63");
        if (textileProduct
                && foreign.stream()
                        .allMatch(m -> TextileStage.of(m.hsCode()) == TextileStage.NOT_TEXTILE)) {
            return Check.of(
                    this,
                    Outcome.PASS,
                    "The foreign materials are not textiles (chapters 50 to 63), so they do not affect this test"
                            + " (Annex 3-A, Note 8).");
        }
        Set<String> done = production.operations();
        if (done.isEmpty()) {
            return Check.of(
                    this, Outcome.REVIEW, "Tell us which production steps you do in India.");
        }
        List<List<String>> met = anyOf.stream().filter(done::containsAll).toList();
        if (met.isEmpty()) {
            return Check.of(
                    this,
                    Outcome.FAIL,
                    "Your steps do not include what this option needs: " + describe() + ".");
        }
        List<Material> tooAdvanced = List.of();
        for (List<String> steps : met) {
            tooAdvanced =
                    foreign.stream()
                            .filter(
                                    m ->
                                            TextileStage.of(m.hsCode())
                                                    .isAfter(TextileStage.acceptedBy(steps)))
                            .toList();
            if (tooAdvanced.isEmpty()) {
                return Check.of(
                        this,
                        Outcome.PASS,
                        "You do the steps this option needs: " + Wording.steps(steps) + ".");
            }
        }
        return Check.of(
                        this,
                        Outcome.FAIL,
                        "You do the right steps, but these foreign materials have already passed them elsewhere: "
                                + Wording.names(tooAdvanced)
                                + ".")
                .withOffending(tooAdvanced);
    }

    private String describe() {
        return String.join("; or ", anyOf.stream().map(Wording::steps).toList());
    }
}
