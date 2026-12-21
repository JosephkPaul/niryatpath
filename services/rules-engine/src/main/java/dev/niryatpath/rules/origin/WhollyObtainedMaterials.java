package dev.niryatpath.rules.origin;

import java.util.List;

/** "All the materials of chapter 9 used are wholly obtained." */
record WhollyObtainedMaterials(String kind, List<String> codes, String text, String relief)
        implements Requirement {

    @Override
    public boolean allowsTolerance() {
        return true;
    }

    @Override
    public Check check(Production production) {
        List<Material> covered =
                production.materials().stream().filter(m -> m.hsCode().matchesAny(codes)).toList();
        List<Material> foreign =
                production.foreignInputs().stream()
                        .filter(m -> m.hsCode().matchesAny(codes))
                        .toList();
        String scope = "HS " + String.join(", ", codes);
        if (!foreign.isEmpty()) {
            return Check.of(
                            this,
                            Outcome.FAIL,
                            "Materials of "
                                    + scope
                                    + " must be wholly obtained in India or the EU. These are foreign: "
                                    + Wording.names(foreign)
                                    + ".")
                    .withOffending(foreign);
        }
        boolean allWhollyObtained =
                covered.stream().allMatch(m -> m.origin() == MaterialOrigin.WHOLLY_OBTAINED);
        if (!allWhollyObtained) {
            return Check.of(
                    this,
                    Outcome.REVIEW,
                    "Materials of "
                            + scope
                            + " originate here, but the rule asks for wholly obtained ones."
                            + " Check where they were grown, caught or farmed.");
        }
        return covered.isEmpty()
                ? Check.of(
                        this,
                        Outcome.REVIEW,
                        "The bill of materials lists nothing from "
                                + scope
                                + ". Add the main ingredient.")
                : Check.of(
                        this, Outcome.PASS, "All materials of " + scope + " are wholly obtained.");
    }
}
