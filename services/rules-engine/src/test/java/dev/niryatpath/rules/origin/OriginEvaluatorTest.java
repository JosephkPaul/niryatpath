package dev.niryatpath.rules.origin;

import static dev.niryatpath.rules.origin.Verdict.DOES_NOT_QUALIFY;
import static dev.niryatpath.rules.origin.Verdict.NEEDS_REVIEW;
import static dev.niryatpath.rules.origin.Verdict.QUALIFIES;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import dev.niryatpath.rules.origin.OriginResult.Action;
import dev.niryatpath.rules.origin.OriginResult.NextStep;
import dev.niryatpath.rules.shared.HsCode;
import java.math.BigDecimal;
import java.util.List;
import java.util.Random;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

/** Uses the real rules of Annex 3-B, so a parser mistake shows up here too. */
class OriginEvaluatorTest {

    private static final RuleBook RULES = new RuleBook();
    private final OriginEvaluator evaluator = new OriginEvaluator(RULES);

    private OriginResult evaluate(Recipe recipe) {
        return evaluator.evaluate(recipe.build(), null);
    }

    private Verdict verdict(Recipe recipe) {
        return evaluate(recipe).verdict();
    }

    @Test
    void loadsEveryRuleOfTheAnnex() {
        assertThat(RULES.size()).isEqualTo(505);
    }

    @Nested
    class Clothing {

        private Recipe shirt() {
            return Recipe.of("620520").steps("WEAVING", "MAKING_UP");
        }

        @Test
        void importedYarnIsFineIfTheFabricIsWovenHere() {
            OriginResult result =
                    evaluate(shirt().foreign("Cotton yarn from China", "520512", "20"));
            assertThat(result.verdict()).isEqualTo(QUALIFIES);
            assertThat(result.criterion()).isEqualTo("PSR");
            assertThat(result.headline()).contains("option 1 of 2");
        }

        @Test
        void importedFabricIsNotFineEvenIfWeavingIsTicked() {
            OriginResult result = evaluate(shirt().foreign("Chinese fabric", "520831", "40"));
            assertThat(result.verdict()).isEqualTo(DOES_NOT_QUALIFY);
            assertThat(result.nextSteps())
                    .anyMatch(
                            s ->
                                    s.action() == Action.REPLACE_MATERIALS
                                            && s.materials().contains("Chinese fabric"));
        }

        @Test
        void fabricWovenByAnIndianSupplierCounts() {
            Recipe recipe =
                    Recipe.of("620520")
                            .made("Fabric from Tiruppur", "520831", "40")
                            .foreign("Buttons", "960621", "3")
                            .steps("MAKING_UP");
            assertThat(verdict(recipe)).isEqualTo(QUALIFIES);
        }

        @ParameterizedTest(name = "foreign trim worth {0} of 100 -> {1}")
        @CsvSource({"9.00, QUALIFIES", "9.01, DOES_NOT_QUALIFY"})
        void smallAmountsOfForeignFabricPassUnderNote8(String value, Verdict expected) {
            Recipe recipe =
                    shirt().foreign("Yarn", "520512", "20")
                            .foreign("Trim fabric", "540752", value, "20");
            assertThat(verdict(recipe)).isEqualTo(expected);
        }

        @Test
        void note8DoesNotCoverLinings() {
            Recipe recipe =
                    shirt().foreign("Yarn", "520512", "20")
                            .foreign("Lining", "540752", "5", MaterialRole.LINING);
            assertThat(verdict(recipe)).isNotEqualTo(QUALIFIES);
        }

        @Test
        void lightForeignTextilesInABlendNeedAHuman() {
            Recipe recipe =
                    shirt().made("Cotton yarn", "520512", "20")
                            .foreign("Fine fabric", "540752", "20", "0.5");
            OriginResult result = evaluate(recipe);
            assertThat(result.verdict()).isEqualTo(NEEDS_REVIEW);
            assertThat(result.rules().get(0).alternatives().get(0).tolerance()).contains("Note 7");
        }

        @ParameterizedTest(name = "printing with foreign materials worth {0} -> {1}")
        @CsvSource({"50, QUALIFIES", "50.01, DOES_NOT_QUALIFY"})
        void printingAloneOnlyCountsBelowTheValueCap(String value, Verdict expected) {
            Recipe recipe =
                    Recipe.of("620520")
                            .foreign("Grey fabric", "520811", value)
                            .steps("PRINTING_STANDALONE", "MAKING_UP");
            assertThat(verdict(recipe)).isEqualTo(expected);
        }

