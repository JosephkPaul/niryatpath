package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.origin.OriginResult.Action;
import dev.niryatpath.rules.origin.OriginResult.AlternativeResult;
import dev.niryatpath.rules.origin.OriginResult.NextStep;
import dev.niryatpath.rules.origin.OriginResult.RuleResult;
import dev.niryatpath.rules.shared.Percent;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.List;

/** Turns test results into things the exporter can do. */
final class Advice {

    private static final BigDecimal HUNDRED = BigDecimal.valueOf(100);

    private Advice() {}

    static List<NextStep> forRule(Production production, RuleResult rule) {
        List<NextStep> steps = new ArrayList<>();
        boolean qualifies = rule.verdict() == Verdict.QUALIFIES;
        for (AlternativeResult option : rule.alternatives()) {
            for (Check check : option.checks()) {
                if (qualifies) {
                    if (option.outcome() == Outcome.PASS && check.outcome() == Outcome.PASS) {
                        headroom(production, option.option(), check).ifPresent(steps::add);
                    }
                } else if (check.outcome() != Outcome.PASS) {
                    steps.add(fix(production, option.option(), check));
                }
            }
        }
        return steps;
    }

    private static NextStep fix(Production production, int option, Check check) {
        String prefix = "Option " + option + ": ";
        if (check.outcome() == Outcome.REVIEW) {
            Action action = "MANUAL".equals(check.kind()) ? Action.ASK_EXPERT : Action.CLARIFY;
            return new NextStep(
                    action, option, null, check.materials(), prefix + check.explanation());
        }
        BigDecimal excess = excessValue(production, check);
        if (excess != null) {
            return new NextStep(
                    Action.REDUCE_FOREIGN_VALUE,
                    option,
                    excess,
                    List.of(),
                    prefix
                            + "buy materials worth at least "
                            + excess.toPlainString()
                            + " more from India or the EU, or lower their price.");
        }
        if ("PROCESS".equals(check.kind()) && check.offending().isEmpty()) {
            return new NextStep(
                    Action.ADD_STEPS, option, null, List.of(), prefix + check.explanation());
        }
        return new NextStep(
                Action.REPLACE_MATERIALS,
                option,
                null,
                check.materials(),
                check.offending().isEmpty()
                        ? prefix + check.explanation()
                        : prefix
                                + "replace with Indian or EU materials: "
                                + Wording.names(check.offending())
                                + ".");
    }

    private static java.util.Optional<NextStep> headroom(
            Production production, int option, Check check) {
        BigDecimal excess = excessValue(production, check);
        if (excess == null || excess.signum() >= 0) {
            return java.util.Optional.empty();
        }
        BigDecimal spare = excess.negate();
        return java.util.Optional.of(
                new NextStep(
                        Action.KEEP_HEADROOM,
                        option,
                        spare,
                        List.of(),
                        "Option "
                                + option
                                + ": you can use foreign materials worth "
                                + spare.toPlainString()
                                + " more before you reach the limit."));
    }

    /** How far the foreign value is above its limit. Negative means there is room left. */
    private static BigDecimal excessValue(Production p, Check check) {
        BigDecimal allowed =
                switch (check.kind()) {
                    case "MAX_NOM" ->
                            p.exWorksPrice() == null
                                    ? null
                                    : Percent.amount(check.limit(), p.exWorksPrice());
                    case "MIN_QVC" ->
                            p.fobPrice() == null
                                    ? null
                                    : Percent.amount(HUNDRED.subtract(check.limit()), p.fobPrice());
                    default -> null;
                };
        return allowed == null
                ? null
                : p.foreignValue().subtract(allowed).setScale(2, RoundingMode.CEILING);
    }
}
