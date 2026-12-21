package dev.niryatpath.rules.origin;

/**
 * A production step the exporter can tick. {@code simple} steps never give origin (Article 3.5).
 */
public record Operation(String code, String label, String labelHi, String help, boolean simple) {}
