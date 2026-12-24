package dev.niryatpath.rules.web;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

/**
 * The settings of the live version: a key in front of everything, and no pages with documentation.
 */
@SpringBootTest(properties = "engine.edge-key=a-key-for-tests")
@AutoConfigureMockMvc
@ActiveProfiles("live")
class EdgeKeyFilterTest {

    private static final String RULES = "/v1/origin/rules/6109";

    @Autowired private MockMvc http;

    @Test
    void answersWithTheKey() throws Exception {
        http.perform(get(RULES).header(EdgeKeyFilter.HEADER, "a-key-for-tests"))
                .andExpect(status().isOk());
    }

    @ParameterizedTest
    @ValueSource(strings = {RULES, "/actuator/prometheus", "/actuator/health", "/v1/none"})
    void refusesWithoutTheKey(String path) throws Exception {
        http.perform(get(path)).andExpect(status().isForbidden()).andExpect(content().string(""));
        http.perform(get(path).header(EdgeKeyFilter.HEADER, "wrong"))
                .andExpect(status().isForbidden());
    }

    @Test
    void saysThatItLives() throws Exception {
        http.perform(get("/actuator/health/readiness")).andExpect(status().isOk());
    }

    @Test
    void hasNoDocumentationPages() throws Exception {
        http.perform(get("/openapi.json").header(EdgeKeyFilter.HEADER, "a-key-for-tests"))
                .andExpect(status().isNotFound());
    }
}
