package dev.niryatpath.rules.shared;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonValue;
import java.util.Collection;

/** A Harmonized System code. "6109.10", "6109 10 00" and "610910" are the same product group. */
public record HsCode(@JsonValue String digits) {

    @JsonCreator(mode = JsonCreator.Mode.DELEGATING)
    public HsCode {
        digits = digits.replaceAll("\\D", "");
        if (digits.length() < 2 || digits.length() > 10) {
            throw new IllegalArgumentException("An HS code has 2 to 10 digits.");
        }
    }

    public int chapter() {
        return Integer.parseInt(digits.substring(0, 2));
    }

    public int length() {
        return digits.length();
    }

    /** Do both codes start with the same {@code count} digits? */
    public boolean sharesPrefix(HsCode other, int count) {
        return length() >= count
                && other.length() >= count
                && digits.regionMatches(0, other.digits, 0, count);
    }

    /** Matches a prefix ("42") or an inclusive range of prefixes ("6101-6117"). */
    public boolean matches(String spec) {
        String[] ends = spec.split("-", 2);
        String low = ends[0];
        String high = ends[ends.length - 1];
        return head(low.length()).compareTo(low) >= 0 && head(high.length()).compareTo(high) <= 0;
    }

    public boolean matchesAny(Collection<String> specs) {
        return specs.stream().anyMatch(this::matches);
    }

    private String head(int count) {
        return digits.substring(0, Math.min(count, digits.length()));
    }

    @Override
    public String toString() {
        return digits;
    }
}
