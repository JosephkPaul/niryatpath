package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.origin.OriginResult.Action;
import dev.niryatpath.rules.origin.OriginResult.AlternativeResult;
import dev.niryatpath.rules.origin.OriginResult.Figures;
import dev.niryatpath.rules.origin.OriginResult.NextStep;
import dev.niryatpath.rules.origin.OriginResult.QuotaOption;
import dev.niryatpath.rules.origin.OriginResult.RuleResult;
import dev.niryatpath.rules.shared.Percent;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.stream.IntStream;
import org.springframework.stereotype.Service;

/**
 * Applies Chapter 3 of the agreement to one production. Pure logic: no clock, no database, no
 * network.
 */
@Service
public class OriginEvaluator {

    private final RuleBook ruleBook;

    public OriginEvaluator(RuleBook ruleBook) {
        this.ruleBook = ruleBook;
    }

    /**
     * @param ruleId the row that fits the product, needed only if the annex has several rows for
     *     its code
     */
    public OriginResult evaluate(Production production, String ruleId) {
        ruleBook.requireKnown(production.operations());
        List<OriginRule> rules = selectRules(production, ruleId);
        OriginResult claimed = assess(production, rules);
        List<String> unproven = unprovenMaterialsThatMatter(production, rules, claimed.verdict());
        if (unproven.isEmpty()) {
            return claimed;
        }
        List<NextStep> steps = new ArrayList<>(claimed.nextSteps());
        steps.add(
                0,
                new NextStep(
                        Action.COLLECT_PROOF,
                        0,
                        null,
                        unproven,
                        "This result only holds if your suppliers prove the origin of: "
                                + String.join(", ", unproven)
                                + "."));
        return new OriginResult(
                claimed.hsCode(),
                claimed.verdict(),
                claimed.criterion(),
                claimed.headline(),
                claimed.rules(),
                claimed.figures(),
                steps,
                unproven,
                claimed.quotaOption());
    }

    private List<OriginRule> selectRules(Production production, String ruleId) {
        List<OriginRule> all = ruleBook.rulesFor(production.product());
        if (ruleId == null || ruleId.isBlank()) {
            return all;
        }
        List<OriginRule> chosen = all.stream().filter(rule -> rule.id().equals(ruleId)).toList();
        if (chosen.isEmpty()) {
            throw new IllegalArgumentException(
                    "Rule " + ruleId + " does not apply to HS " + production.product() + ".");
        }
        return chosen;
    }

    private OriginResult assess(Production production, List<OriginRule> rules) {
        List<RuleResult> results = rules.stream().map(rule -> evaluate(rule, production)).toList();
        Figures figures = figures(production);
        QuotaOption quota = quotaOption(production);

        if (production.isWhollyObtained()) {
            return new OriginResult(
                    production.product().digits(),
                    Verdict.QUALIFIES,
                    "WO",
                    "Your product is wholly obtained in India or the EU, so it originates.",
                    results,
                    figures,
                    List.of(),
                    List.of(),
                    null);
        }

        boolean usesForeign = !production.foreignInputs().isEmpty();
        boolean onlySimple =
                usesForeign
                        && !production.operations().isEmpty()
                        && production.operations().stream().allMatch(ruleBook::isSimple);
        if (onlySimple) {
            return new OriginResult(
                    production.product().digits(),
                    Verdict.DOES_NOT_QUALIFY,
                    null,
                    "The work done here is too simple to give Indian origin (Article 3.5).",
                    results,
                    figures,
                    List.of(
                            new NextStep(
                                    Action.DO_MORE_THAN_SIMPLE_STEPS,
                                    0,
                                    null,
                                    List.of(),
                                    "Packing, sorting, simple cutting and similar steps never give origin on their own."
                                            + " Add real manufacturing in India or use Indian or EU materials.")),
                    List.of(),
                    quota);
        }

        Verdict verdict = combine(results);
        List<NextStep> steps = new ArrayList<>();
        if (results.isEmpty()) {
            steps.add(
                    new NextStep(
                            Action.ASK_EXPERT,
                            0,
                            null,
                            List.of(),
                            "The published annex prints no rule for this code. Ask DGFT or your customs broker before you"
                                    + " promise the lower duty."));
        }
        if (results.size() > 1
                && results.stream().map(RuleResult::verdict).distinct().count() > 1) {
            steps.add(
                    new NextStep(
                            Action.CHOOSE_DESCRIPTION,
                            0,
                            null,
                            List.of(),
                            "The annex has different rules within this code. Choose the description that fits your product."));
        }
        if (usesForeign && production.operations().isEmpty() && verdict == Verdict.QUALIFIES) {
            verdict = Verdict.NEEDS_REVIEW;
            steps.add(
                    new NextStep(
                            Action.CLARIFY,
                            0,
                            null,
                            List.of(),
                            "Tell us what you do in India. Work that is too simple does not give origin (Article 3.5)."));
        }
        results.stream()
                .filter(result -> results.size() == 1 || result.verdict() != Verdict.QUALIFIES)
                .findFirst()
                .ifPresent(result -> steps.addAll(Advice.forRule(production, result)));
        return new OriginResult(
                production.product().digits(),
                verdict,
                verdict == Verdict.QUALIFIES ? "PSR" : null,
                headline(verdict, results),
                results,
                figures,
                steps,
                List.of(),
                verdict == Verdict.QUALIFIES ? null : quota);
    }

