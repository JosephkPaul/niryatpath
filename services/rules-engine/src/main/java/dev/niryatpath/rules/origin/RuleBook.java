package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.HsCode;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.json.JsonMapper;

/**
 * All origin rules, loaded once at start-up. A broken file stops the service instead of giving
 * wrong answers.
 */
@Component
public class RuleBook {

    private static final JsonMapper MAPPER =
            JsonMapper.builder()
                    .disable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
                    .disable(DeserializationFeature.FAIL_ON_NULL_FOR_PRIMITIVES)
                    .build();

    private final List<OriginRule> rules;
    private final List<OriginQuota> quotas;
    private final Map<String, Operation> operations;

    public RuleBook() {
        this.rules = read("origin_rules.json", new TypeReference<>() {});
        this.quotas = read("origin_quotas.json", new TypeReference<>() {});
        List<Operation> known = read("operations.json", new TypeReference<>() {});
        this.operations =
                known.stream()
                        .collect(
                                Collectors.toUnmodifiableMap(Operation::code, Function.identity()));
    }

    public List<OriginRule> rulesFor(HsCode product) {
        return rules.stream().filter(rule -> rule.covers(product)).toList();
    }

    public Optional<OriginQuota> quotaFor(HsCode product) {
        return quotas.stream().filter(quota -> quota.covers(product)).findFirst();
    }

    boolean isSimple(String operationCode) {
        return operations.get(operationCode).simple();
    }

    /**
     * A misspelled step would silently turn a good product into a refused one, so it is an error.
     */
    void requireKnown(Set<String> operationCodes) {
        List<String> unknown =
                operationCodes.stream()
                        .filter(code -> !operations.containsKey(code))
                        .sorted()
                        .toList();
        if (!unknown.isEmpty()) {
            throw new IllegalArgumentException(
                    "Unknown production steps: "
                            + String.join(", ", unknown)
                            + ". Use the codes from operations.json, or OTHER_SUBSTANTIAL for other"
                            + " real manufacturing.");
        }
    }

    public int size() {
        return rules.size();
    }

    private static <T> T read(String file, TypeReference<T> type) {
        try (InputStream in = new ClassPathResource("reference/" + file).getInputStream()) {
            return MAPPER.readValue(in, type);
        } catch (IOException e) {
            throw new UncheckedIOException("Cannot read " + file, e);
        }
    }
}
