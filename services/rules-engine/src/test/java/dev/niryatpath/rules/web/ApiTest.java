package dev.niryatpath.rules.web;

import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.hasSize;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest
@AutoConfigureMockMvc
class ApiTest {

    @Autowired private MockMvc http;

    @Test
    void evaluatesAnOriginRequest() throws Exception {
        String body =
                """
                {"hsCode": "620520", "exWorksPrice": 8, "fobPrice": 8.4,
                 "materials": [{"name": "Yarn", "hsCode": "520512", "origin": "NON_ORIGINATING", "value": 1.7}],
                 "operations": ["WEAVING", "MAKING_UP"]}
                """;
        http.perform(
                        post("/v1/origin/evaluations")
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(body))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.verdict").value("QUALIFIES"))
                .andExpect(jsonPath("$.rules[0].alternatives[0].checks[0].kind").value("PROCESS"))
                .andExpect(jsonPath("$.figures.foreignShareOfExWorks").value(21.25));
    }

    @Test
    void namesEveryWrongField() throws Exception {
        String body =
                """
                {"hsCode": "62", "exWorksPrice": -1,
                 "materials": [{"name": "", "hsCode": "abc", "origin": "NON_ORIGINATING", "value": 1}]}
                """;
        http.perform(
                        post("/v1/origin/evaluations")
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(body))
                .andExpect(status().isBadRequest())
                .andExpect(content().contentType(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.errors", hasSize(4)))
                .andExpect(jsonPath("$.errors[*].field", hasItem("materials[0].hsCode")));
    }

    @Test
    void wrongRuleIsAnUnderstandableError() throws Exception {
        String body =
                """
                {"hsCode": "620520", "ruleId": "other",
                 "materials": [{"name": "Yarn", "hsCode": "520512", "origin": "NON_ORIGINATING", "value": 1}]}
                """;
        http.perform(
                        post("/v1/origin/evaluations")
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(body))
                .andExpect(status().isUnprocessableContent())
                .andExpect(jsonPath("$.detail", containsString("does not apply")));
    }

    @Test
    void misspelledProductionStepIsNotSilentlyIgnored() throws Exception {
        String body =
                """
                {"hsCode": "610910", "operations": ["KNITTING"],
                 "materials": [{"name": "Yarn", "hsCode": "520512", "origin": "NON_ORIGINATING", "value": 1}]}
                """;
        http.perform(
                        post("/v1/origin/evaluations")
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(body))
                .andExpect(status().isUnprocessableContent())
                .andExpect(jsonPath("$.detail", containsString("KNITTING")));
    }

    @Test
    void listsRulesWithTheirQuota() throws Exception {
        http.perform(get("/v1/origin/rules/0306.17"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.rules", hasSize(1)))
                .andExpect(jsonPath("$.rules[0].alternatives[0][0].kind").value("WO_MATERIALS"))
                .andExpect(jsonPath("$.quota.tonnesPerYear").value(6300));
    }

    @Test
    void comparesLandedCost() throws Exception {
        String body =
                """
                {"goodsValue": 1000, "freight": 0, "insurance": 0, "handling": 0, "netWeightKg": 10, "units": 100,
                 "vatPercent": 19, "dutyToday": {"percent": 12, "perHundredKg": 0},
                 "dutyUnderAgreement": {"percent": 0, "perHundredKg": 0}}
                """;
        http.perform(post("/v1/landed-costs").contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.buyerSaves").value(120.00));
    }

    @Test
    void isHealthyAndDescribesItself() throws Exception {
        http.perform(get("/actuator/health/readiness")).andExpect(status().isOk());
        http.perform(get("/openapi.json"))
                .andExpect(jsonPath("$.info.title").value("NiryatPath rules engine"));
    }
}