        @Test
        void missingStepsAreNamed() {
            OriginResult result =
                    evaluate(Recipe.of("620520").foreign("Yarn", "520512", "20").steps("DYEING"));
            assertThat(result.verdict()).isEqualTo(DOES_NOT_QUALIFY);
            assertThat(result.nextSteps())
                    .anyMatch(s -> s.action() == Action.ADD_STEPS && s.text().contains("weaving"));
        }
    }

    @Nested
    class ValueRules {

        private Recipe brakePart(String foreignValue) {
            return Recipe.of("870830")
                    .foreign("Imported brake kit", "870830", foreignValue)
                    .steps("OTHER_SUBSTANTIAL");
        }

        @ParameterizedTest(name = "EXW 100, FOB 110, foreign {0} -> {1}")
        @CsvSource({
            "49.50, QUALIFIES", // MaxNOM 49.5 % and QVC exactly 55 %
            "50.00, QUALIFIES", // MaxNOM exactly 50 %
            "50.01, DOES_NOT_QUALIFY",
        })
        void limitsAreInclusiveAndNeverRounded(String foreignValue, Verdict expected) {
            assertThat(verdict(brakePart(foreignValue).prices("100", "110"))).isEqualTo(expected);
        }

        @Test
        void tellsHowMuchToMoveToIndianSuppliers() {
            OriginResult result = evaluate(brakePart("60"));
            assertThat(result.nextSteps())
                    .filteredOn(s -> s.action() == Action.REDUCE_FOREIGN_VALUE)
                    .extracting(NextStep::amount)
                    .containsExactly(new BigDecimal("10.00"), new BigDecimal("15.00"));
        }

        @Test
        void tellsHowMuchRoomIsLeft() {
            OriginResult result = evaluate(brakePart("30"));
            assertThat(result.nextSteps())
                    .filteredOn(s -> s.action() == Action.KEEP_HEADROOM)
                    .extracting(NextStep::amount)
                    .containsExactly(new BigDecimal("20.00"), new BigDecimal("15.00"));
        }

        @Test
        void asksForMissingPrices() {
            OriginResult result = evaluate(brakePart("60").prices(null, null));
            assertThat(result.verdict()).isEqualTo(NEEDS_REVIEW);
            assertThat(result.nextSteps()).anyMatch(s -> s.text().contains("ex-works price"));
        }

        @Test
        void toleranceNeverRepairsAValueLimit() {
            // 76.08 needs CTH and MaxNOM 50 %: the same-heading part is tiny, but the value limit
            // is broken.
            Recipe recipe =
                    Recipe.of("760820")
                            .foreign("Tube scrap", "760820", "2")
                            .foreign("Alloy", "760120", "70")
                            .steps("OTHER_SUBSTANTIAL");
            assertThat(verdict(recipe)).isEqualTo(DOES_NOT_QUALIFY);
        }
    }

    @Nested
    class TariffShift {

        @Test
        void bagFromItalianLeatherAndChineseZip() {
            Recipe recipe =
                    Recipe.of("420221")
                            .made("Italian leather", "410712", "35")
                            .foreign("Zip", "960711", "5")
                            .steps("OTHER_SUBSTANTIAL");
            assertThat(verdict(recipe)).isEqualTo(QUALIFIES);
        }

        @Test
        void jewelleryFromImportedGold() {
            Recipe recipe =
                    Recipe.of("711319")
                            .foreign("Gold bar", "710812", "85")
                            .steps("OTHER_SUBSTANTIAL");
            assertThat(verdict(recipe)).isEqualTo(QUALIFIES);
        }

        @Test
        void shoeSolesNeedALookBecauseOnlyAssembledUppersAreExcluded() {
            Recipe recipe =
                    Recipe.of("640399").foreign("Soles", "640620", "12").steps("OTHER_SUBSTANTIAL");
            OriginResult result = evaluate(recipe);
            assertThat(result.verdict()).isEqualTo(NEEDS_REVIEW);
            assertThat(result.nextSteps()).anyMatch(s -> s.text().contains("Loose soles"));
        }