    private static Verdict combine(List<RuleResult> results) {
        List<Verdict> verdicts = results.stream().map(RuleResult::verdict).distinct().toList();
        return verdicts.size() == 1 ? verdicts.get(0) : Verdict.NEEDS_REVIEW;
    }

    private static String headline(Verdict verdict, List<RuleResult> results) {
        return switch (verdict) {
            case QUALIFIES -> {
                List<AlternativeResult> options = results.get(0).alternatives();
                int met =
                        options.stream()
                                .filter(option -> option.outcome() == Outcome.PASS)
                                .findFirst()
                                .orElseThrow()
                                .option();
                yield options.size() == 1
                        ? "Your product meets its origin rule."
                        : "Your product meets its origin rule through option "
                                + met
                                + " of "
                                + options.size()
                                + ".";
            }
            case NEEDS_REVIEW ->
                    "The data is not enough for a clear yes or no. See the open points.";
            case DOES_NOT_QUALIFY -> "As described, your product does not meet its origin rule.";
        };
    }

    private static RuleResult evaluate(OriginRule rule, Production production) {
        List<AlternativeResult> alternatives = evaluate(rule.alternatives(), production);
        Verdict verdict =
                Outcome.anyOf(alternatives.stream().map(AlternativeResult::outcome)).toVerdict();
        return new RuleResult(
                rule.id(), rule.condition(), rule.text(), rule.page(), verdict, alternatives);
    }

    private static List<AlternativeResult> evaluate(
            List<List<Requirement>> alternatives, Production production) {
        return IntStream.range(0, alternatives.size())
                .mapToObj(i -> evaluate(i + 1, alternatives.get(i), production))
                .toList();
    }

    private static AlternativeResult evaluate(
            int option, List<Requirement> requirements, Production production) {
        List<Check> checks = requirements.stream().map(r -> r.checkWithRelief(production)).toList();
        Outcome outcome = Outcome.allOf(checks.stream().map(Check::outcome));
        Optional<Tolerance.Result> tolerance =
                outcome == Outcome.FAIL && onlyRepairableFailures(requirements, checks)
                        ? Tolerance.apply(production, offendingIn(checks))
                        : Optional.empty();
        if (tolerance.isEmpty()) {
            return new AlternativeResult(option, outcome, checks, null);
        }
        Outcome others =
                Outcome.allOf(
                        java.util.stream.Stream.concat(
                                checks.stream().map(Check::outcome).filter(o -> o != Outcome.FAIL),
                                java.util.stream.Stream.of(tolerance.get().outcome())));
        return new AlternativeResult(option, others, checks, tolerance.get().explanation());
    }

    /** Article 3.4(2): the tolerance never helps against a value or weight limit. */
    private static boolean onlyRepairableFailures(
            List<Requirement> requirements, List<Check> checks) {
        return IntStream.range(0, checks.size())
                .filter(i -> checks.get(i).outcome() == Outcome.FAIL)
                .allMatch(
                        i ->
                                requirements.get(i).allowsTolerance()
                                        && !checks.get(i).offending().isEmpty());
    }

    private static List<Material> offendingIn(List<Check> checks) {
        return checks.stream()
                .filter(check -> check.outcome() == Outcome.FAIL)
                .flatMap(check -> check.offending().stream())
                .distinct()
                .toList();
    }

    private QuotaOption quotaOption(Production production) {
        return ruleBook.quotaFor(production.product())
                .map(
                        quota -> {
                            List<AlternativeResult> options =
                                    evaluate(quota.alternatives(), production);
                            return new QuotaOption(
                                    Outcome.anyOf(options.stream().map(AlternativeResult::outcome))
                                            .toVerdict(),
                                    quota.tonnesPerYear(),
                                    quota.statementPhrase(),
                                    options);
                        })
                .orElse(null);
    }

    private List<String> unprovenMaterialsThatMatter(
            Production production, List<OriginRule> rules, Verdict claimedVerdict) {
        Production strict = production.withoutUnprovenOrigin();
        if (strict.equals(production) || claimedVerdict == Verdict.DOES_NOT_QUALIFY) {
            return List.of();
        }
        if (assess(strict, rules).verdict() == claimedVerdict) {
            return List.of();
        }
        return production.materials().stream()
                .filter(m -> !m.isForeign() && !m.proofOfOrigin())
                .map(Material::name)
                .toList();
    }

    private static Figures figures(Production p) {
        return new Figures(
                p.foreignValue(),
                p.exWorksPrice() == null ? null : Percent.of(p.foreignValue(), p.exWorksPrice()),
                p.fobPrice() == null
                        ? null
                        : Percent.of(p.fobPrice().subtract(p.foreignValue()), p.fobPrice()));
    }
}
