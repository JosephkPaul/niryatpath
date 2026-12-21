package dev.niryatpath.rules.origin;

/** What a material is used for. The treaty ignores some uses when it decides origin. */
public enum MaterialRole {
    INPUT(true, true),
    /** Linings and interlinings are left out of the 9 % textile tolerance (Annex 3-A, Note 8). */
    LINING(true, true),
    /** Retail packaging counts only towards a value limit (Article 3.10). */
    RETAIL_PACKAGING(false, true),
    /** Accessories, spare parts and manuals count only towards a value limit (Article 3.8). */
    ACCESSORY(false, true),
    /** Shipping packaging never counts (Article 3.9). */
    SHIPPING_PACKAGING(false, false);

    private final boolean mustMeetRule;
    private final boolean countsTowardsValue;

    MaterialRole(boolean mustMeetRule, boolean countsTowardsValue) {
        this.mustMeetRule = mustMeetRule;
        this.countsTowardsValue = countsTowardsValue;
    }

    boolean mustMeetRule() {
        return mustMeetRule;
    }

    boolean countsTowardsValue() {
        return countsTowardsValue;
    }
}
