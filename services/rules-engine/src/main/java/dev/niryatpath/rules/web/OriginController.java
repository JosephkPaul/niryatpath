package dev.niryatpath.rules.web;

import dev.niryatpath.rules.origin.OriginEvaluator;
import dev.niryatpath.rules.origin.OriginQuota;
import dev.niryatpath.rules.origin.OriginResult;
import dev.niryatpath.rules.origin.OriginRule;
import dev.niryatpath.rules.origin.RuleBook;
import dev.niryatpath.rules.shared.HsCode;
import io.micrometer.core.instrument.MeterRegistry;
import jakarta.validation.Valid;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/v1/origin")
class OriginController {

    /** Rules that apply to a product, with the quota alternative if the agreement offers one. */
    record RulesResponse(String hsCode, List<OriginRule> rules, OriginQuota quota) {}

    private final RuleBook ruleBook;
    private final OriginEvaluator evaluator;
    private final MeterRegistry meters;

    OriginController(RuleBook ruleBook, OriginEvaluator evaluator, MeterRegistry meters) {
        this.ruleBook = ruleBook;
        this.evaluator = evaluator;
        this.meters = meters;
    }

    @GetMapping("/rules/{hsCode}")
    RulesResponse rules(@PathVariable String hsCode) {
        HsCode code = new HsCode(hsCode);
        return new RulesResponse(
                code.digits(), ruleBook.rulesFor(code), ruleBook.quotaFor(code).orElse(null));
    }

    @PostMapping("/evaluations")
    OriginResult evaluate(@Valid @RequestBody OriginRequest request) {
        OriginResult result = evaluator.evaluate(request.toProduction(), request.ruleId());
        meters.counter("origin.evaluations", "verdict", result.verdict().name()).increment();
        return result;
    }
}
