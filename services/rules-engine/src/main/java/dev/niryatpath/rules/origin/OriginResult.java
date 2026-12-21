package dev.niryatpath.rules.origin;

import java.math.BigDecimal;
import java.util.List;

/**
 * The answer to "does my product originate in India?", with every step that led to it.
 *
 * @param criterion what goes in box 7 of the Statement on Origin: "WO" or "PSR"; null if it does
 *     not qualify
 * @param unproven materials the answer depends on although their origin is not proven yet
 */
public record OriginResult(
        String hsCode,
        Verdict verdict,
        String criterion,
        String headline,
        List<RuleResult> rules,
        Figures figures,
        List<NextStep> nextSteps,
        List<String> unproven,
        QuotaOption quotaOption) {

    public record RuleResult(
            String ruleId,
            String condition,
            String text,
            int page,
            Verdict verdict,
            List<AlternativeResult> alternatives) {}

    public record AlternativeResult(
            int option, Outcome outcome, List<Check> checks, String tolerance) {}

    /** The numbers behind the value tests. */
    public record Figures(
            BigDecimal foreignValue,
            BigDecimal foreignShareOfExWorks,
            BigDecimal qualifyingShareOfFob) {}

    /** An easier rule that only works while the yearly quota lasts. */
    public record QuotaOption(
            Verdict verdict,
            int tonnesPerYear,
            String statementPhrase,
            List<AlternativeResult> alternatives) {}

    public enum Action {
        REPLACE_MATERIALS,
        REDUCE_FOREIGN_VALUE,
        ADD_STEPS,
        DO_MORE_THAN_SIMPLE_STEPS,
        CHOOSE_DESCRIPTION,
        CLARIFY,
        COLLECT_PROOF,
        ASK_EXPERT,
        KEEP_HEADROOM
    }

    /**
     * @param option which alternative of the rule it belongs to, 0 if it is general
     * @param amount value to move or to spare, in the currency of the prices
     */
    public record NextStep(
            Action action, int option, BigDecimal amount, List<String> materials, String text) {}
}
