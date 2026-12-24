package dev.niryatpath.rules.shared;

import java.math.BigDecimal;
import java.math.RoundingMode;

/** Percentages on exact decimals. Comparisons never round, only the numbers we show do. */
public final class Percent {

    private static final BigDecimal HUNDRED = BigDecimal.valueOf(100);

    private Percent() {}

    /** {@code part} as a percentage of {@code whole}, rounded to two decimals for display. */
    public static BigDecimal of(BigDecimal part, BigDecimal whole) {
        return part.multiply(HUNDRED).divide(whole, 2, RoundingMode.HALF_UP);
    }

    public static boolean isAtMost(BigDecimal part, BigDecimal whole, BigDecimal limit) {
        return part.multiply(HUNDRED).compareTo(limit.multiply(whole)) <= 0;
    }

    public static boolean isAtLeast(BigDecimal part, BigDecimal whole, BigDecimal limit) {
        return part.multiply(HUNDRED).compareTo(limit.multiply(whole)) >= 0;
    }

    /** The amount that {@code percent} of {@code whole} stands for. */
    public static BigDecimal amount(BigDecimal percent, BigDecimal whole) {
        return percent.multiply(whole).divide(HUNDRED, 4, RoundingMode.HALF_UP);
    }
}
