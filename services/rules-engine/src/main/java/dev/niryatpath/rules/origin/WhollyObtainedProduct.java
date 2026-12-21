package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.Percent;
import java.math.BigDecimal;
import java.util.List;

/**
 * "WO": the product itself is grown, caught or mined here. 1 % may be foreign (Article 3.4(4)(b)).
 */
record WhollyObtainedProduct(String kind, String text, String relief) implements Requirement {

    private static final BigDecimal TOLERANCE = BigDecimal.ONE;

    @Override
    public Check check(Production production) {
        if (production.isWhollyObtained()) {
            return Check.of(
                    this, Outcome.PASS, "Everything in it is wholly obtained in India or the EU.");
        }
        var foreign = production.foreignInputs();
        if (foreign.isEmpty()) {
            return Check.of(
                    this,
                    Outcome.REVIEW,
                    "The inputs originate here, but the rule asks for a product that is wholly obtained.");
        }
        if (isWithinTolerance(production)) {
            return Check.of(
                    this,
                    Outcome.PASS,
                    "Foreign materials stay within the 1 % that Article 3.4 allows.");
        }
        return Check.of(
                        this,
                        Outcome.FAIL,
                        "The rule asks for a product that is wholly obtained, but it contains foreign materials.")
                .withOffending(foreign);
    }

    private static boolean isWithinTolerance(Production p) {
        BigDecimal value = p.foreignValue();
        boolean byValue =
                (p.exWorksPrice() != null && Percent.isAtMost(value, p.exWorksPrice(), TOLERANCE))
                        || (p.fobPrice() != null
                                && Percent.isAtMost(value, p.fobPrice(), TOLERANCE));
        boolean byWeight =
                p.netWeightKg() != null
                        && p.foreignWeight(List.of())
                                .filter(w -> Percent.isAtMost(w, p.netWeightKg(), TOLERANCE))
                                .isPresent();
        return byValue || byWeight;
    }
}
