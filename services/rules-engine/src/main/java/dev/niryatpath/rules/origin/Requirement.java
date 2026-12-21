package dev.niryatpath.rules.origin;

import com.fasterxml.jackson.annotation.JsonSubTypes;
import com.fasterxml.jackson.annotation.JsonTypeInfo;

/**
 * One test from Annex 3-B. Each kind knows how to check itself, so adding a kind means adding one
 * class.
 */
@JsonTypeInfo(use = JsonTypeInfo.Id.NAME, property = "kind", visible = true)
@JsonSubTypes({
    @JsonSubTypes.Type(value = WhollyObtainedProduct.class, name = "WO"),
    @JsonSubTypes.Type(value = WhollyObtainedMaterials.class, name = "WO_MATERIALS"),
    @JsonSubTypes.Type(
            value = TariffShift.class,
            names = {"CC", "CTH", "CTSH"}),
    @JsonSubTypes.Type(value = MaxForeignValue.class, name = "MAX_NOM"),
    @JsonSubTypes.Type(value = MinQualifyingValue.class, name = "MIN_QVC"),
    @JsonSubTypes.Type(value = MaxValueOfMaterials.class, name = "MAX_VALUE"),
    @JsonSubTypes.Type(value = MaxForeignWeight.class, name = "MAX_WEIGHT"),
    @JsonSubTypes.Type(value = Processing.class, name = "PROCESS"),
    @JsonSubTypes.Type(value = AnyHeading.class, name = "ANY_HEADING"),
    @JsonSubTypes.Type(value = Manual.class, name = "MANUAL"),
})
public sealed interface Requirement
        permits AnyHeading,
                Manual,
                MaxForeignValue,
                MaxForeignWeight,
                MaxValueOfMaterials,
                MinQualifyingValue,
                Processing,
                TariffShift,
                WhollyObtainedMaterials,
                WhollyObtainedProduct {

    String kind();

    /** The wording of the annex. */
    String text();

    /**
     * An exception in the rule ("however, ... may be used"). A failed test with a relief needs a
     * human.
     */
    String relief();

    Check check(Production production);

    /**
     * May the general tolerance (Article 3.4) repair a failure? Never for value and weight limits.
     */
    default boolean allowsTolerance() {
        return false;
    }

    default Check checkWithRelief(Production production) {
        Check result = check(production);
        boolean hasRelief = relief() != null && !relief().isBlank();
        return result.outcome() == Outcome.FAIL && hasRelief
                ? result.withOutcome(Outcome.REVIEW, "But the rule has an exception: " + relief())
                : result;
    }
}