        @ParameterizedTest(name = "same-heading part {0}, other foreign parts {1} -> {2}")
        @CsvSource({
            "6, 3, QUALIFIES", // all foreign materials are 9 %
            "6, 30, NEEDS_REVIEW", // only the offending part is within 10 %
            "11, 0, DOES_NOT_QUALIFY",
        })
        void generalToleranceCountsAllForeignMaterials(
                String sameHeading, String other, Verdict expected) {
            Recipe recipe =
                    Recipe.of("711319")
                            .foreign("Clasp", "711311", sameHeading)
                            .foreign("Gold", "710812", other)
                            .steps("OTHER_SUBSTANTIAL");
            assertThat(verdict(recipe)).isEqualTo(expected);
        }

        @Test
        void vagueCodesAreQuestionedNotGuessed() {
            Recipe recipe =
                    Recipe.of("711319").foreign("Parts", "71", "20").steps("OTHER_SUBSTANTIAL");
            assertThat(evaluate(recipe).nextSteps())
                    .anyMatch(s -> s.text().contains("at least 4 digits"));
        }

        @Test
        void shippingPackagingIsIgnoredAndRetailPackagingOnlyCountsAsValue() {
            Recipe recipe =
                    Recipe.of("711319")
                            .foreign(
                                    "Box of the same heading",
                                    "711319",
                                    "50",
                                    MaterialRole.SHIPPING_PACKAGING)
                            .foreign("Gift case", "711319", "10", MaterialRole.RETAIL_PACKAGING)
                            .foreign("Gold", "710812", "60")
                            .steps("OTHER_SUBSTANTIAL");
            OriginResult result = evaluate(recipe);
            assertThat(result.verdict()).isEqualTo(QUALIFIES);
            assertThat(result.figures().foreignValue()).isEqualByComparingTo("70");
        }
    }

    @Nested
    class FarmAndSea {

        @Test
        void farmedShrimpIsWhollyObtained() {
            OriginResult result =
                    evaluate(
                            Recipe.of("030617")
                                    .grown("Vannamei from Andhra ponds", "030636", "70"));
            assertThat(result.verdict()).isEqualTo(QUALIFIES);
            assertThat(result.criterion()).isEqualTo("WO");
        }

        @Test
        void peeledImportedShrimpOnlyWorksInsideTheQuota() {
            Recipe recipe =
                    Recipe.of("030617")
                            .foreign("Shrimp from Ecuador", "030617", "70", "90")
                            .steps("PEELING_DEVEINING");
            OriginResult result = evaluate(recipe);
            assertThat(result.verdict()).isEqualTo(DOES_NOT_QUALIFY);
            assertThat(result.quotaOption().verdict()).isEqualTo(QUALIFIES);
            assertThat(result.quotaOption().tonnesPerYear()).isEqualTo(6300);
            assertThat(result.quotaOption().statementPhrase()).contains("Appendix 3-B-4");
        }

        @Test
        @DisplayName("Shelling and packing imported cashew is too simple (Article 3.5)")
        void shelledCashew() {
            Recipe recipe =
                    Recipe.of("080132")
                            .foreign("Raw cashew from Ghana", "080131", "70", "120")
                            .steps("PEELING_SHELLING", "PACKING");
            OriginResult result = evaluate(recipe);
            assertThat(result.verdict()).isEqualTo(DOES_NOT_QUALIFY);
            assertThat(result.nextSteps())
                    .extracting(NextStep::action)
                    .containsExactly(Action.DO_MORE_THAN_SIMPLE_STEPS);
        }

        @ParameterizedTest(name = "foreign tea {0} kg of 100 -> {1}")
        @CsvSource({"10, QUALIFIES", "10.5, DOES_NOT_QUALIFY"})
        void teaBlendsMayContainTenPercentByWeight(String kg, Verdict expected) {
            Recipe recipe =
                    Recipe.of("090240")
                            .grown("Assam tea", "090240", "50")
                            .foreign("Kenyan tea", "090240", "8", kg)
                            .steps("MIXING_BLENDING");
            assertThat(verdict(recipe)).isEqualTo(expected);
        }

        @Test
        void biscuitsWithTooMuchImportedSugar() {
            Recipe recipe =
                    Recipe.of("190531")
                            .grown("Wheat flour", "110100", "20")
                            .foreign("Sugar", "170199", "20", "41")
                            .steps("OTHER_SUBSTANTIAL");
            OriginResult result = evaluate(recipe);
            assertThat(result.verdict()).isEqualTo(DOES_NOT_QUALIFY);
            assertThat(result.rules().get(0).alternatives().get(0).checks())
                    .anyMatch(
                            c ->
                                    c.outcome() == Outcome.FAIL
                                            && c.actual().compareTo(new BigDecimal("41")) == 0);
        }

