package dev.niryatpath.rules.origin;

/** Where a material comes from, in the terms of Chapter 3 of the agreement. */
public enum MaterialOrigin {
    /** Grown, harvested, born, farmed, caught or mined in India or the EU (Article 3.3). */
    WHOLLY_OBTAINED,
    /**
     * Made in India or the EU and meets its own origin rule. EU materials count too (Article 3.6).
     */
    ORIGINATING,
    /** Comes from anywhere else, or nobody can prove its origin. */
    NON_ORIGINATING
}