        @Test
        void originatingButNotWhollyObtainedNeedsAReview() {
            assertThat(
                            verdict(
                                    Recipe.of("090411")
                                            .made("Pepper of unclear farm origin", "090411", "50")))
                    .isEqualTo(NEEDS_REVIEW);
        }

        @Test
        void mangoPulpHasNoPrintedRule() {
            OriginResult result =
                    evaluate(
                            Recipe.of("200899")
                                    .foreign("Sugar", "170199", "5", "10")
                                    .steps("OTHER_SUBSTANTIAL"));
            assertThat(result.verdict()).isEqualTo(NEEDS_REVIEW);
            assertThat(result.nextSteps()).extracting(NextStep::action).contains(Action.ASK_EXPERT);
        }
    }

    @Test
    void steelTubesMustBeMeltedHere() {
        Recipe rolled =
                Recipe.of("730640").foreign("Coil", "721914", "60").steps("OTHER_SUBSTANTIAL");
        Recipe melted = Recipe.of("730640").foreign("Scrap", "720421", "30").steps("MELT_AND_POUR");
        assertThat(verdict(rolled)).isEqualTo(DOES_NOT_QUALIFY);
        assertThat(verdict(melted)).isEqualTo(QUALIFIES);
    }

    @Test
    void aReactionInIndiaMakesAMedicineIndian() {
        Recipe recipe =
                Recipe.of("300490")
                        .foreign("Same-subheading bulk", "300490", "80")
                        .steps("CHEMICAL_REACTION");
        assertThat(evaluate(recipe).headline()).contains("option 2 of 6");
    }

    @Test
    void warnsIfTheResultDependsOnAMissingSupplierDeclaration() {
        Recipe recipe =
                Recipe.of("620520")
                        .madeWithoutProof("Fabric", "520831", "40")
                        .steps("MAKING_UP")
                        .foreign("Button", "960621", "1");
        OriginResult result = evaluate(recipe);
        assertThat(result.verdict()).isEqualTo(QUALIFIES);
        assertThat(result.unproven()).containsExactly("Fabric");
        assertThat(result.nextSteps().get(0).action()).isEqualTo(Action.COLLECT_PROOF);
    }

    @Test
    void asksWhatIsDoneInIndia() {
        OriginResult result = evaluate(Recipe.of("711319").foreign("Gold", "710812", "60"));
        assertThat(result.verdict()).isEqualTo(NEEDS_REVIEW);
        assertThat(result.nextSteps()).extracting(NextStep::action).contains(Action.CLARIFY);
    }

    @Test
    void severalRowsForOneCodeAskForTheRightDescription() {
        Recipe feltTowel =
                Recipe.of("630260").foreign("Yarn", "520512", "20").steps("WEAVING", "MAKING_UP");
        OriginResult open = evaluate(feltTowel);
        assertThat(open.verdict()).isEqualTo(NEEDS_REVIEW);
        assertThat(open.nextSteps())
                .extracting(NextStep::action)
                .contains(Action.CHOOSE_DESCRIPTION);

        String others = RULES.rulesFor(new HsCode("630260")).get(2).id();
        assertThat(evaluator.evaluate(feltTowel.build(), others).verdict()).isEqualTo(QUALIFIES);
    }

    @Test
    void rejectsARuleOfAnotherProduct() {
        Production production = Recipe.of("620520").foreign("Yarn", "520512", "1").build();
        assertThatThrownBy(() -> evaluator.evaluate(production, "nope"))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    @DisplayName("Property: more foreign value never improves the verdict")
    void moreForeignValueNeverHelps() {
        Random random = new Random(20261221);
        List<String> products =
                List.of("870899", "392690", "760820", "940360", "300490", "841370", "711719");
        for (int i = 0; i < 2_000; i++) {
            String product = products.get(random.nextInt(products.size()));
            String material = random.nextBoolean() ? product : "720851";
            int low = random.nextInt(95);
            int high = low + random.nextInt(100 - low);
            Verdict cheaper =
                    verdict(
                            Recipe.of(product)
                                    .foreign("Part", material, "" + low)
                                    .steps("OTHER_SUBSTANTIAL"));
            Verdict dearer =
                    verdict(
                            Recipe.of(product)
                                    .foreign("Part", material, "" + high)
                                    .steps("OTHER_SUBSTANTIAL"));
            assertThat(dearer.ordinal())
                    .as("%s from %s: %d vs %d", product, material, low, high)
                    .isGreaterThanOrEqualTo(cheaper.ordinal());
        }
    }
}
